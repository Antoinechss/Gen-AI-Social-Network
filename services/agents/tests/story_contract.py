"""What every StoryStore must do. Run against the in-memory store (tests/test_story_store.py)
and against Postgres (tests/integration/test_db_story.py): they must behave the same."""

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.ports import StoryStore
from genai_social.agents.schemas.memory import (
    Arc,
    ChapterSummary,
    DaySummary,
    DecisionRecord,
    NewCanonFact,
    NewEvent,
    NewRelationship,
    NewSignal,
    OutlineItem,
    StoryState,
    TopicItem,
)

NOON = datetime(2026, 12, 1, 12, tzinfo=UTC)
Check = Callable[[StoryStore, UUID], Awaitable[None]]
OTHER = uuid4()
"""A persona that must never see another's memory."""


def fact(
    text: str, *, identity: bool = False, entities: tuple[str, ...] = ()
) -> NewCanonFact:
    return NewCanonFact(kind="other", text=text, identity=identity, entities=entities)


def event(text: str, at: datetime = NOON, key: str | None = None) -> NewEvent:
    return NewEvent(kind="other", text=text, at=at, key=key)


async def canon(store: StoryStore, pid: UUID) -> None:
    mine = await store.add_canon(
        pid, fact("Livia lives in Lisbon.", identity=True), "me"
    )
    rosa = await store.add_canon(
        pid, fact("Nonna Rosa sends postcards.", entities=("Nonna Rosa",)), "me"
    )
    await store.add_canon(pid, fact("The red daypack has a sticker per place."), "me")
    assert [f.text for f in await store.identity_canon(pid)] == [mine.text]
    assert [f.fact_id for f in await store.canon_about(pid, ["nonna rosa", "x"])] == [
        rosa.fact_id
    ]
    assert (
        await store.canon_about(pid, ["Livia"]) == ()
    )  # identity facts aren't "about"
    assert await store.canon_about(pid, []) == ()
    found = await store.similar_canon(
        pid, "red daypack stickers", 2, exclude=[mine.fact_id]
    )
    assert found[0].text.startswith("The red daypack")
    assert mine.fact_id not in {f.fact_id for f in found}
    assert await store.identity_canon(OTHER) == ()

    edited = await store.edit_canon(
        pid, rosa.fact_id, "Nonna Rosa sends letters.", "admin", "typo"
    )
    assert (edited.version, edited.text) == (2, "Nonna Rosa sends letters.")
    changes = await store.history(pid, "canon", rosa.fact_id)
    assert [(c.version, c.change, c.by) for c in changes] == [
        (1, "create", "me"),
        (2, "update", "admin"),
    ]
    assert changes[0].data is not None and changes[1].data is not None
    assert changes[1].data["text"] == "Nonna Rosa sends letters."
    with pytest.raises(KeyError):
        await store.edit_canon(pid, uuid4(), "x", "admin", "no such fact")
    with pytest.raises(KeyError):
        await store.edit_canon(OTHER, rosa.fact_id, "x", "admin", "not theirs")


async def events(store: StoryStore, pid: UUID) -> None:
    old = NOON - timedelta(days=30)
    first = await store.add_event(pid, event("Hiked to the lighthouse.", old, key="a"))
    assert first is not None and not first.archived
    assert (
        await store.add_event(pid, event("Again.", NOON, key="a")) is None
    )  # idempotent
    await store.add_event(
        pid, event("Missed the night train.", NOON - timedelta(days=2))
    )
    await store.add_event(pid, event("Met a baker.", NOON))
    since = NOON - timedelta(days=3)
    assert [e.text for e in await store.events_since(pid, since)] == [
        "Missed the night train.",
        "Met a baker.",
    ]
    assert await store.archive_events_before(pid, NOON - timedelta(days=1)) == 2
    assert await store.archive_events_before(pid, NOON - timedelta(days=1)) == 0
    assert [e.text for e in await store.events_since(pid, old)] == ["Met a baker."]
    everything = await store.events_since(pid, old, include_archived=True)
    assert len(everything) == 3 and everything[0].archived

    await store.save_chapter_summary(
        pid,
        ChapterSummary(week_start=date(2026, 11, 2), text="A week at the lighthouse."),
    )
    recall = await store.similar_history(pid, "lighthouse hike", 5, before=NOON)
    assert {r.kind for r in recall} == {"event", "chapter"}
    assert recall[0].similarity >= recall[-1].similarity
    assert (
        "Met a baker." not in {r.text for r in recall}
        or recall[0].text != "Met a baker."
    )
    only_old = await store.similar_history(
        pid, "lighthouse", 5, before=NOON - timedelta(days=20)
    )
    assert all(r.at < NOON - timedelta(days=20) for r in only_old)
    assert await store.events_since(OTHER, old, include_archived=True) == ()


