"""What a genial says in a video: one monologue of complete, linked sentences, checked before any
video is paid for, then spread over the speaking shots (ADR 0036, amended 2026-12-15)."""

import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from genai_social.agents.schemas.persona import Persona
from genai_social.agents.script import (
    first_name,
    script_checks,
    script_problems,
    sentences,
    spread,
)
from genai_social.agents.shot_rules import (
    SHOT_BODY,
    SHOT_VARIETY,
    posture_missing,
)
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.fakes import FAKE_SCRIPTS, FakeSpawnLLM
from genai_social.spawn.intro import DraftShot, IntroPlanDraft, with_script
from genai_social.spawn.script import (
    EXAMPLE,
    ScriptRejected,
    judge,
    system_for,
    verdict,
    write_monologue,
)
from tests.spawn_helpers import run

INTRO = load_spawn_config().intro
ANY_PERSONA = Persona.model_validate(
    json.loads(
        (
            Path(__file__).parent / "fixtures" / "personas" / "livia_explores.json"
        ).read_text()
    )
)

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
    assert any("fragment" in p or "too short" in p for p in problems)


def test_the_check_names_what_to_fix() -> None:
    problems = script_problems("To get lost in Lisbon. To find a bakery.", max_words=24)
    assert "starts with an infinitive" in problems[0]
    # the link between sentences is only a warning
    assert not any("not linked" in p for p in problems)
    assert any(
        c.name == "linked" and not c.ok and not c.blocking
        for c in script_checks("To get lost in Lisbon. To find a bakery.", max_words=24)
    )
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
    # an intro's monologue is a story: facts in any order are a warning there
    assert any(
        c.name == "linked" and not c.ok for c in script_checks(facts, max_words=24)
    )
    assert script_problems("Wrong tram, wrong city.", max_words=24, linked=False)


