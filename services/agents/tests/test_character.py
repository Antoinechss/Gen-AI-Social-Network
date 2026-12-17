"""No caricatures (ADR 0054): a strong trait is a tendency, shows one at a time, is never
named; a word or an expression said too often is kept out of the next."""

import asyncio

from genai_social.agents.reasoning.character import CHARACTER_RULE, named_traits
from genai_social.agents.reasoning.repetition import overused, uses
from genai_social.agents.reasoning.steps import persona_system_prompt
from genai_social.spawn.expand import SYSTEM, PersonaDraft
from genai_social.spawn.voice_line import CLIP_SYSTEM, ONE_TRAIT
from tests.simulation import lab, lab_scenario
from tests.simulation.lab_form import load_form, written
from tests.simulation.lab_llm import RecordingLLM
from tests.simulation.lab_page import render
from tests.simulation.lab_run import LabSimulation
from tests.spawn_helpers import run

TRAITS = ("stubborn", "dramatic", "warm")


def test_a_trait_said_of_oneself_is_found() -> None:
    assert named_traits("I'm so stubborn about soup.", TRAITS) == ("stubborn",)
    assert named_traits("I am a very dramatic person", TRAITS) == ("dramatic",)
    assert named_traits("Being stubborn again", TRAITS) == ("stubborn",)
    assert named_traits("My warmness, honestly", TRAITS) == ("warm",)


def test_a_word_that_only_looks_like_a_trait_is_not_one() -> None:
    assert not named_traits("The soup is warm.", TRAITS)
    assert not named_traits("I'm making warm soup.", TRAITS)
    assert not named_traits("A dramatic sky over the roof.", TRAITS)


SOUP = (
    "Mamma mia, the soup pot again!",
    "I burned the soup and the neighbour laughed.",
    "Mamma mia, who took my ladle?",
    "Soup for the whole building tonight.",
    "Mamma mia, what a day at the market.",
)


def test_a_word_and_an_expression_said_too_often_are_banned() -> None:
    banned = overused(SOUP)
    assert "soup" in banned and "mamma mia" not in banned  # two words: its words are
    assert "mamma" in banned and "neighbour" not in banned
    assert uses("More soup, mamma!", banned) == tuple(
        w for w in banned if w in ("soup", "mamma")
    )


def test_an_expression_of_three_words_is_banned() -> None:
    lines = (
        "You won't believe this.",
        "Oh, you won't believe this!",
        "so: won't believe this",
    )
    assert "won't believe this" in overused(lines)


def test_names_and_the_subject_are_never_banned() -> None:
    lines = ("Juno at the soup stall in Porto.",) * 3
    banned = overused(lines, keep=("Juno", "Porto", "the soup competition"))
    assert "juno" not in banned and "porto" not in banned and "soup" not in banned
    assert "stall" in banned


def test_little_words_are_never_banned() -> None:
    assert not overused(("I think it is the one for me.",) * 5)


def test_the_system_prompt_has_the_rule_and_no_catchphrase_or_signature() -> None:
    juno = lab.load_persona("juno")
    persona = juno.model_copy(
        update={"core": juno.core.model_copy(update={"catchphrases": ("Mamma mia!",)})}
    )
    assert persona.module.kind == "embodied" and persona.module.signature_elements
    prompt = persona_system_prompt(persona)
    assert CHARACTER_RULE in prompt
    assert "catchphrases" not in prompt and "signature_elements" not in prompt
    for phrase in persona.core.catchphrases:
        assert phrase not in prompt


def test_the_file_is_softened_when_it_is_written_from_the_form() -> None:
    assert "never a caricature" in SYSTEM and "No catchphrase" in SYSTEM
    assert "two ordinary sides" in SYSTEM
    assert "signature_elements" not in PersonaDraft.model_fields
    assert "{character}" in CLIP_SYSTEM and "never named" in ONE_TRAIT


def test_the_lab_writes_a_caricatural_form_and_lives_five_days() -> None:
    brutus = load_form("brutus")
    assert "duck" in brutus.watch and "always" in brutus.form.personality.casefold()
    writer = RecordingLLM()
    persona = run(written(brutus, writer))
    assert persona.core.display_name == "Brutus" and persona.core.status == "active"
    assert persona.core.catchphrases == () and persona.module.kind == "embodied"
    assert persona.module.signature_elements == ()
    assert [call.step for call in writer.recorded] == ["SpawnExpand"]
    scenario = lab_scenario.load("tics")
    sim = LabSimulation(persona, scenario, llm=RecordingLLM())
    asyncio.run(sim.run())
    assert not sim.failures
    page = render(sim, [], form_watch=brutus.watch)
    for part in ("## Still a person?", "- duck: ", "Posts naming a trait: 0 of"):
        assert part in page


def test_a_word_of_the_niche_is_kept() -> None:
    juno = lab.load_persona("juno")
    lines = ("My neighbour wants the ladle back.",) * 3
    banned = overused(lines, keep=(juno.core.niche, *juno.core.sub_topics))
    assert "neighbour" not in banned and "ladle" in banned
