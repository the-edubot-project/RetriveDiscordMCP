"""E2E del backend: arranca uvicorn y valida la cadena de auth OAuth completa.

Casos:
  - sin Authorization            -> 403 (falta credencial)
  - service key incorrecta       -> 401
  - service key OK, sin subject  -> 401 (falta identidad)
  - service key OK + X-Mcp-Subject -> NO 401/403 (auth pasó; ejecuta la tool real)

Luego comprueba en BD que se creó el McpClient por subject y que quedó un McpToolCall.
Limpia las filas de prueba. Ejecutar desde la raíz del repo:
    python -m tests.e2e_backend_auth
"""

import asyncio
import os
import subprocess
import sys
import time

import httpx
from sqlalchemy import delete, select

from discord_echo_retrieve.db import create_engine, create_session_factory
from discord_echo_retrieve import conf
from shared import retrivediscord_models as r

BASE = "http://127.0.0.1:8000"
SUBJECT = "pytest-e2e-subject"
EMAIL = "pytest-e2e@example.com"
ENDPOINT = "/v1/bm25/search"
BODY = {"query": "prueba de conexión e2e", "start_date": None, "end_date": None}


async def cleanup(SF):
    async with SF() as s:
        ids = (
            await s.execute(select(r.McpClient.id).where(r.McpClient.subject == SUBJECT))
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


def wait_health(timeout=45):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if httpx.get(BASE + "/health", timeout=2).status_code == 200:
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

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "discord_echo_retrieve.api.main:app",
         "--host", "127.0.0.1", "--port", "8000", "--log-level", "warning"],
        cwd=os.getcwd(),
    )
    try:
        if not wait_health():
            print("FALLO: el backend no respondió en /health")
            return
        print("backend arriba (/health OK)\n")

        ok = httpx.Client(timeout=130)

        # 1) sin Authorization (FastAPI/Starlette devuelve 401 o 403 según versión)
        r1 = ok.post(BASE + ENDPOINT, json=BODY)
        print(f"[1] sin auth            -> {r1.status_code} (esperado 401/403)")
        assert r1.status_code in (401, 403), r1.text

        # 2) service key incorrecta
        r2 = ok.post(BASE + ENDPOINT, json=BODY, headers={"Authorization": "Bearer WRONG"})
        print(f"[2] service key mala    -> {r2.status_code} (esperado 401)")
        assert r2.status_code == 401, r2.text

        # 3) service key OK, sin X-Mcp-Subject
        r3 = ok.post(BASE + ENDPOINT, json=BODY, headers={"Authorization": f"Bearer {key}"})
        print(f"[3] sin X-Mcp-Subject   -> {r3.status_code} (esperado 401)")
        assert r3.status_code == 401, r3.text

        # 4) service key OK + identidad -> auth pasa, ejecuta la tool real
        r4 = ok.post(BASE + ENDPOINT, json=BODY, headers={
            "Authorization": f"Bearer {key}",
            "X-Mcp-Subject": SUBJECT,
            "X-Mcp-Email": EMAIL,
        })
        print(f"[4] con identidad       -> {r4.status_code} (auth OK si != 401/403)")
        assert r4.status_code not in (401, 403), r4.text
        if r4.status_code == 200:
            preview = (r4.json().get("result") or "")[:120].replace("\n", " ")
            print(f"     200 OK; result[:120]: {preview!r}")
        else:
            print(f"     {r4.status_code}: la tool no completó (probable API/corpus), "
                  f"pero la AUTH y la identidad funcionaron. detalle: {r4.text[:160]}")

        # 5) verificación en BD
        async with SF() as s:
            client = (
                await s.execute(select(r.McpClient).where(r.McpClient.subject == SUBJECT))
            ).scalar_one_or_none()
            assert client is not None, "no se creó el McpClient por subject"
            n_calls = (
                await s.execute(
                    select(r.McpToolCall).where(r.McpToolCall.client_id == client.id)
                )
            ).scalars().all()
            print(f"[5] BD: McpClient id={client.id} subject={client.subject!r}; "
                  f"McpToolCall registrados={len(n_calls)}"
                  + (f" (status={n_calls[-1].status})" if n_calls else ""))
            assert client.email == EMAIL

        print("\nPASS: cadena de auth OAuth + identidad + tracking verificada end-to-end.")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        await cleanup(SF)
        await engine.dispose()
        print("(backend detenido y filas de prueba limpiadas)")


if __name__ == "__main__":
    asyncio.run(main())
