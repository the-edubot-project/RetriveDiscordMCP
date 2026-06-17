"""Ejemplo de cómo un agente LangChain propio se conecta a este MCP server por HTTP.

Auth: el servidor usa OAuth (WorkOS AuthKit). Un cliente programático como este debe
mandar un **token OAuth válido de AuthKit** en `Authorization: Bearer <token>` (obtenerlo
está fuera del alcance de este ejemplo; los clientes de Claude lo hacen por ti con el flujo
de login en el navegador).

En **modo dev sin OAuth** (el servidor arrancó con AUTHKIT_DOMAIN/MCP_BASE_URL vacíos) no
hace falta header: la identidad la fija el servidor con DEV_SUBJECT.

Requiere (en el entorno del agente, NO en el contenedor del MCP):
    pip install langchain langchain-mcp-adapters langchain-groq  # o el provider que uses

Ejecutar:
    python example_client.py
"""

import asyncio
import os

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain.agents import create_agent


# --- Configuración del MCP ---
_server = {
    "transport": "http",
    "url": os.getenv("MCP_URL", "http://localhost:8080/mcp"),
}
# Si tienes un token OAuth de AuthKit, pásalo; en modo dev sin OAuth, déjalo vacío.
_oauth_token = os.getenv("DISCORD_ECHO_OAUTH_TOKEN")
if _oauth_token:
    _server["headers"] = {"Authorization": f"Bearer {_oauth_token}"}

MCP_CONFIG = {"discord-echo": _server}


async def main():
    client = MultiServerMCPClient(MCP_CONFIG)
    tools = await client.get_tools()
    print(f"Tools cargadas desde el MCP: {[t.name for t in tools]}")

    agent = create_agent("claude-sonnet-4-6", tools)
    response = await agent.ainvoke(
        {"messages": [{"role": "user", "content": "¿Qué se ha hablado del proyecto Manhattan?"}]}
    )
    print(response["messages"][-1].content)


if __name__ == "__main__":
    asyncio.run(main())
