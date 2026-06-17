"""E2E de extremo a extremo en modo DEV (sin OAuth):

  cliente MCP  ──▶  discord_echo_mcp (:8080)  ──service key + X-Mcp-Subject──▶  backend (:8000)  ──▶ BD

Arranca backend y MCP como subprocesos, conecta un cliente FastMCP al MCP, lista las
tools y llama a bm25_search. Verifica en BD que el MCP propagó la identidad dev
(DEV_SUBJECT="dev-local") y que quedó el tracking. Limpia y detiene todo.

Ejecutar desde la raíz del repo:
    python -m tests.e2e_mcp_dev
"""

import asyncio
import os
import subprocess
import sys
import time

import httpx
from fastmcp import Client
from sqlalchemy import delete, select

from discord_echo_retrieve.db import create_engine, create_session_factory
from discord_echo_retrieve import conf
from shared import retrivediscord_models as r

BACKEND = "http://127.0.0.1:8000"
MCP_URL = "http://127.0.0.1:8080/mcp"
DEV_SUBJECT = "dev-local"  # debe coincidir con el default de discord_echo_mcp.conf


async def cleanup(SF):
    async with SF() as s:
        ids = (
            await s.execute(select(r.McpClient.id).where(r.McpClient.subject == DEV_SUBJECT))
        ).scalars().all()
        if ids:
            kids = (
                await s.execute(select(r.McpApiKey.id).where(r.McpApiKey.client_id.in_(ids)))
            ).scalars().all()
            if kids:
                await s.execute(delete(r.McpToolCall).where(r.McpToolCall.api_key_id.in_(kids)))
            await s.execute(delete(r.McpApiKey).where(r.McpApiKey.client_id.in_(ids)))
            await s.execute(delete(r.McpClient).where(r.McpClient.id.in_(ids)))
            await s.commit()


def wait(url, predicate, timeout=45):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if predicate(url):
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


async def main():
    key = conf.MCP_SERVICE_KEY
    assert key, "MCP_SERVICE_KEY no está en el entorno/.env"

    engine = create_engine()
    SF = create_session_factory(engine)
    await cleanup(SF)

    env = dict(os.environ)
    env["MCP_SERVICE_KEY"] = key
    env["BACKEND_BASE_URL"] = BACKEND
    env["AUTHKIT_DOMAIN"] = ""   # fuerza modo dev (sin OAuth)
    env["MCP_BASE_URL"] = ""
    env["MCP_HOST"] = "127.0.0.1"
    env["MCP_PORT"] = "8080"

    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "discord_echo_retrieve.api.main:app",
         "--host", "127.0.0.1", "--port", "8000", "--log-level", "warning"],
        cwd=os.getcwd(), env=env,
    )
    mcp = None
    try:
        if not wait(BACKEND + "/health", lambda u: httpx.get(u, timeout=2).status_code == 200):
            print("FALLO: backend no respondió"); return
        print("backend arriba")

        mcp = subprocess.Popen(
            [sys.executable, "-m", "discord_echo_mcp.server"],
            cwd=os.getcwd(), env=env,
        )

        # Espera a que el MCP acepte conexiones de cliente.
        async def mcp_ready():
            try:
                async with Client(MCP_URL) as c:
                    await c.list_tools()
                return True
            except Exception:
                return False

        t0 = time.time()
        ready = False
        while time.time() - t0 < 45:
            if await mcp_ready():
                ready = True
                break
            await asyncio.sleep(1)
        assert ready, "el servidor MCP no aceptó conexiones"
        print("MCP arriba\n")

        async with Client(MCP_URL) as client:
            tools = await client.list_tools()
            names = sorted(t.name for t in tools)
            print(f"[1] tools expuestas por el MCP: {names}")
            assert {"bm25_search", "bm25_answer", "naive_rag_search",
                    "naive_rag_answer", "search_by_keyword"} <= set(names)

            res = await client.call_tool("bm25_search", {"query": "prueba e2e del mcp"})
            text = getattr(res, "data", None)
            if text is None and getattr(res, "content", None):
                text = getattr(res.content[0], "text", "")
            text = str(text or "")
            print(f"[2] call_tool bm25_search -> {len(text)} chars; preview: "
                  f"{text[:120].replace(chr(10), ' ')!r}")
            assert text, "la tool no devolvió contenido"

        # Verificación en BD: el MCP propagó DEV_SUBJECT y se trackeó.
        async with SF() as s:
            client_row = (
                await s.execute(select(r.McpClient).where(r.McpClient.subject == DEV_SUBJECT))
            ).scalar_one_or_none()
            assert client_row is not None, "el MCP no propagó la identidad al backend"
            calls = (
                await s.execute(select(r.McpToolCall).where(r.McpToolCall.client_id == client_row.id))
            ).scalars().all()
            print(f"[3] BD: McpClient id={client_row.id} subject={client_row.subject!r}; "
                  f"tool_calls={len(calls)}"
                  + (f" (último status={calls[-1].status}, tool={calls[-1].tool_name})" if calls else ""))
            assert calls, "no se registró el McpToolCall"

        print("\nPASS: el MCP sirve las tools y la cadena MCP→backend→BD funciona end-to-end.")
    finally:
        for p in (mcp, backend):
            if p is not None:
                p.terminate()
                try:
                    p.wait(timeout=10)
                except Exception:
                    p.kill()
        await cleanup(SF)
        await engine.dispose()
        print("(servidores detenidos y filas de prueba limpiadas)")


if __name__ == "__main__":
    asyncio.run(main())
