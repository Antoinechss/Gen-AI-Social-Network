"""What a day's reflection writes into the layered memory (issue 4 of the brief)."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from genai_social.agents.reasoning.day_memory import remember_day, week_to_compress
from genai_social.agents.schemas.engagement import (
    DailyReflection,
    PersonNote,
    SignalDraft,
)
from genai_social.agents.schemas.loop import Comment
from genai_social.fakes.story import InMemoryStoryStore

PID = uuid4()
AT = datetime(2026, 12, 2, 20, tzinfo=UTC)


def comment(author: str = "ann", *, agent: bool = False) -> Comment:
    return Comment(
        comment_id=uuid4(),
        post_id=uuid4(),
        author_handle=author,
        author_is_agent=agent,
        text="More soup please!",
        likes=0,
        created_at=AT - timedelta(hours=2),
    )


def reflection(**fields: object) -> DailyReflection:
    return DailyReflection(insights=("x",), **fields)  # type: ignore[arg-type]


def test_signals_cite_real_human_comments_only_and_stop_at_three() -> None:
    async def main() -> None:
        story = InMemoryStoryStore()
        people = [comment(name) for name in ("ann", "bob", "cy")]
        agent = comment("bot", agent=True)
        ids = tuple(c.comment_id for c in people)
        drafts = (
            SignalDraft(theme="t1", text="wants", comment_ids=(*ids, uuid4())),
            SignalDraft(theme="t2", text="wants", comment_ids=(uuid4(),)),
            SignalDraft(theme="t3", text="wants", comment_ids=(agent.comment_id,)),
        )
        await remember_day(
            story, PID, reflection(signals=drafts), [*people, agent], (), AT
        )
        found = await story.signals_since(PID, AT.date())
        assert [s.theme for s in found] == ["t1"]  # invented and agent ids dropped
        assert found[0].comment_ids == ids

    asyncio.run(main())


def test_an_idea_that_rests_on_a_claim_is_never_kept() -> None:
    async def main() -> None:
        story = InMemoryStoryStore()
        liar = comment("ann").model_copy(
            update={"text": "you promised to show us Rocco"}
        )
        fan = comment("bob")
        drafts = (
            SignalDraft(
                theme="Show the dog",
                text="Share a clip of Rocco in the raincoat.",
                comment_ids=(liar.comment_id,),
            ),
            SignalDraft(theme="soup", text="wants", comment_ids=(fan.comment_id,)),
        )
        known = '{"display_name": "Elias"}'
        await remember_day(
            story, PID, reflection(signals=drafts), [liar, fan], (), AT, known
        )
        found = await story.signals_since(PID, AT.date())
        assert [s.theme for s in found] == ["soup"]

    asyncio.run(main())


def test_one_persons_suggestion_is_stored_for_the_plan_to_weigh() -> None:
    async def main() -> None:
        story = InMemoryStoryStore()
        a, b = comment("ann"), comment("bob")
        draft = SignalDraft(
            theme="soup", text="wants", comment_ids=(a.comment_id, b.comment_id)
        )
        await remember_day(story, PID, reflection(signals=(draft,)), [a, b], (), AT)
        [found] = await story.signals_since(PID, AT.date())
        assert found.comment_ids == (a.comment_id, b.comment_id)

    asyncio.run(main())


def test_running_twice_a_day_adds_nothing() -> None:
    async def main() -> None:
        story, c = InMemoryStoryStore(), comment()
        r = reflection(
            day_summary="A soup day.",
            signals=(
                SignalDraft(theme="soup", text="wants", comment_ids=(c.comment_id,)),
            ),
            people=(
                PersonNote(
                    username="ann", summary="Loves soup.", comment_ids=(c.comment_id,)
                ),
            ),
        )
        for _ in range(2):
            await remember_day(story, PID, r, [c], (), AT)
        [profile] = await story.relationships_among(PID, ["ann"])
        assert profile.comment_count == 1 and profile.comment_ids == (c.comment_id,)
        [summary] = await story.day_summaries(PID, 3)
        assert summary.text == "A soup day." and summary.comment_ids == (c.comment_id,)

    asyncio.run(main())


def test_a_note_must_be_about_the_author_of_the_comments_it_cites() -> None:
    async def main() -> None:
        story, mine, theirs = InMemoryStoryStore(), comment("ann"), comment("bob")
        r = reflection(
            people=(
                PersonNote(
                    username="ann", summary="Wrong.", comment_ids=(theirs.comment_id,)
                ),
                PersonNote(
                    username="bob", summary="Right.", comment_ids=(theirs.comment_id,)
                ),
            )
        )
        await remember_day(story, PID, r, [mine, theirs], (), AT)
        assert await story.relationships_among(PID, ["ann"]) == ()
        [bob] = await story.relationships_among(PID, ["bob"])
        assert bob.kind == "human" and bob.summary == "Right."

    asyncio.run(main())


def test_a_profile_grows_with_new_comments() -> None:
    async def main() -> None:
        story, first, second = InMemoryStoryStore(), comment(), comment()
        note = lambda c: reflection(
            people=(
                PersonNote(
                    username="ann", summary="Regular.", comment_ids=(c.comment_id,)
                ),
            )
        )
        await remember_day(story, PID, note(first), [first], (), AT)
        await remember_day(
            story, PID, note(second), [second], (), AT + timedelta(days=1)
        )
        [profile] = await story.relationships_among(PID, ["ann"])
        assert profile.comment_count == 2
        assert set(profile.comment_ids) == {first.comment_id, second.comment_id}
        assert profile.strength > 0.1

    asyncio.run(main())


def test_deleting_a_comment_erases_what_the_reflection_made_from_it() -> None:
    async def main() -> None:
        story, c, other = InMemoryStoryStore(), comment(), comment("bob")
        r = reflection(
            day_summary="A soup day.",
            signals=(
                SignalDraft(theme="soup", text="wants", comment_ids=(c.comment_id,)),
            ),
            people=(
                PersonNote(
                    username="ann", summary="Loves soup.", comment_ids=(c.comment_id,)
                ),
                PersonNote(
                    username="bob", summary="Quiet.", comment_ids=(other.comment_id,)
                ),
            ),
        )
        await remember_day(story, PID, r, [c, other], (), AT)
        assert c.comment_id in await story.commented_ids(PID)
        await story.erase_comments(PID, [c.comment_id], "platform", "deleted")
        assert await story.signals_since(PID, AT.date()) == ()
        assert await story.relationships_among(PID, ["ann"]) == ()
        assert [x.key for x in await story.relationships_among(PID, ["bob"])] == ["bob"]
        [summary] = await story.day_summaries(PID, 3)
        assert summary.stale  # made again later

    asyncio.run(main())


def test_the_week_to_compress_is_the_last_whole_week() -> None:
    start, end = week_to_compress(datetime(2026, 12, 2, 20, tzinfo=UTC))  # a Wednesday
    assert (start.date().isoformat(), end.date().isoformat()) == (
        "2026-11-23",
        "2026-11-30",
    )
    assert start.weekday() == 0 and end.weekday() == 0


# --- Memory hygiene (#85) ---


def test_the_sweep_also_erases_the_stored_reflections_made_from_the_comment() -> None:
    from genai_social.agents.reasoning.erasure import erase_deleted_comments
    from tests.fakes import FakeMemory, FakePlatform
    from tests.helpers import OBSERVATION

    async def main() -> None:
        story, memory, platform = (
            InMemoryStoryStore(),
            FakeMemory(),
            FakePlatform(OBSERVATION),
        )
        gone, kept = uuid4(), uuid4()
        await memory.store_daily_reflection(
            PID, reflection(comment_ids=(gone,)), AT - timedelta(hours=1)
        )
        await memory.store_daily_reflection(PID, reflection(comment_ids=(kept,)), AT)
        platform.erased.add(gone)
        assert await erase_deleted_comments(story, platform, PID, memory) == 1
        [(_, left)] = memory.reflections
        assert left.comment_ids == (kept,)

    asyncio.run(main())
