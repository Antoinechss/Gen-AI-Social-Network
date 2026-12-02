"""PostgresMemoryStore: every MemoryStore method, pgvector similarity and TopicDedup."""

import dataclasses
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4, uuid5

import pytest

from genai_social.agents.reasoning.context import PipelineContext, PipelineResult
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.ports import EMBEDDING_DIMENSIONS, TopicMatch
from genai_social.agents.schemas.engagement import DailyReflection
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.agents.schemas.persona import Persona
from genai_social.db.engine import Sessions
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.fakes.embedder import FakeEmbedder
from tests.helpers import FACELESS, PARTIAL, plan, reply_record, setup
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

OTHER = PARTIAL.model_copy(
    update={"core": PARTIAL.core.model_copy(update={"id": uuid4(), "handle": "other"})}
)
PID = FACELESS.core.id


def with_store[T](
    db: str, scenario: Callable[[PostgresMemoryStore], Awaitable[T]]
) -> T:
    async def main(sessions: Sessions) -> T:
        personas = PostgresPersonaRepository(sessions)
        await personas.upsert(FACELESS)
        await personas.upsert(OTHER)
        return await scenario(PostgresMemoryStore(sessions, FakeEmbedder()))

    return run_db(db, main)


def approved(
    topic: str, persona: Persona = FACELESS, status: str = "approved"
) -> PublishRequest:
    return PublishRequest(
        request_id=uuid4(),
        persona_id=persona.core.id,
        plan=plan(topic),
        media_uri=f"s3://media/{uuid4()}.mp4",
        caption="caption",
        status=status,  # type: ignore[arg-type]
    )


# --- Posts, topics and similarity ---


def test_record_post_and_recent_topics(db: str) -> None:
    async def scenario(store: PostgresMemoryStore) -> tuple[tuple[str, ...], ...]:
        duplicate = approved("lentil soup")
        for request in (
            approved("meal prep"),
            duplicate,
            duplicate,
            approved("air fryer"),
        ):
            await store.record_post(request)
        await store.record_post(approved("rejected idea", status="rejected"))
        await store.record_post(approved("someone else's", persona=OTHER))
        return await store.recent_topics(PID, 10), await store.recent_topics(PID, 2)

    everything, last_two = with_store(db, scenario)
    assert everything == ("meal prep", "lentil soup", "air fryer")  # oldest first
    assert last_two == ("lentil soup", "air fryer")
    [(summary,)] = sql(
        db, "SELECT summary FROM agent.post_memory WHERE topic = 'air fryer'"
    )
    assert isinstance(summary, str)
    assert summary.startswith("five lunches under 20 euros")


def test_post_id_is_the_request_id(db: str) -> None:
    request = approved("lentil soup")
    legacy = approved("legacy soup").model_copy(update={"request_id": None})

    async def scenario(store: PostgresMemoryStore) -> None:
        await store.record_post(request)
        await store.record_post(request)  # retried hook: stored once
        await store.record_post(legacy)

    with_store(db, scenario)
    rows = {
        topic: post_id
        for topic, post_id in sql(db, "SELECT topic, post_id FROM agent.post_memory")
    }
    assert rows == {
        "lentil soup": request.request_id,
        # Requests recorded before request_id existed: id derived from media URI.
        "legacy soup": uuid5(FACELESS.core.id, legacy.media_uri),
    }


def test_record_post_rejects_pending_review(db: str) -> None:
    async def scenario(store: PostgresMemoryStore) -> None:
        await store.record_post(approved("x", status="pending_review"))

    with pytest.raises(ValueError, match="only approved or rejected"):
        with_store(db, scenario)


def test_similar_topics_uses_cosine_similarity(db: str) -> None:
    async def scenario(store: PostgresMemoryStore) -> dict[str, tuple[TopicMatch, ...]]:
        await store.record_post(approved("weekly meal prep"))
        await store.record_post(approved("air fryer snacks"))
        await store.record_post(
            approved("rejected weekly meal prep", status="rejected")
        )
        await store.record_post(approved("weekly meal prep", persona=OTHER))
        return {
            "reordered": await store.similar_topics(PID, "Meal prep, weekly!", 0.85),
            "partial@0.85": await store.similar_topics(PID, "meal prep", 0.85),
            "partial@0.8": await store.similar_topics(PID, "meal prep", 0.8),
            "unrelated": await store.similar_topics(PID, "lentil soup", 0.85),
        }

    found = with_store(db, scenario)
    [match] = found["reordered"]
    assert match.topic == "weekly meal prep"
    assert match.similarity == pytest.approx(1.0)
    assert found["partial@0.85"] == ()  # 2/sqrt(6) = 0.816
    [partial] = found["partial@0.8"]
    assert partial.similarity == pytest.approx(0.816, abs=0.001)
    assert found["unrelated"] == ()


