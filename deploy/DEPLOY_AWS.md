# Despliegue en el server de AWS (edubotmcp.uner.gy)

Topología: un **nginx externo (en otra nube)** resuelve el DNS de `edubotmcp.uner.gy`,
termina el TLS público y hace de reverse proxy hacia la EC2 `54.174.147.51`, que **solo
expone el puerto 8080** (el servidor MCP). NO se usa Caddy ni se exponen 80/443; la EC2 no
se publica a internet.

```
Claude ──OAuth (WorkOS)──▶
Internet ──443 (TLS)──▶ nginx (otra nube) ──HTTP──▶ EC2 54.174.147.51:8080 (discord-echo-mcp)
                                                          │ service key + identidad
                                                          ▼
                                                  discord-echo-retrieve:8000 (interno)
                                                          │ host.docker.internal:5434
                                                          ▼
                                          Postgres (contenedor con el corpus, en este server)
```

- El **nginx externo** maneja el DNS y el certificado TLS. La EC2 **no** necesita 80/443 ni
  un registro DNS propio: solo recibir tráfico del nginx en el 8080.
- `DB_HOST=host.docker.internal` hace que el backend (en su red Docker) salga al host y
  alcance el puerto donde tu contenedor Postgres publica la BD.

> **¿No tienes un nginx delante?** Si prefieres que la propia EC2 termine el TLS con Caddy y
> un dominio que apunte **directo** a ella (DNS → `54.174.147.51`, puertos 80/443 abiertos),
> usa `docker-compose.prod.yml` y sigue `DEPLOYMENT.md`. Esta guía cubre el caso con **nginx
> externo** (`docker-compose.nginx.yml`).

---

## 0. Prerequisitos en el server

- El **nginx externo** ya tiene `edubotmcp.uner.gy` apuntando a él, termina el TLS y reenvía
  a `http://54.174.147.51:8080`.
- La EC2 puede recibir tráfico del nginx en el **8080**. El allowlist (qué origen puede
  entrar a ese puerto) lo gestiona la nube donde está alojada la EC2; a quien administra el
  nginx solo hay que indicarle el **puerto: 8080**.
- Tu Postgres con el corpus `the_edubot_db` corre en este server, **publicando un puerto en el
  host** (p. ej. `5434`). Verifícalo: `docker ps` debe mostrar `0.0.0.0:5434->5432/tcp`.

## 1. Coordinación con quien administra el nginx

Para que el proxy funcione, pásale estos datos (no funciona sin ellos):

- **Destino (`proxy_pass`):** `http://54.174.147.51:8080`
- **Proxear TODO el dominio (`location /`)**, no solo `/mcp`: el descubrimiento OAuth de
  Claude vive en la raíz (`/.well-known/oauth-protected-resource`). Si solo se proxea
  `/mcp`, el login OAuth falla.
- **Soporte de streaming (SSE)** — el MCP usa conexiones largas; con el buffering por
  defecto de nginx se cortan:
  ```nginx
  proxy_http_version 1.1;
  proxy_buffering off;
  proxy_read_timeout 3600s;
  proxy_send_timeout 3600s;
  ```
- La URL pública debe quedar **exactamente** `https://edubotmcp.uner.gy` (de ahí salen el
  discovery OAuth y el `aud` del token que valida WorkOS).

> **Nota de seguridad.** El allowlist limita *quién* conecta al 8080, pero no cifra ese
> salto: si el nginx llega por HTTP plano, el token OAuth y las consultas viajan en texto
> claro por el tramo nginx↔EC2. Si se quiere cifrar también ahí, hay que servir TLS en el
> 8080 del MCP. Si la política acepta el allowlist como suficiente, se despliega tal cual.

## 2. Instalar Docker + compose plugin

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER    # cierra sesión y vuelve a entrar para aplicarlo
```

## 3. Subir el código al server

Desde tu máquina (donde está el proyecto), por ejemplo con rsync:

```bash
rsync -av --exclude '.git' --exclude '__pycache__' --exclude '.venv' --exclude '.env' \
  ~/Documents/dev/klima/RetriveDiscordMCP/  ubuntu@54.174.147.51:~/RetriveDiscordMCP/
```
(o `git clone` si lo subes a un repo.)

## 4. Crear el `.env` en el server

En `~/RetriveDiscordMCP/.env`:

```dotenv
# Base de datos (tu Postgres en este mismo server)
DB_USER=postgres
DB_PASS=<tu-password>
DB_HOST=host.docker.internal      # IMPORTANTE: no 'localhost'
DB_PORT=5434                      # el puerto que publica tu contenedor Postgres
DB_NAME=the_edubot_db

