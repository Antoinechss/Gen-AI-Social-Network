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
)
from genai_social.agents.reasoning.pipeline import MAX_RETRIES, build_pipeline
from genai_social.agents.reasoning.ports import ReviewContext
from genai_social.agents.schemas.drafting import (
    FactCheck,
    MediaInspection,
    PostCritique,
    PostDraft,
    SourcedNotes,
    TextCritique,
    VisualSpec,
)
from genai_social.agents.schemas.loop import PostPlan, Reflection
from genai_social.agents.schemas.memory import DaySummary
from genai_social.agents.schemas.persona import Persona
from genai_social.fakes.story import InMemoryStoryStore
from genai_social.llm.tracing import CONTENT_STEPS
from tests.factories import VOICE, embodied_module, faceless_module, make_persona
from tests.fakes import FakeDeps, FakeMedia, FakeMemory
from tests.helpers import (
    DRAFT,
    EMBODIED,
    EMBODIED_KNOWLEDGE,
    FACELESS,
    FACELESS_KNOWLEDGE,
    IMAGE,
    NOTES,
    PARTIAL,
    PASS,
    QUOTE,
    VISUAL,
    fact_check,
    fail,
    human_comment,
    media_critique,
    media_inspection,
    plan,
    run,
    setup,
    text_critique,
)

FACELESS_WITH_VOICE = make_persona(faceless_module(voice=VOICE))
TWENTY_WORDS = " ".join(["word"] * 20)

# --- Order ---

HEAD = ["Observe", "Reflect", "Plan"]
TAIL = ["TextCritique", "Generate", "MediaCritique", "SubmitForReview"]


@pytest.mark.parametrize(
    ("persona", "middle"),
    [
        (
            EMBODIED,
            ["ContinuityCheck", "DraftText", "WriteSpec", "IdentityInjection"],
        ),
        (PARTIAL, ["DraftText", "WriteSpec", "SignatureInjection"]),
        (FACELESS, ["TopicDedup", "DraftText", "WriteSpec"]),
        (
            FACELESS_KNOWLEDGE,
            ["TopicDedup", "GroundedResearch", "DraftText", "FactCheck", "WriteSpec"],
        ),
        (
            EMBODIED_KNOWLEDGE,
            [
                *("ContinuityCheck", "GroundedResearch", "DraftText", "FactCheck"),
                *("WriteSpec", "IdentityInjection"),
            ],
        ),
    ],
    ids=["embodied", "partial", "faceless", "faceless-knowledge", "embodied-knowledge"],
)
def test_everything_but_the_media_is_checked_before_generating_it(
    persona: Persona, middle: list[str]
) -> None:
    steps = build_pipeline(persona, setup(persona).deps)
    assert [type(step).__name__ for step in steps] == [*HEAD, *middle, *TAIL]


