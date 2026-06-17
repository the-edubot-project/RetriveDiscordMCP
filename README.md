# RetriveDiscordMCP

Proyecto standalone (extraído de `Klima-Echo-Agents`) que recupera información del
Discord de la empresa y la expone a un LLM vía **MCP**. Dos servicios desplegables:

| Paquete | Qué es | Puerto |
|---|---|---|
| `discord_echo_retrieve/` | Backend **FastAPI**: BM25, RAG por embeddings y búsqueda por keyword sobre la BD (Postgres + pgvector). Autentica y trackea consumo. | 8000 (interno) |
| `discord_echo_mcp/` | Servidor **MCP** (FastMCP HTTP). Proxy que expone las búsquedas como *tools* y reenvía al backend. | 8080 (público) |
| `shared/` | Código común: `settings`, modelos SQLAlchemy (`discord_models`, `retrivediscord_models`), logging. Lo usa solo el backend. | — |

```
Cliente Claude ──HTTP/MCP──▶ discord_echo_mcp ──HTTP (red interna)──▶ discord_echo_retrieve ──▶ Postgres
```

> El MCP es **autónomo**: no importa nada de `shared/` (solo habla HTTP con el backend).

## Modelo de autenticación

**OAuth 2.1 (WorkOS AuthKit) unificado** para Claude Code, Desktop y Web. El MCP valida
el JWT entrante contra AuthKit, extrae la identidad (`sub`/`email`) y se la pasa al backend
junto con una **service key** compartida (red interna). El backend resuelve/crea el
`McpClient` por `sub` y trackea el consumo. El JWT del usuario nunca sale del MCP. Detalle y
decisiones en [`PLAN_REFACTOR_MCP_OAUTH.md`](./PLAN_REFACTOR_MCP_OAUTH.md).

> **Modo dev sin OAuth:** si `AUTHKIT_DOMAIN`/`MCP_BASE_URL` están vacíos, el MCP arranca
> sin auth y usa `DEV_SUBJECT` como identidad fija. Útil para probar en local; **no usar en
> producción**.

### Configuración en WorkOS (una vez)

1. Crear cuenta y AuthKit; anotar el `authkit_domain`.
2. **Activar Dynamic Client Registration** (Applications → Configuration).
3. **Activar Resource Indicators (RFC 8707)** y registrar como recurso la URL pública del MCP
   (`https://mcp.tu-dominio.com/mcp`) — si no, el JWT se rechaza por `aud`.
4. Añadir la URL del MCP en la pestaña **Redirects**.

## Requisitos

- PostgreSQL con `pgvector`, ya poblada con las tablas `discord_*` (corpus) — este proyecto
  **lee** ese corpus; la ingesta vive en el proyecto original.
- API keys de Groq, Google (embeddings) y DeepInfra (reranker).
- (Producción) cuenta WorkOS AuthKit + dominio HTTPS para el MCP.

## Puesta en marcha (Docker)

```bash
cp .env.example .env            # rellena DB, proveedores, MCP_SERVICE_KEY y (prod) AuthKit
python -c "import secrets; print(secrets.token_urlsafe(48))"   # genera MCP_SERVICE_KEY
docker compose up --build
```

- El MCP queda en `http://localhost:8080/mcp`.
- El backend NO expone puerto al host (solo red interna). Para depurarlo en local,
  descomenta `ports: ["8000:8000"]` en `docker-compose.yml`.

## Producción

El MCP necesita estar tras **HTTPS** y con OAuth activo. Hay dos topologías según quién
termina el TLS; elige **una** (no las combines, se pelearían por el 80/443):

1. **TLS propio con Caddy** (`docker-compose.prod.yml`). El DNS de tu dominio apunta
   **directo** a la máquina, que abre 80/443; Caddy obtiene y renueva el certificado solo.
   Requiere `MCP_DOMAIN` y `ACME_EMAIL` en `.env`. Pasos y troubleshooting en
   [`DEPLOYMENT.md`](./DEPLOYMENT.md).

2. **Detrás de un reverse proxy externo** que ya termina el TLS — p. ej. un **nginx** en
   otra red/nube (`docker-compose.nginx.yml`). Aquí **no** hay Caddy: la máquina **solo
   expone el 8080** y el proxy externo reenvía hacia él. No necesitas `MCP_DOMAIN` ni
   `ACME_EMAIL`. El proxy debe reenviar **todo el dominio** (`location /`, no solo `/mcp`,
   porque el discovery OAuth vive en `/.well-known/...`) y soportar streaming/SSE. Caso
   concreto (AWS + nginx) en [`deploy/DEPLOY_AWS.md`](./deploy/DEPLOY_AWS.md).

En ambos casos `MCP_BASE_URL` debe ser la **URL pública** (`https://tu-dominio`), nunca una
IP: de ahí salen el discovery OAuth y el `aud` que valida WorkOS.

## Puesta en marcha (sin Docker)

```bash
pip install -r discord_echo_retrieve/requirements.txt -r discord_echo_mcp/requirements.txt
cp .env.example .env            # settings.py / conf.py cargan .env desde el cwd

# Migración de esquema OAuth (idempotente) + tablas mcp_*
python -m discord_echo_retrieve.manage_keys init-db
python -m discord_echo_retrieve.manage_keys migrate-oauth

# Backend
uvicorn discord_echo_retrieve.api.main:app --reload          # :8000

# MCP (otra terminal) apuntando al backend local
BACKEND_BASE_URL=http://localhost:8000 python -m discord_echo_mcp.server   # :8080
```

## Migración del esquema

El modo OAuth añade la columna `mcp_clients.subject`. Aplícala (idempotente) con:

```bash
python -m discord_echo_retrieve.manage_keys migrate-oauth
```

`manage_keys` (create-client / issue / list / revoke de keys `dek_`) sigue disponible para
administración interna, pero el login de usuarios finales ya es OAuth, no `dek_`.

## Conectar Claude (OAuth)

Con el MCP desplegado tras HTTPS (`https://mcp.tu-dominio.com/mcp`):

- **Claude Code:** `claude mcp add --transport http discord-echo https://mcp.tu-dominio.com/mcp`
  (sin `--header`; al primer uso abre el login OAuth en el navegador).
- **Claude Desktop:** conector remoto con la URL, o `npx mcp-remote https://mcp.tu-dominio.com/mcp`
  (gestiona el flujo OAuth). Sin key.
- **Claude Web:** `claude.ai/settings/connectors` → añadir la URL → login OAuth.

Antes de exponer el dominio puedes validar el flujo en local con `http://localhost` (HTTP solo
se permite en localhost).
