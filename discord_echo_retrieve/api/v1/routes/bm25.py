from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ...deps import get_authenticated_client, get_session, run_tool
from ....auth.api_key import AuthContext
from ..schemas.bm25 import Bm25Request
from ..schemas.common import ToolResponse

router = APIRouter(prefix="/bm25", tags=["bm25"])


@router.post("/search", response_model=ToolResponse)
async def bm25_search(
    body: Bm25Request,
    request: Request,
    auth: AuthContext = Depends(get_authenticated_client),
    session: AsyncSession = Depends(get_session),
):
    """Búsqueda léxica BM25 + reranker; devuelve los resúmenes CRUDOS."""
    service = request.app.state.bm25_service
    return await run_tool(
        session=session,
        auth=auth,
        tool_name="bm25_search",
        params=body.model_dump(),
        call=lambda: service.search(session, body.query, body.start_date, body.end_date),
    )


@router.post("/answer", response_model=ToolResponse)
async def bm25_answer(
    body: Bm25Request,
    request: Request,
    auth: AuthContext = Depends(get_authenticated_client),
    session: AsyncSession = Depends(get_session),
):
    """Igual que /search pero un LLM redacta la respuesta final."""
    service = request.app.state.bm25_service
    return await run_tool(
        session=session,
        auth=auth,
        tool_name="bm25_answer",
        params=body.model_dump(),
        call=lambda: service.answer(session, body.query, body.start_date, body.end_date),
    )
