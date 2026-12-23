"""Offline MediaClient: generates nothing, returns a unique placeholder URI."""

from uuid import uuid4

from genai_social.agents.reasoning.ports import MediaImage
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona

PLACEHOLDER_SCHEME = "fake://media/"


class PlaceholderMedia:
    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str, part: int = 0
    ) -> str:
        extension = "mp4" if spec.media_type == "video" else "png"
        return f"{PLACEHOLDER_SCHEME}{uuid4()}.{extension}"

    async def video_affordable(self, persona: Persona, seconds: float) -> bool:
        return True

    async def can_narrate(self, persona: Persona) -> bool:
        return persona.module.voice is not None

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        return ()  # there is nothing to see

    async def references(self, persona: Persona) -> tuple[MediaImage, ...]:
        return ()

    async def silences(
        self, media_uri: str, *, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...] | None:
        return None  # there is nothing to hear

    async def splice(
        self, media_uri: str, part_uri: str, start_s: float, end_s: float
    ) -> str:
        return f"{PLACEHOLDER_SCHEME}{uuid4()}.mp4"