async def summaries(store: StoryStore, pid: UUID) -> None:
    for day in range(10):
        await store.save_day_summary(
            pid,
            DaySummary(day=date(2026, 12, 1) + timedelta(days=day), text=f"day {day}"),
        )
    await store.save_day_summary(
        pid, DaySummary(day=date(2026, 12, 10), text="rewritten")
    )
    last = await store.day_summaries(pid, 3)
    assert [s.text for s in last] == ["day 7", "day 8", "rewritten"]  # oldest first
    assert len(await store.day_summaries(pid, 100)) == 10
    assert await store.day_summaries(OTHER, 3) == ()
    assert await store.latest_chapter(pid) is None
    for week, text in (
        (date(2026, 11, 2), "one"),
        (date(2026, 11, 16), "three"),
        (date(2026, 11, 9), "two"),
    ):
        await store.save_chapter_summary(
            pid, ChapterSummary(week_start=week, text=text)
        )
    await store.save_chapter_summary(
        pid, ChapterSummary(week_start=date(2026, 11, 16), text="three!")
    )
    latest = await store.latest_chapter(pid)
    assert latest is not None and latest.text == "three!"


async def signals(store: StoryStore, pid: UUID) -> None:
    comment = uuid4()
    made = await store.add_signal(
        pid,
        NewSignal(
            day=date(2026, 12, 1),
            theme="food",
            text="Wants street food.",
            comment_ids=(comment,),
        ),
    )
    assert made.comment_ids == (comment,)
    assert [s.signal_id for s in await store.signals_since(pid, date(2026, 12, 1))] == [
        made.signal_id
    ]
    assert await store.signals_since(pid, date(2026, 12, 2)) == ()
    assert await store.signals_since(OTHER, date(2026, 1, 1)) == ()


async def story(store: StoryStore, pid: UUID) -> None:
    assert await store.story_state(pid) is None
    arc = Arc(
        title="Lost in Porto", premise="No map.", stakes="A missed train.",
        target_days=10, stage="setup", started_on=date(2026, 12, 1),
    )  # fmt: skip
    first = await store.save_story_state(
        pid, StoryState(mode="narrative", main_arc=arc), "reflection", "opened"
    )
    later = StoryState(
        mode="narrative",
        main_arc=arc.model_copy(update={"stage": "build"}),
        outline=(OutlineItem(idea="Find the station", format="video"),),
    )
    source = uuid4()
    second = await store.save_story_state(
        pid, later, "admin", "nudged", sources=[source]
    )
    assert (first.version, second.version) == (1, 2)
    current = await store.story_state(pid)
    assert (
        current is not None and current.state == later and current.sources == (source,)
    )
    history = await store.story_history(pid)
    assert [(v.version, v.by) for v in history] == [(1, "reflection"), (2, "admin")]
    assert (
        history[0].state.main_arc is not None
        and history[0].state.main_arc.stage == "setup"
    )
    assert (
        await store.story_state(OTHER) is None
        and await store.story_history(OTHER) == ()
    )


