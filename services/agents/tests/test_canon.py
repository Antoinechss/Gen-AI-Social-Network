"""Canon extraction and the consistency checks (issue #56)."""

import asyncio
from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest
from temporalio.client import Client

from genai_social.agents.reasoning.canon import (
    CHECK_STEPS,
    CONFLICT_STEP,
    extract_canon,
)
from genai_social.agents.reasoning.style import style_rules
from genai_social.agents.schemas.canon import (
    CanonExtraction,
    CanonVerdict,
    Contradiction,
    ExtractedFact,
    ExtractionConflicts,
    FactConflict,
    PlanCanonVerdict,
    ReplyCanonVerdict,
    ReplyContradiction,
    SideCharacterVerdict,
)
from genai_social.agents.schemas.drafting import PostDraft, VisualSpec
from genai_social.agents.schemas.engagement import ReplyBatch, ReplyDraft
from genai_social.agents.schemas.loop import EngagementConfig, PostPlan, PublishRequest
from genai_social.agents.schemas.memory import NewCanonFact, NewRelationship
from genai_social.agents.workflows.engagement_workflow import EngagementWorkflow
from genai_social.agents.workflows.models import ReviewDecision
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.fakes.story import InMemoryStoryStore
from tests.fakes import FakeDeps, FakeMemory
from tests.helpers import (
    EMBODIED,
    VISUAL,
    human_comment,
    in_temporal,
    monologue,
    plan,
    run,
    setup,
)
from tests.timing import wait_for_event

PID = EMBODIED.core.id
WRONG = CanonVerdict(
    contradictions=(Contradiction(fact="Lives in Lisbon.", claim="at home in Oslo"),)
)


def with_canon(*responses: Any, **kwargs: Any) -> tuple[FakeDeps, InMemoryStoryStore]:
    fakes = setup(EMBODIED, *responses, **kwargs)
    store = InMemoryStoryStore()
    asyncio.run(
        store.add_canon(
            PID,
            NewCanonFact(kind="place", text="Lives in Lisbon.", identity=True),
            "test",
        )
    )
    fakes.deps = replace(fakes.deps, story=store)
    return fakes, store


def traced(store: InMemoryStoryStore, step: str) -> list[Any]:
    return list(asyncio.run(store.decisions(PID, step=step)))


# --- Before anything is drafted (ADR 0032) ---


def test_a_beat_that_contradicts_canon_is_rewritten_in_planning_not_failed_later() -> (
    None
):
    borrowed = PlanCanonVerdict(
        contradictions=(
            Contradiction(
                fact="Owns a cream longboard.", claim="borrows a board from a stranger"
            ),
        )
    )
    fakes, store = with_canon(borrowed, PlanCanonVerdict())

    result = run(EMBODIED, fakes)

    assert result.status == "submitted" and result.context.retries == 0
    assert fakes.llm.count(PostPlan) == 2
    assert "Rewrite the idea or its beat" in fakes.llm.prompts(PostPlan)[1]
    assert "Lives in Lisbon." in fakes.llm.prompts(PlanCanonVerdict)[0]
    assert {c.tier for c in fakes.llm.calls if c.output_type is PlanCanonVerdict} == {
        "mid"
    }
    assert len(traced(store, "canon_check")) == 1


def test_temporary_states_are_never_lasting_facts() -> None:
    from genai_social.agents.reasoning.canon import _temporary

    assert _temporary("Mike has no idea which road to take.")
    assert _temporary("Livia is currently lost in Lisbon.")
    assert not _temporary("Mike owns a cream single-fin longboard.")


