"""Servidor MCP (FastMCP, transporte HTTP) para recuperar información del Discord.

Auth por OAuth 2.1 (WorkOS AuthKit, con DCR) cuando está configurado: FastMCP valida
el JWT entrante contra el JWKS de AuthKit y publica la metadata de protected-resource
que los clientes de Claude (Code/Desktop/Web) necesitan. La identidad del usuario
(`sub`/`email`) se extrae del token validado y se reenvía al backend
DiscordEchoRetrieve —junto con la service key compartida— para resolver el cliente y
trackear el consumo. El JWT del usuario NO sale del MCP.

Sin OAuth configurado (AUTHKIT_DOMAIN/MCP_BASE_URL ausentes) arranca sin auth para
desarrollo local, usando conf.DEV_SUBJECT como identidad.

Ejecutar: python -m discord_echo_mcp.server
"""

from typing import Literal, Optional, Tuple

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_access_token

from . import conf
from .backend_client import call_backend

# Auth OAuth solo si está toda la config (si no, dev sin auth).
_auth = None
if conf.OAUTH_ENABLED:
    from fastmcp.server.auth.providers.workos import AuthKitProvider

    _auth = AuthKitProvider(
        authkit_domain=conf.AUTHKIT_DOMAIN,
        base_url=conf.MCP_BASE_URL,
    )

mcp = FastMCP(
    name="DiscordEcho",
    instructions=(
        "Herramientas para consultar la información del Discord de la empresa "
        "(resúmenes y mensajes): búsqueda léxica BM25, búsqueda semántica (RAG) y "
        "búsqueda por palabra clave sobre mensajes crudos."
    ),
    auth=_auth,
)


def _identity() -> Tuple[Optional[str], Optional[str]]:
    """(subject, email) de la identidad de la petición. Con OAuth salen de los
    claims del JWT validado; sin OAuth (dev) se usa conf.DEV_SUBJECT."""
    if not conf.OAUTH_ENABLED:
        return conf.DEV_SUBJECT, None
    token = get_access_token()
    claims = getattr(token, "claims", None) or {}
    return claims.get("sub"), claims.get("email")


@mcp.tool
async def bm25_search(query: str, start_date: Optional[str] = None, end_date: Optional[str] = None) -> str:
    """Búsqueda léxica (BM25) sobre los resúmenes cronológicos del Discord. Devuelve
    los resúmenes más relevantes CRUDOS (con canal, servidor e intervalo). Útil cuando
    la consulta trae términos o nombres concretos que esperas encontrar literalmente.

    query: consulta autocontenida y descriptiva.
    start_date/end_date: 'YYYY-MM-DD' (por defecto, últimos 4 meses)."""
    body = {"query": query, "start_date": start_date, "end_date": end_date}
    subject, email = _identity()
    return await call_backend("/v1/bm25/search", body, subject=subject, email=email)


@mcp.tool
async def bm25_answer(query: str, start_date: Optional[str] = None, end_date: Optional[str] = None) -> str:
    """Igual que bm25_search pero un LLM redacta la RESPUESTA FINAL en español a partir
    de los resúmenes recuperados (citando canal y fechas). Úsala cuando quieras
    directamente la respuesta a la pregunta.

    query: consulta autocontenida. start_date/end_date: 'YYYY-MM-DD' (def. últimos 4 meses)."""
    body = {"query": query, "start_date": start_date, "end_date": end_date}
    subject, email = _identity()
    return await call_backend("/v1/bm25/answer", body, subject=subject, email=email)


@mcp.tool
async def naive_rag_search(query: str, start_date: Optional[str] = None, end_date: Optional[str] = None) -> str:
    """Búsqueda semántica (RAG por embeddings) sobre los resúmenes del Discord. Devuelve
    los fragmentos más relevantes CRUDOS (con canal, servidor e intervalo). Útil cuando
    quieres inspeccionar tú mismo los fragmentos antes de razonar.

    query: frase clara con todo el contexto (no palabras sueltas).
    start_date/end_date: 'YYYY-MM-DD' (por defecto, últimos 4 meses)."""
    body = {"query": query, "start_date": start_date, "end_date": end_date}
    subject, email = _identity()
    return await call_backend("/v1/naive-rag/search", body, subject=subject, email=email)


@mcp.tool
async def naive_rag_answer(query: str, start_date: Optional[str] = None, end_date: Optional[str] = None) -> str:
    """Igual que naive_rag_search pero un LLM redacta la RESPUESTA FINAL en español a
    partir de los fragmentos recuperados (citando canal y fechas). Úsala cuando quieras
    directamente la respuesta a la pregunta.

    query: frase clara y autocontenida. start_date/end_date: 'YYYY-MM-DD' (def. últimos 4 meses)."""
    body = {"query": query, "start_date": start_date, "end_date": end_date}
    subject, email = _identity()
    return await call_backend("/v1/naive-rag/answer", body, subject=subject, email=email)


@mcp.tool
async def search_by_keyword(
    key_word: str,
    type_search: Literal["ilike", "regex"],
    query: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> str:
    """Busca en los mensajes CRUDOS del Discord aquellos que contienen `key_word`,
    recupera el contexto conversacional por canal y un LLM redacta una respuesta parcial
    por canal a partir de la `query`.

    key_word: palabra clave a buscar (evita términos muy genéricos).
    type_search: 'ilike' (subcadena: 'python' encuentra 'python3') o 'regex' (palabra exacta).
    query: pregunta completa y descriptiva a responder.
    start_date/end_date: 'YYYY-MM-DD' (por defecto, últimos 4 meses)."""
    body = {
        "key_word": key_word,
        "type_search": type_search,
        "query": query,
        "start_date": start_date,
        "end_date": end_date,
    }
    subject, email = _identity()
    return await call_backend("/v1/regex/search", body, subject=subject, email=email)


if __name__ == "__main__":
    mcp.run(transport="http", host=conf.MCP_HOST, port=conf.MCP_PORT, path=conf.MCP_PATH)
