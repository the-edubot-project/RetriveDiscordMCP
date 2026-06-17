"""Router raíz de la API v1: agrupa los sub-routers de cada toolkit."""

from fastapi import APIRouter

from .routes import bm25, naive_rag, regex_search

router = APIRouter(prefix="/v1")
router.include_router(bm25.router)
router.include_router(naive_rag.router)
router.include_router(regex_search.router)
