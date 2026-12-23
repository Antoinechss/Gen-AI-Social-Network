"""The posting pipeline: words and spec are checked before any media is generated."""

import asyncio
import logging
from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from genai_social.agents.reasoning.context import PipelineContext, StepFailed
from genai_social.agents.reasoning.drafting_steps import (
    AMBIENT_AUDIO,
    QUOTES_FIRST,
    WriteSpec,
    photo_plan,
)
from genai_social.agents.reasoning.pipeline import MAX_RETRIES, build_pipeline
from genai_social.agents.reasoning.ports import ReviewContext
from genai_social.agents.schemas.drafting import (
    CharacterInspection,
    FactCheck,
    PostCritique,
    PostDraft,
    SourcedNotes,
    TextCritique,
    VisualSpec,
)
from genai_social.agents.schemas.loop import ContinuityVerdict, PostPlan, Reflection
from genai_social.agents.schemas.memory import DaySummary
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.voice_words import lively
from genai_social.fakes.story import InMemoryStoryStore
from genai_social.llm.tracing import CONTENT_STEPS
from tests.factories import VOICE, embodied_module
from tests.fakes import FakeDeps, FakeMedia
from tests.helpers import (
    DRAFT,
    EMBODIED,
    EMBODIED_KNOWLEDGE,
    IMAGE,
    NOTES,
    OTHER_CHARACTER,
    OTHER_KNOWLEDGE,
    QUOTE,
    SPOKEN_LINE,
    THIRD_CHARACTER,
    VISUAL,
    character_inspection,
    contradiction,
    fact_check,
    human_comment,
    media_critique,
    plan,
    run,
    setup,
    spoken,
    text_critique,
)

MOST_WORDS = spoken(57)  # 25 s x 85% x 2.7 words a second (ADR 0046, 0078)

# --- Order ---

HEAD = ["Observe", "Reflect", "Plan"]
TAIL = ["TextCritique", "Generate", "MediaCritique", "SubmitForReview"]


@pytest.mark.parametrize(
    ("persona", "middle"),
    [
        (
            EMBODIED,
            [
                *("TopicDedup", "ContinuityCheck", "DraftText", "CanonCheck"),
                *("WriteSpec", "IdentityInjection", "SideCharacterCheck"),
            ],
        ),
        (
            EMBODIED_KNOWLEDGE,
            [
                *("TopicDedup", "ContinuityCheck", "GroundedResearch", "DraftText"),
                *("FactCheck", "CanonCheck", "WriteSpec", "IdentityInjection"),
                "SideCharacterCheck",
            ],
        ),
    ],
    ids=["character", "knowledge"],
)
def test_everything_but_the_media_is_checked_before_generating_it(
    persona: Persona, middle: list[str]
) -> None:
    steps = build_pipeline(persona, setup(persona).deps)
    assert [type(step).__name__ for step in steps] == [*HEAD, *middle, *TAIL]


@pytest.mark.parametrize(
    "persona",
    [EMBODIED, THIRD_CHARACTER, OTHER_CHARACTER, OTHER_KNOWLEDGE, EMBODIED_KNOWLEDGE],
)
def test_submits_the_final_caption_for_review(persona: Persona) -> None:
    fakes = setup(persona)
    result = run(persona, fakes)

    assert (result.status, result.context.retries) == ("submitted", 0)
    [request] = fakes.platform.submitted
    assert request.status == "pending_review"
    assert request.caption == DRAFT.caption != plan().caption_draft
    assert request.media_uri == "fake://media/1.mp4"


def test_each_submission_gets_its_own_request_id() -> None:
    fakes = setup(OTHER_CHARACTER)
    run(OTHER_CHARACTER, fakes)
    run(OTHER_CHARACTER, fakes)
    first, second = fakes.platform.submitted
    assert first.request_id is not None and second.request_id is not None
    assert first.request_id != second.request_id


def test_only_the_writing_and_the_looks_at_the_media_use_frontier() -> None:
    fakes = setup(EMBODIED_KNOWLEDGE)
    fakes.media.previews = (IMAGE,)
    run(EMBODIED_KNOWLEDGE, fakes)
    tiers = {call.step: call.tier for call in fakes.llm.calls}
    assert tiers == {
        "Plan": "mid",
        "ContinuityCheck": "mid",
        "FindPages1": "mid",
        "FindPages2": "mid",
        "GroundedResearch": "mid",
        "DraftText": "frontier",  # a spoken video: a better model writes what is said
        "FactCheck": "frontier",
        "WriteSpec": "frontier",
        "TextCritique": "mid",
        "MediaCritique": "frontier",
        "FrameCheck": "frontier",  # a video's broken bodies (ADR 0078)
    }


