"""The intro plan's text limits: a model that goes a little over is cut at a word, not sent back
(a retry is a paid call: the first real plan was refused for 105 and 133 characters)."""

import pytest
from pydantic import ValidationError

from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.intro import (
    MAX_SETTING_CHARS,
    MAX_SHOT_CHARS,
    IntroPlan,
    fit,
    system_for,
)


def plan(setting: str, prompt: str) -> IntroPlan:
    return IntroPlan.model_validate(
        {
            "setting": setting,
            "shots": [{"prompt": prompt, "says": "", "duration_s": 15}],
        }
    )


def test_a_text_a_little_over_is_cut_at_the_last_whole_word() -> None:
    long_setting = (
        "a cramped tiled kitchen in an old Lisbon flat with morning light " * 2
    )
    assert MAX_SETTING_CHARS < len(long_setting) <= MAX_SETTING_CHARS * 1.6
    made = plan(long_setting, "Medium shot, " + "she hurries across the room " * 5)
    assert len(made.setting) <= MAX_SETTING_CHARS
    assert long_setting.startswith(made.setting)  # a prefix, ending on a word
    assert long_setting[len(made.setting)] == " "
    assert len(made.shots[0].prompt) <= MAX_SHOT_CHARS


def test_a_text_far_over_is_still_sent_back_to_the_model() -> None:
    with pytest.raises(ValidationError):
        plan("x " * MAX_SETTING_CHARS, "a shot")
    with pytest.raises(ValidationError):
        plan("a street", "walks " * 60)


def test_fit_leaves_what_fits_and_what_is_not_text() -> None:
    assert fit("a  street", 100) == "a street"  # only the spaces are tidied
    assert fit(None, 10) is None and fit(3, 10) == 3
    assert fit("x" * 150, 100) == "x" * 100  # no space to cut at: cut at the limit


def test_the_model_is_told_the_limits_in_numbers() -> None:
    text = system_for(load_spawn_config().intro, silent=False)
    assert (
        f"at most {MAX_SETTING_CHARS} characters" in text
        and str(MAX_SHOT_CHARS) in text
    )