@pytest.mark.parametrize(
    "persona", [EMBODIED, PARTIAL, FACELESS, FACELESS_KNOWLEDGE, EMBODIED_KNOWLEDGE]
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
    fakes = setup(FACELESS)
    run(FACELESS, fakes)
    run(FACELESS, fakes)
    first, second = fakes.platform.submitted
    assert first.request_id is not None and second.request_id is not None
    assert first.request_id != second.request_id


def test_only_the_fact_check_final_spec_and_media_critique_use_frontier() -> None:
    fakes = setup(EMBODIED_KNOWLEDGE)
    fakes.media.previews = (IMAGE,)
    run(EMBODIED_KNOWLEDGE, fakes)
    tiers = {call.step: call.tier for call in fakes.llm.calls}
    assert tiers == {
        "Reflect": "mid",
        "Plan": "mid",
        "ContinuityCheck": "mid",
        "FindPages1": "mid",
        "FindPages2": "mid",
        "GroundedResearch": "mid",
        "DraftText": "mid",
        "FactCheck": "frontier",
        "WriteSpec": "frontier",
        "TextCritique": "mid",
        "MediaCritique": "frontier",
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
    fakes = setup(FACELESS_KNOWLEDGE, *answers)
    result = run(FACELESS_KNOWLEDGE, fakes)
    assert (result.status, result.context.retries) == ("submitted", 1)
    assert counts(fakes) == expected | {"media": 1}


@pytest.mark.parametrize(
    "answer", [fact_check("invented"), text_critique("rewrite")], ids=["fact", "text"]
)
def test_a_post_that_never_passes_the_checks_costs_no_media(
    answer: Any, caplog: pytest.LogCaptureFixture
) -> None:
    fakes = setup(FACELESS_KNOWLEDGE, answer)
    with caplog.at_level(logging.WARNING):
        result = run(FACELESS_KNOWLEDGE, fakes)
    assert result.status == "dropped"
    assert result.reason is not None and "max retries (2) reached" in result.reason
    assert fakes.llm.count(PostDraft) == MAX_RETRIES + 1
    assert fakes.media.specs == [] and fakes.platform.submitted == []
    assert "post dropped" in caplog.text


def test_the_text_critique_can_drop_a_post_at_once() -> None:
    fakes = setup(FACELESS, text_critique("drop"))
    result = run(FACELESS, fakes)
    assert (result.status, result.context.retries) == ("dropped", 0)
    assert fakes.media.specs == []


def test_a_rewrite_gets_the_problem_and_the_previous_draft() -> None:
    fakes = setup(FACELESS_KNOWLEDGE, fact_check("9g isn't quoted"), fact_check())
    result = run(FACELESS_KNOWLEDGE, fakes)
    assert result.context.feedback == (
        "fact check failed: '9g of protein': 9g isn't quoted",
    )
    first, second = fakes.llm.prompts(PostDraft)
    assert "Your previous version" not in first
    assert "Your previous version" in second and "9g isn't quoted" in second


def test_wrong_numbers_are_sent_back_without_asking_the_model() -> None:
    wrong = PostDraft(caption="Lentils: 19 grams of protein per 100 grams.")
    fakes = setup(FACELESS_KNOWLEDGE, wrong, DRAFT)
    result = run(FACELESS_KNOWLEDGE, fakes)
    assert (result.status, result.context.retries) == ("submitted", 1)
    [problem] = result.context.feedback
    assert problem.startswith("fact check failed: '19 grams' in ")
    assert problem in fakes.llm.prompts(PostDraft)[1]
    assert fakes.llm.count(FactCheck) == 1  # only for the corrected draft


def test_a_new_plan_starts_from_a_clean_draft() -> None:
    fakes = setup(FACELESS, text_critique("replan"), text_critique())
    run(FACELESS, fakes)
    assert "needs replan" in fakes.llm.prompts(PostPlan)[1]
    assert "Your previous version" not in fakes.llm.prompts(PostDraft)[1]


def test_gates_and_checks_share_the_retry_limit() -> None:
    fakes = setup(FACELESS, memory=FakeMemory(topics=["meal prep"]))
    result = run(FACELESS, fakes)  # every plan is a duplicate
    assert result.status == "dropped"
    assert fakes.llm.count(PostPlan) == MAX_RETRIES + 1
    assert fakes.llm.count(PostDraft) == 0


def test_topic_dedup_and_continuity_replan() -> None:
    fakes = setup(
        FACELESS, plan("meal prep"), plan("air fryer"), memory=FakeMemory(["meal prep"])
    )
    run(FACELESS, fakes)
    assert fakes.platform.submitted[0].plan.topic == "air fryer"

    fakes = setup(EMBODIED, fail("character never owned a car"), PASS)
    assert run(EMBODIED, fakes).context.retries == 1
    assert fakes.llm.count(PostPlan) == 2


# --- What each check sees ---


def test_the_fact_check_only_sees_the_quotes_and_the_words() -> None:
    fakes = setup(FACELESS_KNOWLEDGE)
    run(FACELESS_KNOWLEDGE, fakes)
    [prompt] = fakes.llm.prompts(FactCheck)
    assert f'1. "{QUOTE}" ({NOTES.quotes[0].url})' in prompt
    assert DRAFT.caption in prompt
    for hidden in (plan().caption_draft, plan().angle, VISUAL.prompt):
        assert hidden not in prompt


def test_the_text_critique_sees_the_plan_words_and_spec_but_no_media() -> None:
    fakes = setup(EMBODIED, PostDraft(caption="Final words.", narration="Hello all."))
    run(EMBODIED, fakes)
    [prompt] = fakes.llm.prompts(TextCritique)
    for seen in (plan().angle, "Final words.", "Hello all.", VISUAL.prompt):
        assert seen in prompt
    assert "fake://media" not in prompt
    assert plan().caption_draft not in prompt  # replaced by the final caption


def test_the_quotes_override_a_plan_made_before_the_research() -> None:
    """In a real run, the fact check rejected the plan's hook, then the text critique
    rejected the post for leaving it out, until it was dropped."""
    fakes = setup(FACELESS_KNOWLEDGE)
    run(FACELESS_KNOWLEDGE, fakes)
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
    fakes = setup(FACELESS, minor)
    result = run(FACELESS, fakes)
    assert (result.status, result.context.retries) == ("submitted", 0)
    assert "list the minor" in fakes.llm.prompts(TextCritique)[0]


def test_the_media_critique_only_judges_the_media_it_can_see() -> None:
    fakes = setup(FACELESS, media_inspection(images=2))
    fakes.media.previews = (IMAGE, IMAGE)
    result = run(FACELESS, fakes)
    assert result.context.media_critique == media_critique()
    [call] = [c for c in fakes.llm.calls if c.output_type is MediaInspection]
    assert call.images == (IMAGE, IMAGE)
    assert VISUAL.prompt in call.prompt
    for hidden in (DRAFT.caption, plan().angle):
        assert hidden not in call.prompt


def test_media_that_cannot_be_seen_is_not_judged() -> None:
    fakes = setup(FACELESS)  # no previews, like placeholder media
    result = run(FACELESS, fakes)
    assert result.status == "submitted"
    assert result.context.media_critique is None
    assert fakes.llm.count(MediaInspection) == 0


def test_rejected_media_is_generated_again_without_redoing_the_text() -> None:
    fakes = setup(FACELESS, media_inspection("regenerate"), media_inspection())
    fakes.media.previews = (IMAGE,)
    result = run(FACELESS, fakes)
    assert result.context.retries == 1
    assert fakes.platform.submitted[0].media_uri == "fake://media/2.mp4"
    assert (fakes.llm.count(VisualSpec), fakes.llm.count(TextCritique)) == (1, 1)

    fakes = setup(FACELESS, media_inspection("drop"))
    fakes.media.previews = (IMAGE,)
    assert run(FACELESS, fakes).status == "dropped"


def test_the_reviewer_gets_both_critiques() -> None:
    fakes = setup(FACELESS)
    run(FACELESS, fakes)
    fakes.media.previews = (IMAGE,)
    run(FACELESS, fakes)
    assert [context and context.critique for context in fakes.platform.contexts] == [
        PostCritique(text=text_critique()),
        PostCritique(text=text_critique(), media=media_critique()),
    ]


@pytest.mark.parametrize(
    ("persona", "sources"),
    [(EMBODIED, None), (FACELESS, None), (EMBODIED_KNOWLEDGE, NOTES)],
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
    fakes = setup(PARTIAL, DRAFT)  # silent: the voice can't be used
    assert PARTIAL.module.voice is not None

    async def cannot_narrate(persona: Persona) -> bool:
        return False

    monkeypatch.setattr(fakes.media, "can_narrate", cannot_narrate)
    run(PARTIAL, fakes)
    assert "has no voice: narration must be null" in fakes.llm.prompts(PostDraft)[0]
    [spec] = fakes.media.specs
    assert (spec.voice, spec.narration_script, spec.audio) == (None, None, "ambient")


def test_visual_prompts_that_are_too_long_are_sent_back_to_the_model() -> None:
    long = VisualSpec(prompt="x" * 1000, negative_prompt="y" * 201)
    fakes = setup(FACELESS, long, VISUAL)
    result = run(FACELESS, fakes)
    assert (result.status, result.context.retries) == ("submitted", 0)
    assert "1201 characters together" in fakes.llm.prompts(VisualSpec)[1]


def test_the_persona_pays_for_its_media() -> None:
    fakes = setup(EMBODIED)
    run(EMBODIED, fakes)
    assert fakes.media.paid_by == [(EMBODIED.core.id, "Generate")]


def test_videos_last_8_seconds_by_default() -> None:
    fakes = setup(FACELESS)
    run(FACELESS, fakes)
    assert fakes.media.specs[0].duration_s == 8


def test_narration_that_is_too_long_is_sent_back_to_the_model() -> None:
    long = PostDraft(caption="c", narration=f"{TWENTY_WORDS} word")
    short = PostDraft(caption="c", narration=TWENTY_WORDS)
    fakes = setup(EMBODIED, long, short)
    result = run(EMBODIED, fakes)
    assert (result.status, result.context.retries) == ("submitted", 0)
    assert (
        "narration has 21 words, but at most 20 fit in 8 seconds"
        in (fakes.llm.prompts(PostDraft)[1])
    )
    [spec] = fakes.media.specs
    assert (spec.narration_script, spec.duration_s) == (TWENTY_WORDS, 8)


@pytest.mark.parametrize(
    "persona", [EMBODIED, PARTIAL, FACELESS_WITH_VOICE], ids=lambda p: p.core.archetype
)
def test_the_voice_always_comes_from_the_persona(persona: Persona) -> None:
    fakes = setup(persona, PostDraft(caption="c", narration="Hello.", duration_s=5))
    run(persona, fakes)
    [spec] = fakes.media.specs
    assert spec.voice == persona.module.voice
    assert spec.voice is not None and spec.voice.voice_id == VOICE["voice_id"]
    assert (spec.audio, spec.narration_script, spec.duration_s) == (
        "narration",
        "Hello.",
        5,
    )


def test_no_model_output_can_set_a_voice_duration_or_reference_image() -> None:
    assert set(VisualSpec.model_fields) == {"prompt", "negative_prompt", "aspect_ratio"}
    assert "voice" not in str(PostDraft.model_json_schema()["properties"].keys())


def test_faceless_personas_without_a_voice_only_have_music_or_ambient_sound() -> None:
    narrated = PostDraft(caption="c", narration="Hello.")
    fakes = setup(FACELESS, narrated, DRAFT)
    run(FACELESS, fakes)
    first, second = fakes.llm.prompts(PostDraft)
    assert "This persona has no voice" in first
    assert "this persona has no voice: narration must be null" in second
    [spec] = fakes.media.specs
    assert (spec.audio, spec.voice, spec.narration_script) == ("ambient", None, None)
    assert AMBIENT_AUDIO in spec.prompt


def test_a_faceless_video_without_narration_is_ambient_even_with_a_voice() -> None:
    fakes = setup(FACELESS_WITH_VOICE)
    assert FACELESS_WITH_VOICE.module.voice is not None
    run(FACELESS_WITH_VOICE, fakes)
    assert "It can be null (music only)" in fakes.llm.prompts(PostDraft)[0]
    [spec] = fakes.media.specs
    assert (spec.audio, spec.voice) == ("ambient", None)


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
    image = plan().model_copy(update={"format": "image"})
    fakes = setup(FACELESS, image)
    run(FACELESS, fakes)
    [spec] = fakes.media.specs
    assert spec.media_type == "image"
    assert spec.audio is spec.duration_s is spec.narration_script is None
    assert AMBIENT_AUDIO not in spec.prompt


def test_a_spec_outside_the_providers_limits_never_reaches_it() -> None:
    """E.g. a draft written before the limits changed."""
    fakes = setup(FACELESS)
    ctx = PipelineContext(
        persona=FACELESS,
        plan=plan(),
        draft=PostDraft(caption="c", duration_s=30),
    )
    with pytest.raises(StepFailed, match="30 s is outside kling-omni's limits"):
        asyncio.run(WriteSpec(fakes.deps).run(ctx))


def test_reflection_still_runs_once() -> None:
    fakes = setup(FACELESS, text_critique("replan"), text_critique())
    run(FACELESS, fakes)
    assert fakes.llm.count(Reflection) == 1


# --- What may be sent to Langfuse (ADR 0025) ---


@pytest.mark.parametrize("persona", [FACELESS_KNOWLEDGE, EMBODIED, PARTIAL])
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
    assert comment in given["Reflect"] and remembered in given["Plan"]
    expected = CONTENT_STEPS - (set() if persona.knowledge else {"FactCheck"})
    assert expected <= set(given)  # every step that may send content did run
    leaked = {
        c.step
        for c in fakes.llm.calls
        if c.step in CONTENT_STEPS and (comment in c.prompt or remembered in c.prompt)
    }
    assert not leaked