def test_similar_topics_orders_by_similarity_and_respects_recent_window(
    db: str,
) -> None:
    # Similarity to "vegan baking tips" with the bag-of-words fake embedder:
    stored = [
        "vegan baking tips at home",  # oldest; 3/sqrt(3*5) = 0.775
        "vegan baking",  # 2/sqrt(2*3) = 0.816
        "vegan baking tips today",  # 3/sqrt(3*4) = 0.866
        "vegan baking tips",  # 1.0
    ]

    async def scenario(
        store: PostgresMemoryStore,
    ) -> tuple[tuple[TopicMatch, ...], ...]:
        for topic in stored:
            await store.record_post(approved(topic))
        return (
            await store.similar_topics(PID, "vegan baking tips", 0.5),
            await store.similar_topics(PID, "vegan baking tips", 0.5, recent=3),
        )

    all_posts, last_three = with_store(db, scenario)
    assert [m.topic for m in all_posts] == list(reversed(stored))
    assert [round(m.similarity, 3) for m in all_posts] == [1.0, 0.866, 0.816, 0.775]
    assert [m.topic for m in last_three] == list(reversed(stored[1:]))


def test_embedder_dimension_mismatch_is_an_error(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(FACELESS)
        store = PostgresMemoryStore(sessions, FakeEmbedder(dimensions=8))
        await store.log_life_event(PID, "x")

    with pytest.raises(ValueError, match="returned 8 dimensions, expected 1536"):
        run_db(db, scenario)


def test_topic_dedup_replans_semantically_similar_topic(db: str) -> None:
    fakes = setup(FACELESS, plan("Meal prep, weekly"), plan("air fryer snacks"))

    async def scenario(store: PostgresMemoryStore) -> PipelineResult:
        await store.record_post(approved("weekly meal prep"))
        deps = dataclasses.replace(fakes.deps, memory=store)
        steps = build_pipeline(FACELESS, deps)
        return await run_pipeline(steps, PipelineContext(persona=FACELESS))

    result = with_store(db, scenario)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert result.context.plan is not None
    assert result.context.plan.topic == "air fryer snacks"
    assert "similar to 'weekly meal prep', 1.00" in result.context.feedback[0]


def test_topic_dedup_threshold_is_configurable(db: str) -> None:
    fakes = setup(FACELESS, plan("meal prep"))  # 0.816 similar to the stored topic

    async def scenario(store: PostgresMemoryStore) -> tuple[int, int]:
        await store.record_post(approved("weekly meal prep"))
        retries = []
        for threshold in (0.85, 0.8):
            deps = dataclasses.replace(
                fakes.deps, memory=store, topic_similarity_threshold=threshold
            )
            result = await run_pipeline(
                build_pipeline(FACELESS, deps), PipelineContext(persona=FACELESS)
            )
            retries.append(result.context.retries)
        return retries[0], retries[1]

    default_retries, strict_retries = with_store(db, scenario)
    assert default_retries == 0  # 0.816 < 0.85: allowed
    assert strict_retries == 2  # 0.816 >= 0.8: every plan rejected, then dropped


# --- Life events ---


def test_life_events_keyed_on_request_are_logged_once(db: str) -> None:
    request_id = uuid4()

    async def scenario(store: PostgresMemoryStore) -> tuple[str, ...]:
        await store.log_life_event(PID, "Posted about soup", request_id=request_id)
        await store.log_life_event(PID, "Posted about soup", request_id=request_id)
        await store.log_life_event(PID, "Unkeyed")
        await store.log_life_event(PID, "Unkeyed")  # no key: always added
        return await store.life_events(PID)

    assert with_store(db, scenario) == (
        "Posted about soup",
        "Unkeyed",
        "Unkeyed",
    )
    assert sql(
        db, "SELECT count(*) FROM agent.life_events WHERE request_id = %s", request_id
    ) == [(1,)]


def test_life_events_are_logged_in_order_with_embeddings(db: str) -> None:
    async def scenario(
        store: PostgresMemoryStore,
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        await store.log_life_event(PID, "Moved to a loft")
        await store.log_life_event(PID, "Adopted a cat")
        await store.log_life_event(OTHER.core.id, "Not mine")
        return await store.life_events(PID), await store.life_events(uuid4())

    mine, nobody = with_store(db, scenario)
    assert mine == ("Moved to a loft", "Adopted a cat")
    assert nobody == ()
    [(dims,)] = sql(db, "SELECT DISTINCT vector_dims(embedding) FROM agent.life_events")
    assert dims == EMBEDDING_DIMENSIONS


# --- Review feedback ---


def test_review_feedback_limit_and_since(db: str) -> None:
    async def scenario(store: PostgresMemoryStore) -> list[tuple[str, ...]]:
        for text in ("too salesy", "hands look off", "great hook"):
            await store.record_review_feedback(PID, text)
        await store.record_review_feedback(OTHER.core.id, "not mine")
        now = datetime.now(UTC)
        return [
            await store.review_feedback(PID, 2),
            await store.review_feedback_since(PID, now - timedelta(hours=1)),
            await store.review_feedback_since(PID, now + timedelta(hours=1)),
        ]

    last_two, recent, future = with_store(db, scenario)
    assert last_two == ("hands look off", "great hook")  # oldest first
    assert recent == ("too salesy", "hands look off", "great hook")
    assert future == ()


# --- Engagement ---


def test_engagement_cursor_get_set_update(db: str) -> None:
    first = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
    second = first + timedelta(minutes=20)

    async def scenario(store: PostgresMemoryStore) -> list[datetime | None]:
        before = await store.engagement_cursor(PID)
        await store.set_engagement_cursor(PID, first)
        after_first = await store.engagement_cursor(PID)
        await store.set_engagement_cursor(PID, second)
        return [before, after_first, await store.engagement_cursor(PID)]

    assert with_store(db, scenario) == [None, first, second]


def test_replies_record_lookup_and_since(db: str) -> None:
    recent = reply_record("Thanks!", hours_ago=1)
    old = reply_record("Old one", hours_ago=30)
    duplicate = reply_record("Again?", hours_ago=0.5).model_copy(
        update={"comment_id": recent.comment_id}
    )

    async def scenario(store: PostgresMemoryStore) -> tuple[object, ...]:
        for reply in (old, recent, duplicate):
            await store.record_reply(PID, reply)
        unknown = uuid4()
        return (
            await store.replied_comment_ids(
                PID, (recent.comment_id, old.comment_id, unknown)
            ),
            await store.replied_comment_ids(PID, ()),
            await store.replied_comment_ids(OTHER.core.id, (recent.comment_id,)),
            await store.replies_since(PID, datetime.now(UTC) - timedelta(hours=24)),
        )

    replied, empty, other, since = with_store(db, scenario)
    assert replied == frozenset({recent.comment_id, old.comment_id})
    assert empty == frozenset()
    assert other == frozenset()
    assert since == (recent,)  # duplicate for the same comment was ignored


# --- Daily reflections ---


def test_latest_daily_reflection(db: str) -> None:
    older = DailyReflection(insights=("older",))
    newer = DailyReflection(insights=("newer",), life_timeline_summary="Picnic day.")
    yesterday = datetime.now(UTC) - timedelta(days=1)

    async def scenario(store: PostgresMemoryStore) -> list[DailyReflection | None]:
        before = await store.latest_daily_reflection(PID)
        await store.store_daily_reflection(PID, newer, yesterday + timedelta(hours=12))
        await store.store_daily_reflection(
            PID, older, yesterday
        )  # stored later, older `at`
        return [before, await store.latest_daily_reflection(PID)]

    assert with_store(db, scenario) == [None, newer]


def test_a_deleted_comment_erases_the_reflections_made_from_it(db: str) -> None:
    gone, kept = uuid4(), uuid4()
    at = datetime.now(UTC)

    async def scenario(
        store: PostgresMemoryStore,
    ) -> tuple[tuple[UUID, ...], int, int, DailyReflection | None]:
        mine = DailyReflection(insights=("a",), comment_ids=(gone, kept))
        other = DailyReflection(insights=("b",), comment_ids=(kept,))
        await store.store_daily_reflection(PID, mine, at - timedelta(hours=1))
        await store.store_daily_reflection(PID, other, at)
        ids = await store.reflection_comment_ids(PID)
        erased = await store.erase_reflections(PID, [gone])
        again = await store.erase_reflections(PID, [gone])
        return ids, erased, again, await store.latest_daily_reflection(PID)

    ids, erased, again, latest = with_store(db, scenario)
    assert set(ids) == {gone, kept} and (erased, again) == (1, 0)
    assert latest is not None and latest.insights == ("b",)
