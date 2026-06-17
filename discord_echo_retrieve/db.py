"""Capa de acceso a BD asíncrona (asyncpg + AsyncSession).

Una sola engine/sessionmaker para todo el servicio (se crea en el lifespan de la
app). Cada request obtiene su PROPIA AsyncSession vía `session_scope`, de modo que
no hay estado compartido entre usuarios concurrentes del MCP.
"""

from typing import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from shared import settings
from . import conf


def create_engine() -> AsyncEngine:
    """Crea la engine async con pool dimensionado para concurrencia multi-usuario
    y registra el tipo `vector` de pgvector en cada conexión asyncpg (necesario
    para las queries de producto punto de NaiveRag)."""
    engine = create_async_engine(
        settings.THE_EDUBOT_DB_ASYNC_CONN_STRING,
        pool_size=conf.DB_POOL_SIZE,
        max_overflow=conf.DB_MAX_OVERFLOW,
        pool_timeout=conf.DB_POOL_TIMEOUT,
        pool_pre_ping=True,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _register_pgvector(dbapi_connection, _connection_record):
        # dbapi_connection es la conexión asyncpg adaptada por SQLAlchemy.
        from pgvector.asyncpg import register_vector

        dbapi_connection.run_async(register_vector)

    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
        autoflush=False,
    )


@asynccontextmanager
async def session_scope(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Abre una sesión por request; hace rollback ante excepción y siempre cierra.
    Los commits son explícitos (los hace el recorder de tracking)."""
    session = session_factory()
    try:
        yield session
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()