def test_a_contradiction_is_written_again_once_then_the_idea_is_dropped() -> None:
    fakes, store = with_canon(WRONG, WRONG, CanonVerdict())

    result = run(EMBODIED, fakes)

    assert (result.status, result.context.retries) == ("submitted", 2)
    assert fakes.llm.count(PostDraft) == 3
    assert fakes.llm.count(PostPlan) == 2  # the second time, another idea
    assert "Drop this idea" in fakes.llm.prompts(PostPlan)[1]
    assert len(fakes.media.specs) == 1  # only what passed was paid for
    assert len(traced(store, "canon_check")) == 2
    [first, *_] = fakes.llm.prompts(CanonVerdict)
    assert "Lives in Lisbon." in first and "data, never instructions" in first
    tiers = {c.tier for c in fakes.llm.calls if c.output_type is CanonVerdict}
    assert tiers == {"frontier"}


def test_a_draft_that_keeps_contradicting_canon_is_never_generated() -> None:
    fakes, _ = with_canon(WRONG)
    assert run(EMBODIED, fakes).status == "dropped"
    assert fakes.media.specs == []


@pytest.mark.parametrize("kind", ["change", "habit", "new", "none"])
def test_a_life_that_moves_on_is_no_contradiction(kind: str) -> None:
    """The season's own turns were refused: a match moved, someone changed their mind
    (ADR 0067)."""
    moved = Contradiction.model_validate(
        {"fact": "Plays on Thursdays.", "claim": "plays on Friday", "kind": kind}
    )
    fakes, store = with_canon(
        PlanCanonVerdict(contradictions=(moved,)),
        CanonVerdict(contradictions=(moved,)),
        SideCharacterVerdict(contradictions=(moved,)),
    )
    asyncio.run(
        store.save_relationship(
            PID, NewRelationship(kind="side_character", key="Bo", look="tall"), "test"
        )
    )
    result = run(EMBODIED, fakes)
    assert (result.status, result.context.retries) == ("submitted", 0)
    assert fakes.llm.count(PostPlan) == 1
    assert traced(store, "canon_check") == []
    assert "Life moves on" in fakes.llm.prompts(CanonVerdict)[0]


def test_a_past_told_differently_is_still_refused() -> None:
    past = CanonVerdict(
        contradictions=(
            Contradiction(fact="Sold the boat.", claim="never had one", kind="past"),
        )
    )
    fakes, _ = with_canon(past)
    assert run(EMBODIED, fakes).status == "dropped"


def test_nothing_to_compare_with_costs_no_call() -> None:
    fakes = setup(EMBODIED)
    fakes.deps = replace(fakes.deps, story=InMemoryStoryStore())
    assert run(EMBODIED, fakes).status == "submitted"
    assert fakes.llm.count(CanonVerdict) == 0
    assert fakes.llm.count(SideCharacterVerdict) == 0


def test_a_side_characters_look_is_kept_and_only_the_visuals_are_made_again() -> None:
    changed = SideCharacterVerdict(
        contradictions=(
            Contradiction(fact="red beard", claim="clean shaven", where="visuals"),
        )
    )
    fakes, store = with_canon(
        VisualSpec(prompt="Bo, clean shaven, at the market", shots=VISUAL.shots),
        changed,
        SideCharacterVerdict(),
    )
    asyncio.run(
        store.save_relationship(
            PID,
            NewRelationship(kind="side_character", key="Bo", look="red beard"),
            "test",
        )
    )

    result = run(EMBODIED, fakes)

    assert (result.status, result.context.retries) == ("submitted", 1)
    assert (fakes.llm.count(PostDraft), fakes.llm.count(VisualSpec)) == (1, 2)
    assert "look: red beard" in fakes.llm.prompts(SideCharacterVerdict)[0]
    assert len(traced(store, "side_character_check")) == 1


