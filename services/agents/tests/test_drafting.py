"""Rules on drafts, quotes and fact checks, and the provider limits behind them."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from genai_social.agents.media_limits import VideoLimits, load_video_limits
from genai_social.agents.schemas.drafting import (
    PAGES_KEY,
    QUOTE_COUNT_KEY,
    RULES_KEY,
    DraftRules,
    FactCheck,
    MediaCritique,
    PostCritique,
    PostDraft,
    SourcedNotes,
    TextCritique,
)
from genai_social.agents.schemas.loop import GenerationSpec, MediaType
from tests.helpers import spoken, text_critique

LIMITS = VideoLimits(
    provider="a-range",
    min_duration_s=3,
    max_duration_s=15,
    default_duration_s=8,
    words_per_second=2.5,
)
"""A provider with a range of lengths, to test the rules."""


def words(count: int) -> str:
    return spoken(count)


# --- Limits ---


def test_the_limits_are_25_seconds_in_7_or_8_short_shots() -> None:
    limits = load_video_limits()
    assert (
        limits
        == VideoLimits(
            provider="kling-v4",
            min_duration_s=25,
            max_duration_s=25,
            default_duration_s=25,
            words_per_second=3.2,
            speech_share_max=1.0,
            speech_share_min=0.75,
            min_silent_shots=0,
            min_shots=7,
            max_shots=8,
            min_shot_s=2,
            max_shot_s=4,
            silent_shot_max_s=4,
            delivery=limits.delivery,  # the wording is config/media.toml's, tested with Kling's prompt
        )
    )
    assert "fast" in limits.delivery
    assert [limits.allows(s) for s in (15, 25, 26)] == [False, True, False]
    assert limits.max_words(25) == 80  # about 80 spoken words


def test_another_config_can_be_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "media.toml"
    values = LIMITS.model_dump() | {"max_duration_s": 10}
    path.write_text(
        "[video]\n" + "\n".join(f"{k} = {json.dumps(v)}" for k, v in values.items())
    )
    monkeypatch.setenv("GENAI_MEDIA_LIMITS", str(path))
    assert load_video_limits().max_duration_s == 10


@pytest.mark.parametrize("default", [2, 16])
def test_the_default_duration_must_be_allowed(default: float) -> None:
    with pytest.raises(ValidationError, match="min <= default <= max"):
        VideoLimits.model_validate(
            LIMITS.model_dump() | {"default_duration_s": default}
        )


# --- Drafts ---


def draft(
    format: MediaType = "video", has_voice: bool = True, **fields: Any
) -> PostDraft:
    rules = DraftRules(format, has_voice, LIMITS)
    return PostDraft.model_validate(
        {"caption": "c"} | fields, context={RULES_KEY: rules}
    )


@pytest.mark.parametrize(
    ("duration", "most"), [(None, 12), (3, 4), (8, 12), (15, 24)], ids=str
)
def test_narration_must_fit_the_duration(duration: float | None, most: int) -> None:
    """Speech fills at most 60% of a video, at 2.7 words a second (ADR 0046)."""
    draft(narration=words(most), duration_s=duration)
    with pytest.raises(
        ValidationError, match=f"{most + 1} words, but speech may fill at most 60%"
    ):
        draft(narration=words(most + 1), duration_s=duration)


def test_the_speech_rule_asks_for_a_silent_shot_once_there_are_shots() -> None:
    assert LIMITS.speech_problems(10, 4, 1, 25) == []
    assert LIMITS.speech_problems(0, 4, 0, 25) == []  # nobody speaks: music only anyway
    [problem] = LIMITS.speech_problems(10, 4, 0, 25)
    assert "at least 1 shot must have no speech" in problem
    [too_long] = LIMITS.speech_problems(41, 0, 0, 25)
    assert "41 words are spoken" in too_long and "40 words" in too_long


@pytest.mark.parametrize("duration", [0, 2.9, 15.1, 30])
def test_durations_must_be_between_3_and_15_seconds(duration: float) -> None:
    with pytest.raises(ValidationError, match="between 3 and 15 seconds"):
        draft(duration_s=duration)


def test_narration_needs_a_voice_and_words() -> None:
    with pytest.raises(ValidationError, match="has no voice"):
        draft(has_voice=False, narration="Hello.")
    with pytest.raises(ValidationError, match="narration is empty"):
        draft(narration="  ")
    assert draft(has_voice=False).narration is None


@pytest.mark.parametrize("field", [{"narration": "Hi."}, {"duration_s": 8}])
def test_images_have_no_narration_or_duration(field: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="an image has no narration"):
        draft(format="image", **field)
    assert draft(format="image").caption == "c"


# --- Quotes ---

URL = "https://nasa.gov/webb"
TEXT = "Webb’s “first clear evidence”\nfor carbon dioxide – on a  distant planet."


def notes(quote: str, url: str = URL) -> SourcedNotes:
    return SourcedNotes.model_validate(
        {"quotes": [{"quote": quote, "url": url}]}, context={PAGES_KEY: {URL: TEXT}}
    )


@pytest.mark.parametrize(
    "quote",
    [
        "first clear evidence”\nfor carbon dioxide",
        'Webb\'s "first clear evidence" for carbon dioxide - on a distant planet.',
    ],
    ids=["exact", "other quotes, dashes and spaces"],
)
def test_quotes_are_found_whatever_their_typography(quote: str) -> None:
    assert notes(quote).quotes[0].quote == quote


@pytest.mark.parametrize(
    "quote",
    [
        "first definitive evidence for carbon dioxide",
        "first clear evidence ... on a distant planet",
        "FIRST CLEAR EVIDENCE for carbon dioxide",
    ],
    ids=["changed", "cut", "case"],
)
def test_quotes_that_are_not_in_the_page_are_rejected(quote: str) -> None:
    with pytest.raises(ValidationError, match="quote 1 is not in https://nasa.gov"):
        notes(quote)


def test_quotes_must_come_from_a_fetched_page() -> None:
    with pytest.raises(ValidationError, match="was not fetched"):
        notes("first clear evidence", url="https://nasa.gov/other")


# --- Fact checks ---


def check(*claims: dict[str, Any], quotes: int = 2) -> FactCheck:
    return FactCheck.model_validate(
        {"claims": claims}, context={QUOTE_COUNT_KEY: quotes}
    )


def test_one_unsupported_claim_fails_the_check() -> None:
    good = {"claim": "a", "supported": True, "quote_numbers": [2]}
    bad = {"claim": "b", "supported": False, "problem": "not quoted"}
    assert check(good).issues == ()
    assert check(good, bad).issues == ("'b': not quoted",)


@pytest.mark.parametrize(
    ("claim", "error"),
    [
        ({"supported": True}, "must name the quotes"),
        ({"supported": True, "quote_numbers": [3]}, r"no quotes \[3\]: only 1 to 2"),
        ({"supported": True, "quote_numbers": [0]}, r"no quotes \[0\]"),
        ({"supported": False}, "must say what the problem is"),
    ],
)
def test_every_verdict_needs_evidence(claim: dict[str, Any], error: str) -> None:
    with pytest.raises(ValidationError, match=error):
        check({"claim": "a"} | claim)


def test_a_check_of_nothing_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least 1 item"):
        check()


# --- Critiques and recorded payloads ---


@pytest.mark.parametrize(
    ("model", "scores"),
    [
        (TextCritique, {"persona_fit": 1, "plan_adherence": 1}),
        (MediaCritique, {"quality": 1, "spec_adherence": 1}),
    ],
)
def test_critiques_must_be_consistent(
    model: type[BaseModel], scores: dict[str, float]
) -> None:
    for verdict, error in (
        ({"passed": True, "action": "drop"}, "exactly when passed"),
        ({"passed": False, "action": "accept"}, "exactly when passed"),
        ({"passed": False, "action": "drop"}, "at least one issue"),
    ):
        with pytest.raises(ValidationError, match=error):
            model.model_validate(scores | verdict)


def test_recorded_payloads_decode_without_the_rules_of_their_run() -> None:
    """Temporal decodes them without a validation context, and limits can change."""
    PostDraft.model_validate({"caption": "c", "narration": words(99), "duration_s": 60})
    SourcedNotes.model_validate({"quotes": [{"quote": "x" * 20, "url": "gone"}]})
    FactCheck.model_validate(
        {"claims": [{"claim": "a", "supported": True, "quote_numbers": [99]}]}
    )
    # Specs from before the 15 s limit, like the first real post's.
    old = GenerationSpec(media_type="video", prompt="p", duration_s=30)
    assert old.audio is None
    critique = PostCritique(text=text_critique())
    assert PostCritique.model_validate(critique.model_dump(mode="json")) == critique


# --- First-try drafts (engine bench, 2026-12-18) ---


def test_an_okay_so_opener_is_taken_off_instead_of_asking_again() -> None:
    from genai_social.agents.reasoning.style import without_okay_so

    assert without_okay_so("Okay so the shelf is still up.") == "The shelf is still up."
    assert without_okay_so("ok, so, I did it.") == "I did it."
    assert (
        without_okay_so("Okay so") == "Okay so"
    )  # nothing left: the check still says why
    assert without_okay_so("So okay, fine.") == "So okay, fine."
    draft = PostDraft(caption="Okay so we won.", narration="OK so I finally fixed it.")
    assert (draft.caption, draft.narration) == ("We won.", "I finally fixed it.")


def test_a_short_reaction_after_the_first_sentence_is_said_not_refused() -> None:
    from genai_social.agents.script import script_problems

    said = "I dropped the mug in the middle of the demo. Honestly, fair enough."
    assert script_problems(said, max_words=40, linked=False) == []
    assert script_problems("Honestly, fair enough. I dropped it.", linked=False)
