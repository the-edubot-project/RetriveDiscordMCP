"""Schemas compartidos de la API v1."""

from typing import Optional
from pydantic import BaseModel, Field


class DateRangeRequest(BaseModel):
    query: str = Field(..., description="Consulta autocontenida sobre la información del Discord.")
    start_date: Optional[str] = Field(
        default=None, description="Inicio del intervalo 'YYYY-MM-DD'. Por defecto, últimos 4 meses."
    )
    end_date: Optional[str] = Field(
        default=None, description="Fin del intervalo 'YYYY-MM-DD'. Por defecto, la fecha actual."
    )


class UsageSummary(BaseModel):
    input_tokens: int
    output_tokens: int
    cost: float


class ToolResponse(BaseModel):
    result: str
    tool_call_id: int
    usage: UsageSummary
