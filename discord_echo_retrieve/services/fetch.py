"""Acceso a datos asíncrono (select() + AsyncSession) para los tres pipelines.

Reescritura async de las queries de v1; v2 no importa nada de v1. Solo lee de los
modelos de Discord (src/discord_models.py).
"""

import bisect
from datetime import datetime, timedelta
from typing import Dict, List, Literal, TypedDict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared import discord_models as models
from .. import conf
from .format_messages import format_messages

from shared.logging_config import get_logger

logger = get_logger(module_name="fetch", DIR="DiscordEchoRetrive")


# ---------------------------------------------------------------------------
# BM25: resúmenes cuyo intervalo interseca [start, end]
# ---------------------------------------------------------------------------
class SummaryRecord(TypedDict):
    summary: str
    summary_id: int
    channel_id: int
    channel_name: str
    server_name: str
    start_time: str
    end_time: str


async def fetch_summaries_in_interval(
    session: AsyncSession, start_date: datetime, end_date: datetime
) -> List[SummaryRecord]:
    stmt = (
        select(
            models.DiscordChannelChronologicalSummary,
            models.DiscordChannel,
            models.DiscordGuild,
        )
        .join(
            models.DiscordChannel,
            models.DiscordChannelChronologicalSummary.channel_id == models.DiscordChannel.id,
        )
        .outerjoin(
            models.DiscordGuild,
            models.DiscordChannel.guild_id == models.DiscordGuild.id,
        )
        .where(
            models.DiscordChannelChronologicalSummary.start_time <= end_date,
            models.DiscordChannelChronologicalSummary.end_time >= start_date,
            models.DiscordChannelChronologicalSummary.summary.isnot(None),
        )
    )

    rows = (await session.execute(stmt)).all()
    logger.info(f"BM25: {len(rows)} summaries en [{start_date} .. {end_date}]")

    results: List[SummaryRecord] = []
    for summary, channel, guild in rows:
        results.append(
            {
                "summary": summary.summary,
                "summary_id": summary.id,
                "channel_id": channel.id,
                "channel_name": channel.name,
                "server_name": guild.name if guild else "desconocido",
                "start_time": summary.start_time.strftime("%d/%m/%Y %H:%M") if summary.start_time else "",
                "end_time": summary.end_time.strftime("%d/%m/%Y %H:%M") if summary.end_time else "",
            }
        )
    return results


# ---------------------------------------------------------------------------
# NaiveRag: chunks por producto punto, filtrados por intersección de intervalos
# ---------------------------------------------------------------------------
class ChunkResult(TypedDict):
    chunk: str
    summary_id: int
    channel_id: int
    channel_name: str
    server_name: str
    start_time: str
    end_time: str


async def fetch_relevant_chunks(
    session: AsyncSession,
    query_embedding: List[float],
    start_date: datetime,
    end_date: datetime,
    top_k: int,
) -> List[ChunkResult]:
    stmt = (
        select(
            models.DiscordChunkEmbeddings,
            models.DiscordChannelChronologicalSummary,
            models.DiscordChannel,
            models.DiscordGuild,
        )
        .join(
            models.DiscordChannelChronologicalSummary,
            models.DiscordChunkEmbeddings.summary_id == models.DiscordChannelChronologicalSummary.id,
        )
        .join(
            models.DiscordChannel,
            models.DiscordChannelChronologicalSummary.channel_id == models.DiscordChannel.id,
        )
        .outerjoin(
            models.DiscordGuild,
            models.DiscordChannel.guild_id == models.DiscordGuild.id,
        )
        .where(
            models.DiscordChannelChronologicalSummary.start_time <= end_date,
            models.DiscordChannelChronologicalSummary.end_time >= start_date,
        )
        .order_by(models.DiscordChunkEmbeddings.embedding.max_inner_product(query_embedding))
        .limit(top_k)
    )

    rows = (await session.execute(stmt)).all()
    logger.info(f"NaiveRag: {len(rows)} chunks candidatos en [{start_date} .. {end_date}]")

    results: List[ChunkResult] = []
    for emb, summary, channel, guild in rows:
        results.append(
            {
                "chunk": emb.chunk,
                "summary_id": summary.id,
                "channel_id": channel.id,
                "channel_name": channel.name,
                "server_name": guild.name if guild else "desconocido",
                "start_time": summary.start_time.strftime("%d/%m/%Y %H:%M") if summary.start_time else "",
                "end_time": summary.end_time.strftime("%d/%m/%Y %H:%M") if summary.end_time else "",
            }
        )
    return results


# ---------------------------------------------------------------------------
# RegexSearch: mensajes por keyword + ventana de contexto por canal
# ---------------------------------------------------------------------------
class MessagesKeyWord(TypedDict):
    message_id: int
    message_create_at: datetime


class MergeMessages(TypedDict):
    messages: str
    channel_id: int
    start_time: str
    end_time: str
    channel_name: str
    server_name: str


