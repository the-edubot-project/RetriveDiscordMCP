"""Tipos compartidos por la capa de servicio.

Toda función de servicio devuelve un `ToolResult`: el texto que se entrega al MCP
más la lista de `UsageEvent` (una por invocación de modelo) que el recorder usará
para calcular el costo y persistir los McpUsageEvent.
"""

from dataclasses import dataclass, field
from typing import List, Literal

UsageKind = Literal["llm", "reranker", "embedding"]


@dataclass
class UsageEvent:
    kind: UsageKind
    model_name: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ToolResult:
    output: str
    usage: List[UsageEvent] = field(default_factory=list)
