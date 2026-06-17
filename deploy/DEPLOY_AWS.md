# Despliegue en el server de AWS (edubotmcp.uner.gy)

Topología (todo en la misma EC2 `54.174.147.51`):

```
Claude ──OAuth (WorkOS)──▶
Internet ──443──▶ Caddy ──▶ discord-echo-mcp ──service key + identidad──▶ discord-echo-retrieve
                                                                                │ host.docker.internal:5434
                                                                                ▼
                                                          Postgres (contenedor que corres TÚ, con el corpus)
```

`DB_HOST=host.docker.internal` hace que el backend (en su red Docker) salga al host y
alcance el puerto donde tu contenedor Postgres publica la BD.

---

## 0. Prerequisitos en el server

- El dominio `edubotmcp.uner.gy` ya apunta (DNS A) a `54.174.147.51`. ✅
- Tu Postgres con el corpus `the_edubot_db` corre en este server, **publicando un puerto en el
  host** (p. ej. `5434`). Verifícalo: `docker ps` debe mostrar `0.0.0.0:5434->5432/tcp`.

## 1. Abrir puertos en el Security Group (AWS)

En la consola EC2 → la instancia → Security → Security Group → **Inbound rules** → Edit → Add:

| Type  | Port | Source     |
|-------|------|------------|
| HTTP  | 80   | 0.0.0.0/0  |
| HTTPS | 443  | 0.0.0.0/0  |

(El 22/SSH ya lo tendrás.) Sin 80/443 abiertos, Caddy no puede emitir el certificado.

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

# OAuth + dominio
AUTHKIT_DOMAIN=https://comfortable-paragon-35-staging.authkit.app
MCP_DOMAIN=edubotmcp.uner.gy
MCP_BASE_URL=https://edubotmcp.uner.gy
ACME_EMAIL=tu-email@uner.gy
```

## 5. Configurar WorkOS (dashboard)

1. **Redirects** → añade `https://edubotmcp.uner.gy`
2. **Connect → Configuration** → activa **Dynamic Client Registration**
3. **Resource Indicators** → añade **exacto** `https://edubotmcp.uner.gy/mcp`

## 6. Migrar esquema y desplegar

```bash
cd ~/RetriveDiscordMCP

# Construir imágenes
docker compose -f docker-compose.prod.yml build

# Crear tablas mcp_* + columna subject (corre dentro del contenedor backend,
# así no instalas Python en el host). Usa la misma config/red del servicio.
docker compose -f docker-compose.prod.yml run --rm discord-echo-retrieve \
  python -m discord_echo_retrieve.manage_keys init-db
docker compose -f docker-compose.prod.yml run --rm discord-echo-retrieve \
  python -m discord_echo_retrieve.manage_keys migrate-oauth

# Levantar todo (backend + MCP + Caddy con TLS automático)
docker compose -f docker-compose.prod.yml up -d --build

# Logs (Caddy tarda ~unos segundos en emitir el certificado la primera vez)
docker compose -f docker-compose.prod.yml logs -f caddy discord-echo-mcp
```

## 7. Verificar

```bash
# Debe devolver un JSON con "resource": "https://edubotmcp.uner.gy/mcp"
curl https://edubotmcp.uner.gy/.well-known/oauth-protected-resource
```

Luego conecta Claude (login OAuth en el navegador, sin pegar keys):

- **Claude Code:** `claude mcp add --transport http edubot https://edubotmcp.uner.gy/mcp`
- **Claude Desktop:** conector remoto con la URL (o `npx mcp-remote https://edubotmcp.uner.gy/mcp`)
- **Claude Web:** `claude.ai/settings/connectors` → Add custom connector → la URL

## Troubleshooting rápido

| Síntoma | Causa |
|---|---|
| Caddy no saca certificado | 80/443 cerrados en el Security Group, o el DNS aún no propagó. |
| Backend no conecta a la BD | `DB_HOST` quedó en `localhost` (debe ser `host.docker.internal`) o el puerto publicado no es el de `DB_PORT`. |
| Claude conecta pero 401 en cada tool | Falta el Resource Indicator `https://edubotmcp.uner.gy/mcp` exacto en WorkOS (mismatch de `aud`). |
| `/.well-known/...` da 404 | El MCP arrancó sin OAuth (revisa `AUTHKIT_DOMAIN`/`MCP_BASE_URL` en `.env`). |
