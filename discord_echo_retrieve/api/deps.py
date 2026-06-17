"""Dependencias FastAPI: sesión por request, autenticación servicio-a-servicio
(MCP → backend) y un helper que ejecuta el servicio + persiste el tracking inline.

Modelo de auth: el backend NO ve la identidad del usuario final como una API key.
El MCP valida el OAuth (WorkOS AuthKit) y nos llama con:
  - `Authorization: Bearer <MCP_SERVICE_KEY>`  (secreto compartido MCP↔backend)
  - `X-Mcp-Subject: <sub>` (obligatorio)  ·  `X-Mcp-Email: <email>` (opcional)
A partir de esa identidad resolvemos/creamos el `McpClient` y devolvemos un
`AuthContext` idéntico al de antes, de modo que el tracking no cambia.
"""

import secrets
from time import perf_counter
from typing import AsyncIterator, Awaitable, Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from sqlalchemy.ext.asyncio import AsyncSession

from .. import conf
from ..db import session_scope
from ..auth.api_key import AuthContext
from ..auth.identity import resolve_identity
from ..services.types import ToolResult
from ..tracking.recorder import record_tool_call
from .v1.schemas.common import ToolResponse, UsageSummary

bearer_scheme = HTTPBearer(auto_error=True)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Una AsyncSession por request, tomada del sessionmaker creado en el lifespan."""
    async with session_scope(request.app.state.session_factory) as session:
        yield session


def _check_service_key(credentials: HTTPAuthorizationCredentials) -> None:
    """Valida el Bearer contra MCP_SERVICE_KEY en tiempo constante."""
    expected = conf.MCP_SERVICE_KEY
    if not expected:
        # Mala configuración del servidor: sin secreto no podemos autenticar.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="MCP_SERVICE_KEY no configurada en el backend.",
        )
    if not secrets.compare_digest(credentials.credentials, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Service key inválida.",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_authenticated_client(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> AuthContext:
    """Autentica la llamada del MCP (service key) y resuelve la identidad OAuth en
    `AuthContext`. FastAPI cachea get_session, así que esta sesión es la MISMA que
    recibe la ruta (auth + tracking comparten sesión)."""
    _check_service_key(credentials)

    subject = request.headers.get("X-Mcp-Subject")
    if not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Falta la identidad del usuario (header X-Mcp-Subject).",
        )
    email = request.headers.get("X-Mcp-Email")
    name = request.headers.get("X-Mcp-Name")

    ctx = await resolve_identity(session, subject=subject, email=email, name=name)
    if ctx is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cliente suspendido.",
        )

    # Persistir cliente/key companion ANTES de ejecutar la tool: si la tool falla,
    # run_tool hace rollback y registra el error, pero la identidad ya está a salvo
    # (evita un FK roto al insertar el McpToolCall del error).
    await session.commit()
    return ctx


async def run_tool(
    *,
    session: AsyncSession,
    auth: AuthContext,
    tool_name: str,
    params: dict,
    call: Callable[[], Awaitable[ToolResult]],
) -> ToolResponse:
    """Ejecuta la coroutine del servicio, mide latencia y persiste McpToolCall +
    McpUsageEvent antes de responder. Ante error, registra status='error' y
    responde 502."""
    client_id = auth.client.id
    api_key_id = auth.api_key.id
    t0 = perf_counter()
    try:
        result = await call()
        latency_ms = int((perf_counter() - t0) * 1000)
        outcome = await record_tool_call(
            session,
            client_id=client_id,
            api_key_id=api_key_id,
            tool_name=tool_name,
            params=params,
            status="success",
            latency_ms=latency_ms,
            result=result,
        )
        return ToolResponse(
            result=result.output,
            tool_call_id=outcome.tool_call_id,
            usage=UsageSummary(
                input_tokens=outcome.usage.input_tokens,
                output_tokens=outcome.usage.output_tokens,
                cost=outcome.usage.cost,
            ),
        )
    except Exception as e:
        latency_ms = int((perf_counter() - t0) * 1000)
        # Limpia cualquier transacción fallida antes de registrar el error.
        await session.rollback()
        await record_tool_call(
            session,
            client_id=client_id,
            api_key_id=api_key_id,
            tool_name=tool_name,
            params=params,
            status="error",
            latency_ms=latency_ms,
            error_message=str(e)[:2000],
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error procesando la tool '{tool_name}': {e}",
        )
