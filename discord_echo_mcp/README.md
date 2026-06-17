# DiscordEcho MCP Server

Servidor MCP (FastMCP, transporte **HTTP**) que expone como tools la recuperación
de información del Discord. Autentica por **OAuth 2.1 (WorkOS AuthKit)**: valida el
JWT entrante contra AuthKit, extrae la identidad del usuario (`sub`/`email`) y la
reenvía al backend `DiscordEchoRetrieve` junto con una **service key** compartida
(red interna). El JWT del usuario NO sale del MCP.

```
Claude (Code/Desktop/Web) ──OAuth login──▶ WorkOS AuthKit
        │  HTTP/MCP (Authorization: Bearer <JWT AuthKit>)
        ▼
   DiscordEcho MCP  ──Bearer <MCP_SERVICE_KEY> + X-Mcp-Subject/Email──▶ DiscordEchoRetrieve
```

## Tools expuestas

| Tool | Endpoint backend | Qué hace |
|---|---|---|
| `bm25_search` | `POST /v1/bm25/search` | BM25 → resúmenes crudos |
| `bm25_answer` | `POST /v1/bm25/answer` | BM25 + LLM redacta la respuesta |
| `naive_rag_search` | `POST /v1/naive-rag/search` | Embeddings → fragmentos crudos |
| `naive_rag_answer` | `POST /v1/naive-rag/answer` | Embeddings + LLM redacta la respuesta |
| `search_by_keyword` | `POST /v1/regex/search` | Keyword (ilike/regex) sobre mensajes crudos + LLM |

## Levantar

Desde la raíz del repo (levanta backend + MCP con el compose combinado):

```bash
docker compose up --build
```

El MCP queda en `http://localhost:8080/mcp`.

### Variables de entorno

| Variable | Default | Descripción |
|---|---|---|
| `BACKEND_BASE_URL` | `http://localhost:8000` | URL del backend DiscordEchoRetrieve |
| `BACKEND_TIMEOUT` | `120` | Timeout (s) de las peticiones al backend |
| `MCP_SERVICE_KEY` | — | Secreto compartido MCP↔backend (obligatorio) |
| `AUTHKIT_DOMAIN` | — | Dominio de WorkOS AuthKit (`https://<app>.authkit.app`) |
| `MCP_BASE_URL` | — | URL pública del MCP (`https://mcp.tu-dominio.com`) |
| `DEV_SUBJECT` | `dev-local` | Identidad fija cuando OAuth está desactivado (dev) |
| `MCP_PORT` | `8080` | Puerto expuesto del MCP |
| `MCP_PATH` | `/mcp` | Ruta del endpoint MCP |

> Si `AUTHKIT_DOMAIN`/`MCP_BASE_URL` están vacíos, el MCP arranca **sin OAuth** (modo
> dev) y usa `DEV_SUBJECT` como identidad. No usar en producción.

## Conectar Claude

Con el MCP tras HTTPS (`https://mcp.tu-dominio.com/mcp`), el usuario solo añade la URL y
hace login OAuth en el navegador — sin pegar ninguna key:

- **Claude Code:** `claude mcp add --transport http discord-echo https://mcp.tu-dominio.com/mcp`
- **Claude Desktop:** conector remoto con la URL (o `npx mcp-remote <url>`).
- **Claude Web:** `claude.ai/settings/connectors` → añadir la URL.

Para un cliente programático propio (LangChain) ver `example_client.py`.
