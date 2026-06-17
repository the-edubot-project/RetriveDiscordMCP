"""Punto de arranque de la API v2 DiscordEchoRetrive (FastAPI + uvicorn).

En el lifespan se crean UNA sola vez los recursos compartidos (engine async,
clientes LLM/embeddings, semáforo, instancias de servicio) y se guardan en
app.state. Cada request obtiene su propia AsyncSession (ver deps.get_session).

Levantar en local:
    uvicorn discord_echo_retrieve.api.main:app --reload
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langchain_groq import ChatGroq
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from shared import settings
from .. import conf
from ..db import create_engine, create_session_factory
from ..services.bm25_service import Bm25Service
from ..services.naive_rag_service import NaiveRagService
from ..services.regex_service import RegexService
from .v1.router import router as v1_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- Recursos compartidos (creados una vez) ---
    engine = create_engine()
    session_factory = create_session_factory(engine)

    answer_llm = ChatGroq(
        model=conf.LLM_ANSWER_MODEL, temperature=conf.LLM_TEMPERATURE, api_key=settings.GROQ_API_KEY
    )
    regex_llm = ChatGroq(
        model=conf.LLM_REGEX_MODEL, temperature=conf.LLM_TEMPERATURE, api_key=settings.GROQ_API_KEY
    )
    embeddings = GoogleGenerativeAIEmbeddings(
        model=conf.EMBEDDING_MODEL, google_api_key=settings.GOOGLE_API_KEY
    )
    regex_semaphore = asyncio.Semaphore(conf.REGEX_LLM_CONCURRENCY)

    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.bm25_service = Bm25Service(
        llm=answer_llm, llm_model=conf.LLM_ANSWER_MODEL, reranker_api_key=settings.DEEPINFRA_API_KEY
    )
    app.state.naive_rag_service = NaiveRagService(
        llm=answer_llm,
        llm_model=conf.LLM_ANSWER_MODEL,
        embeddings=embeddings,
        reranker_api_key=settings.DEEPINFRA_API_KEY,
    )
    app.state.regex_service = RegexService(
        llm=regex_llm, llm_model=conf.LLM_REGEX_MODEL, semaphore=regex_semaphore
    )

    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="DiscordEchoRetrive", version="2.0", lifespan=lifespan)
app.include_router(v1_router)


@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok"}
