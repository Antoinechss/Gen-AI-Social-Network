"""The music model as a MusicGenerator: a paid media job like any other (saved before it is sent,
never sent twice, through PaidCalls and the ledger), with the media client doing the work."""

from genai_social.agents.schemas.persona import Persona
from genai_social.media.client import PaidMediaClient


class MediaMusicGenerator:
    def __init__(self, media: PaidMediaClient, step: str = "Music") -> None:
        self._media = media
        self._step = step

    async def track(self, persona: Persona, prompt: str, key: str) -> str:
        return await self._media.music(
            prompt, persona=persona, step=self._step, key=key
        )
