"""A genial's sound card, and the prompt it makes for the music model.

The card only holds names from the closed lists of config/music.toml, so no free text (and no
artist's or song's name) can reach the music model. `check_prompt` is a second line of defence.
The instrument family is the genial's signature: every track it gets has it.
"""

import hashlib
import re
from collections.abc import Mapping

from genai_social.agents.schemas.sound import SoundCard
from genai_social.music.config import MusicConfig

__all__ = [
    "MAX_PROMPT_CHARS",
    "RefusedMusicText",
    "SoundCard",
    "card_for",
    "check_prompt",
    "default_family",
    "music_prompt",
]

MAX_PROMPT_CHARS = 2000
"""MiniMax Music 2.6: 10 to 2,000 characters."""


class RefusedMusicText(ValueError):
    """A prompt that names an artist or a song, or asks for a style 'of' someone."""


def _digest(handle: str) -> int:
    return int.from_bytes(hashlib.sha256(handle.encode()).digest()[:8], "big")


def card_for(handle: str, family: str, config: MusicConfig) -> SoundCard:
    """The card of a genial: its family (chosen when it was written), and a key and tempo that
    follow from its handle, so the same genial always gets the same ones. Raises ValueError
    for a family that isn't in the config."""
    if family not in config.families:
        raise ValueError(
            f"unknown instrument family {family!r}: {sorted(config.families)}"
        )
    n = _digest(handle)
    low, high = config.genre.bpm_min, config.genre.bpm_max
    return SoundCard(
        family=family,
        key=config.genre.keys[n % len(config.genre.keys)],
        bpm=low + (n >> 8) % (high - low + 1),
    )


def default_family(handle: str, config: MusicConfig) -> str:
    """For a genial written before sound cards: a family that follows from its handle."""
    names = sorted(config.families)
    return names[_digest(handle) % len(names)]


def music_prompt(card: SoundCard, mood: str, config: MusicConfig) -> str:
    """The text for MiniMax. Raises KeyError for a mood that isn't in the config, and
    RefusedMusicText if the result trips the filter."""
    genre = config.genre
    prompt = (
        f"Instrumental, {genre.avoid}. {genre.base.capitalize()}, {card.bpm} BPM, {card.key}. "
        f"{config.families[card.family].instruments.capitalize()}. {genre.feel.capitalize()}. "
        f"Mood: {config.moods[mood]}. {genre.length.capitalize()}. Original music."
    )
    check_prompt(prompt, config)
    return prompt


def check_prompt(prompt: str, config: MusicConfig) -> None:
    """Raises RefusedMusicText for a prompt that is too long, asks for a style 'of' someone,
    or names an artist from the list. The list is not complete: the closed vocabulary is
    the protection, this catches what a later change to the lists could let in."""
    if len(prompt) > MAX_PROMPT_CHARS:
        raise RefusedMusicText(f"the music prompt is {len(prompt)} characters")
    text = f" {prompt.lower()} "
    for phrase in config.filter.phrases:
        if phrase in text:
            raise RefusedMusicText(f"the music prompt says {phrase!r}")
    for artist in config.filter.artists:
        if re.search(rf"(?<![a-z0-9]){re.escape(artist)}(?![a-z0-9])", text):
            raise RefusedMusicText(f"the music prompt names {artist!r}")


def families_for_prompt(config: MusicConfig) -> Mapping[str, str]:
    """The families with what each plays, for the persona step's instructions."""
    return {name: family.instruments for name, family in config.families.items()}
