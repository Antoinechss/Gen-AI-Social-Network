"""Nothing takes over a genial's posts, and facts expire (ADR 0063). Offline."""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime

from genai_social.agents.reasoning.balance import (
    about_topic,
    leads,
    may_leave,
    resting,
    room_for,
    tired_events,
    touches,
)
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.hooks import on_post_approved
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.storyline import published
from genai_social.agents.schemas.canon import FactNow, FactsNow
from genai_social.agents.schemas.drafting import TextCritique
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import (
    NewCanonFact,
    PostNote,
    SeasonDraft,
    StoryState,
)
from genai_social.fakes.story import InMemoryStoryStore
from tests.helpers import OTHER_CHARACTER, plan, season_state, setup
from tests.test_nudges_in_planning import FakeNudges

DAY = date(2026, 12, 2)
NOW = datetime(2026, 12, 2, 9, tzinfo=UTC)
PID = OTHER_CHARACTER.core.id


def note(**fields: object) -> PostNote:
    return PostNote.model_validate(fields)


# --- What counts ---


def test_what_led_two_of_the_last_posts_rests_until_it_is_out_of_the_window() -> None:
    dana = [note(driver="Dana"), note(driver="a kite"), note(driver="Dana Cole")]
    assert resting(dana) == ("Dana",)
    assert resting([*dana, *[note()] * 5]) == ()
    assert resting(dana, keep="Dana calls at night") == ()  # the post must be about it


def test_a_place_and_the_seasons_own_subject_rest_too() -> None:
    notes = [
        note(place="the roof", on_topic=True),
        note(place="a tram"),
        note(place="the roof", on_topic=True),
    ]
    # The season is the story: it has more room than a place.
    assert resting(notes, "empty flat") == ("the roof",)
    notes += [note(on_topic=True)] * 2
    assert resting(notes, "empty flat") == ("the roof", "empty flat")
    flat = plan("the empty flat again")
    assert about_topic(flat, "empty flat") and not about_topic(flat, "")
    assert leads(flat, ("the roof", "empty flat"), "empty flat") == ["empty flat"]


def test_outside_inputs_have_their_own_caps_and_one_together() -> None:
    assert room_for("nudge", [note(source="nudge")])
    assert not room_for("nudge", [note(source="nudge")] * 2)
    assert not room_for("idea", [note(source="idea")])
    mixed = [note(source="nudge"), note(source="nudge"), note(source="world")]
    assert not room_for("idea", mixed)  # three from outside already
    assert room_for("idea", [*mixed, *[note(source="season")] * 6])


def test_no_sort_of_event_becomes_a_tic_and_quiet_posts_stay_rare() -> None:
    fights = [note(event="conflict")] * 3
    assert tired_events(fights) == ("conflict",)
    assert tired_events([note(event="conflict")] * 2) == ()
    assert tired_events([note(event="quiet"), note(event="win")]) == ("quiet",)
    assert tired_events([note(event="quiet"), *[note(event=None)] * 5]) == ()


def test_one_post_in_five_at_most_leaves_the_season() -> None:
    cast = ("Marta", "Rui")
    inside, beside = note(people=("Marta Alves",)), note(people=("a tourist",))
    assert may_leave([], cast) and may_leave([beside, *[inside] * 4], cast)
    assert not may_leave([inside, beside, inside], cast)
    assert touches(("marta",), cast) and not touches(("Mia",), cast)


# --- In the Plan step ---


def planned(state: StoryState, *nudges: str, first: PostPlan | None = None):  # type: ignore[no-untyped-def]
    fakes = setup(OTHER_CHARACTER, *([first] if first else []))
    store = InMemoryStoryStore()
    asyncio.run(store.save_story_state(PID, state, "t", "t"))
    asked = FakeNudges(*nudges)
    fakes.deps = replace(fakes.deps, story=store, nudges=asked, clock=lambda: NOW)
    steps = build_pipeline(OTHER_CHARACTER, fakes.deps)
    result = asyncio.run(run_pipeline(steps, PipelineContext(persona=OTHER_CHARACTER)))
    assert result.context.plan is not None
    return result.context, fakes, store


def after_nudges(count: int) -> StoryState:
    state = season_state(OTHER_CHARACTER, DAY)
    for n in range(count):
        state = published(
            state, plan(f"wish {n}").model_copy(update={"source": "nudge"}), DAY
        )
    return state


