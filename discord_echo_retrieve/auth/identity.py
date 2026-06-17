"""Resolución de identidad OAuth → AuthContext.

Con OAuth (WorkOS AuthKit) el MCP ya no manda una API key del usuario, sino la
identidad verificada (claims `sub`/`email`) en headers. Aquí la traducimos al
modelo de datos existente:

  - get-or-create de `McpClient` por `subject` (el `sub` del token). Si no existe
    pero el email coincide con un cliente legacy (creado con manage_keys), se
    enlaza ese cliente fijándole el `subject`.
  - se garantiza una `McpApiKey` "companion" (label="oauth") por cliente. Su único
    papel es satisfacer el FK NOT NULL `api_key_id` del tracking; NO es una key de
    login: su `key_hash` es aleatorio y nunca coincide con sha256(secreto), así que
    no puede usarse en el flujo `dek_`.

El tracking (`McpToolCall`/`McpUsageEvent`) y `run_tool` quedan intactos: siguen
recibiendo un `AuthContext(client, api_key)`.
"""

import secrets
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared import retrivediscord_models as rmodels
from .api_key import AuthContext

_OAUTH_KEY_LABEL = "oauth"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _get_or_create_client(
    session: AsyncSession, *, subject: str, email: Optional[str], name: Optional[str]
) -> rmodels.McpClient:
    # 1) por subject (caso normal a partir del segundo login)
    client = (
        await session.execute(
            select(rmodels.McpClient).where(rmodels.McpClient.subject == subject)
        )
    ).scalar_one_or_none()
    if client is not None:
        return client

    # 2) por email: enlaza un cliente legacy (dek_) al primer login OAuth
    if email:
        client = (
            await session.execute(
                select(rmodels.McpClient).where(rmodels.McpClient.email == email)
            )
        ).scalars().first()
        if client is not None:
            if client.subject is None:
                client.subject = subject
            return client

    # 3) cliente nuevo
    client = rmodels.McpClient(
        name=name or email or subject,
        email=email,
        subject=subject,
        status="active",
    )
    session.add(client)
    await session.flush()  # asigna client.id
    return client


async def _ensure_companion_key(
    session: AsyncSession, client: rmodels.McpClient
) -> rmodels.McpApiKey:
    api_key = (
        await session.execute(
            select(rmodels.McpApiKey).where(
                rmodels.McpApiKey.client_id == client.id,
                rmodels.McpApiKey.label == _OAUTH_KEY_LABEL,
            )
        )
    ).scalars().first()
    if api_key is None:
        api_key = rmodels.McpApiKey(
            client_id=client.id,
            label=_OAUTH_KEY_LABEL,
            # Hash aleatorio: NO es un secreto válido de login, solo cumple el FK.
            key_hash=secrets.token_hex(32),
            key_prefix=_OAUTH_KEY_LABEL,
            is_active=True,
        )
        session.add(api_key)
        await session.flush()  # asigna api_key.id
    return api_key


async def resolve_identity(
    session: AsyncSession,
    *,
    subject: str,
    email: Optional[str] = None,
    name: Optional[str] = None,
) -> Optional[AuthContext]:
    """Devuelve AuthContext para la identidad OAuth, creando cliente/key companion
    si hace falta. Devuelve None si el cliente está suspendido.

    No hace commit: lo hace el llamador (la dependencia de auth) para que la
    identidad persista aunque la tool falle luego.
    """
    client = await _get_or_create_client(
        session, subject=subject, email=email, name=name
    )
    if client.status != "active":
        return None

    api_key = await _ensure_companion_key(session, client)
    api_key.last_used_at = _utcnow()
    return AuthContext(client=client, api_key=api_key)
