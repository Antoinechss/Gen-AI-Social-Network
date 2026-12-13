"""Settings-driven container and the offline backends it selects (no database)."""

import asyncio
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from pydantic import SecretStr, ValidationError

from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.engagement import check_drafts
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.engagement_activities import EngagementActivities
from genai_social.agents.workflows.models import (
    DayDigest,
    DraftReflectionInput,
    DraftRepliesInput,
)
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.container import (
    build_llm,
    build_media,
    build_pages,
    build_public_media,
    build_storage,
    open_deps,
)
from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from genai_social.fakes.llm import CannedLLM
from genai_social.fakes.media import PLACEHOLDER_SCHEME, PlaceholderMedia
from genai_social.fakes.web import CannedPages
from genai_social.llm import prices
from genai_social.llm.client import LiteLLMClient
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import PriceBook, load_price_book
from genai_social.media.client import PaidMediaClient
from genai_social.media.config import ProviderName
from genai_social.media.fal import FalMediaClient
from genai_social.media.publishing import BucketPublicMedia, NoPublicMedia
from genai_social.media.replicate import ReplicateMediaClient
from genai_social.media.s3 import S3MediaStorage
from genai_social.media.storage import LocalMediaStorage
from genai_social.settings import BackendNotReady, MissingCredentials, Settings
from genai_social.spawn.cartoon_media import CartoonMedia
from genai_social.web.fetcher import HttpPageFetcher
from tests.fakes import FakeCosts, FakeMemory, FakePersonas, FakePlatform
from tests.helpers import (
    EMBODIED,
    EMBODIED_KNOWLEDGE,
    OBSERVATION,
    OTHER_CHARACTER,
    OTHER_KNOWLEDGE,
    THIRD_CHARACTER,
    human_comment,
)
from tests.media_fakes import FakeMediaJobs, FakeProvider, MediaLab

UNREACHABLE_DB = "postgresql+psycopg://genai:genai@localhost:1/none"


def settings(**overrides: object) -> Settings:
    return Settings.model_validate({"database_url": UNREACHABLE_DB} | overrides)


def offline_deps(persona: Persona) -> PipelineDeps:
    return PipelineDeps(
        llm=CannedLLM(),
        media=PlaceholderMedia(),
        memory=FakeMemory(),
        platform=FakePlatform(OBSERVATION),
        personas=FakePersonas(persona),
        costs=FakeCosts(),
        pages=CannedPages(),
        video_limits=load_video_limits(),
        public_media=NoPublicMedia(),
    )


# --- Container ---


def test_container_wires_postgres_stores_fake_backends_and_threshold() -> None:
    async def main() -> PipelineDeps:
        # Connections are lazy: building the deps never touches the database.
        async with open_deps(settings(topic_similarity_threshold=0.6)) as deps:
            return deps

    deps = asyncio.run(main())
    assert isinstance(deps.llm, CannedLLM)
    assert isinstance(deps.media, PlaceholderMedia)
    assert isinstance(deps.memory, PostgresMemoryStore)
    assert isinstance(deps.platform, PostgresPlatformClient)
    assert isinstance(deps.personas, PostgresPersonaRepository)
    assert deps.topic_similarity_threshold == 0.6


def test_backends_and_threshold_come_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GENAI_TOPIC_SIMILARITY_THRESHOLD", "0.7")
    monkeypatch.setenv("GENAI_LLM_BACKEND", "fake")
    loaded = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (loaded.topic_similarity_threshold, loaded.llm_backend) == (0.7, "fake")

    monkeypatch.setenv("GENAI_MEDIA_BACKEND", "litellm")  # doesn't make media
    with pytest.raises(ValidationError, match="media_backend"):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_a_real_model_is_never_grounded_on_fake_pages() -> None:
    assert isinstance(build_pages(settings(llm_backend="fake")), CannedPages)
    assert isinstance(build_pages(settings(llm_backend="litellm")), HttpPageFetcher)


@pytest.mark.parametrize(
    ("backend", "client"),
    [("fal", FalMediaClient), ("replicate", ReplicateMediaClient)],
)
def test_the_media_backend_is_chosen_by_the_setting(
    backend: ProviderName,
    client: type[PaidMediaClient],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda tool: f"/usr/bin/{tool}")
    chosen = settings(
        media_backend=backend,
        media_dir=tmp_path,
        fal_key=SecretStr("not-a-real-key"),
        replicate_api_token=SecretStr("not-a-real-key"),
    )
    calls = MediaLab(tmp_path, OTHER_CHARACTER, FakeProvider(), backend).client._calls
    storage = LocalMediaStorage(tmp_path)
    built = build_media(chosen, calls, FakeMediaJobs(), storage)
    if backend == "fal":  # in front of it, the client of cartoon genials (ADR 0042)
        assert isinstance(built, CartoonMedia) and type(built.plain) is client
    else:
        assert type(built) is client
    fake = build_media(settings(), calls, FakeMediaJobs(), storage)
    assert isinstance(fake, PlaceholderMedia)


def test_the_media_storage_is_chosen_by_the_setting(tmp_path: Path) -> None:
    local = settings(media_dir=tmp_path)  # tests/conftest.py asks for "local"
    assert isinstance(build_storage(local), LocalMediaStorage)
    s3 = settings(media_storage="s3", media_cache_dir=tmp_path / "cache")
    storage = build_storage(s3)  # nothing connects yet
    assert isinstance(storage, S3MediaStorage)
    sessions = create_sessions(create_engine(UNREACHABLE_DB))
    public = build_public_media(s3, sessions, storage)
    assert isinstance(public, BucketPublicMedia)
    assert isinstance(build_public_media(local, sessions, storage), NoPublicMedia)