def test_a_nudge_leads_then_happens_inside_the_season_once_it_had_its_share() -> None:
    ctx, fakes, _ = planned(after_nudges(1), "get a parrot")
    assert ctx.plan.source == "nudge" and not ctx.plan.nudge_inside
    assert "your next post is about it" in fakes.llm.prompts(PostPlan)[0]

    ctx, fakes, _ = planned(after_nudges(2), "get a parrot")
    prompt = fakes.llm.prompts(PostPlan)[0]
    assert "get a parrot" in prompt and "your story leads" in prompt
    assert "plays the next turn" in prompt  # two posts without a turn: it is due
    assert ctx.plan.nudge_inside and ctx.plan.plays_turn
    assert "must happen somewhere in the post" in fakes.llm.prompts(TextCritique)[0]
    request = ctx.publish_request
    assert request is not None and len(request.nudge_ids) == 1  # spent all the same


def test_a_detail_from_a_nudge_opens_nothing_to_come_back_to() -> None:
    asks = plan().model_copy(update={"open_question": "Will the parrot learn a song?"})
    ctx, *_ = planned(season_state(OTHER_CHARACTER, DAY), "get a parrot", first=asks)
    assert ctx.plan.open_question == ""


def test_a_post_about_what_had_its_share_is_asked_again_twice_then_kept() -> None:
    state = season_state(OTHER_CHARACTER, DAY)
    market = {"driver": "the market", "place": "a tram", "event": "comedy"}
    for n in range(2):
        state = published(
            state, plan(f"m{n}").model_copy(update=market | {"place": f"p{n}"}), DAY
        )
    state = state.model_copy(update={"since_turn": 0})
    again = plan("stalls").model_copy(update={"driver": "market", "place": "a bridge"})
    ctx, fakes, _ = planned(state, first=again)
    first, second, third = fakes.llm.prompts(PostPlan)
    assert '"the market"' in first and "had its share" in second
    assert "Leave the idea above" in third
    assert ctx.plan.driver == "market"  # a post is never lost over balance


# --- Facts expire ---


def moved() -> PostPlan:
    return plan().model_copy(update={"situation": "I live in Porto now."})


def test_a_published_change_replaces_the_old_fact_and_bends_the_season() -> None:
    fact = NewCanonFact(kind="place", text="Nova lives in Lisbon.", identity=True)
    state = season_state(OTHER_CHARACTER, DAY)
    ctx, fakes, store = planned(state, "move to Porto", first=moved())
    old = asyncio.run(store.add_canon(PID, fact, "t"))
    now = FactsNow(changed=(FactNow(number=1, now="Nova lives in Porto."),))
    fakes.llm.script(now)
    request = ctx.publish_request
    assert request is not None
    asyncio.run(on_post_approved(request, OTHER_CHARACTER, fakes.deps, at=NOW))

    texts = [f.text for f in asyncio.run(store.identity_canon(PID))]
    assert texts == ["Nova lives in Porto.", "I live in Porto now."]
    history = asyncio.run(store.history(PID, "canon", old.fact_id))
    assert [h.data["text"] for h in history if h.data] == [
        "Nova lives in Lisbon.",
        "Nova lives in Porto.",
    ]
    version = asyncio.run(store.story_state(PID))
    assert version is not None and version.state.bent
    assert version.state.situation == ("I live in Porto now.",)

    asyncio.run(on_post_approved(request, OTHER_CHARACTER, fakes.deps, at=NOW))
    assert len(asyncio.run(store.identity_canon(PID))) == 2  # a retry adds nothing


def test_the_next_post_starts_from_the_change_and_knows_what_is_true_now() -> None:
    state = published(
        season_state(OTHER_CHARACTER, DAY),
        moved().model_copy(update={"source": "nudge"}),
        DAY,
    )
    ctx, fakes, store = planned(state)
    prompt, *_ = fakes.llm.prompts(SeasonDraft)
    assert "changed your situation" in prompt and "I live in Porto now." in prompt
    assert ctx.plan.now == ("I live in Porto now.",)
    version = asyncio.run(store.story_state(PID))
    assert version is not None and not version.state.bent
    assert version.state.arc_history[-1].ending == "I live in Porto now."
