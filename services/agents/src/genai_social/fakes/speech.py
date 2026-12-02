"""Offline text to speech: silence, as long as the words would take to say."""

import math
import tempfile
import wave
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from genai_social.agents.schemas.persona import Persona
from genai_social.media.speech import SpokenAudio

WORDS_PER_SECOND = 2.5
"""Like the real narration limits (config/media.toml)."""
SAMPLE_RATE = 24_000


class SilentSpeech:
    """Offline and free: a silent recording as long as the text would take to say."""

    @asynccontextmanager
    async def speak(
        self, text: str, *, persona: Persona, step: str
    ) -> AsyncIterator[SpokenAudio]:
        seconds = max(1.0, math.ceil(len(text.split()) / WORDS_PER_SECOND * 10) / 10)
        with tempfile.TemporaryDirectory(prefix="speech-") as folder:
            path = Path(folder) / "speech.wav"
            with wave.open(str(path), "wb") as file:
                file.setnchannels(1)
                file.setsampwidth(2)
                file.setframerate(SAMPLE_RATE)
                file.writeframes(b"\x00\x00" * round(SAMPLE_RATE * seconds))
            yield SpokenAudio(path, seconds)
