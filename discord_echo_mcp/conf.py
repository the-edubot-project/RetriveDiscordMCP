"""Configuración del servidor MCP (standalone).

Todo por variables de entorno para que el contenedor sea autónomo: NO importa
nada del resto del repo. Necesita saber a dónde enviar las peticiones HTTP (el
backend DiscordEchoRetrieve), en qué host/puerto exponer el transporte MCP y la
configuración de OAuth (WorkOS AuthKit).
"""

import os

# Backend HTTP (la API FastAPI DiscordEchoRetrieve) al que se reenvían las tools.
BACKEND_BASE_URL = os.getenv("BACKEND_BASE_URL", "http://localhost:8000").rstrip("/")
BACKEND_TIMEOUT = float(os.getenv("BACKEND_TIMEOUT", "120"))

# Secreto compartido MCP↔backend. El MCP autentica al backend con él y le adjunta
# la identidad OAuth verificada en headers. DEBE coincidir con el del backend.
MCP_SERVICE_KEY = os.getenv("MCP_SERVICE_KEY")

# --- OAuth (WorkOS AuthKit) ---
# Si AUTHKIT_DOMAIN y MCP_BASE_URL están definidos, el servidor exige OAuth (DCR)
# y valida el JWT entrante. Si faltan, el servidor arranca SIN auth (solo para
# desarrollo local) y usa DEV_SUBJECT como identidad fija.
AUTHKIT_DOMAIN = os.getenv("AUTHKIT_DOMAIN")        # https://<app>.authkit.app
MCP_BASE_URL = os.getenv("MCP_BASE_URL")            # https://mcp.tu-dominio.com
DEV_SUBJECT = os.getenv("DEV_SUBJECT", "dev-local") # identidad de fallback sin OAuth

# Transporte MCP (streamable-http). Los agentes se conectan a http://<host>:<port><path>.
MCP_HOST = os.getenv("MCP_HOST", "0.0.0.0")
MCP_PORT = int(os.getenv("MCP_PORT", "8080"))
MCP_PATH = os.getenv("MCP_PATH", "/mcp")

# OAuth habilitado solo si está toda la config necesaria.
OAUTH_ENABLED = bool(AUTHKIT_DOMAIN and MCP_BASE_URL)
