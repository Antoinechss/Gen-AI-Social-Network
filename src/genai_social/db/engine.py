"""Async engine and session factory (psycopg 3 driver)."""

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine as _create_async_engine

from genai_social.settings import get_settings

Sessions = async_sessionmaker[AsyncSession]


def create_engine(url: str | None = None) -> AsyncEngine:
    return _create_async_engine(url or get_settings().database_url, pool_pre_ping=True)


def create_sessions(engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(engine, expire_on_commit=False)