def test_r2_without_a_cdn_purge_stops_startup() -> None:
    r2 = "https://account.r2.cloudflarestorage.com"
    with pytest.raises(MissingCredentials, match="must be purged"):
        settings(media_storage="s3", s3_endpoint=r2).check_credentials()
    purging = {"cloudflare_zone_id": "zone", "cloudflare_api_token": "not-a-token"}
    settings(media_storage="s3", s3_endpoint=r2, **purging).check_credentials()
    settings(media_storage="s3").check_credentials()  # local: nothing caches it


def test_the_buckets_must_differ(tmp_path: Path) -> None:
    chosen = settings(media_storage="s3", s3_public_bucket="genai-private")

    async def start() -> None:
        async with open_deps(chosen):
            raise AssertionError("started")

    with pytest.raises(BackendNotReady, match="must be different"):
        asyncio.run(start())


@pytest.mark.parametrize(
    "half",
    [{"cloudflare_zone_id": "zone"}, {"cloudflare_api_token": "not-a-real-token"}],
)
def test_half_a_cdn_setup_stops_startup(half: dict[str, str]) -> None:
    with pytest.raises(MissingCredentials, match="or neither") as error:
        settings(**half).check_credentials()
    assert "not-a-real-token" not in str(error.value)


@pytest.mark.parametrize("backend", ["fal", "replicate"])
def test_media_without_confirmed_prices_or_ffmpeg_stops_startup(
    backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    others = [
        price
        for versions in load_price_book()._versions.values()
        for price in versions
        if price.provider != backend
    ]
    monkeypatch.setattr(prices, "load_price_book", lambda: PriceBook(others))
    secret = SecretStr("not-a-real-key")
    chosen = settings(
        media_backend=backend,
        llm_backend="litellm",
        anthropic_api_key=secret,
        fal_key=secret,
        replicate_api_token=secret,
        langfuse_public_key=secret,
        langfuse_secret_key=secret,
        langfuse_host="http://localhost:1",
    )

    async def start() -> None:
        async with open_deps(chosen):
            raise AssertionError("started")

    for tool, problem in ((None, "ffmpeg"), ("/usr/bin/x", "has no price for")):
        monkeypatch.setattr(shutil, "which", lambda _, found=tool: found)
        with pytest.raises(BackendNotReady, match=problem) as error:
            asyncio.run(start())
        assert "not-a-real-key" not in str(error.value)


# --- Offline backends ---


@pytest.mark.parametrize(
    "persona",
    [EMBODIED, THIRD_CHARACTER, OTHER_CHARACTER, OTHER_KNOWLEDGE, EMBODIED_KNOWLEDGE],
    ids=lambda p: f"{p.core.archetype}-{p.core.content_mode}",
)
def test_canned_llm_gets_every_pipeline_to_submission(persona: Persona) -> None:
    deps = offline_deps(persona)
    steps = build_pipeline(persona, deps)
    result = asyncio.run(run_pipeline(steps, PipelineContext(persona=persona)))
    assert (result.status, result.context.retries) == ("submitted", 0)
    request = result.context.publish_request
    assert request is not None
    assert request.media_uri.startswith(PLACEHOLDER_SCHEME)


def test_canned_topics_differ_so_topic_dedup_never_rewinds() -> None:
    deps = offline_deps(OTHER_CHARACTER)
    memory = deps.memory
    assert isinstance(memory, FakeMemory)

    async def two_posts() -> list[str]:
        topics = []
        for _ in range(2):
            steps = build_pipeline(OTHER_CHARACTER, deps)
            result = await run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER))
            assert result.status == "submitted" and result.context.retries == 0
            request = result.context.publish_request
            assert request is not None
            topics.append(request.plan.topic)
            await memory.record_post(request.model_copy(update={"status": "approved"}))
        return topics

    first, second = asyncio.run(two_posts())
    assert first != second


def test_canned_replies_answer_candidates_within_budget() -> None:
    candidates = tuple(human_comment(f"question {i}?") for i in range(3))
    activities = EngagementActivities(offline_deps(OTHER_CHARACTER))
    batch = asyncio.run(
        activities.draft_replies(
            DraftRepliesInput(persona=OTHER_CHARACTER, candidates=candidates, budget=2)
        )
    )
    accepted, dropped = check_drafts(batch.replies, candidates, (), budget=2)
    assert [d.comment_id for d in accepted] == [c.comment_id for c in candidates[:2]]
    assert dropped == ()


@pytest.mark.parametrize(
    "persona", [EMBODIED, EMBODIED_KNOWLEDGE], ids=["persona", "knowledge"]
)
def test_canned_daily_reflection_is_valid(persona: Persona) -> None:
    digest = DayDigest(
        since=datetime.now(UTC) - timedelta(days=1),
        posts=(),
        top_comments=(),
        review_feedback=(),
        replies=(),
    )
    activities = ReflectionActivities(offline_deps(persona))
    reflection = asyncio.run(
        activities.draft_daily_reflection(
            DraftReflectionInput(persona=persona, digest=digest)
        )
    )
    assert reflection.life_timeline_summary


@pytest.mark.parametrize("on", [False, True])
def test_the_langfuse_content_setting_reaches_the_client(on: bool) -> None:
    configured = settings(
        llm_backend="litellm", anthropic_api_key="not-a-key", langfuse_log_content=on
    )
    calls = SimpleNamespace(check_price=lambda *_: None)
    client = build_llm(configured, cast(PaidCalls, calls))
    assert isinstance(client, LiteLLMClient) and client._trace_content is on
