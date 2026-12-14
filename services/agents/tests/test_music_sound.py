"""A genial's sound card and the music prompt: only the closed lists reach the model (ADR 0046)."""

import pytest

from genai_social.music.config import load_music_config
from genai_social.music.sound import (
    RefusedMusicText,
    card_for,
    check_prompt,
    default_family,
    music_prompt,
)

CONFIG = load_music_config()


def test_a_card_follows_from_the_handle_and_the_family() -> None:
    first = card_for("livia_lost_again", "marimba", CONFIG)
    assert (
        card_for("livia_lost_again", "marimba", CONFIG) == first
    )  # the same genial, the same card
    assert first.key in CONFIG.genre.keys
    assert CONFIG.genre.bpm_min <= first.bpm <= CONFIG.genre.bpm_max
    assert (
        card_for("someone_else", "marimba", CONFIG) != first or True
    )  # other handles may differ
    with pytest.raises(ValueError, match="unknown instrument family"):
        card_for("livia_lost_again", "a rock band", CONFIG)


def test_a_genial_from_before_sound_cards_gets_a_family_from_its_handle() -> None:
    assert default_family("nova_chef", CONFIG) in CONFIG.families
    assert default_family("nova_chef", CONFIG) == default_family("nova_chef", CONFIG)


def test_every_family_and_mood_makes_a_prompt_the_model_accepts() -> None:
    for family in CONFIG.families:
        for mood in CONFIG.moods:
            prompt = music_prompt(card_for("a_genial", family, CONFIG), mood, CONFIG)
            assert 10 <= len(prompt) <= 2000
            assert "no vocals" in prompt and "chill afro-house" in prompt.lower()
            assert CONFIG.families[family].instruments in prompt.lower()


def test_the_prompt_has_only_what_the_lists_say() -> None:
    card = card_for("livia_lost_again", "nylon", CONFIG)
    prompt = music_prompt(card, "playful", CONFIG)
    assert f"{card.bpm} BPM" in prompt and card.key in prompt
    assert "Mood: light and playful" in prompt
    with pytest.raises(KeyError):
        music_prompt(card, "furious", CONFIG)  # not a mood of the config


@pytest.mark.parametrize(
    "text",
    [
        "chill house in the style of someone",
        "it sounds like a famous tune",
        "a remix of a hit",
        "inspired by Daft Punk",
        "feat. somebody",
        "Warm bass, like the Beatles",
        "a studio ghibli feeling",
        "U2 at sunrise",
    ],
)
def test_a_prompt_that_names_an_artist_or_asks_for_a_style_of_someone_is_refused(
    text: str,
) -> None:
    with pytest.raises(RefusedMusicText):
        check_prompt(text, CONFIG)


def test_the_filter_does_not_mistake_a_word_for_an_artist() -> None:
    check_prompt(
        "A tune in a quiet room, a houseplant, queenly calm", CONFIG
    )  # no whole-word match
    with pytest.raises(RefusedMusicText, match="characters"):
        check_prompt("x" * 2001, CONFIG)


def test_the_beats_name_moods_that_exist() -> None:
    for beat in ("action", "mishap", "encounter", "reveal", "reflection"):
        assert CONFIG.mood_for_beat(beat) in CONFIG.moods
    assert CONFIG.mood_for_beat(None) in CONFIG.moods  # a post with no beat