# --- Retries before the media ---


def counts(fakes: FakeDeps) -> dict[str, int]:
    types = (PostPlan, SourcedNotes, PostDraft, VisualSpec)
    return {t.__name__: fakes.llm.count(t) for t in types} | {
        "media": len(fakes.media.specs)
    }


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        pytest.param(
            (fact_check("invented"), fact_check()),
            {"PostPlan": 1, "SourcedNotes": 1, "PostDraft": 2, "VisualSpec": 1},
            id="fact check",
        ),
        pytest.param(
            (text_critique("rewrite"), text_critique()),
            {"PostPlan": 1, "SourcedNotes": 1, "PostDraft": 2, "VisualSpec": 2},
            id="rewrite",
        ),
        pytest.param(
            (text_critique("respec"), text_critique()),
            {"PostPlan": 1, "SourcedNotes": 1, "PostDraft": 1, "VisualSpec": 2},
            id="respec",
        ),
        pytest.param(
            (text_critique("replan"), text_critique()),
            {"PostPlan": 2, "SourcedNotes": 2, "PostDraft": 2, "VisualSpec": 2},
            id="replan",
        ),
    ],
)
def test_a_failed_check_only_redoes_what_it_must_and_costs_no_media(
    answers: tuple[Any, ...], expected: dict[str, int]
) -> None:
    fakes = setup(OTHER_KNOWLEDGE, *answers)
    result = run(OTHER_KNOWLEDGE, fakes)
    assert (result.status, result.context.retries) == ("submitted", 1)
    assert counts(fakes) == expected | {"media": 1}


@pytest.mark.parametrize(
    "answer", [fact_check("invented"), text_critique("rewrite")], ids=["fact", "text"]
)
def test_a_post_that_never_passes_the_checks_costs_no_media(
    answer: Any, caplog: pytest.LogCaptureFixture
) -> None:
    fakes = setup(OTHER_KNOWLEDGE, answer)
    with caplog.at_level(logging.WARNING):
        result = run(OTHER_KNOWLEDGE, fakes)
    assert result.status == "dropped"
    assert result.reason is not None and "max retries (2) reached" in result.reason
    assert fakes.llm.count(PostDraft) == MAX_RETRIES + 1
    assert fakes.media.specs == [] and fakes.platform.submitted == []
    assert "post dropped" in caplog.text


def test_the_text_critique_can_drop_a_post_at_once() -> None:
    fakes = setup(OTHER_CHARACTER, text_critique("drop"))
    result = run(OTHER_CHARACTER, fakes)
    assert (result.status, result.context.retries) == ("dropped", 0)
    assert fakes.media.specs == []


def test_a_rewrite_gets_the_problem_and_the_previous_draft() -> None:
    fakes = setup(OTHER_KNOWLEDGE, fact_check("9g isn't quoted"), fact_check())
    result = run(OTHER_KNOWLEDGE, fakes)
    assert result.context.feedback == (
        "fact check failed: '9g of protein': 9g isn't quoted",
    )
    first, second = fakes.llm.prompts(PostDraft)
    assert "Your previous version" not in first
    assert "Your previous version" in second and "9g isn't quoted" in second


def test_wrong_numbers_are_sent_back_without_asking_the_model() -> None:
    wrong = PostDraft(
        caption="Lentils: 19 grams of protein per 100 grams.", narration=SPOKEN_LINE
    )
    fakes = setup(
        OTHER_KNOWLEDGE, wrong, DRAFT.model_copy(update={"narration": SPOKEN_LINE})
    )
    result = run(OTHER_KNOWLEDGE, fakes)
    assert (result.status, result.context.retries) == ("submitted", 1)
    [problem] = result.context.feedback
    assert problem.startswith("fact check failed: '19 grams' in ")
    assert problem in fakes.llm.prompts(PostDraft)[1]
    assert fakes.llm.count(FactCheck) == 1  # only for the corrected draft


def test_a_new_plan_starts_from_a_clean_draft() -> None:
    fakes = setup(OTHER_CHARACTER, text_critique("replan"), text_critique())
    run(OTHER_CHARACTER, fakes)
    assert "needs replan" in fakes.llm.prompts(PostPlan)[1]
    assert "Your previous version" not in fakes.llm.prompts(PostDraft)[1]


