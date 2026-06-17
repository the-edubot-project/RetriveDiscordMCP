from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ...deps import get_authenticated_client, get_session, run_tool
from ....auth.api_key import AuthContext
from ..schemas.naive_rag import NaiveRagRequest
from ..schemas.common import ToolResponse

router = APIRouter(prefix="/naive-rag", tags=["naive-rag"])


@router.post("/search", response_model=ToolResponse)
async def naive_rag_search(
    body: NaiveRagRequest,
    request: Request,
    auth: AuthContext = Depends(get_authenticated_client),
    session: AsyncSession = Depends(get_session),
):
    """Búsqueda semántica (embeddings) + reranker; devuelve los chunks CRUDOS."""
    service = request.app.state.naive_rag_service
    return await run_tool(
        session=session,
        auth=auth,
        tool_name="naive_rag_search",
        params=body.model_dump(),
        call=lambda: service.search(session, body.query, body.start_date, body.end_date),
    )


@router.post("/answer", response_model=ToolResponse)
async def naive_rag_answer(
    body: NaiveRagRequest,
    request: Request,
    auth: AuthContext = Depends(get_authenticated_client),
    session: AsyncSession = Depends(get_session),
):
    """Igual que /search pero un LLM redacta la respuesta final."""
    service = request.app.state.naive_rag_service
    return await run_tool(
        session=session,
        auth=auth,
        tool_name="naive_rag_answer",
        params=body.model_dump(),
        call=lambda: service.answer(session, body.query, body.start_date, body.end_date),
    )
