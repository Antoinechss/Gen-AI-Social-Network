"""The line every voice sample of a spawn says (ADR 0036, amended 2026-12-15).

One short line in the character's own voice, written from the persona (its personality and the
start of its story) by the cheap model, once per spawn: the three samples, and the new ones the
person may ask for, all say it, so they can be compared. It replaces one generic text that
every character used to say. If no valid line can be written, the configured neutral text is
used (a model failure never stops the voices).
"""

import logging
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.llm_output import OutputValidationError
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.voice_words import energetic
from genai_social.spawn.config import VoiceConfig
from genai_social.spawn.expand import SpawnLLM
from genai_social.spawn.form import EMAIL, HANDLE_AT, PHONE, URL, SpawnForm

logger = logging.getLogger(__name__)

STEP = "SpawnVoiceLine"
"""The name in the cost ledger, and the cap on its output in config/llm_models.toml."""

ONE_TRAIT = (
    "A whole person, never a caricature: at most one trait shows, never named; no "
    "catchphrase, tic or signature object."
)

SYSTEM = """You write what a fictional cartoon character says, out loud, in a voice sample. The
video model learns their voice from it, so it must be clean and lively.

Write ONE spoken passage of 4 to 6 plain sentences, between {low} and {high} characters (count
them: about 20 to 25 seconds aloud), in the first person, in this character's own way of
speaking, about something from their story. Upbeat and engaging from start to end.
{character} No laughs, no
hesitations or fillers (no "ha", "um", "uh", "hmm", no "..."), no shouting, no stage directions
or brackets. It is read aloud: no emoji, no hashtags, no lists.

Never name a real person, a brand, a company, a product, a song or a film, and never give a
website, a handle or a number. Do not describe the voice or the accent. Answer with the passage
only."""

CLIP_SYSTEM = """You write what a fictional cartoon character says, out loud, the first time
they appear on video. Their voice is learned from it.

Write ONE spoken passage of exactly {target} words (never fewer than {low}, never more than
{high}): 3 or 4 short sentences, about {seconds} seconds aloud said fast. Count every word before
you answer. In the first person, in this character's own way of speaking, about something from
their story. It grabs attention from the first word. {character} Plain sentences, upbeat and full
of energy. No laughs, no hesitations or fillers (no "ha", "um", "uh", "hmm", no "..."), no stage
directions or brackets, no emoji, no hashtags.

Never name a real person, a brand, a company, a product, a song or a film, and never give a
website, a handle or a number. Do not describe the voice or the accent. Answer with the passage
only."""

SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

UNSTEADY = re.compile(
    r"\b(?:a?ha(?:ha)+|ha|heh|hah|um+|uh+|erm+|hmm+)\b|\.\.\.|…", re.IGNORECASE
)
"""A laugh or a hesitation written out: the sample would copy it into every video."""


class VoiceLine(BaseModel):
    """What the model writes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(
        description="The spoken line: 2 or 3 short sentences in the character's voice, "
        "plain words only."
    )

    @field_validator("text")
    @classmethod
    def _spoken(cls, text: str, info: ValidationInfo) -> str:
        text = _plain(text)
        context = info.context if isinstance(info.context, dict) else {}
        config = context.get("voice")
        if isinstance(config, VoiceConfig) and not (
            config.line_min_chars <= len(text) <= config.line_max_chars
        ):
            raise ValueError(
                f"{len(text)} characters: between {config.line_min_chars} and "
                f"{config.line_max_chars}"
            )
        return text


class ClipLine(BaseModel):
    """What the model writes for a voice clip (ADR 0051): the same checks, far shorter. A line
    over the range is cut after its last whole sentence that fits (models overshoot a word
    count); one still out of it is sent back with the count and what to change."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(
        description="The spoken passage: 3 or 4 short sentences in the character's voice, "
        "plain words only."
    )

    @field_validator("text")
    @classmethod
    def _spoken(cls, text: str, info: ValidationInfo) -> str:
        text = _plain(text).replace('"', "'")
        context = info.context if isinstance(info.context, dict) else {}
        config = context.get("voice")
        if not isinstance(config, VoiceConfig):
            return text
        low, high = config.clip.line_min_words, config.clip.line_max_words
        text = fit_sentences(text, high)
        words = len(text.split())
        if words < low:
            raise ValueError(
                f"{words} words: {low - words} too few, write {target_words(config)} "
                f"(between {low} and {high})"
            )
        if words > high:
            raise ValueError(
                f"{words} words: {words - high} too many, write {target_words(config)} "
                f"(between {low} and {high})"
            )
        return text