def test_gates_and_checks_share_the_retry_limit() -> None:
    fakes = setup(OTHER_CHARACTER, contradiction("never owned a car"))
    result = run(OTHER_CHARACTER, fakes)  # every plan contradicts the character
    assert result.status == "dropped"
    assert fakes.llm.count(PostPlan) == MAX_RETRIES + 1
    assert fakes.llm.count(PostDraft) == 0


def test_a_continuity_failure_replans() -> None:
    fakes = setup(
        EMBODIED, contradiction("character never owned a car"), ContinuityVerdict()
    )
    assert run(EMBODIED, fakes).context.retries == 1
    assert fakes.llm.count(PostPlan) == 2


# --- What each check sees ---


def test_the_fact_check_only_sees_the_quotes_and_the_words() -> None:
    fakes = setup(OTHER_KNOWLEDGE)
    run(OTHER_KNOWLEDGE, fakes)
    [prompt] = fakes.llm.prompts(FactCheck)
    assert f'1. "{QUOTE}" ({NOTES.quotes[0].url})' in prompt
    assert DRAFT.caption in prompt
    for hidden in (plan().caption_draft, plan().angle, VISUAL.prompt):
        assert hidden not in prompt


def test_the_text_critique_sees_the_plan_words_and_spec_but_no_media() -> None:
    fakes = setup(EMBODIED, PostDraft(caption="Final words.", narration=SPOKEN_LINE))
    run(EMBODIED, fakes)
    [prompt] = fakes.llm.prompts(TextCritique)
    for seen in (plan().angle, "Final words.", SPOKEN_LINE, VISUAL.prompt):
        assert seen in prompt
    assert "fake://media" not in prompt
    assert plan().caption_draft not in prompt  # replaced by the final caption


def test_the_quotes_override_a_plan_made_before_the_research() -> None:
    """In a real run, the fact check rejected the plan's hook, then the text critique
    rejected the post for leaving it out, until it was dropped."""
    fakes = setup(OTHER_KNOWLEDGE)
    run(OTHER_KNOWLEDGE, fakes)
    for output_type in (PostDraft, VisualSpec, TextCritique):
        [prompt] = fakes.llm.prompts(output_type)
        assert QUOTES_FIRST in prompt, output_type
    [critique_prompt] = fakes.llm.prompts(TextCritique)
    assert f'1. "{QUOTE}"' in critique_prompt
    assert "Don't check them again, correct them from memory" in critique_prompt
    assert "choose replan" in critique_prompt

    other = setup(EMBODIED)  # no research, so nothing overrides its plan
    run(EMBODIED, other)
    for output_type in (PostDraft, VisualSpec, TextCritique):
        [prompt] = other.llm.prompts(output_type)
        assert QUOTES_FIRST not in prompt and "Quotes:" not in prompt


def test_minor_issues_do_not_fail_the_text_critique() -> None:
    minor = text_critique().model_copy(update={"issues": ("a bit long",)})
    fakes = setup(OTHER_CHARACTER, minor)
    result = run(OTHER_CHARACTER, fakes)
    assert (result.status, result.context.retries) == ("submitted", 0)
    assert "list the minor" in fakes.llm.prompts(TextCritique)[0]


def test_the_media_critique_only_judges_the_media_it_can_see() -> None:
    fakes = setup(OTHER_CHARACTER, character_inspection(images=2))
    fakes.media.previews = (IMAGE, IMAGE)
    result = run(OTHER_CHARACTER, fakes)
    assert result.context.media_critique == media_critique()
    [call] = [c for c in fakes.llm.calls if c.output_type is CharacterInspection]
    assert call.images[-2:] == (IMAGE, IMAGE)  # after the references
    assert VISUAL.prompt in call.prompt
    for hidden in (DRAFT.caption, plan().angle):
        assert hidden not in call.prompt


def test_media_that_cannot_be_seen_is_not_judged() -> None:
    fakes = setup(OTHER_CHARACTER)  # no previews, like placeholder media
    result = run(OTHER_CHARACTER, fakes)
    assert result.status == "submitted"
    assert result.context.media_critique is None
    assert fakes.llm.count(CharacterInspection) == 0


