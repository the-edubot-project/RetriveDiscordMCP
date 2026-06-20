# Despliegue en producción (OAuth con Claude Code/Desktop/Web)

Topología:

```
Claude (Code/Desktop/Web) ──OAuth──▶ WorkOS AuthKit
        │  HTTPS
        ▼
   Caddy (:443, TLS auto)  ──http interno──▶  discord-echo-mcp (:8080)
                                                   │  service key + identidad
                                                   ▼
                                          discord-echo-retrieve (:8000, interno) ──▶ Postgres
```

Solo Caddy se expone a internet. El MCP valida el JWT de AuthKit y reenvía la identidad
al backend con la service key (red interna).

> **¿El TLS lo termina otro proxy (p. ej. un nginx externo)?** Entonces NO uses Caddy ni
> abras 80/443: la máquina **solo expone el 8080** y el proxy externo reenvía hacia él. Esa
> variante usa `docker-compose.nginx.yml` y está documentada en
> [`deploy/DEPLOY_AWS.md`](./deploy/DEPLOY_AWS.md). **Esta guía** cubre el caso en que **la
> propia máquina termina el TLS con Caddy** (DNS → esta máquina, puertos 80/443 abiertos).

---

## 1. Prerrequisitos

- Un dominio para el MCP, p. ej. `mcp.tu-dominio.com`, con **registro DNS A/AAAA apuntando
  a la IP de esta máquina**.
- Puertos **80 y 443 abiertos** al exterior (Caddy los usa para el reto ACME y el tráfico).
- Postgres con `pgvector` y el corpus `discord_*` accesible desde el contenedor del backend.
- Cuenta en [WorkOS](https://workos.com) con AuthKit.

---

## 2. Configuración en WorkOS (una vez)

> Docs oficiales: https://workos.com/docs/authkit/mcp/integrating/token-verification

1. **Crear aplicación + AuthKit.** Anota tu **AuthKit domain** (algo como
   `https://<tu-app>.authkit.app`). → va en `AUTHKIT_DOMAIN`.
2. **Activar Dynamic Client Registration (DCR).**
   Applications → Configuration → activa **Dynamic Client Registration**.
   (Es lo que permite a Claude registrarse solo como cliente OAuth.)
3. **Activar Resource Indicators (RFC 8707)** y registrar el recurso:
   añade **exactamente** la URL pública del endpoint MCP como recurso:
   `https://mcp.tu-dominio.com/mcp`
   ⚠️ **Crítico:** el `JWTVerifier` liga el `aud` del token a esta URL. Si no coincide
   (o falta), todos los tokens se rechazan. Es el fallo #1 al integrar.
4. **Redirects.** Añade la URL del servidor MCP en la pestaña *Redirects* del dashboard
   (p. ej. `https://mcp.tu-dominio.com`).
5. (Recomendado) Asegúrate de que el token incluya los claims `sub` (siempre) y, si puedes,
   `email`. El mapeo funciona solo con `sub`; el `email` es best-effort.

---

## 3. Configurar `.env` (producción)

En la raíz del repo, sobre tu `.env`:

```dotenv
# Base de datos + proveedores (igual que en dev)
DB_USER=...  DB_PASS=...  DB_HOST=...  DB_PORT=...  DB_NAME=the_edubot_db
GROQ_API_KEY=...  GOOGLE_API_KEY=...  DEEPINFRA_API_KEY=...

# Service key MCP↔backend (genérala fuerte):
#   python -c "import secrets; print(secrets.token_urlsafe(48))"
MCP_SERVICE_KEY=<secreto-largo>

# OAuth + dominio público
AUTHKIT_DOMAIN=https://<tu-app>.authkit.app
MCP_DOMAIN=mcp.tu-dominio.com
MCP_BASE_URL=https://mcp.tu-dominio.com
ACME_EMAIL=tu-email@tu-dominio.com
```

> `MCP_BASE_URL` = `https://` + `MCP_DOMAIN`. El path `/mcp` lo añade el servidor; la URL
> que registras en WorkOS como recurso es `https://$MCP_DOMAIN/mcp`.

---

## 4. Migrar el esquema y desplegar

```bash
# 1) Migración OAuth (idempotente) — añade mcp_clients.subject
python -m discord_echo_retrieve.manage_keys init-db
python -m discord_echo_retrieve.manage_keys migrate-oauth

# 2) Levantar backend + MCP + Caddy (TLS automático)
docker compose -f docker-compose.prod.yml up -d --build

# 3) Logs
docker compose -f docker-compose.prod.yml logs -f caddy discord-echo-mcp
```

La primera vez, Caddy tarda unos segundos en emitir el certificado.

---

## 5. Verificación

```bash
# El servidor MCP publica la metadata de protected-resource (lo que Claude busca).
# OJO al sufijo /mcp (RFC 9728: el path del recurso se anexa al well-known); la ruta
# sin sufijo devuelve 404 aunque todo esté bien.
curl https://mcp.tu-dominio.com/.well-known/oauth-protected-resource/mcp
# -> JSON con "resource" = https://mcp.tu-dominio.com/mcp y el authorization_server de AuthKit
```

Conectar los clientes (ninguno teclea una key; login OAuth en el navegador):

- **Claude Code:**
  `claude mcp add --transport http discord-echo https://mcp.tu-dominio.com/mcp`
- **Claude Desktop:** conector remoto con la URL, o `npx mcp-remote https://mcp.tu-dominio.com/mcp`.
- **Claude Web:** `claude.ai/settings/connectors` → *Add custom connector* → la URL.

Tras el primer login, en la BD aparece un `McpClient` con el `subject` del usuario y los
`McpToolCall` se registran con su `client_id`/`api_key_id`.

---

## 6. Gotchas y troubleshooting

| Síntoma | Causa probable |
|---|---|
| Claude no conecta / "invalid token" / 401 en cada tool | Resource Indicators no activado o la URL del recurso no es **exactamente** `https://$MCP_DOMAIN/mcp` (mismatch de `aud`). |
| `/.well-known/oauth-protected-resource/mcp` da 404 | El MCP arrancó sin OAuth (faltan `AUTHKIT_DOMAIN`/`MCP_BASE_URL`) o Caddy no proxya la raíz. (La ruta sin el sufijo `/mcp` da 404 siempre; es lo normal.) |
| Caddy no saca certificado | DNS no apunta aún a la máquina, o 80/443 cerrados. Revisa `docker compose logs caddy`. |
| Desktop pierde sesión seguido (token expira) | Considera forzar refresh token: en `AuthKitProvider` no aplica, pero si migras a `WorkOSProvider` usa `extra_authorize_params={"scope": "... offline_access"}`. |
| Backend responde 500 "MCP_SERVICE_KEY no configurada" | Falta `MCP_SERVICE_KEY` en `.env` (debe ser el MISMO en MCP y backend). |

### Validar localmente antes del dominio público
Puedes probar el flujo OAuth contra AuthKit usando `http://localhost` como `MCP_BASE_URL`
(HTTP solo se permite en localhost) sin Caddy, arrancando el MCP con `AUTHKIT_DOMAIN` y
`MCP_BASE_URL=http://localhost:8080` y registrando ese recurso en WorkOS.

---

## 7. Operación

```bash
# Estado / logs / parar
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f
docker compose -f docker-compose.prod.yml down

# Suspender un cliente (deja de poder usar el MCP)
#   UPDATE mcp_clients SET status='suspended' WHERE subject='<sub>';
```
