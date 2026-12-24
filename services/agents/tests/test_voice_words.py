"""Every voice is fast and engaging (ADR 0052): what reaches a prompt never asks for a low,
slow or calm one."""

import re
from pathlib import Path

import pytest

from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.steps import persona_system_prompt
from genai_social.agents.voice_words import energetic, lively
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.fakes import FakeVoiceDesigner
from tests.factories import embodied_module, make_persona
from tests.spawn_helpers import Lab, form, run

DULL = re.compile(
    r"\b(low|lower|slow\w*|calm\w*|sleepy|relaxed|whisper\w*|unhurried|moderate\w*|"
    r"steadily|gentle|quiet|laid-back|pauses|monotone)\b",
    re.IGNORECASE,
)


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        (
            "low, calm, unhurried, with a Scottish accent",
            "deep, with a Scottish accent",
        ),
        ("Soft and poetic", "Soft and poetic"),
        ("a very slow and sleepy drawl", ""),
        ("speaks slowly", ""),
        ("calm and warm, mid-low pitch", "warm, mid-deep pitch"),
        (
            "Male, relaxed and warm, slightly husky, lots of easy pauses. Never rushed.",
            "Male, warm, slightly husky",
        ),
        ("bright, quick, laughs at herself", "bright, quick, laughs at herself"),
    ],
)
def test_the_dull_words_go_and_timbre_and_accent_stay(said: str, kept: str) -> None:
    assert energetic(said) == kept
    assert energetic(energetic(said)) == kept


def test_no_delivery_in_the_config_asks_for_a_dull_voice() -> None:
    voice = load_spawn_config().voice
    said = [
        voice.default_pace,
        voice.steady,
        load_video_limits().delivery,
        *voice.clip.deliveries,
    ]
    assert [text for text in said if DULL.search(text)] == []
    assert all("fast" in d for d in voice.clip.deliveries)
    assert len(set(voice.clip.deliveries)) == voice.clip.tries == 3


def test_the_line_of_a_clip_is_long_enough_for_a_fast_voice() -> None:
    clip = load_spawn_config().voice.clip
    words = len(clip.fallback_line.split())
    slowest, fastest = clip.words_per_s
    assert clip.line_min_words <= words <= clip.line_max_words
    assert (
        clip.line_min_words / fastest >= clip.min_speech_s >= 5.5
    )  # create-voice: 5 s
    assert clip.line_max_words / slowest <= clip.seconds


def test_a_slow_low_form_keeps_its_timbre_and_accent_and_gets_energy(
    tmp_path: Path,
) -> None:
    made = Lab(tmp_path)
    asked = form(voice="low, slow and calm, husky, with an Irish accent")
    spawn = run(made.spawner.new(asked))
    voices = FakeVoiceDesigner(made.store.folder(spawn.run_id))
    made.spawner.designer = lambda run_id: voices
    run(made.spawner.voices(spawn))
    [(prompt, _, _)] = voices.asked
    assert "deep" in prompt and "husky" in prompt and "Irish accent" in prompt
    assert load_spawn_config().voice.default_pace in prompt
    assert not DULL.search(prompt)
    assert spawn.persona.module.spoken_style == "quick and bright"  # the draft's


def test_a_post_prompt_never_quotes_a_dull_voice() -> None:
    base = make_persona(embodied_module())
    voice = base.module.voice.model_copy(
        update={"voice_description": "calm, low and slow", "speaking_pace": "slow"}
    )
    module = base.module.model_copy(update={"voice": voice})
    prompt = persona_system_prompt(base.model_copy(update={"module": module}))
    assert '"voice_description":"deep"' in prompt
    assert '"speaking_pace":"fast"' in prompt


def test_a_posts_voice_is_always_fast_and_its_file_is_kept() -> None:
    base = make_persona(embodied_module())
    slow = base.module.voice.model_copy(
        update={
            "voice_description": "Low, calm and slightly amused",
            "speaking_pace": "slow",
        }
    )
    used = lively(slow)
    assert used.speaking_pace == "fast" and "calm" not in used.voice_description
    assert used.voice_id == slow.voice_id and used.clip == slow.clip
    assert slow.speaking_pace == "slow"
    dull = slow.model_copy(update={"voice_description": "calm and slow"})
    assert lively(dull).voice_description == "bright and lively"


def test_the_text_critique_never_sees_the_voice_id_or_the_paths() -> None:
    from genai_social.agents.reasoning.drafting_steps import _spec_json
    from tests.helpers import spec

    seen = _spec_json(spec(reference_images=()))
    assert "llm-picked-voice" not in seen and '"voice_id"' not in seen
    assert '"clip"' not in seen and '"reference_images"' not in seen
    assert '"speaking_pace"' in seen
