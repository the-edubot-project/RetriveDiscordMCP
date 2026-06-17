"""Pipeline BM25: intervalo -> BM25 -> reranker -> [LLM en answer].

Devuelve ToolResult(output, usage). `search` genera 1 UsageEvent de reranker;
`answer` añade además 1 UsageEvent de LLM.
"""

import asyncio
from typing import List, Optional, Tuple

from langchain_core.language_models.chat_models import BaseChatModel

from sqlalchemy.ext.asyncio import AsyncSession

from .. import conf
from ..prompts import PROMPT_FINAL_ANSWER
from .bm25_rank import bm25_top_k
from .dates import resolve_interval
from .fetch import SummaryRecord, fetch_summaries_in_interval
from .reranker import rerank
from .types import ToolResult, UsageEvent

from shared.logging_config import get_logger

logger = get_logger(module_name="bm25_service", DIR="DiscordEchoRetrive")


def _format(summaries: List[SummaryRecord]) -> str:
    blocks = []
    for s in summaries:
        title = (
            f"# Nombre del server de discord: {s.get('server_name')} "
            f"Nombre del canal: {s.get('channel_name')} "
            f"Fecha: desde {s.get('start_time')} hasta {s.get('end_time')}"
        )
        blocks.append("\n\n".join([title, s.get("summary") or "", "---"]))
    return "\n\n\n\n".join(blocks)


class Bm25Service:
    def __init__(self, llm: BaseChatModel, llm_model: str, reranker_api_key: str):
        self.llm = llm
        self.llm_model = llm_model
        self.reranker_api_key = reranker_api_key

    async def _retrieve(
        self, session: AsyncSession, query: str, start_date: Optional[str], end_date: Optional[str]
    ) -> Tuple[List[SummaryRecord], List[UsageEvent]]:
        start_dt, end_dt = resolve_interval(start_date, end_date, conf.DEFAULT_LOOKBACK_MONTHS)

        candidates = await fetch_summaries_in_interval(session, start_dt, end_dt)
        if not candidates:
            return [], []

        # BM25 es CPU-bound: lo sacamos del event loop para no bloquear bajo carga.
        documents = [c.get("summary") or "" for c in candidates]
        bm25_ranked = await asyncio.to_thread(bm25_top_k, query, documents, conf.TOP_K_BM25)
        top_candidates = [candidates[i] for i, _ in bm25_ranked]

        rerank_docs = [c.get("summary") or "" for c in top_candidates]
        rr = await rerank(query, rerank_docs, self.reranker_api_key, conf.TOP_K_RERANK_BM25)
        usage = [UsageEvent(kind="reranker", model_name=conf.RERANKER_MODEL, input_tokens=rr.input_tokens)]

        return [top_candidates[i] for i, _ in rr.ranked], usage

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
