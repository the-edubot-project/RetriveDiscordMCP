# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Standalone project (extracted from `Klima-Echo-Agents`) that retrieves information from
the company Discord and exposes it to an LLM over **MCP**. Two deployable services plus a
shared library. The codebase comments and docs are in Spanish; keep that convention when
editing.

```
Claude client ──HTTP/MCP──▶ discord_echo_mcp ──HTTP (internal net)──▶ discord_echo_retrieve ──▶ Postgres
```

- **`discord_echo_mcp/`** — FastMCP HTTP server (public, port 8080). A thin proxy: each
  `@mcp.tool` validates OAuth, extracts identity, and forwards to the backend over HTTP. It
  is **autonomous** — imports nothing from `shared/`, only talks HTTP to the backend.
- **`discord_echo_retrieve/`** — FastAPI backend (internal, port 8000). Implements the three
  retrieval toolkits (BM25, embedding RAG, keyword search) over Postgres + pgvector.
  Authenticates the MCP and tracks consumption.
- **`shared/`** — settings, SQLAlchemy models, logging. Used **only** by the backend.

This project **reads** an existing `discord_*` corpus (summaries + chunk embeddings). The
ingestion that populates it lives in the original project, not here.

## Commands

Run everything from the repo root. `settings.py`/`conf.py` load `.env` from the cwd.

```bash
# Install (no-Docker dev)
pip install -r discord_echo_retrieve/requirements.txt -r discord_echo_mcp/requirements.txt

# DB schema (idempotent): create mcp_* tables + OAuth column
python -m discord_echo_retrieve.manage_keys init-db
python -m discord_echo_retrieve.manage_keys migrate-oauth

# Backend (:8000)
uvicorn discord_echo_retrieve.api.main:app --reload

# MCP (:8080), pointing at the local backend
BACKEND_BASE_URL=http://localhost:8000 python -m discord_echo_mcp.server

# Docker: both services (MCP published on :8080, backend internal only)
docker compose up --build
# Production, option A — Caddy terminates TLS (DNS → this host, ports 80/443 open):
docker compose -f docker-compose.prod.yml up -d --build
# Production, option B — behind an EXTERNAL reverse proxy (e.g. nginx in another cloud)
# that terminates TLS; this host runs no Caddy and only exposes :8080:
docker compose -f docker-compose.nginx.yml up -d --build
```

### Tests

There is no pytest harness; tests are standalone scripts run as modules against a **real
DB** (they create and clean up their own rows). Run individually from the repo root:

```bash
python -m tests.test_resolve_identity   # integration: OAuth identity → AuthContext
python -m tests.e2e_backend_auth        # E2E: backend auth chain (spawns uvicorn)
python -m tests.e2e_mcp_dev             # E2E: MCP→backend in dev mode (no OAuth)
```

### Client/key admin CLI

`manage_keys` also manages legacy `dek_` API keys (create-client / issue / list / revoke).
End-user login is now OAuth, so `dek_` is for internal administration only.

## Architecture notes

**Auth model (the non-obvious core).** End users authenticate via **OAuth 2.1 (WorkOS
AuthKit, with Dynamic Client Registration)** at the MCP. The user's JWT never leaves the
MCP. The MCP validates it, extracts `sub`/`email`, and calls the backend with:
- `Authorization: Bearer <MCP_SERVICE_KEY>` — shared secret, identical in both services,
  internal network only.
- `X-Mcp-Subject` (required) / `X-Mcp-Email` (optional) — the verified identity.

`MCP_SERVICE_KEY` must match in MCP and backend. `deps.get_authenticated_client` checks the
service key (constant-time) then calls `auth/identity.resolve_identity`, which does
get-or-create of an `McpClient` by `subject` (linking a legacy email-matched client on first
login) and ensures a companion `McpApiKey` (label `"oauth"`) that exists only to satisfy the
tracking FK — it is not a usable login key.

**Dev mode without OAuth.** If `AUTHKIT_DOMAIN`/`MCP_BASE_URL` are empty, the MCP starts
*without* auth (`conf.OAUTH_ENABLED = False`) and uses `DEV_SUBJECT` as a fixed identity.
Local only — never production.

