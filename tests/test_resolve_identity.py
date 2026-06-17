"""Test de integración de resolve_identity contra la BD real.

Valida el núcleo del refactor OAuth:
  1. Primer login: crea McpClient por `subject` + key companion (label="oauth").
  2. Idempotencia: segundo login con mismo subject -> mismo client y misma key.
  3. Enlace por email: un cliente legacy (sin subject) se enlaza al primer login OAuth.
  4. Suspensión: un cliente status="suspended" -> resolve_identity devuelve None.

Limpia todo lo que crea. Ejecutar desde la raíz del repo:
    python -m tests.test_resolve_identity
"""

import asyncio

from sqlalchemy import delete, select

from discord_echo_retrieve.db import create_engine, create_session_factory
from discord_echo_retrieve.auth.identity import resolve_identity
from shared import retrivediscord_models as r

PREFIX = "pytest-oauth-"  # marca para identificar/limpiar filas de prueba
SUB_A = PREFIX + "subject-A"
SUB_B = PREFIX + "subject-B"
SUB_C = PREFIX + "subject-C"
EMAIL_LEGACY = PREFIX + "legacy@example.com"


async def _cleanup(SF):
    """Borra clientes de prueba (y sus keys/tool_calls por el prefijo)."""
    async with SF() as s:
        ids = (
            await s.execute(
                select(r.McpClient.id).where(r.McpClient.name.like(PREFIX + "%"))
            )
        ).scalars().all()
        ids += (
            await s.execute(
                select(r.McpClient.id).where(r.McpClient.subject.like(PREFIX + "%"))
            )
        ).scalars().all()
        ids = list(set(ids))
        if ids:
            await s.execute(delete(r.McpApiKey).where(r.McpApiKey.client_id.in_(ids)))
            await s.execute(delete(r.McpClient).where(r.McpClient.id.in_(ids)))
            await s.commit()


async def main():
    engine = create_engine()
    SF = create_session_factory(engine)
    await _cleanup(SF)  # estado limpio por si quedó algo de una corrida previa
    try:
        # 1) Primer login: crea cliente + key companion
        async with SF() as s:
            ctx = await resolve_identity(s, subject=SUB_A, email=PREFIX + "a@x.com", name=PREFIX + "User A")
            await s.commit()
            cid, kid = ctx.client.id, ctx.api_key.id
            assert ctx.client.subject == SUB_A, "subject no asignado"
            assert ctx.api_key.label == "oauth", "la key companion debe tener label 'oauth'"
            assert ctx.api_key.key_prefix == "oauth"
            assert ctx.api_key.last_used_at is not None
        print(f"[1] OK crear: client_id={cid} api_key_id={kid} (label=oauth)")

        # 2) Idempotencia: mismo subject -> mismo client y misma key
        async with SF() as s:
            ctx2 = await resolve_identity(s, subject=SUB_A, email=PREFIX + "a@x.com")
            await s.commit()
            assert ctx2.client.id == cid, "debería reutilizar el mismo cliente"
            assert ctx2.api_key.id == kid, "debería reutilizar la misma key companion"
        print(f"[2] OK idempotencia: mismo client_id={ctx2.client.id} api_key_id={ctx2.api_key.id}")

        # 3) Enlace por email: cliente legacy sin subject -> se enlaza
        async with SF() as s:
            legacy = r.McpClient(name=PREFIX + "Legacy", email=EMAIL_LEGACY, status="active")
            s.add(legacy)
            await s.flush()
            legacy_id = legacy.id
            await s.commit()
        async with SF() as s:
            ctx3 = await resolve_identity(s, subject=SUB_B, email=EMAIL_LEGACY)
            await s.commit()
            assert ctx3.client.id == legacy_id, "debería enlazar el cliente legacy por email"
            assert ctx3.client.subject == SUB_B, "debería fijar el subject en el cliente legacy"
        print(f"[3] OK enlace por email: legacy client_id={legacy_id} ahora subject={SUB_B}")

        # 4) Suspensión -> None
        async with SF() as s:
            susp = r.McpClient(name=PREFIX + "Susp", subject=SUB_C, status="suspended")
            s.add(susp)
            await s.commit()
        async with SF() as s:
            ctx4 = await resolve_identity(s, subject=SUB_C)
            await s.commit()
            assert ctx4 is None, "cliente suspendido debe dar None"
        print("[4] OK suspensión: resolve_identity devuelve None")

        print("\nPASS: resolve_identity funciona contra la BD real.")
    finally:
        await _cleanup(SF)
        await engine.dispose()
        print("(filas de prueba limpiadas)")


if __name__ == "__main__":
    asyncio.run(main())
