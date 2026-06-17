"""Persistencia inline del consumo: escribe McpToolCall + McpUsageEvent.

Por cada UsageEvent del ToolResult busca el pricing en models_provider (un único
query para todos los modelos), congela el precio unitario en el evento y calcula
el costo. El total se denormaliza como rollup en el McpToolCall.
"""

from dataclasses import dataclass
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared import discord_models as dmodels
from shared import retrivediscord_models as rmodels
from ..services.types import ToolResult, UsageEvent

from shared.logging_config import get_logger

logger = get_logger(module_name="recorder", DIR="DiscordEchoRetrive")


@dataclass
class UsageSummary:
    input_tokens: int
    output_tokens: int
    cost: float


@dataclass
class RecordOutcome:
    tool_call_id: int
    usage: UsageSummary


async def _pricing_map(session: AsyncSession, model_names: List[str]) -> dict:
    """{model_name: (id, price_in, price_out)} para los modelos presentes."""
    if not model_names:
        return {}
    stmt = select(dmodels.ModelsProvider).where(dmodels.ModelsProvider.model_name.in_(set(model_names)))
    rows = (await session.execute(stmt)).scalars().all()
    return {
        m.model_name: (m.id, m.pricing_input_tokens or 0.0, m.pricing_output_tokens or 0.0)
        for m in rows
    }


def _build_event(usage: UsageEvent, pricing: dict) -> rmodels.McpUsageEvent:
    provider_id, price_in, price_out = pricing.get(usage.model_name, (None, None, None))
    cost = 0.0
    if price_in is not None:
        cost = usage.input_tokens * price_in + usage.output_tokens * (price_out or 0.0)
    return rmodels.McpUsageEvent(
        kind=usage.kind,
        model_name=usage.model_name,
        model_provider_id=provider_id,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        unit_price_input=price_in,
        unit_price_output=price_out,
        cost=cost,
    )


async def record_tool_call(
    session: AsyncSession,
    *,
    client_id: int,
    api_key_id: int,
    tool_name: str,
    params: dict,
    status: str,
    latency_ms: int,
    result: Optional[ToolResult] = None,
    error_message: Optional[str] = None,
) -> RecordOutcome:
    """Inserta el McpToolCall y sus McpUsageEvent en una sola transacción y commitea."""
    usage_events = result.usage if result else []
    pricing = await _pricing_map(session, [u.model_name for u in usage_events])

    events = [_build_event(u, pricing) for u in usage_events]
    total_in = sum(e.input_tokens for e in events)
    total_out = sum(e.output_tokens for e in events)
    total_cost = sum(e.cost for e in events)

    tool_call = rmodels.McpToolCall(
        client_id=client_id,
        api_key_id=api_key_id,
        tool_name=tool_name,
        params=params,
        status=status,
        error_message=error_message,
        latency_ms=latency_ms,
        total_input_tokens=total_in,
        total_output_tokens=total_out,
        total_cost=total_cost,
        usage_events=events,
    )
    session.add(tool_call)
    await session.commit()
    await session.refresh(tool_call)

    return RecordOutcome(
        tool_call_id=tool_call.id,
        usage=UsageSummary(input_tokens=total_in, output_tokens=total_out, cost=total_cost),
    )