def target_words(config: VoiceConfig) -> int:
    """What the prompt asks for: the middle of the range."""
    return (config.clip.line_min_words + config.clip.line_max_words) // 2


def fit_sentences(text: str, high: int) -> str:
    """The text, or if it has over `high` words, its longest start of whole sentences that
    has at most `high` (the text itself if even its first sentence is too long)."""
    if len(text.split()) <= high:
        return text
    kept: list[str] = []
    for sentence in SENTENCE_END.split(text):
        if len(" ".join([*kept, sentence]).split()) > high:
            break
        kept.append(sentence)
    return " ".join(kept) if kept else text


def clip_line_fits(text: str, config: VoiceConfig) -> bool:
    """Whether a clip saying this line can be kept: plain words, as many as the range allows
    (which the config checks against the speech a clip needs). Checked before any clip is
    paid for."""
    try:
        _plain(text)
    except ValueError:
        return False
    clip = config.clip
    return clip.line_min_words <= len(text.split()) <= clip.line_max_words


def _plain(text: str) -> str:
    """What every spoken line must be."""
    text = " ".join(text.split())
    if any(pattern.search(text) for pattern in (URL, EMAIL, PHONE, HANDLE_AT)):
        raise ValueError("a spoken line has no address, handle or number")
    if any(mark in text for mark in "[]{}<>#*_"):
        raise ValueError("a spoken line has no markup or stage directions")
    if UNSTEADY.search(text):
        raise ValueError("no laughs, hesitations or '...': say it plainly")
    return text


def _names(voice_line: str, words: tuple[str, ...]) -> bool:
    alternatives = "|".join(re.escape(word) for word in words)
    return re.search(rf"\b(?:{alternatives})\b", voice_line, re.IGNORECASE) is not None


def names_accent(voice_line: str, config: VoiceConfig) -> bool:
    """Whether the person's own voice line already names an accent (or where the voice is
    from), in which case none is added to the prompt."""
    return _names(voice_line, config.accent_words)


def prompt_for(persona: Persona, form: SpawnForm) -> str:
    traits = ", ".join(persona.core.personality_traits)
    return (
        f"Character: {form.name}.\n"
        f"Tendencies, not constants: {traits}\n"
        f"Tone: {energetic(persona.core.tone)}\n"
        f"The start of their story: {form.story}\n"
    )


def fits(line: VoiceLine, config: VoiceConfig) -> bool:
    return config.line_min_chars <= len(line.text) <= config.line_max_chars


async def write_line(
    llm: SpawnLLM, persona: Persona, form: SpawnForm, config: VoiceConfig
) -> str:
    """The line for this character, or the neutral text if the model could not write a valid
    one (budget and transient errors are raised: they are not a reason to change the text)."""
    try:
        line = await llm.generate_for(
            persona_id=None,
            profile="default",
            step=STEP,
            tier="cheap",
            system=SYSTEM.format(
                low=config.line_min_chars,
                high=config.line_max_chars,
                character=ONE_TRAIT,
            ),
            prompt=prompt_for(persona, form),
            output_type=VoiceLine,
            validation_context={"voice": config},
        )
    except (StepFailed, OutputValidationError) as exc:
        logger.warning("no voice line written (%s): the neutral text is used", exc)
        return config.text
    if not fits(line, config):
        logger.warning(
            "the voice line is %d characters: the neutral text is used", len(line.text)
        )
        return config.text
    return line.text


async def write_clip_line(
    llm: SpawnLLM, persona: Persona, form: SpawnForm, config: VoiceConfig
) -> str:
    """The one line of a voice clip: like `write_line`, with the configured line if the model
    could not write a valid one. Always a line that `clip_line_fits` (the fallback is checked
    when the config is loaded)."""
    clip = config.clip
    try:
        line = await llm.generate_for(
            persona_id=None,
            profile="default",
            step=STEP,
            tier="cheap",
            system=CLIP_SYSTEM.format(
                character=ONE_TRAIT,
                target=target_words(config),
                low=clip.line_min_words,
                high=clip.line_max_words,
                seconds=clip.seconds,
            ),
            prompt=prompt_for(persona, form),
            output_type=ClipLine,
            validation_context={"voice": config},
        )
    except (StepFailed, OutputValidationError) as exc:
        logger.warning("no clip line written (%s): the neutral one is used", exc)
        return clip.fallback_line
    if not clip_line_fits(line.text, config):
        logger.warning("the clip line doesn't fit: the neutral one is used")
        return clip.fallback_line
    return line.text