def test_the_script_is_spread_in_whole_sentences_in_order() -> None:
    script = FAKE_SCRIPTS[0]
    assert sentences(script) == [
        "Hey, I'm Livia.",
        "Just moved to Lisbon, trying to find a bakery that's open.",
        "I love the chaos, but I'm kind of lost.",
    ]
    assert spread(script, [5, 5]) == [
        "Hey, I'm Livia. Just moved to Lisbon, trying to find a bakery that's open.",
        "I love the chaos, but I'm kind of lost.",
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


def judged(text: str):  # type: ignore[no-untyped-def]
    return judge(text, INTRO)


def test_every_attempt_is_kept_with_its_text_its_words_and_each_verdict() -> None:
    attempt = judged(FRAGMENTS[0])
    assert not attempt.accepted and attempt.text == FRAGMENTS[0]
    assert attempt.words == len(FRAGMENTS[0].split())
    names = [c.name for c in attempt.checks]
    assert "words" in names and "sentence 1" in names  # passed checks are listed too
    assert any(c.ok for c in attempt.checks) and any(not c.ok for c in attempt.checks)
    assert "BAD" in verdict(attempt) and FRAGMENTS[0] in verdict(attempt)


def test_a_few_words_over_the_limit_are_tolerated_but_not_many() -> None:
    assert INTRO.max_spoken_words == 24 and INTRO.hard_max_words == 26

    def words_check(extra: int) -> tuple[int, bool]:
        text = (
            "Hey, I'm Livia. Just moved to Lisbon, trying to find a bakery. "
            "Honestly it was " + "really " * extra + "great."
        )
        attempt = judged(text)
        return attempt.words, next(c for c in attempt.checks if c.name == "words").ok

    assert words_check(8) == (24, True)
    assert words_check(10) == (26, True)  # the tolerance
    assert words_check(11) == (27, False)


def test_the_prompt_gives_the_limit_as_a_hard_number_aims_lower_and_shows_the_tone() -> (
    None
):
    system = system_for(INTRO)
    assert "HARD LIMIT: at most 24 words" in system
    assert "aim for 20" in system
    assert EXAMPLE in system
    assert "{" not in system.replace('{"scripts"', "")  # every placeholder was filled
    assert "at most one starts with 'Hey, I'm'" in system
    for step in (
        "first name",
        "situation",
        "what they want",
        "feeling or contradiction",
    ):
        assert (
            step in system.replace("their ", "").replace("(1) ", "") or step in system
        )


TEN = [  # hand-written: 5 a person would say, 5 that must not be spoken
    (True, "I lost my keys again. So I searched my whole flat twice. They were in my hand."),
    (True, "Everyone thinks New York never sleeps. Honestly, I just can't find a quiet bench. That's why I carry a tiny pillow."),
    (True, "I moved here with one suitcase. It had nothing but socks, and now I own a hundred plants. Funny how that goes."),
    (True, "Last week a pigeon stole my sandwich. I chased it for three blocks, but it was faster. Respect, honestly."),
    (True, "My grandmother taught me to bake. She never measured anything, so my cakes are always a surprise. Today's was a brick."),
    (False, "To get lost, to find new streets, to make friends, to eat well."),
    (False, "Walking through the city. Getting lost in Lisbon. Looking for coffee. Maps everywhere."),
    (False, "Coffee. Lisbon. Rain. Friends. Dreams."),
    (False, "Because I love the sea. Which makes me happy. Although the waves."),
    (False, "Exploring hidden alleys and tasting local food and meeting strangers who become friends along the way every single day without fail"),
]  # fmt: skip


@pytest.mark.parametrize(("good", "text"), TEN)
def test_ten_hand_written_scripts_five_good_five_bad(good: bool, text: str) -> None:
    attempt = judged(text)
    if attempt.words <= INTRO.hard_max_words:
        assert attempt.accepted is good, verdict(attempt)


def test_the_link_between_sentences_is_a_warning_not_a_blocker() -> None:
    """The first real run refused an answer for it: a word list can't see a link."""
    text = "The market opens at dawn. Cinnamon fills the street. Pigeons gather on the roof."
    attempt = judged(text)
    linked = next(c for c in attempt.checks if c.name == "linked")
    assert not linked.ok and not linked.blocking and attempt.accepted


def test_the_reference_passes_our_checks_with_its_dropped_i() -> None:
    """'Just moved to NYC' has no 'I': natural speech, accepted."""
    assert EXAMPLE.startswith("Hey, I'm Elias. Just moved to NYC")
    assert (
        script_problems(EXAMPLE, max_words=INTRO.max_spoken_words, name="Elias") == []
    )
    assert len(EXAMPLE.split()) <= INTRO.max_spoken_words


OPENINGS = [  # the openings vary: not every genial starts with "Hey, I'm"
    "Elias here. Just moved to NYC, and honestly I miss people. I want a life outside the office, but I'm scared to try.",
    "Ever moved to a city and felt invisible? I'm Elias, and I did. I want friends, not just coworkers, but I'm kind of shy.",
    "Okay, confession: I'm Elias, and I hate my commute. Just moved to NYC, trying to find a real life. Funny, I love it here anyway.",
]  # fmt: skip


@pytest.mark.parametrize("text", OPENINGS)
def test_varied_openings_pass(text: str) -> None:
    assert script_problems(text, max_words=INTRO.hard_max_words, name="Elias") == []


def test_the_first_name_must_be_in_the_script() -> None:
    nameless = "Just moved to NYC, trying to find a life outside the office. I love the vibe, but I'm kind of lonely."
    problems = script_problems(nameless, max_words=26, name="Elias")
    assert problems and "first name, Elias" in problems[0]
    assert script_problems(nameless, max_words=26) == []  # no name asked: posts, tests
    assert first_name("Elias Ward") == "Elias" and first_name("Livia") == "Livia"
    assert (
        script_problems("Hey, I'm Eliasz.", max_words=26, name="Elias") != []
    )  # a word


@pytest.mark.parametrize(
    "text",
    [
        "Hey, I'm Elias. New city. No friends. Big office. Lonely.",
        "I'm Elias. Moved. NYC. Office. Lonely.",
        "Elias. NYC. No friends. Big office. Quiet nights.",
    ],
)
def test_a_chain_of_disconnected_fragments_is_still_refused(text: str) -> None:
    problems = script_problems(text, max_words=26, name="Elias")
    assert problems, text


def test_one_scrap_is_fine_a_chain_is_not() -> None:
    assert (
        script_problems(
            "Elias here. Just moved to NYC and I'm kind of lost.",
            max_words=26,
            name="Elias",
        )
        == []
    )


def calls_of(llm: FakeSpawnLLM) -> int:
    return llm.calls.count("SpawnIntroScript")


def test_one_call_gives_three_candidates_and_the_first_that_passes_is_used() -> None:
    llm = FakeSpawnLLM()
    llm.scripts = [[FRAGMENTS[0], FAKE_SCRIPTS[1], FAKE_SCRIPTS[2]]]
    kept: list = []  # type: ignore[type-arg]
    text = run(write_monologue(llm, ANY_PERSONA, INTRO, kept))
    assert text == FAKE_SCRIPTS[1]  # the second, the first that passes
    assert calls_of(llm) == 1  # one call
    assert [a.accepted for a in kept] == [
        False,
        True,
        True,
    ]  # all three judged and kept
    assert kept[0].text == FRAGMENTS[0] and {a.call for a in kept} == {1}


def test_the_model_is_asked_again_only_when_all_three_fail_with_the_reasons() -> None:
    llm = FakeSpawnLLM()
    seen: list[str] = []
    original = llm.generate_for

    async def spy(**kwargs):  # type: ignore[no-untyped-def]
        seen.append(kwargs["prompt"])
        return await original(**kwargs)

    llm.generate_for = spy  # type: ignore[method-assign]
    llm.scripts = [list(FRAGMENTS[:3]), [FRAGMENTS[3], FAKE_SCRIPTS[0]]]
    kept: list = []  # type: ignore[type-arg]
    text = run(write_monologue(llm, ANY_PERSONA, INTRO, kept))
    assert text == FAKE_SCRIPTS[0] and calls_of(llm) == 2
    assert "refused" not in seen[0] and FRAGMENTS[0] in seen[1] and "refused" in seen[1]
    assert [a.call for a in kept] == [1, 1, 1, 2, 2]


def test_when_every_candidate_of_every_call_is_refused_it_stops_and_keeps_all_the_texts() -> (
    None
):
    llm = FakeSpawnLLM()
    llm.scripts = [list(FRAGMENTS[:3]), list(FRAGMENTS[:3]), list(FRAGMENTS[:3])]
    kept: list = []  # type: ignore[type-arg]
    with pytest.raises(ScriptRejected) as stopped:
        run(write_monologue(llm, ANY_PERSONA, INTRO, kept))
    assert calls_of(llm) == INTRO.script_attempts == 3  # never a fourth call
    assert len(kept) == 9 and len(stopped.value.attempts) == 9
    assert [a.text for a in kept[:3]] == list(FRAGMENTS[:3])


def draft(speaks: tuple[bool, ...], lengths: tuple[int, ...]) -> IntroPlanDraft:
    return IntroPlanDraft(
        setting="a street",
        shots=tuple(
            DraftShot(
                prompt=(
                    f"shot {n}, walking and speaking to the camera"
                    if n == 1
                    else f"shot {n}, sitting on a step, feet on the pavement"
                ),
                speaks=s,
                duration_s=d,
            )
            for n, (s, d) in enumerate(zip(speaks, lengths, strict=True), start=1)
        ),
    )


def test_the_opening_line_is_said_to_the_camera_in_the_first_shot() -> None:
    context = {"intro": INTRO, "script": FAKE_SCRIPTS[0]}
    late = draft((False, True, False), (5, 5, 5))
    with pytest.raises(ValidationError, match="first shot must speak"):
        IntroPlanDraft.model_validate(late.model_dump(), context=context)
    shots = [s.model_dump() for s in draft((True, True, False), (5, 5, 5)).shots]
    shots[0]["prompt"] = "standing in the street, a wide shot"
    with pytest.raises(ValidationError, match="to the camera"):
        IntroPlanDraft.model_validate(
            {"setting": "a street", "shots": shots}, context=context
        )


def test_the_plan_prompt_wants_everyday_life_not_a_static_talking_head() -> None:
    from genai_social.spawn.intro import system_for as plan_system

    text = plan_system(INTRO, silent=False)
    assert "not a static talking head" in text and "camera" in text
    assert not re.search(r"cafe|coffee|café|latte|espresso", text, re.IGNORECASE)
    assert (
        SHOT_VARIETY in text and SHOT_BODY in text
    )  # one prop or place per video, the body


def test_a_shot_must_say_where_the_body_is_and_what_it_rests_on() -> None:
    context = {"intro": INTRO, "script": FAKE_SCRIPTS[0]}
    base = draft((True, True, False), (5, 5, 5)).model_dump()
    base["shots"][1]["prompt"] = "a relaxed close-up with a calm expression"
    with pytest.raises(
        ValidationError, match="shot 2 doesn't say where the character's body"
    ):
        IntroPlanDraft.model_validate(base, context=context)
    base["shots"][1]["prompt"] = "sitting on the sofa, feet on the floor"
    IntroPlanDraft.model_validate(base, context=context)
    for pose in (
        "sitting on the sofa, feet on the floor",
        "Standing at a window, one hand on the sill",
        "walking along a pavement",
        "leaning against a wall",
        "lying on the grass",
    ):
        assert not posture_missing(pose)
    assert posture_missing("relaxing at home")
    assert posture_missing("a close-up with a calm expression")
    assert "feet on the floor" in SHOT_BODY and "different" in SHOT_VARIETY.lower()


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


def test_a_title_or_a_number_ends_no_sentence() -> None:
    text = "Mrs. Alvarez told me the bus left at 7.30 and Mr. Kowalski laughed."
    assert sentences(text) == [text]
    assert len(sentences("I went to St. Ouen. Nobody was there!")) == 2


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "She rang at 6 a.m. and said, an hour, and don't stop. I said yes.",
            ["She rang at 6 a.m. and said, an hour, and don't stop.", "I said yes."],
        ),
        ("At 6 a.m. Odile knocked. I hid.", ["At 6 a.m. Odile knocked.", "I hid."]),
        (
            "We were still there at 2 p.m. Then Odile left.",
            ["We were still there at 2 p.m.", "Then Odile left."],
        ),
        (
            "It sold in the U.S. first. I cried.",
            ["It sold in the U.S. first.", "I cried."],
        ),
        ("It went to plan B. So I left.", ["It went to plan B.", "So I left."]),
    ],
)
def test_an_abbreviation_does_not_end_a_sentence(
    text: str, expected: list[str]
) -> None:
    # a post was dropped for "m.", read as a sentence, on all three tries
    assert sentences(text) == expected
