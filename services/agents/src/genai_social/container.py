"""Dependency container: builds the worker's PipelineDeps from Settings.

Each port picks its backend from Settings: LLM, media and embeddings are offline
fakes for now (GENAI_LLM_BACKEND / GENAI_MEDIA_BACKEND / GENAI_EMBEDDER_BACKEND);
personas, memory and the platform are always Postgres (GENAI_DATABASE_URL).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from genai_social.agents.reasoning.ports import (
    Embedder,
    LLMClient,
    MediaClient,
    PipelineDeps,
)
from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.fakes.llm import CannedLLM
from genai_social.fakes.media import PlaceholderMedia
from genai_social.settings import (
    EmbedderBackend,
    LLMBackend,
    MediaBackend,
    Settings,
    get_settings,
)


def build_llm(backend: LLMBackend) -> LLMClient:
    match backend:
        case "fake":
            return CannedLLM()


def build_media(backend: MediaBackend) -> MediaClient:
    match backend:
        case "fake":
            return PlaceholderMedia()


def build_embedder(backend: EmbedderBackend) -> Embedder:
    match backend:
        case "fake":
            return FakeEmbedder()


@asynccontextmanager
async def open_deps(settings: Settings | None = None) -> AsyncIterator[PipelineDeps]:
    """Yield PipelineDeps for `settings` (default: the environment); the database
    engine is disposed on exit. Connections are opened lazily, on first use."""
    settings = settings or get_settings()
    engine = create_engine(settings.database_url)
    sessions = create_sessions(engine)
    try:
        yield PipelineDeps(
            llm=build_llm(settings.llm_backend),
            media=build_media(settings.media_backend),
            memory=PostgresMemoryStore(
                sessions, build_embedder(settings.embedder_backend)
            ),
            platform=PostgresPlatformClient(sessions),
            personas=PostgresPersonaRepository(sessions),
            topic_similarity_threshold=settings.topic_similarity_threshold,
        )
    finally:
        await engine.dispose()
