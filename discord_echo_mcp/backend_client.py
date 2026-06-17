"""Cliente HTTP hacia el backend DiscordEchoRetrieve.

Cada tool del MCP delega aquí: el MCP autentica al backend con la service key
compartida (`Authorization: Bearer <MCP_SERVICE_KEY>`) y le adjunta la identidad
OAuth verificada del usuario en headers (`X-Mcp-Subject`/`X-Mcp-Email`). Devuelve
el campo `result` como texto para el agente.
"""

from typing import Optional

import httpx

from . import conf


async def call_backend(
    path: str,
    body: dict,
    *,
    subject: Optional[str],
    email: Optional[str] = None,
) -> str:
    """POST a {BACKEND_BASE_URL}{path} con la service key + identidad del usuario.
    Devuelve el texto `result`; ante error HTTP devuelve un mensaje legible para que
    el agente reaccione."""
    headers = {}
    if conf.MCP_SERVICE_KEY:
        headers["Authorization"] = f"Bearer {conf.MCP_SERVICE_KEY}"
    if subject:
        headers["X-Mcp-Subject"] = subject
    if email:
        headers["X-Mcp-Email"] = email

    url = f"{conf.BACKEND_BASE_URL}{path}"
    try:
        async with httpx.AsyncClient(timeout=conf.BACKEND_TIMEOUT) as client:
            resp = await client.post(url, json=body, headers=headers)
    except httpx.RequestError as e:
        return f"Error de conexión con el backend ({url}): {e}"

    if resp.status_code == 401:
        return (
            "No autorizado (401): el backend rechazó la service key o falta la "
            "identidad del usuario. Revisa MCP_SERVICE_KEY y la configuración OAuth."
        )
    if resp.status_code >= 400:
        detail = resp.text
        try:
            detail = resp.json().get("detail", detail)
        except Exception:
            pass
        return f"Error del backend ({resp.status_code}): {detail}"

    data = resp.json()
    return data.get("result", "")
