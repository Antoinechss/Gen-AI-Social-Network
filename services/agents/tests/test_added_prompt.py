"""The text code adds to prompts must leave enough room for the visuals (issue 39)."""

from pathlib import Path
from typing import Any, get_args

import pytest

from genai_social.agents.media_limits import NARRATION_CHARS, load_video_limits
from genai_social.agents.reasoning.added_prompt import (
    added_prompt,
    added_prompt_problem,
)
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.drafting_steps import AMBIENT_AUDIO
from genai_social.agents.schemas.drafting import VisualSpec
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona
from genai_social.media.client import Asset
from genai_social.media.config import ProviderName, load_media_config
from tests.factories import VOICE, embodied_module, make_persona
from tests.helpers import (
    EMBODIED,
    SPOKEN_LINE,
    VISUAL,
    run,
    setup,
)
from tests.media_fakes import FakeProvider, MediaLab

LIMITS = load_video_limits()


def embodied(added: int) -> Persona:
    """A photoreal persona whose text has exactly `added` characters."""

    def make(description: str) -> Persona:
        module = embodied_module(
            art_style="photoreal", character_description=description
        )
        return make_persona(module)

    return make("x" * (added - len(added_prompt(make("")))))


def test_the_limit_is_the_lowest_of_the_providers() -> None:
    providers: tuple[ProviderName, ...] = get_args(ProviderName)
    lowest = min(load_media_config(p).provider.max_prompt_chars for p in providers)
    assert lowest == LIMITS.max_prompt_chars
    assert (LIMITS.max_added_chars, LIMITS.min_visual_chars) == (1300, 500)


def test_long_text_lowers_the_limit_on_the_visuals() -> None:
    assert LIMITS.visual_chars(0, 0) == 1200
    assert LIMITS.visual_chars(1100, 0) == 1200
    assert LIMITS.visual_chars(1101, 0) == 1199
    assert LIMITS.visual_chars(LIMITS.max_added_chars, NARRATION_CHARS) == 500


def test_the_text_is_what_the_pipeline_adds() -> None:
    fakes = setup(EMBODIED)
    assert run(EMBODIED, fakes).status == "submitted"
    assert added_prompt(EMBODIED) in fakes.media.specs[0].prompt


def test_a_persona_at_the_limit_can_post_and_the_model_is_told_its_limit() -> None:
    persona = embodied(LIMITS.max_added_chars)
    assert len(added_prompt(persona)) == LIMITS.max_added_chars
    assert added_prompt_problem(persona, LIMITS) is None
    fakes = setup(persona)
    assert run(persona, fakes).status == "submitted"
    narration = len(SPOKEN_LINE)
    most = LIMITS.visual_chars(LIMITS.max_added_chars, narration)
    [prompt] = fakes.llm.prompts(VisualSpec)
    assert f"at most {most} characters together" in prompt
    assert f"aim for {most * 70 // 100} " in prompt  # models overshoot


def test_a_post_video_is_told_the_shot_rules_with_no_cafe_example() -> None:
    import re

    from genai_social.agents.shot_rules import SHOT_RULES_POST, SHOT_VARIETY

    fakes = setup(EMBODIED)
    assert run(EMBODIED, fakes).status == "submitted"
    [prompt] = fakes.llm.prompts(VisualSpec)
    assert SHOT_VARIETY in prompt and SHOT_RULES_POST in prompt
    assert "what it rests on" in prompt
    assert not re.search(r"cafe|coffee|latte|espresso", prompt, re.IGNORECASE)


def test_visuals_over_their_limit_are_sent_back() -> None:
    persona = embodied(LIMITS.max_added_chars)
    most = LIMITS.visual_chars(LIMITS.max_added_chars, len(SPOKEN_LINE))
    shots = sum(len(s.prompt) for s in VISUAL.shots)  # the shots count too
    # A video's setting is short now: it's the negative prompt that uses the room.
    room = most - shots - len(VISUAL.prompt)
    long = VisualSpec(
        prompt=VISUAL.prompt, negative_prompt="n" * (room + 1), shots=VISUAL.shots
    )
    fits = VisualSpec(
        prompt=VISUAL.prompt, negative_prompt="n" * room, shots=VISUAL.shots
    )
    fakes = setup(persona, long, fits)
    assert run(persona, fakes).status == "submitted"
    assert fakes.media.specs[0].negative_prompt == fits.negative_prompt
    assert fakes.llm.count(VisualSpec) == 2


def test_a_persona_over_the_limit_fails_before_any_paid_call() -> None:
    persona = embodied(LIMITS.max_added_chars + 1)
    fakes = setup(persona)
    with pytest.raises(StepFailed, match="at most 1300 fit: shorten it by"):
        run(persona, fakes)
    assert fakes.llm.calls == [] and fakes.media.specs == []


@pytest.mark.parametrize(
    ("provider", "changes"),
    [
        ("fal", {"media_type": "image"}),
        ("fal", {"audio": "ambient"}),
        ("fal", {"audio": "narration", "narration_script": "n", "voice": VOICE}),
        ("replicate", {"audio": "ambient"}),
    ],
)
def test_the_longest_prompts_fit_every_provider(
    provider: ProviderName, changes: dict[str, Any], tmp_path: Path
) -> None:
    persona = embodied(LIMITS.max_added_chars)
    if narrated := "narration_script" in changes:
        changes = changes | {"narration_script": "n" * NARRATION_CHARS}
    narration = NARRATION_CHARS if narrated else 0
    visual = LIMITS.visual_chars(LIMITS.max_added_chars, narration)
    prompt = "v" * (visual - 100)
    if changes.get("audio") == "ambient":
        prompt += f"\n{AMBIENT_AUDIO}"
    fields: dict[str, Any] = {"media_type": "video"} | changes
    if fields["media_type"] == "video":
        fields["duration_s"] = 30
    spec = GenerationSpec.model_validate(
        fields
        | {
            "prompt": f"{prompt}\n{added_prompt(persona)}",
            "negative_prompt": "a" * 100,
        }
    )
    references = [Asset(Path(f"{n}.png"), b"x") for n in range(5)]
    client = MediaLab(tmp_path, persona, FakeProvider(), provider).client
    request = client._build(spec, references, "0" if narrated else None)
    assert len(request.body["prompt"]) <= LIMITS.max_prompt_chars
    client._check(request)
