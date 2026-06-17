"""Autenticación por API key del MCP.

El secreto en claro nunca se persiste: se guarda y compara su sha256 hex contra
McpApiKey.key_hash. El lookup valida además vigencia de la key y estado del cliente.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared import retrivediscord_models as rmodels


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


@dataclass
class AuthContext:
    client: rmodels.McpClient
    api_key: rmodels.McpApiKey


async def authenticate(session: AsyncSession, raw_key: str) -> Optional[AuthContext]:
    """Devuelve (client, api_key) si la key es válida (activa, no revocada, no
    expirada y cliente activo); en caso contrario None. Marca last_used_at en la
    sesión (el commit lo hace el recorder más tarde)."""
    key_hash = hash_key(raw_key)

    stmt = (
        select(rmodels.McpApiKey, rmodels.McpClient)
        .join(rmodels.McpClient, rmodels.McpApiKey.client_id == rmodels.McpClient.id)
        .where(rmodels.McpApiKey.key_hash == key_hash)
    )
    row = (await session.execute(stmt)).first()
    if row is None:
        return None

    api_key, client = row

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if not api_key.is_active or api_key.revoked_at is not None:
        return None
    if api_key.expires_at is not None and api_key.expires_at < now:
        return None
    if client.status != "active":
        return None

    api_key.last_used_at = now
    return AuthContext(client=client, api_key=api_key)
