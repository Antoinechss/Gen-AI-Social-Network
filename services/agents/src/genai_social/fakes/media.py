"""Offline MediaClient: generates nothing, returns a unique placeholder URI."""

from uuid import uuid4

from genai_social.agents.reasoning.ports import MediaImage
from genai_social.agents.schemas.loop import GenerationSpec

PLACEHOLDER_SCHEME = "fake://media/"


class PlaceholderMedia:
    async def generate(self, spec: GenerationSpec) -> str:
        extension = "mp4" if spec.media_type == "video" else "png"
        return f"{PLACEHOLDER_SCHEME}{uuid4()}.{extension}"

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        return ()  # there is nothing to see
