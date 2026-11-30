"""Settings-driven container and the offline backends it selects (no database)."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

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
from genai_social.container import build_pages, open_deps
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from genai_social.fakes.llm import CannedLLM
from genai_social.fakes.media import PLACEHOLDER_SCHEME, PlaceholderMedia
from genai_social.fakes.web import CannedPages
from genai_social.settings import Settings
from genai_social.web.fetcher import HttpPageFetcher
from tests.fakes import FakeCosts, FakeMemory, FakePersonas, FakePlatform
from tests.helpers import (
    EMBODIED,
    EMBODIED_KNOWLEDGE,
    FACELESS,
    FACELESS_KNOWLEDGE,
    OBSERVATION,
    PARTIAL,
    human_comment,
)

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

    monkeypatch.setenv("GENAI_MEDIA_BACKEND", "litellm")  # not implemented yet
    with pytest.raises(ValidationError, match="media_backend"):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_a_real_model_is_never_grounded_on_fake_pages() -> None:
    assert isinstance(build_pages(settings(llm_backend="fake")), CannedPages)
    assert isinstance(build_pages(settings(llm_backend="litellm")), HttpPageFetcher)


# --- Offline backends ---


@pytest.mark.parametrize(
    "persona",
    [EMBODIED, PARTIAL, FACELESS, FACELESS_KNOWLEDGE, EMBODIED_KNOWLEDGE],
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
    deps = offline_deps(FACELESS)
    memory = deps.memory
    assert isinstance(memory, FakeMemory)

    async def two_posts() -> list[str]:
        topics = []
        for _ in range(2):
            steps = build_pipeline(FACELESS, deps)
            result = await run_pipeline(steps, PipelineContext(persona=FACELESS))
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
    activities = EngagementActivities(offline_deps(FACELESS))
    batch = asyncio.run(
        activities.draft_replies(
            DraftRepliesInput(persona=FACELESS, candidates=candidates, budget=2)
        )
    )
    accepted, dropped = check_drafts(batch.replies, candidates, (), budget=2)
    assert [d.comment_id for d in accepted] == [c.comment_id for c in candidates[:2]]
    assert dropped == ()


@pytest.mark.parametrize("persona", [EMBODIED, FACELESS], ids=["embodied", "faceless"])
def test_canned_daily_reflection_is_valid_for_every_archetype(
    persona: Persona,
) -> None:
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
    embodied = persona is EMBODIED
    assert (reflection.life_timeline_summary is not None) == embodied
