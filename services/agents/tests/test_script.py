"""What a genial says in a video: one monologue of complete, linked sentences, checked before any
video is paid for, then spread over the speaking shots (ADR 0036, amended 2026-12-15)."""

import pytest
from pydantic import ValidationError

from genai_social.agents.script import script_problems, sentences, spread
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.fakes import FAKE_SCRIPTS
from genai_social.spawn.intro import DraftShot, IntroPlanDraft, with_script
from genai_social.spawn.script import Monologue

INTRO = load_spawn_config().intro

GOOD = [
    *FAKE_SCRIPTS,
    "Okay, so I got lost in Lisbon. The bakery was open, and it was packed. It was the best mistake ever.",
    "Honestly, my backpack weighs more than I do. I packed it anyway, so now I feel it.",
]
FRAGMENTS = [
    "To get lost in Lisbon. To find a bakery. To eat a pastry.",
    "Getting lost. Wrong tram, wrong city. Always the wrong way.",
    "Lost again. Pastry. Lisbon rain.",
    "Wrong tram, wrong city. Always the wrong way.",
    "Walking in the rain. Looking for the bakery. Finding the goat.",
]


@pytest.mark.parametrize("text", GOOD)
def test_a_monologue_of_linked_sentences_passes(text: str) -> None:
    assert script_problems(text, max_words=INTRO.max_spoken_words) == [], text


@pytest.mark.parametrize("text", FRAGMENTS)
def test_fragments_are_refused_with_the_reason(text: str) -> None:
    problems = script_problems(text, max_words=INTRO.max_spoken_words)
    assert problems
    assert any(
        "fragment" in p or "too short" in p or "not linked" in p for p in problems
    )


def test_the_check_names_what_to_fix() -> None:
    problems = script_problems("To get lost in Lisbon. To find a bakery.", max_words=24)
    assert "starts with an infinitive" in problems[0]
    assert any("not linked" in p for p in problems)
    assert (
        script_problems("I love it. " * 20, max_words=24)[0] == "60 words, at most 24"
    )
    assert (
        "one long sentence"
        in script_problems(
            "I went to the old bakery near the river and I bought way too many pastries",
            max_words=40,
        )[0]
    )
    assert script_problems("", max_words=24) == ["the script is empty"]


def test_a_sentence_in_the_middle_of_nowhere_is_still_a_sentence_if_it_has_a_subject() -> (
    None
):
    assert (
        script_problems(
            "So now I just call it brunch. Honestly, it works.", max_words=24
        )
        == []
    )
    assert (
        script_problems(
            "Lentils pack plenty of protein. They are cheap too.", max_words=24
        )
        == []
    )


def test_posts_are_not_asked_to_be_a_story() -> None:
    """A post's narration may be facts in any order: only fragments are refused."""
    facts = "Lentils pack plenty of protein. Beans bring the fibre."
    assert script_problems(facts, max_words=24, linked=False) == []
    assert script_problems(facts, max_words=24)  # an intro's monologue must follow
    assert script_problems("Wrong tram, wrong city.", max_words=24, linked=False)


def test_the_script_is_spread_in_whole_sentences_in_order() -> None:
    script = FAKE_SCRIPTS[0]
    assert sentences(script) == [
        "I took the wrong tram again.",
        "It was packed, so I stayed on anyway.",
        "Honestly, it was the best ride of my week.",
    ]
    assert spread(script, [5, 5]) == [
        "I took the wrong tram again. It was packed, so I stayed on anyway.",
        "Honestly, it was the best ride of my week.",
    ]
    assert spread(script, [5, 5, 5]) == sentences(script)  # one each
    assert spread("I am here today.", [5, 5]) == [
        "I am here today.",
        "",
    ]  # fewer than shots
    assert spread(script, []) == []
    for lengths in ([2, 8], [8, 2], [3, 3, 3, 3]):
        spoken = spread(script, [float(n) for n in lengths])
        assert " ".join(p for p in spoken if p) == script  # nothing lost or reordered


def test_the_monologue_the_model_writes_is_checked_against_the_budget() -> None:
    context = {"intro": INTRO}
    assert Monologue.model_validate({"text": FAKE_SCRIPTS[0]}, context=context)
    with pytest.raises(ValidationError, match="fragment"):
        Monologue.model_validate({"text": FRAGMENTS[0]}, context=context)
    with pytest.raises(ValidationError, match="words, at most"):
        Monologue.model_validate(
            {"text": GOOD[3] + " " + GOOD[4] + " " + GOOD[0]}, context=context
        )


def draft(speaks: tuple[bool, ...], lengths: tuple[int, ...]) -> IntroPlanDraft:
    return IntroPlanDraft(
        setting="a street",
        shots=tuple(
            DraftShot(prompt=f"shot {n}", speaks=s, duration_s=d)
            for n, (s, d) in enumerate(zip(speaks, lengths, strict=True), start=1)
        ),
    )


def test_the_plan_only_says_which_shots_speak_and_code_puts_the_words_in_them() -> None:
    plan = draft((True, True, False), (5, 5, 5))
    made = with_script(plan, FAKE_SCRIPTS[1])
    assert [bool(s.says) for s in made.shots] == [True, True, False]
    assert " ".join(s.says for s in made.shots).strip() == FAKE_SCRIPTS[1]
    assert sum(s.duration_s for s in made.shots) == 15
    silent = with_script(plan, "")
    assert all(s.says == "" for s in silent.shots)


def test_a_plan_is_checked_for_a_silent_shot_and_for_speech_when_there_is_no_script() -> (
    None
):
    with_words = {"intro": INTRO, "script": FAKE_SCRIPTS[0]}
    IntroPlanDraft.model_validate(
        draft((True, True, False), (5, 5, 5)).model_dump(), context=with_words
    )
    with pytest.raises(ValidationError, match="no speech"):
        IntroPlanDraft.model_validate(
            draft((True, True, True), (5, 5, 5)).model_dump(), context=with_words
        )
    with pytest.raises(ValidationError, match="at least one shot must speak"):
        IntroPlanDraft.model_validate(
            draft((False, False, False), (5, 5, 5)).model_dump(), context=with_words
        )
    nobody = {"intro": INTRO, "script": ""}
    with pytest.raises(ValidationError, match="nobody speaks"):
        IntroPlanDraft.model_validate(
            draft((True, False, False), (5, 5, 5)).model_dump(), context=nobody
        )
    with pytest.raises(ValidationError, match="must last 15"):
        IntroPlanDraft.model_validate(
            draft((True, False, False), (5, 5, 4)).model_dump(), context=with_words
        )
