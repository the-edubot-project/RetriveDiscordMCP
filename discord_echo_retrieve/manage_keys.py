"""CLI de administración de clientes y API keys del MCP DiscordEchoRetrive.

El secreto en claro de la API key se muestra UNA sola vez al emitirla (solo se
persiste su sha256). Reutiliza `auth.api_key.hash_key` para garantizar que el hash
de emisión coincide con el de verificación de la API.

Usa el engine SÍNCRONO (psycopg2) por ser una tarea administrativa puntual.

Ejemplos:
    # Crear las tablas mcp_* si no existen
    python -m discord_echo_retrieve.manage_keys init-db

    # Crear un cliente
    python -m discord_echo_retrieve.manage_keys create-client \
        --name "Equipo Soporte" --email soporte@empresa.com

    # Emitir una API key para ese cliente (imprime el secreto UNA vez)
    python -m discord_echo_retrieve.manage_keys issue \
        --client-id 1 --label "laptop-thomas" --expires-days 90

    # Listar / revocar
    python -m discord_echo_retrieve.manage_keys list-clients
    python -m discord_echo_retrieve.manage_keys list-keys --client-id 1
    python -m discord_echo_retrieve.manage_keys revoke --key-id 3
"""

import argparse
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from shared import settings
from shared.discord_models import Base
from shared import retrivediscord_models as rmodels
from .auth.api_key import hash_key

# Prefijo legible del secreto (Discord Echo Key).
_KEY_PREFIX = "dek_"
_PREFIX_DISPLAY_LEN = 12  # caracteres guardados en key_prefix para mostrar