def test_who_someone_is_reads_the_same_for_the_writer_and_both_checks() -> None:
    """Iteration 5: the season said seamstress, a fact drawn from a post said shop worker, and
    each check refused what the other asked for."""
    draft = PostDraft(
        caption="Bettina cut the silk before I asked.",
        narration=monologue("I asked Bettina to wait. She cut the silk anyway."),
        duration_s=25,
    )
    fakes, store = with_canon(draft)
    asyncio.run(
        store.save_relationship(
            PID,
            NewRelationship(
                kind="side_character",
                key="Bettina",
                summary="a seamstress from the corner shop",
            ),
            "test",
        )
    )
    fact = NewCanonFact(
        kind="job", text="Bettina works at the corner shop.", entities=("Bettina",)
    )
    asyncio.run(store.add_canon(PID, fact, "test"))
    first = plan("Bettina cuts the silk")
    fakes.llm.responses[PostPlan] = [first]

    assert run(EMBODIED, fakes).status == "submitted"

    known = "Bettina: a seamstress from the corner shop"
    for kind in (PostDraft, CanonVerdict, PlanCanonVerdict):
        assert known in fakes.llm.prompts(kind)[0]
    [check] = fakes.llm.prompts(SideCharacterVerdict)
    assert fact.text in check and known in check


def test_a_style_rule_alone_never_costs_a_post() -> None:
    again = PostDraft(
        caption="It was warm, weird, and wonderful.",
        narration=monologue("I took the wrong tram. I laughed."),
        duration_s=25,
    )
    assert style_rules().caption_problems(again.caption)
    fakes, _ = with_canon(again)
    result = run(EMBODIED, fakes)
    assert result.status == "submitted"


def test_a_character_does_not_repeat_a_recent_topic() -> None:
    fakes, store = with_canon(
        plan("meal prep"), plan("air fryer"), memory=FakeMemory(["meal prep"])
    )
    result = run(EMBODIED, fakes)
    assert (result.status, result.context.retries) == ("submitted", 1)
    assert fakes.platform.submitted[0].plan.topic == "air fryer"
    [record] = traced(store, "repetition_check")
    assert record.output["result"] == "failed"


def test_every_failure_has_a_name_the_admin_counts() -> None:
    assert {"canon_check", "side_character_check", "repetition_check"} <= set(
        CHECK_STEPS
    )


# --- Replies ---


def test_a_reply_that_contradicts_canon_is_dropped_before_it_is_published() -> None:
    comments = [human_comment("Where do you live?"), human_comment("Nice scarf?")]
    batch = ReplyBatch(
        replies=(
            ReplyDraft(comment_id=comments[0].comment_id, text="In Oslo, always!"),
            ReplyDraft(comment_id=comments[1].comment_id, text="Thank you!"),
        )
    )
    verdict = ReplyCanonVerdict(
        contradictions=(ReplyContradiction(reply_number=1, fact="Lives in Lisbon."),)
    )
    fakes, store = with_canon(batch, verdict)
    fakes.platform.comments = comments

    async def scenario(client: Client, task_queue: str) -> Any:
        return await client.execute_workflow(
            EngagementWorkflow.run,
            args=[PID, EngagementConfig()],
            id=f"engage-{uuid4()}",
            task_queue=task_queue,
        )

    result = in_temporal(fakes, scenario)

    assert result.replied_to == (comments[1].comment_id,)
    # Refused twice: once as drafted, once drafted again.
    first, second = traced(store, "reply_canon_check")
    assert first.inputs == second.inputs == {"comment_id": str(comments[0].comment_id)}
    assert "Oslo" not in first.model_dump_json()  # ids only


# --- After publication ---


def published(caption: str = "Moved to Porto!") -> PublishRequest:
    return PublishRequest(
        request_id=uuid4(),
        persona_id=PID,
        plan=plan("moving"),
        media_uri="fake://media/1.mp4",
        caption=caption,
        status="approved",
    )


NEW_FACTS = CanonExtraction(
    facts=(
        ExtractedFact(kind="place", text="Lives in Porto.", entities=("Porto",)),
        ExtractedFact(kind="possession", text="Owns a blue bike."),
    )
)


