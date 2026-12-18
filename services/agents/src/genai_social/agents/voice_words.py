"""Every genial's voice is fast and engaging, never low, slow or calm (ADR 0052): models
exaggerate those words into sleepy speech. What a person or a model wrote about a voice is
kept as it was; this takes the words out of it wherever it goes into a prompt. Timbre and
accent stay ("low" becomes "deep")."""

import re

from genai_social.agents.schemas.shared import VoiceProfile

LIVELY_PACE = "fast"
"""Every voice's pace, whatever its file says: never slow."""

_DEEPER = (
    (re.compile(r"\blow[- ]pitched\b", re.IGNORECASE), "deep"),
    (re.compile(r"\blower\b", re.IGNORECASE), "deeper"),
    (re.compile(r"\blow\b(?![- ](?:key|budget))", re.IGNORECASE), "deep"),
)
_DULL = re.compile(
    r"(?:\b(?:very|quite|rather|slightly|so|a bit|a little)\s+)?"
    r"(?<![\w-])(?:slow|slowly|slower|sleepy|sleepily|drowsy|tired|calm|calmly|calming|"
    r"unhurried|relaxed|laid[- ]?back|lazy|lazily|lethargic|sluggish|languid|drawl|"
    r"drawling|monotone|whisper|whispers|whispered|whispering|whispery|hushed|murmur|"
    r"murmurs|murmuring|mumble|mumbles|mumbling|serene|soothing|mellow|measured|steady|"
    r"steadily|moderate|moderately|gentle|gently|quiet|quietly|soft[- ]spoken|softly|"
    r"subdued|restrained|flat)(?![\w-])",
    re.IGNORECASE,
)
_PACING = re.compile(
    r"\b(?:paus\w+|never rushed|unrushed|takes? (?:his|her|their|my) time)\b",
    re.IGNORECASE,
)
"""A clause about pauses or taking one's time goes whole."""
_EMPTY = frozenset(
    [
        "a",
        "an",
        "and",
        "or",
        "but",
        "with",
        "in",
        "of",
        "the",
        "is",
        "are",
        "very",
        "never",
        "not",
        "no",
        "nor",
        "speaks",
        "talks",
        "speaking",
        "talking",
        "sounds",
        "pace",
        "speed",
    ]
)


def energetic(text: str) -> str:
    """`text` without the words that make a voice low, slow or calm. It may come out
    empty."""
    parts = re.split(r"([,.;:!?]+)", text)
    kept: list[str] = []
    for clause, mark in zip(parts[::2], [*parts[1::2], ""], strict=True):
        if _PACING.search(clause):
            continue
        for pattern, deeper in _DEEPER:
            clause = pattern.sub(deeper, clause)
        cleaned = _DULL.sub("", clause)
        if cleaned != clause:  # what the word leaves dangling
            cleaned = re.sub(r"\b(never|not|no)\s+(?:and|or)\b", r"\1", cleaned)
            cleaned = re.sub(r"^\s*(?:and|or|but)\b|\b(?:and|or|but)\s*$", "", cleaned)
        words = cleaned.split()
        if not words or all(word.casefold() in _EMPTY for word in words):
            continue
        kept.append(" ".join(words) + mark)
    return " ".join(kept).rstrip(",;: ")


def lively(voice: VoiceProfile) -> VoiceProfile:
    """The voice as a post uses it: fast, without the words that make it slow. Its file keeps
    what was written."""
    return voice.model_copy(
        update={
            "speaking_pace": LIVELY_PACE,
            "voice_description": energetic(voice.voice_description)
            or "bright and lively",
        }
    )