def _utcnow() -> datetime:
    """UTC naive, consistente con las comparaciones de auth.api_key."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _make_session():
    engine = create_engine(settings.THE_EDUBOT_DB_CONN_STRING)
    return engine, sessionmaker(bind=engine)()


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------
def cmd_init_db(args):
    """Crea solo las tablas mcp_* (checkfirst evita tocar las que ya existen)."""
    engine, session = _make_session()
    try:
        mcp_tables = [
            rmodels.McpClient.__table__,
            rmodels.McpApiKey.__table__,
            rmodels.McpToolCall.__table__,
            rmodels.McpUsageEvent.__table__,
        ]
        Base.metadata.create_all(engine, tables=mcp_tables, checkfirst=True)
        print("Tablas mcp_* creadas (o ya existentes):", [t.name for t in mcp_tables])
    finally:
        session.close()


def cmd_migrate_oauth(args):
    """Migración idempotente para el modo OAuth: añade mcp_clients.subject y su
    índice único. Seguro de re-ejecutar (IF NOT EXISTS)."""
    engine, session = _make_session()
    try:
        session.execute(
            text("ALTER TABLE mcp_clients ADD COLUMN IF NOT EXISTS subject VARCHAR")
        )
        session.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_mcp_clients_subject "
                "ON mcp_clients (subject)"
            )
        )
        session.commit()
        print("OK: columna mcp_clients.subject + índice único listos.")
    finally:
        session.close()


def cmd_create_client(args):
    engine, session = _make_session()
    try:
        client = rmodels.McpClient(name=args.name, email=args.email, status="active")
        session.add(client)
        session.commit()
        session.refresh(client)
        print(f"Cliente creado: id={client.id} name={client.name!r} email={client.email!r}")
    finally:
        session.close()


def cmd_list_clients(args):
    engine, session = _make_session()
    try:
        clients = session.execute(select(rmodels.McpClient).order_by(rmodels.McpClient.id)).scalars().all()
        if not clients:
            print("No hay clientes.")
            return
        print(f"{'id':>4}  {'status':<10} {'name':<25} email")
        for c in clients:
            print(f"{c.id:>4}  {c.status:<10} {(c.name or ''):<25} {c.email or ''}")
    finally:
        session.close()


def cmd_issue(args):
    engine, session = _make_session()
    try:
        client = session.get(rmodels.McpClient, args.client_id)
        if client is None:
            print(f"ERROR: no existe el cliente id={args.client_id}. Usa create-client primero.")
            return

        # Secreto en claro: lo que el usuario pondrá en 'Authorization: Bearer <key>'.
        raw_key = _KEY_PREFIX + secrets.token_urlsafe(32)
        key_hash = hash_key(raw_key)

        expires_at = None
        if args.expires_days is not None:
            expires_at = _utcnow() + timedelta(days=args.expires_days)

        api_key = rmodels.McpApiKey(
            client_id=client.id,
            label=args.label,
            key_hash=key_hash,
            key_prefix=raw_key[:_PREFIX_DISPLAY_LEN],
            is_active=True,
            expires_at=expires_at,
        )
        session.add(api_key)
        session.commit()
        session.refresh(api_key)

        print("=" * 70)
        print("API KEY EMITIDA — guárdala ahora, NO se vuelve a mostrar.")
        print("=" * 70)
        print(f"  client_id : {client.id} ({client.name})")
        print(f"  key_id    : {api_key.id}")
        print(f"  label     : {args.label or '(sin label)'}")
        print(f"  expira    : {expires_at.isoformat() if expires_at else 'nunca'}")
        print()
        print(f"  API KEY   : {raw_key}")
        print()
        print("  Config del MCP (headers):")
        print(f'    "Authorization": "Bearer {raw_key}"')
        print("=" * 70)
    finally:
        session.close()


def cmd_list_keys(args):
    engine, session = _make_session()
    try:
        stmt = select(rmodels.McpApiKey)
        if args.client_id is not None:
            stmt = stmt.where(rmodels.McpApiKey.client_id == args.client_id)
        keys = session.execute(stmt.order_by(rmodels.McpApiKey.id)).scalars().all()
        if not keys:
            print("No hay API keys.")
            return
        print(f"{'id':>4} {'client':>7} {'active':<7} {'label':<16} {'prefix':<14} {'expires':<20} {'last_used'}")
        for k in keys:
            active = "sí" if (k.is_active and k.revoked_at is None) else "no"
            exp = k.expires_at.isoformat(sep=" ", timespec="minutes") if k.expires_at else "nunca"
            last = k.last_used_at.isoformat(sep=" ", timespec="minutes") if k.last_used_at else "-"
            print(f"{k.id:>4} {k.client_id:>7} {active:<7} {(k.label or '-'):<16} {(k.key_prefix or ''):<14} {exp:<20} {last}")
    finally:
        session.close()


def cmd_revoke(args):
    engine, session = _make_session()
    try:
        key = session.get(rmodels.McpApiKey, args.key_id)
        if key is None:
            print(f"ERROR: no existe la API key id={args.key_id}.")
            return
        key.is_active = False
        key.revoked_at = _utcnow()
        session.commit()
        print(f"API key id={key.id} (cliente {key.client_id}) revocada.")
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="manage_keys", description="Administración de clientes y API keys del MCP.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="Crear las tablas mcp_* si no existen").set_defaults(func=cmd_init_db)

    sub.add_parser(
        "migrate-oauth",
        help="Añadir mcp_clients.subject (+índice) para el modo OAuth. Idempotente.",
    ).set_defaults(func=cmd_migrate_oauth)

    p = sub.add_parser("create-client", help="Crear un cliente")
    p.add_argument("--name", required=True)
    p.add_argument("--email", default=None)
    p.set_defaults(func=cmd_create_client)

    sub.add_parser("list-clients", help="Listar clientes").set_defaults(func=cmd_list_clients)

    p = sub.add_parser("issue", help="Emitir una API key para un cliente")
    p.add_argument("--client-id", type=int, required=True)
    p.add_argument("--label", default=None, help="Etiqueta legible para identificar la key (p. ej. laptop-thomas)")
    p.add_argument("--expires-days", type=int, default=None, help="Días hasta expirar (por defecto, no expira)")
    p.set_defaults(func=cmd_issue)

    p = sub.add_parser("list-keys", help="Listar API keys")
    p.add_argument("--client-id", type=int, default=None)
    p.set_defaults(func=cmd_list_keys)

    p = sub.add_parser("revoke", help="Revocar una API key")
    p.add_argument("--key-id", type=int, required=True)
    p.set_defaults(func=cmd_revoke)

    return parser


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