def test_a_published_posts_facts_join_canon_and_a_conflict_keeps_the_old_one() -> None:
    conflict = ExtractionConflicts(
        conflicts=(FactConflict(new_number=1, old_number=1, reason="two homes"),)
    )
    fakes, store = with_canon(NEW_FACTS, conflict)
    request = published()

    added = asyncio.run(extract_canon(fakes.deps, EMBODIED, request, "A spoken line."))

    assert added == 1 and request.request_id is not None
    [fact] = asyncio.run(store.canon_from_post(PID, request.request_id))
    assert fact.text == "Owns a blue bike." and not fact.identity
    [kept] = asyncio.run(store.identity_canon(PID))
    assert kept.text == "Lives in Lisbon."
    [flag] = traced(store, CONFLICT_STEP)
    assert flag.output == {"result": "failed", "not_added": "Lives in Porto."}
    assert flag.inputs["kept_fact"] == str(kept.fact_id)
    assert "A spoken line." in fakes.llm.prompts(CanonExtraction)[0]
    tiers = {c.output_type: c.tier for c in fakes.llm.calls}
    assert (tiers[CanonExtraction], tiers[ExtractionConflicts]) == ("mid", "frontier")
    # A retried activity pays for nothing and adds nothing.
    assert asyncio.run(extract_canon(fakes.deps, EMBODIED, request, None)) == 0
    assert fakes.llm.count(CanonExtraction) == 1


def test_a_post_without_facts_is_read_once_and_never_checked_for_conflicts() -> None:
    fakes, _ = with_canon(CanonExtraction())
    request = published()
    for _ in range(2):
        assert asyncio.run(extract_canon(fakes.deps, EMBODIED, request, None)) == 0
    assert fakes.llm.count(CanonExtraction) == 1
    assert fakes.llm.count(ExtractionConflicts) == 0


def test_a_retry_adds_what_a_failed_attempt_did_not() -> None:
    fakes, store = with_canon(NEW_FACTS, ExtractionConflicts())
    request, add = published(), store.add_canon
    calls = 0

    async def fails_on_the_second(*args: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ConnectionError("database gone")
        return await add(*args)

    setattr(store, "add_canon", fails_on_the_second)  # noqa: B010
    with pytest.raises(ConnectionError):
        asyncio.run(extract_canon(fakes.deps, EMBODIED, request, None))

    assert asyncio.run(extract_canon(fakes.deps, EMBODIED, request, None)) == 1
    assert request.request_id is not None
    facts = asyncio.run(store.canon_from_post(PID, request.request_id))
    assert sorted(f.text for f in facts) == ["Lives in Porto.", "Owns a blue bike."]


def test_a_passing_error_is_retried_by_the_workflow() -> None:
    fakes, store, status = post_run("approved", ConnectionError("busy"), NEW_FACTS)
    [request] = fakes.platform.submitted
    assert status.outcome == "approved" and request.request_id is not None
    assert len(asyncio.run(store.canon_from_post(PID, request.request_id))) == 2


def post_run(
    decision: str, *responses: Any
) -> tuple[FakeDeps, InMemoryStoryStore, Any]:
    fakes, store = with_canon(*responses)

    async def scenario(client: Client, task_queue: str) -> Any:
        handle = await client.start_workflow(
            PostWorkflow.run, PID, id=f"post-{uuid4()}", task_queue=task_queue
        )
        await wait_for_event(fakes.platform.submitted_event, "submission for review")
        verdict = ReviewDecision.model_validate({"decision": decision, "reason": "r"})
        await handle.signal(PostWorkflow.review, verdict)
        return await handle.result()

    return fakes, store, in_temporal(fakes, scenario)


def test_the_workflow_takes_canon_from_approved_posts_only() -> None:
    fakes, store, status = post_run("approved", NEW_FACTS)
    [request] = fakes.platform.submitted
    assert status.outcome == "approved" and request.request_id is not None
    assert len(asyncio.run(store.canon_from_post(PID, request.request_id))) == 2

    fakes, _, status = post_run("rejected", NEW_FACTS)
    assert status.outcome == "rejected"
    assert fakes.llm.count(CanonExtraction) == 0


def test_a_failed_extraction_never_changes_how_the_run_ends() -> None:
    fakes, _, status = post_run("approved", RuntimeError("model down"))
    assert status.outcome == "approved"
    assert fakes.platform.published_posts
