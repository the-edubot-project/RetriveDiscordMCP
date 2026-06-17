"""Pipeline RegexSearch: mensajes por keyword -> ventana de contexto por canal ->
una respuesta parcial por canal (LLM, concurrente con semáforo) -> concatenación.

Devuelve ToolResult con UN UsageEvent de LLM cuyos tokens son la suma de todas
las respuestas parciales.
"""

import asyncio
from typing import List, Literal, Optional, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel

from sqlalchemy.ext.asyncio import AsyncSession

from .. import conf
from ..prompts import PROMPT_CHANNEL_MESSAGES
from .dates import resolve_interval
from .fetch import MergeMessages, fetch_messages_by_keyword, merge_message
from .types import ToolResult, UsageEvent

from shared.logging_config import get_logger

logger = get_logger(module_name="regex_service", DIR="DiscordEchoRetrive")


class _PartialResult(TypedDict):
    response: str
    input_tokens: int
    output_tokens: int
    title: str


class RegexService:
    def __init__(self, llm: BaseChatModel, llm_model: str, semaphore: asyncio.Semaphore):
        self.llm = llm
        self.llm_model = llm_model
        self.semaphore = semaphore

    async def _partial(self, prompt: str, title: str) -> Optional[_PartialResult]:
        async with self.semaphore:
            try:
                ai_message = await self.llm.ainvoke(prompt)
                meta = ai_message.usage_metadata or {}
                return {
                    "response": ai_message.content,
                    "input_tokens": meta.get("input_tokens", 0),
                    "output_tokens": meta.get("output_tokens", 0),
                    "title": title,
                }
            except Exception as e:
                logger.error(f"Error en respuesta parcial: {e}")
                return None

    async def search(
        self,
        session: AsyncSession,
        key_word: str,
        type_search: Literal["ilike", "regex"],
        query: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> ToolResult:
        start_dt, end_dt = resolve_interval(start_date, end_date, conf.DEFAULT_LOOKBACK_MONTHS)

        channel_dict = await fetch_messages_by_keyword(session, key_word, type_search, start_dt, end_dt)

        # Ventana de contexto por canal (queries async, secuencial sobre la misma sesión).
        merged: List[MergeMessages] = []
        for channel_id, hits in channel_dict.items():
            dates = [h.get("message_create_at") for h in hits]
            result = await merge_message(session, channel_id, dates)
            if result:
                merged.append(result)

        # Construir prompts y validar presupuesto aproximado de tokens.
        prompts = []
        aprox_tokens = 0
        for item in merged:
            prompt = PROMPT_CHANNEL_MESSAGES.format(
                channel_name=item.get("channel_name"),
                query=query,
                messages=item.get("messages"),
            )
            aprox_tokens += len(prompt) / 4
            title = (
                f"# Nombre del server de discord: {item.get('server_name')} "
                f"Nombre del canal: {item.get('channel_name')} "
                f"Fecha: desde {item.get('start_time')} hasta {item.get('end_time')}"
            )
            prompts.append((prompt, title))

        if aprox_tokens > conf.MAX_APROX_TOKENS:
            raise ValueError(
                f"Se han extraído demasiados mensajes para las respuestas parciales "
                f"(tokens aproximados: {aprox_tokens:.0f})."
            )

        results = await asyncio.gather(*[self._partial(p, t) for p, t in prompts])

        input_tokens, output_tokens = 0, 0
        blocks = []
        for r in results:
            if not r:
                continue
            input_tokens += r["input_tokens"]
            output_tokens += r["output_tokens"]
            blocks.append("\n\n".join([r["title"], r["response"], "---"]))

        usage = [
            UsageEvent(
                kind="llm",
                model_name=self.llm_model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        ]
        return ToolResult(output="\n\n\n\n".join(blocks), usage=usage)
