from sqlalchemy import (
    Column,
    BigInteger,
    Integer,
    String,
    DateTime,
    Text,
    func,
    Boolean,
    Enum,
    ForeignKey,
    Float,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

# Compartimos el mismo Base/MetaData que los modelos de Discord: estas tablas
# viven en la misma base de datos y `mcp_usage_events` referencia
# `models_provider` (definida en discord_models.py) para el pricing.
from shared.discord_models import Base


# ---------------------------------------------------------------------------
# Tracking del MCP de recuperación de información de Discord.
#
# Modelo de datos: una petición HTTP que llega desde el MCP de un usuario es
# UN `McpToolCall`. Como una sola tool puede disparar varias invocaciones de
# modelo (p. ej. RegexSearch hace N resúmenes con LLM; NaiveRag hace 1 embedding
# + 1 reranker + 1 LLM), los tokens se desglosan en `McpUsageEvent` (un evento
# por invocación de modelo). El total se denormaliza en `McpToolCall` como rollup
# para consultar consumo rápido sin agregar la tabla hija.
#
#   mcp_clients ──1:N── mcp_api_keys
#        │                   │
#        └────────1:N────────┴──→ mcp_tool_calls ──1:N──→ mcp_usage_events ──N:1──→ models_provider
# ---------------------------------------------------------------------------


class McpClient(Base):
    """Usuario/tenant que tiene acceso al MCP. Todos consultan el corpus completo
    (sin restricción de canales/servidores)."""

    __tablename__ = "mcp_clients"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    email = Column(String, nullable=True, index=True)
    # Identidad OAuth: el `sub` del IdP (WorkOS AuthKit). Es la clave por la que el
    # MCP resuelve/crea al cliente cuando la auth es por OAuth. Nullable para filas
    # legacy creadas con manage_keys (modo `dek_`).
    subject = Column(String, nullable=True, unique=True, index=True)
    status = Column(
        Enum("active", "suspended", name="mcp_client_status"),
        nullable=False,
        server_default="active",
    )
    created_at = Column(DateTime, server_default=func.now())

    api_keys = relationship("McpApiKey", back_populates="client")
    tool_calls = relationship("McpToolCall", back_populates="client")


class McpApiKey(Base):
    """API key que identifica al cliente en cada petición del MCP. Un cliente
    puede tener varias (rotación/revocación). Solo se guarda el hash; el secreto
    en claro nunca se persiste."""

    __tablename__ = "mcp_api_keys"

    id = Column(Integer, primary_key=True, autoincrement=True)
    client_id = Column(Integer, ForeignKey("mcp_clients.id"), nullable=False, index=True)

    # Etiqueta legible para identificar la key (p. ej. "laptop-thomas") al listarla/revocarla.
    label = Column(String, nullable=True)
    # Hash (p. ej. sha256 hex) del secreto. El lookup en cada request se hace por aquí.
    key_hash = Column(String, nullable=False, unique=True, index=True)
    # Primeros caracteres del secreto, solo para mostrar/identificar la key en UI.
    key_prefix = Column(String, nullable=False)

    is_active = Column(Boolean, nullable=False, server_default="true")
    expires_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    client = relationship("McpClient", back_populates="api_keys")
    tool_calls = relationship("McpToolCall", back_populates="api_key")


class McpToolCall(Base):
    """Una petición del MCP procesada por las rutinas de recuperación. Guarda los
    parámetros de la tool, el resultado (status/error/latencia) y el rollup de
    tokens/costo agregado desde sus `McpUsageEvent`."""

    __tablename__ = "mcp_tool_calls"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    client_id = Column(Integer, ForeignKey("mcp_clients.id"), nullable=False, index=True)
    api_key_id = Column(Integer, ForeignKey("mcp_api_keys.id"), nullable=False, index=True)

    # Nombre de la tool invocada: bm25_search, bm25_answer, naive_rag_search,
    # naive_rag_answer, search_by_keyword.
    tool_name = Column(String, nullable=False, index=True)
    # Parámetros recibidos: query, key_word, type_search, start_date, end_date...
    params = Column(JSONB)

    status = Column(
        Enum("success", "error", name="mcp_tool_call_status"),
        nullable=False,
    )
    error_message = Column(Text, nullable=True)
    latency_ms = Column(Integer, nullable=True)

    # Rollup denormalizado de los McpUsageEvent hijos.
    total_input_tokens = Column(Integer, nullable=False, server_default="0")
    total_output_tokens = Column(Integer, nullable=False, server_default="0")
    total_cost = Column(Float, nullable=False, server_default="0")

    created_at = Column(DateTime, server_default=func.now(), index=True)

    client = relationship("McpClient", back_populates="tool_calls")
    api_key = relationship("McpApiKey", back_populates="tool_calls")
    usage_events = relationship(
        "McpUsageEvent", back_populates="tool_call", cascade="all, delete-orphan"
    )


class McpUsageEvent(Base):
    """Una invocación de modelo dentro de un McpToolCall (un LLM resumiendo, el
    reranker, o el embedding de la query). Guarda los tokens y un snapshot del
    precio unitario al momento, de modo que el costo facturado queda inmutable
    aunque luego cambie la tarifa en `models_provider`."""

    __tablename__ = "mcp_usage_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tool_call_id = Column(
        BigInteger,
        ForeignKey("mcp_tool_calls.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    kind = Column(
        Enum("llm", "reranker", "embedding", name="mcp_usage_kind"),
        nullable=False,
    )

    # Nombre del modelo siempre presente (aunque no exista pricing aún); el FK a
    # models_provider es solo para el JOIN de tarifas y puede quedar nulo.
    model_name = Column(String, nullable=False)
    model_provider_id = Column(
        Integer, ForeignKey("models_provider.id"), nullable=True, index=True
    )

    input_tokens = Column(Integer, nullable=False, server_default="0")
    output_tokens = Column(Integer, nullable=False, server_default="0")

    # Snapshot del pricing por token al momento del cobro (copiado de
    # models_provider). cost = input*unit_price_input + output*unit_price_output.
    unit_price_input = Column(Float, nullable=True)
    unit_price_output = Column(Float, nullable=True)
    cost = Column(Float, nullable=False, server_default="0")

    created_at = Column(DateTime, server_default=func.now())

    tool_call = relationship("McpToolCall", back_populates="usage_events")
