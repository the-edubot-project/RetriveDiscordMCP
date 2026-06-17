from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ...deps import get_authenticated_client, get_session, run_tool
from ....auth.api_key import AuthContext
from ..schemas.regex_search import RegexSearchRequest
from ..schemas.common import ToolResponse

router = APIRouter(prefix="/regex", tags=["regex"])


@router.post("/search", response_model=ToolResponse)
async def regex_search(
    body: RegexSearchRequest,
    request: Request,
    auth: AuthContext = Depends(get_authenticated_client),
    session: AsyncSession = Depends(get_session),
):
    """Busca mensajes crudos por keyword (ilike/regex), recupera contexto por canal
    y un LLM redacta una respuesta parcial por canal."""
    service = request.app.state.regex_service
    return await run_tool(
        session=session,
        auth=auth,
        tool_name="search_by_keyword",
        params=body.model_dump(),
        call=lambda: service.search(
            session, body.key_word, body.type_search, body.query, body.start_date, body.end_date
        ),
    )