# Proveedores de modelos
GROQ_API_KEY=...
GOOGLE_API_KEY=...
DEEPINFRA_API_KEY=...

# Service key MCP↔backend (genérala):
#   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
MCP_SERVICE_KEY=<secreto-largo>

# OAuth + URL pública (la del nginx; NO la IP de la EC2)
AUTHKIT_DOMAIN=https://comfortable-paragon-35-staging.authkit.app
MCP_BASE_URL=https://edubotmcp.uner.gy
```

> Ya **no** se usan `MCP_DOMAIN` ni `ACME_EMAIL`: eran de Caddy, y aquí el TLS lo hace el
> nginx externo. `MCP_BASE_URL` debe ser la URL pública (`https://edubotmcp.uner.gy`), nunca
> la IP de la EC2.

## 5. Configurar WorkOS (dashboard)

1. **Redirects** → añade `https://edubotmcp.uner.gy`
2. **Connect → Configuration** → activa **Dynamic Client Registration**
3. **Resource Indicators** → añade **exacto** `https://edubotmcp.uner.gy/mcp`

## 6. Migrar esquema y desplegar

```bash
cd ~/RetriveDiscordMCP

# Construir imágenes
docker compose -f docker-compose.nginx.yml build

# Crear tablas mcp_* + columna subject (corre dentro del contenedor backend,
# así no instalas Python en el host). Usa la misma config/red del servicio.
docker compose -f docker-compose.nginx.yml run --rm discord-echo-retrieve \
  python -m discord_echo_retrieve.manage_keys init-db
docker compose -f docker-compose.nginx.yml run --rm discord-echo-retrieve \
  python -m discord_echo_retrieve.manage_keys migrate-oauth

# Levantar todo (backend + MCP; sin Caddy)
docker compose -f docker-compose.nginx.yml up -d --build

# Logs del MCP (debe arrancar CON OAuth, sin errores)
docker compose -f docker-compose.nginx.yml logs -f discord-echo-mcp
```

## 7. Verificar

```bash
# 1) En la EC2 (local), antes de involucrar al nginx: el MCP responde y trae OAuth.
#    OJO al sufijo /mcp en la ruta (RFC 9728: el path del recurso se anexa al
#    well-known). La ruta SIN sufijo devuelve 404 aunque todo esté bien.
curl -s http://localhost:8080/.well-known/oauth-protected-resource/mcp
# -> JSON con "resource": "https://edubotmcp.uner.gy/mcp"

# 2) A través del nginx (desde fuera): mismo JSON.
curl -s https://edubotmcp.uner.gy/.well-known/oauth-protected-resource/mcp
```

Si el (1) ya muestra la URL pública correcta, el MCP está listo y el nginx puede apuntar al
`54.174.147.51:8080`. Luego conecta Claude (login OAuth en el navegador, sin pegar keys):

- **Claude Code:** `claude mcp add --transport http edubot https://edubotmcp.uner.gy/mcp`
- **Claude Desktop:** conector remoto con la URL (o `npx mcp-remote https://edubotmcp.uner.gy/mcp`)
- **Claude Web:** `claude.ai/settings/connectors` → Add custom connector → la URL

## Troubleshooting rápido

| Síntoma | Causa |
|---|---|
| El `curl` local al 8080 no responde | El MCP no levantó (revisa `docker compose -f docker-compose.nginx.yml logs discord-echo-mcp`) o el 8080 no quedó publicado. |
| nginx llega pero da 404 en `/.well-known/...` | El nginx solo proxea `/mcp`; debe proxear **todo** el dominio (`location /`). |
| La conexión MCP se cuelga o se corta | Falta el soporte de streaming en nginx (`proxy_buffering off`, timeouts largos, `proxy_http_version 1.1`). |
| Backend no conecta a la BD | `DB_HOST` quedó en `localhost` (debe ser `host.docker.internal`) o el puerto publicado no es el de `DB_PORT`. |
| Claude conecta pero 401 en cada tool | Falta el Resource Indicator `https://edubotmcp.uner.gy/mcp` exacto en WorkOS (mismatch de `aud`). |
| `/.well-known/oauth-protected-resource/mcp` da 404 en el 8080 local | El MCP arrancó sin OAuth (revisa `AUTHKIT_DOMAIN`/`MCP_BASE_URL` en `.env`). Nota: la ruta SIN el sufijo `/mcp` da 404 siempre (es lo normal), no lo confundas con un error. |