async def relationships(store: StoryStore, pid: UUID) -> None:
    rosa = await store.save_relationship(
        pid,
        NewRelationship(
            kind="side_character", key="Nonna Rosa", relation="family", strength=0.9,
            summary="Writes back bluntly.", look="Silver bun.", personality="Blunt.",
        ),
        "extractor",
    )  # fmt: skip
    again = await store.save_relationship(
        pid,
        NewRelationship(
            kind="side_character",
            key="nonna ROSA",
            relation="family",
            strength=1.0,
            look="Silver bun.",
        ),
        "extractor",
    )
    assert again.relationship_id == rosa.relationship_id and again.strength == 1.0
    assert again.key == "Nonna Rosa"  # the first spelling stays
    human = await store.save_relationship(
        pid,
        NewRelationship(
            kind="human", key="big_fan", relation="regular", comment_count=12
        ),
        "reflection",
    )
    same_name = await store.save_relationship(
        pid, NewRelationship(kind="agent", key="big_fan", relation="friend"), "graph"
    )
    assert (
        len({rosa.relationship_id, human.relationship_id, same_name.relationship_id})
        == 3
    )
    assert [r.key for r in await store.side_characters(pid)] == ["Nonna Rosa"]
    among = await store.relationships_among(pid, ["NONNA rosa", "big_fan", "nobody"])
    assert {(r.kind, r.key) for r in among} == {
        ("side_character", "Nonna Rosa"), ("human", "big_fan"), ("agent", "big_fan"),
    }  # fmt: skip
    assert await store.relationships_among(pid, []) == ()
    assert await store.relationships_among(OTHER, ["big_fan"]) == ()
    changes = await store.history(pid, "relationship", rosa.relationship_id)
    assert [(c.version, c.change) for c in changes] == [(1, "create"), (2, "update")]


async def deletion(store: StoryStore, pid: UUID) -> None:
    secret = await store.add_canon(
        pid, fact("Livia's secret: she can't swim.", entities=("Livia",)), "me"
    )
    keep = await store.add_canon(pid, fact("Livia has a red daypack."), "me")
    await store.edit_canon(
        pid, secret.fact_id, "Livia's secret: she fears deep water.", "me", "clearer"
    )
    note = await store.add_event(
        pid, event("Told the follower her secret.", key="told")
    )
    assert note is not None
    day, week = date(2026, 12, 1), date(2026, 11, 30)
    await store.save_day_summary(
        pid, DaySummary(day=day, text="secret day", sources=(secret.fact_id,))
    )
    await store.save_day_summary(
        pid,
        DaySummary(
            day=day + timedelta(days=1), text="plain day", sources=(keep.fact_id,)
        ),
    )
    await store.save_chapter_summary(
        pid,
        ChapterSummary(week_start=week, text="secret week", sources=(note.event_id,)),
    )
    made_from = await store.add_signal(
        pid,
        NewSignal(
            day=day,
            theme="secret",
            text="Asks about the secret.",
            comment_ids=(uuid4(),),
            sources=(secret.fact_id,),
        ),
    )
    unrelated = await store.add_signal(
        pid,
        NewSignal(day=day, theme="food", text="Wants food.", comment_ids=(uuid4(),)),
    )
    arc = Arc(
        title="t", premise="p", stakes="s", target_days=7, stage="build", started_on=day
    )
    await store.save_story_state(
        pid,
        StoryState(mode="narrative", main_arc=arc),
        "reflection",
        "x",
        sources=[secret.fact_id],
    )
    await store.save_story_state(
        pid, StoryState(mode="narrative", main_arc=arc), "reflection", "y"
    )

    assert (
        await store.delete_memory(
            OTHER, "canon", secret.fact_id, "admin", "wrong persona"
        )
        is False
    )
    assert (
        await store.delete_memory(pid, "canon", uuid4(), "admin", "no such fact")
        is False
    )
    assert (
        await store.delete_memory(pid, "canon", secret.fact_id, "admin", "private")
        is True
    )
    assert (
        await store.delete_memory(pid, "canon", secret.fact_id, "admin", "again")
        is False
    )

    # The item, its embedding and its words are gone ...
    assert all(
        f.fact_id != secret.fact_id
        for f in await store.similar_canon(pid, "secret swim water", 10)
    )
    assert secret.fact_id not in {f.fact_id for f in await store.identity_canon(pid)}
    changes = await store.history(pid, "canon", secret.fact_id)
    assert [c.change for c in changes] == ["create", "update", "delete"]
    assert all(c.data is None for c in changes)
    assert [c.version for c in changes] == [1, 2, 3]
    # ... and what was made from it.
    assert [s.signal_id for s in await store.signals_since(pid, day)] == [
        unrelated.signal_id
    ]
    summaries = {s.day: s for s in await store.day_summaries(pid, 5)}
    assert summaries[day].stale and not summaries[day + timedelta(days=1)].stale
    assert not (await store.latest_chapter(pid)).stale  # type: ignore[union-attr]
    versions = await store.story_history(pid)
    assert [v.stale for v in versions] == [True, False]
    # Deleting what a chapter was made from makes it stale too.
    assert (
        await store.delete_memory(pid, "event", note.event_id, "admin", "private")
        is True
    )
    assert (await store.latest_chapter(pid)).stale  # type: ignore[union-attr]
    assert (
        await store.similar_history(pid, "secret", 5, before=NOON + timedelta(days=60))
        == ()
    )
    assert made_from.signal_id not in {
        s.signal_id for s in await store.signals_since(pid, day)
    }

    logged = await store.decisions(pid, step="delete_canon")
    assert [(r.kind, r.actor, r.reasoning) for r in logged] == [
        ("admin_action", "admin", "private")
    ]
    assert logged[0].inputs == {"entity": "canon", "id": str(secret.fact_id)}
    assert "secret" not in str(logged[0].model_dump(mode="json")).replace("private", "")
    # A relationship and a signal can be deleted too.
    rel = await store.save_relationship(
        pid, NewRelationship(kind="human", key="x"), "me"
    )
    assert (
        await store.delete_memory(
            pid, "relationship", rel.relationship_id, "admin", "gone"
        )
        is True
    )
    assert (
        await store.delete_memory(pid, "signal", unrelated.signal_id, "admin", "gone")
        is True
    )