def test_the_reviewer_gets_both_critiques() -> None:
    fakes = setup(OTHER_CHARACTER)
    run(OTHER_CHARACTER, fakes)
    fakes.media.previews = (IMAGE,)
    run(OTHER_CHARACTER, fakes)
    assert [context and context.critique for context in fakes.platform.contexts] == [
        PostCritique(text=text_critique()),
        PostCritique(text=text_critique(), media=media_critique()),
    ]


@pytest.mark.parametrize(
    ("persona", "sources"),
    [(EMBODIED, None), (EMBODIED_KNOWLEDGE, NOTES)],
)
def test_the_reviewer_gets_the_spec_that_was_generated_and_the_sources(
    persona: Persona, sources: SourcedNotes | None
) -> None:
    fakes = setup(persona)
    run(persona, fakes)
    [generated] = fakes.media.specs
    assert fakes.platform.contexts == [
        ReviewContext(
            critique=PostCritique(text=text_critique()),
            spec=generated,
            sources=sources,
        )
    ]


# --- Duration, narration and voice ---


def test_a_voice_the_media_client_cannot_use_is_never_replaced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fakes = setup(THIRD_CHARACTER, DRAFT)  # silent: the voice can't be used
    assert THIRD_CHARACTER.module.voice is not None

    async def cannot_narrate(persona: Persona) -> bool:
        return False

    monkeypatch.setattr(fakes.media, "can_narrate", cannot_narrate)
    run(THIRD_CHARACTER, fakes)
    assert "has no voice: narration must be null" in fakes.llm.prompts(PostDraft)[0]
    [spec] = fakes.media.specs
    assert (spec.voice, spec.narration_script, spec.audio) == (None, None, "ambient")


def test_visual_prompts_that_are_too_long_are_sent_back_to_the_model() -> None:
    long = VisualSpec(prompt="x" * 1000, negative_prompt="y" * 201)
    fakes = setup(OTHER_CHARACTER, long, VISUAL)
    result = run(OTHER_CHARACTER, fakes)
    assert (result.status, result.context.retries) == ("submitted", 0)
    retry = fakes.llm.prompts(VisualSpec)[1]
    assert "1201 characters together" in retry and "remove at least" in retry


def test_the_persona_pays_for_its_media() -> None:
    fakes = setup(EMBODIED)
    run(EMBODIED, fakes)
    assert fakes.media.paid_by == [(EMBODIED.core.id, "Generate")]


def test_videos_last_25_seconds() -> None:
    fakes = setup(OTHER_CHARACTER)
    run(OTHER_CHARACTER, fakes)
    assert fakes.media.specs[0].duration_s == 25


def test_narration_that_is_too_long_is_sent_back_to_the_model() -> None:
    long = PostDraft(caption="c", narration=f"{MOST_WORDS} word")
    short = PostDraft(caption="c", narration=MOST_WORDS)
    fakes = setup(EMBODIED, long, short)
    result = run(EMBODIED, fakes)
    assert (result.status, result.context.retries) == ("submitted", 0)
    assert (
        "narration has 58 words, but speech may fill at most 85%"
        in (fakes.llm.prompts(PostDraft)[1])
    )
    [spec] = fakes.media.specs
    assert (spec.narration_script, spec.duration_s) == (MOST_WORDS, 25)


def test_the_voice_always_comes_from_the_persona() -> None:
    persona = EMBODIED
    fakes = setup(persona, PostDraft(caption="c", narration=SPOKEN_LINE, duration_s=25))
    run(persona, fakes)
    [spec] = fakes.media.specs
    assert spec.voice == lively(persona.module.voice)  # fast, whatever its file says
    assert spec.voice is not None and spec.voice.voice_id == VOICE["voice_id"]
    assert (spec.audio, spec.narration_script, spec.duration_s) == (
        "narration",
        SPOKEN_LINE,
        25,
    )


def test_no_model_output_can_set_a_voice_duration_or_reference_image() -> None:
    visuals = {
        "prompt",
        "negative_prompt",
        "aspect_ratio",
        "alt_text",
        "more_slides",
        "shows_person",
        "shots",
    }
    assert set(VisualSpec.model_fields) == visuals
    assert "voice" not in str(PostDraft.model_json_schema()["properties"].keys())