**Request → service flow.** Each backend route (`api/v1/routes/`) depends on
`get_authenticated_client` + `get_session`, then calls `deps.run_tool(...)` passing a
`call` lambda that invokes the relevant service from `app.state`. Service instances (LLM
clients, embeddings, semaphore, async engine) are created **once** in the FastAPI `lifespan`
(`api/main.py`) and stored on `app.state`; each request gets its own `AsyncSession` from
`db.session_scope`. Commits are explicit (done by the tracking recorder), never automatic.

**Tracking / billing.** `tracking/recorder.record_tool_call` writes one `McpToolCall` per
HTTP request plus one `McpUsageEvent` per model invocation (a tool may trigger several:
embedding + reranker + LLM). It snapshots per-token pricing from `models_provider` into each
event so cost stays immutable, and denormalizes a rollup total onto the `McpToolCall`.
`run_tool` records `status="success"` with usage, or on error rolls back, records
`status="error"`, and returns 502. Identity is committed *before* the tool runs so a failed
tool still has a valid FK for the error row.

**The three toolkits** (each = a service in `services/` + a router in `api/v1/routes/` + a
matching MCP tool). Each has a raw `search` (returns retrieved text) and an `answer` variant
(an LLM synthesizes a final Spanish answer):
- **BM25** (`bm25_service`) — lexical search over chronological `summary` text: interval →
  BM25 top-K → DeepInfra reranker → [LLM]. BM25 runs in a thread (CPU-bound).
- **NaiveRAG** (`naive_rag_service`) — semantic search: Google embeddings → pgvector dot
  product → reranker → [LLM].
- **RegexSearch** (`regex_service`, MCP tool `search_by_keyword`) — searches *raw* messages
  by `ilike`/`regex`, gathers per-channel conversational context within a token window, and
  writes a partial per-channel answer with a bounded-concurrency LLM (`REGEX_LLM_CONCURRENCY`
  semaphore).

**Tuning constants** (top-K, models, lookback window, pool sizes, token windows) live in
`discord_echo_retrieve/conf.py`. Secrets come from env via `shared/settings.py`. MCP runtime
config is in `discord_echo_mcp/conf.py`.

**Database.** Single Postgres (`pgvector`). The backend uses an async engine (asyncpg);
`db.create_engine` registers the pgvector type on each connection (needed for NaiveRAG dot
products). `manage_keys` uses a sync engine (psycopg2) since it's a one-off admin task. The
`mcp_*` tables and `discord_*`/`models_provider` corpus tables share one `Base`/MetaData
(`shared/discord_models.py`); `mcp_usage_events` FKs `models_provider` for pricing.

## Deployment topologies

Two production layouts, pick one (never both — they'd fight over 80/443):
- **Caddy terminates TLS** (`docker-compose.prod.yml`): DNS points directly at the host,
  Caddy opens 80/443 and auto-issues the cert. Needs `MCP_DOMAIN` + `ACME_EMAIL`. See
  `DEPLOYMENT.md`.
- **External reverse proxy** (`docker-compose.nginx.yml`): an upstream nginx (often in
  another network/cloud) terminates TLS; this host runs **no Caddy** and **only exposes
  :8080**. No `MCP_DOMAIN`/`ACME_EMAIL`. The proxy must forward the **whole domain**
  (`location /`, not just `/mcp` — OAuth discovery lives at `/.well-known/...`) and support
  streaming/SSE. The nginx→host hop is guarded by an IP allowlist, not TLS. This is the
  current production setup; see `deploy/DEPLOY_AWS.md`.

In both, `MCP_BASE_URL` must be the **public URL** (`https://<domain>`), never an IP — the
OAuth discovery `resource` and the JWT `aud` are derived from it.

## Critical production gotcha

In WorkOS you must enable **Resource Indicators (RFC 8707)** and register the resource as
**exactly** `<MCP_BASE_URL>/mcp` (e.g. `https://$MCP_DOMAIN/mcp` under the Caddy layout).
The `JWTVerifier` binds the token `aud` to this URL; any mismatch rejects every token (the
#1 integration failure). Full deployment steps and troubleshooting table are in
`DEPLOYMENT.md` (Caddy) / `deploy/DEPLOY_AWS.md` (external nginx).