async def tombstones(store: StoryStore, pid: UUID) -> None:
    """A deleted event keeps its key: a late retry of its write is recognised."""
    kept = await store.add_event(pid, event("Swam at dawn.", key="reply:1"))
    assert kept is not None
    assert await store.delete_memory(pid, "event", kept.event_id, "admin", "x")
    assert await store.events_since(pid, NOON - timedelta(days=1)) == ()
    assert await store.add_event(pid, event("Swam at dawn.", key="reply:1")) is None
    assert await store.events_since(pid, NOON - timedelta(days=1)) == ()
    assert (
        await store.delete_memory(pid, "event", kept.event_id, "admin", "again")
        is False
    )


async def erasure(store: StoryStore, pid: UUID) -> None:
    """A person's deletion of a comment erases everything copied from it."""
    gone, kept_comment = uuid4(), uuid4()
    post = uuid4()
    day = date(2026, 12, 1)
    copied = await store.add_event(
        pid,
        NewEvent(
            kind="reply_sent", text="Replied to @ann: secret words", at=NOON,
            refs=(post, gone), key="reply:gone",
        ),
    )  # fmt: skip
    other = await store.add_event(
        pid,
        NewEvent(kind="reply_sent", text="Replied to @bob", at=NOON,
                 refs=(post, kept_comment), key="reply:kept"),
    )  # fmt: skip
    assert copied is not None and other is not None
    from_comment = await store.add_signal(
        pid,
        NewSignal(
            day=day, theme="food", text="Wants soup.", comment_ids=(gone, kept_comment)
        ),
    )
    unrelated = await store.add_signal(
        pid,
        NewSignal(
            day=day, theme="sea", text="Wants waves.", comment_ids=(kept_comment,)
        ),
    )
    made_from_event = await store.add_signal(
        pid,
        NewSignal(day=day, theme="x", text="From the event.", comment_ids=(kept_comment,),
                  sources=(copied.event_id,)),
    )  # fmt: skip
    await store.save_day_summary(
        pid, DaySummary(day=day, text="Day.", sources=(copied.event_id,))
    )
    # A day summary, a chapter and a profile made from comments keep their ids too.
    await store.save_day_summary(
        pid, DaySummary(day=day, text="Day.", comment_ids=(gone,))
    )
    await store.save_chapter_summary(
        pid, ChapterSummary(week_start=day, text="Week.", comment_ids=(gone,))
    )
    profile = await store.save_relationship(
        pid,
        NewRelationship(kind="human", key="ann", comment_ids=(gone,), summary="Ann."),
        "reflection",
    )
    kept_profile = await store.save_relationship(
        pid,
        NewRelationship(kind="human", key="bob", comment_ids=(kept_comment,)),
        "reflection",
    )
    # Topic ideas made from comments keep their ids too, in every version of the story.
    queue = StoryState(
        mode="topic",
        topic_queue=(
            TopicItem(topic="secret idea", source="comment", comment_ids=(gone,)),
            TopicItem(topic="kept idea", source="comment", comment_ids=(kept_comment,)),
        ),
    )
    await store.save_story_state(pid, queue, "reflection", "queue")
    await store.save_story_state(pid, queue, "post_published", "again")
    assert gone in await store.commented_ids(pid)  # so the sweep checks them
    assert set(await store.commented_ids(pid)) == {gone, kept_comment}  # never posts

    assert await store.erase_comments(pid, (), "platform", "none") == 0
    assert await store.erase_comments(OTHER, (gone,), "platform", "wrong persona") == 0
    assert await store.erase_comments(pid, (gone,), "platform", "deleted") == 3

    # The words, the signals made from the comment or from them, and the key's late retry.
    assert [
        e.event_id for e in await store.events_since(pid, NOON - timedelta(days=1))
    ] == [other.event_id]
    assert {s.signal_id for s in await store.signals_since(pid, day)} == {
        unrelated.signal_id
    }
    assert from_comment.signal_id not in {
        s.signal_id for s in await store.signals_since(pid, day)
    }
    assert made_from_event.signal_id not in {
        s.signal_id for s in await store.signals_since(pid, day)
    }
    assert (await store.day_summaries(pid, 3))[0].stale
    assert (await store.latest_chapter(pid)).stale  # type: ignore[union-attr]
    for version in await store.story_history(pid):
        topics = [t.topic for t in version.state.topic_queue]
        assert "secret idea" not in topics  # erased from every version
    latest = await store.story_state(pid)
    assert latest is not None
    assert [t.topic for t in latest.state.topic_queue] == ["kept idea"]
    assert await store.relationships_among(pid, ["ann"]) == ()
    assert [
        r.relationship_id for r in await store.relationships_among(pid, ["bob"])
    ] == [kept_profile.relationship_id]
    assert profile.relationship_id not in {
        r.relationship_id for r in await store.relationships_among(pid, ["ann", "bob"])
    }
    # Stale summaries keep the id until they are made again: the sweep is idempotent.
    assert set(await store.commented_ids(pid)) == {gone, kept_comment}
    assert (
        await store.add_event(
            pid,
            NewEvent(
                kind="reply_sent", text="Replied again", at=NOON, key="reply:gone"
            ),
        )
        is None
    )
    history = await store.history(pid, "event", copied.event_id)
    assert all(c.data is None for c in history)
    assert [c.change for c in history][-1] == "delete"

    logged = [r for r in await store.decisions(pid, step="delete_event")]
    assert [(r.kind, r.actor) for r in logged] == [("erasure", "platform")]
    assert "secret" not in str(logged[0].model_dump(mode="json"))
    # Idempotent.
    assert await store.erase_comments(pid, (gone,), "platform", "again") == 0