def test_a_characters_video_must_be_spoken_and_the_prompt_says_so() -> None:
    silent = PostDraft(caption="Lentils: about 9 grams of protein per 100 grams.")
    spoken = silent.model_copy(update={"narration": "Nine grams in a hundred."})
    fakes = setup(EMBODIED, silent, spoken)
    run(EMBODIED, fakes)
    [spec] = fakes.media.specs
    assert (spec.audio, spec.narration_script) == ("narration", spoken.narration)
    module = embodied_module()
    assert spec.reference_images == tuple(module["reference_images"])
    assert module["character_description"] in spec.prompt
    first, second = fakes.llm.prompts(PostDraft)[:2]
    assert "It is required" in first and "plan's hook" in first
    assert "must be spoken" in second  # the silent draft was sent back, with why


def test_images_have_no_sound_or_duration() -> None:
    one = next(t for t in (f"topic {n}" for n in range(99)) if len(photo_plan(t)) == 1)
    image = plan().model_copy(update={"format": "image", "topic": one})
    fakes = setup(OTHER_CHARACTER, image, DRAFT)
    run(OTHER_CHARACTER, fakes)
    [spec] = fakes.media.specs
    assert spec.media_type == "image"
    assert spec.audio is spec.duration_s is spec.narration_script is None
    assert AMBIENT_AUDIO not in spec.prompt


def test_a_spec_outside_the_providers_limits_never_reaches_it() -> None:
    """E.g. a draft written before the limits changed."""
    fakes = setup(OTHER_CHARACTER)
    ctx = PipelineContext(
        persona=OTHER_CHARACTER,
        plan=plan(),
        draft=PostDraft(caption="c", duration_s=15),
    )
    with pytest.raises(StepFailed, match="15 s is outside kling-v4's limits"):
        asyncio.run(WriteSpec(fakes.deps).run(ctx))


def test_reflection_still_runs_once() -> None:
    fakes = setup(OTHER_CHARACTER, text_critique("replan"), text_critique(), likes=True)
    run(OTHER_CHARACTER, fakes)
    assert fakes.llm.count(Reflection) == 1


def test_likes_do_not_choose_topics_so_nothing_is_asked_about_them() -> None:
    fakes = setup(OTHER_CHARACTER)
    run(OTHER_CHARACTER, fakes)
    assert fakes.llm.count(Reflection) == 0
    [prompt] = fakes.llm.prompts(PostPlan)
    for gone in ("like ratio", "Quality signals", "Trending", "Favour", " earned"):
        assert gone not in prompt


# --- What may be sent to Langfuse (ADR 0025) ---


@pytest.mark.parametrize("persona", [OTHER_KNOWLEDGE, EMBODIED, THIRD_CHARACTER])
def test_no_step_whose_content_may_be_sent_is_given_a_comment(
    persona: Persona,
) -> None:
    comment, remembered = "ZEBRA-COMMENT-7731", "ZEBRA-MEMORY-5502"
    media = FakeMedia()
    media.previews = (IMAGE,)  # so that MediaCritique asks the model
    fakes = setup(persona, media=media)
    fakes.platform.observation = fakes.platform.observation.model_copy(
        update={"top_comments": (human_comment(comment),)}
    )
    store = InMemoryStoryStore()
    day = DaySummary(
        day=date(2026, 11, 26), text=remembered, sources=(), comment_ids=()
    )
    asyncio.run(store.save_day_summary(persona.core.id, day))
    fakes.deps = replace(fakes.deps, story=store)

    run(persona, fakes)

    given = {c.step: c.prompt for c in fakes.llm.calls}
    # No post step reads a comment's words at all (ADR 0050): what they claim is not a
    # fact, and ideas reach a plan as signals.
    assert not any(comment in prompt for prompt in given.values())
    assert remembered in given["Plan"]
    expected = CONTENT_STEPS - (set() if persona.knowledge else {"FactCheck"})
    assert expected <= set(given)  # every step that may send content did run
    leaked = {
        c.step
        for c in fakes.llm.calls
        if c.step in CONTENT_STEPS and (comment in c.prompt or remembered in c.prompt)
    }
    assert not leaked


def test_a_narration_that_stays_too_long_is_started_afresh_not_lost() -> None:
    long = PostDraft(caption="c", narration=f"{MOST_WORDS} word")
    short = PostDraft(caption="c", narration=SPOKEN_LINE)
    fakes = setup(EMBODIED, long, long, long, short)
    assert run(EMBODIED, fakes).status == "submitted"
    assert "28 to 42 words in all" in fakes.llm.prompts(PostDraft)[3]
