"""Narration: text to speech, in the persona's own voice. One interface for every post
that narrates, whoever draws the pictures (media/fal.py implements it; the offline fake
here makes silence)."""

from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from genai_social.agents.schemas.persona import Persona

MAX_SPEECH_CHARS = 1500
"""The most characters one narration may have (about two minutes spoken): checked before
anything is paid."""
AMBIENT_AUDIO = "Audio: music or ambient sounds only, with no speech or voice-over."


def audio_extension(path: Path) -> str:
    """From the file's content, not from what a provider says: 'audio' if unknown."""
    with path.open("rb") as file:
        start = file.read(12)
    if start[:4] == b"RIFF" and start[8:12] == b"WAVE":
        return "wav"
    if start[:3] == b"ID3" or (start[0:1] == b"\xff" and start[1] & 0xE0 == 0xE0):
        return "mp3"
    if start[4:8] == b"ftyp":
        return "m4a"
    if start[:4] == b"OggS":
        return "ogg"
    if start[:4] == b"fLaC":
        return "flac"
    return "audio"


@dataclass(frozen=True)
class SpokenAudio:
    path: Path
    """Valid only inside the `with` that made it."""
    duration_s: float


class TextToSpeech(Protocol):
    def speak(
        self, text: str, *, persona: Persona, step: str
    ) -> AbstractAsyncContextManager[SpokenAudio]:
        """The text, said in the persona's own voice. Raises StepFailed if it can't be,
        and BudgetExceeded instead of passing a budget. A retry never pays twice."""
        ...
