"""Pipeline NaiveRag: embedding -> producto punto -> reranker -> [LLM en answer].

`search` genera UsageEvents de embedding + reranker; `answer` añade el de LLM.
Los tokens del embedding se aproximan con el tokenizer de Gemma (LangChain no los
expone).
"""

from typing import List, Optional, Tuple

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel

from sqlalchemy.ext.asyncio import AsyncSession

from .. import conf
from ..prompts import PROMPT_FINAL_ANSWER
from .dates import resolve_interval
from .fetch import ChunkResult, fetch_relevant_chunks
from .reranker import rerank
from .token_counter import count_tokens
from .types import ToolResult, UsageEvent

from shared.logging_config import get_logger

logger = get_logger(module_name="naive_rag_service", DIR="DiscordEchoRetrive")


def _format(chunks: List[ChunkResult]) -> str:
    blocks = []
    for c in chunks:
        title = (
            f"# Nombre del server de discord: {c.get('server_name')} "
            f"Nombre del canal: {c.get('channel_name')} "
            f"Fecha: desde {c.get('start_time')} hasta {c.get('end_time')}"
        )
        blocks.append("\n\n".join([title, c.get("chunk") or "", "---"]))
    return "\n\n\n\n".join(blocks)


class NaiveRagService:
    def __init__(self, llm: BaseChatModel, llm_model: str, embeddings: Embeddings, reranker_api_key: str):
        self.llm = llm
        self.llm_model = llm_model
        self.embeddings = embeddings
        self.reranker_api_key = reranker_api_key

    async def _retrieve(
        self, session: AsyncSession, query: str, start_date: Optional[str], end_date: Optional[str]
    ) -> Tuple[List[ChunkResult], List[UsageEvent]]:
        start_dt, end_dt = resolve_interval(start_date, end_date, conf.DEFAULT_LOOKBACK_MONTHS)

        query_embedding = await self.embeddings.aembed_query(query)
        usage = [
            UsageEvent(kind="embedding", model_name=conf.EMBEDDING_MODEL, input_tokens=count_tokens(query))
        ]

        candidates = await fetch_relevant_chunks(
            session, query_embedding, start_dt, end_dt, conf.TOP_K_EMBEDDING
        )
        if not candidates:
            return [], usage

        documents = [c.get("chunk") or "" for c in candidates]
        rr = await rerank(query, documents, self.reranker_api_key, conf.TOP_K_RERANK_NAIVE)
        usage.append(UsageEvent(kind="reranker", model_name=conf.RERANKER_MODEL, input_tokens=rr.input_tokens))

        return [candidates[i] for i, _ in rr.ranked], usage

    async def search(
        self, session: AsyncSession, query: str, start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> ToolResult:
        top, usage = await self._retrieve(session, query, start_date, end_date)
        if not top:
            return ToolResult(output="No se encontró información en el intervalo de tiempo indicado.", usage=usage)
        return ToolResult(output=_format(top), usage=usage)

    async def answer(
        self, session: AsyncSession, query: str, start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> ToolResult:
        top, usage = await self._retrieve(session, query, start_date, end_date)
        if not top:
            return ToolResult(output="No se encontró información en el intervalo de tiempo indicado.", usage=usage)

        prompt = PROMPT_FINAL_ANSWER.format(query=query, documents=_format(top))
        ai_message = await self.llm.ainvoke(prompt)
        meta = ai_message.usage_metadata or {}
        usage.append(
            UsageEvent(
                kind="llm",
                model_name=self.llm_model,
                input_tokens=meta.get("input_tokens", 0),
                output_tokens=meta.get("output_tokens", 0),
            )
        )
        return ToolResult(output=ai_message.content, usage=usage)