async def trace(store: StoryStore, pid: UUID) -> None:
    def record(step: str, at: datetime, **fields: object) -> DecisionRecord:
        return DecisionRecord(persona_id=pid, step=step, at=at, **fields)  # type: ignore[arg-type]

    for hour, step in enumerate(["Plan", "DraftText", "Plan", "Generate"]):
        await store.record_decision(record(step, NOON + timedelta(hours=hour)))
    full = record(
        "FactCheck", NOON + timedelta(hours=5), run_id="run-1",
        inputs={"canon": ["a"]}, output={"result": "rewind"}, reasoning="a number is off",
        model="frontier", cost_usd=Decimal("0.007"), kind="step",
    )  # fmt: skip
    await store.record_decision(full)
    await store.record_decision(record("Plan", NOON, actor=None))
    every = await store.decisions(pid)
    assert [r.step for r in every] == [
        "Plan",
        "Plan",
        "DraftText",
        "Plan",
        "Generate",
        "FactCheck",
    ]
    assert every[-1].model_dump() == full.model_dump()
    assert [r.at.hour for r in await store.decisions(pid, step="Plan")] == [12, 12, 14]
    assert [
        r.step for r in await store.decisions(pid, since=NOON + timedelta(hours=3))
    ] == ["Generate", "FactCheck"]
    assert [r.step for r in await store.decisions(pid, limit=2)] == [
        "Generate",
        "FactCheck",
    ]
    assert await store.decisions(OTHER) == ()


CHECKS: dict[str, Check] = {
    "canon": canon,
    "events": events,
    "summaries": summaries,
    "signals": signals,
    "story": story,
    "relationships": relationships,
    "deletion": deletion,
    "tombstones": tombstones,
    "erasure": erasure,
    "trace": trace,
}