async def fetch_messages_by_keyword(
    session: AsyncSession,
    key_word: str,
    type_search: Literal["ilike", "regex"],
    start_date: datetime,
    end_date: datetime,
) -> Dict[int, List[MessagesKeyWord]]:
    base = select(models.DiscordMessage).where(
        models.DiscordMessage.message_create_at.between(start_date, end_date)
    )

    if type_search == "ilike":
        stmt = base.where(models.DiscordMessage.content.ilike(f"%{key_word}%"))
    elif type_search == "regex":
        stmt = base.where(models.DiscordMessage.content.op("~*")(rf"\m{key_word}\M"))
    else:
        raise ValueError(f"type_search debe ser 'ilike' o 'regex'. Recibido: {type_search}")

    records = (await session.execute(stmt)).scalars().all()
    logger.info(f"Regex: {len(records)} mensajes con {type_search}:{key_word} en [{start_date} .. {end_date}]")

    if not records:
        raise ValueError(f"No se ha recuperado ningún mensaje con la key_word: {key_word}")

    if len(records) >= conf.MAX_MESSAGES_FETCHED:
        logger.warning(f"Demasiados mensajes con la key_word: {key_word} ({len(records)})")

    channels: Dict[int, List[MessagesKeyWord]] = {}
    for msg in records:
        channels.setdefault(msg.channel_id, []).append(
            {"message_id": msg.id, "message_create_at": msg.message_create_at}
        )
    return channels


def _estimate_tokens(msg: models.DiscordMessage) -> int:
    content = msg.content or ""
    display_name = msg.user_display_name or ""
    chars = len(content) + len(display_name) + 40
    return chars // conf.CHARS_PER_TOKEN


async def merge_message(
    session: AsyncSession, channel_id: int, messages_date: List[datetime]
) -> MergeMessages:
    """Crece una ventana de contexto (en tokens) alrededor de cada coincidencia,
    fusiona intervalos solapados y devuelve el transcript formateado del canal."""
    if not messages_date:
        return {}

    pivots = sorted(messages_date)
    outer_start = pivots[0] - timedelta(days=conf.MAX_WINDOW_DAYS)
    outer_end = pivots[-1] + timedelta(days=conf.MAX_WINDOW_DAYS)

    stmt = (
        select(models.DiscordMessage)
        .where(
            models.DiscordMessage.channel_id == channel_id,
            models.DiscordMessage.message_create_at.between(outer_start, outer_end),
        )
        .order_by(models.DiscordMessage.message_create_at)
    )
    messages_record = (await session.execute(stmt)).scalars().all()
    if not messages_record:
        return {}

    # Lógica de ventana: CPU/in-memory (rápida), no toca la BD.
    dates = [m.message_create_at for m in messages_record]
    prefix = [0]
    for m in messages_record:
        prefix.append(prefix[-1] + _estimate_tokens(m))

    def tokens_between(a: datetime, b: datetime) -> int:
        lo = bisect.bisect_left(dates, a)
        hi = bisect.bisect_right(dates, b)
        return prefix[hi] - prefix[lo]

    def grow(pivot: datetime, direction: int) -> int:
        d = conf.WINDOW_STEP_DAYS
        while True:
            if direction < 0:
                tok = tokens_between(pivot - timedelta(days=d), pivot)
            else:
                tok = tokens_between(pivot, pivot + timedelta(days=d))
            if tok > conf.CONTEXT_TOKEN_WINDOW or d >= conf.MAX_WINDOW_DAYS:
                return min(d, conf.MAX_WINDOW_DAYS)
            d += conf.WINDOW_STEP_DAYS

    intervals = []
    for pivot in pivots:
        back = grow(pivot, -1)
        fwd = grow(pivot, +1)
        intervals.append((pivot - timedelta(days=back), pivot + timedelta(days=fwd)))

    intervals.sort()
    merged = [intervals[0]]
    for s, e in intervals[1:]:
        ls, le = merged[-1]
        if s <= le:
            merged[-1] = (ls, max(le, e))
        else:
            merged.append((s, e))

    selected: List[models.DiscordMessage] = []
    for s, e in merged:
        lo = bisect.bisect_left(dates, s)
        hi = bisect.bisect_right(dates, e)
        selected.extend(messages_record[lo:hi])

    if not selected:
        return {}

    start_time = selected[0].message_create_at.strftime("%d/%m/%Y %H:%M")
    end_time = selected[-1].message_create_at.strftime("%d/%m/%Y %H:%M")
    messages = format_messages(messages_records=selected)

    channel = (
        await session.execute(
            select(models.DiscordChannel).where(models.DiscordChannel.id == channel_id)
        )
    ).scalar_one_or_none()
    guild = None
    if channel is not None:
        guild = (
            await session.execute(
                select(models.DiscordGuild).where(models.DiscordGuild.id == channel.guild_id)
            )
        ).scalar_one_or_none()

    return {
        "messages": messages,
        "channel_id": channel_id,
        "start_time": start_time,
        "end_time": end_time,
        "channel_name": channel.name if channel else "desconocido",
        "server_name": guild.name if guild else "desconocido",
    }
