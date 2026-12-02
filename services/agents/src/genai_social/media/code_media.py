"""Media that code draws, with no video model: a faceless persona's maps.

CodeMapsMedia stands in front of the real MediaClient. Faceless personas whose
`render_mode` is `code_maps` get a map drawn here, with the spoken voice-over and the
overlay; every other persona goes straight to the client behind it. Nothing in
Generate or in the posting pipeline knows the difference
(docs/decisions/0021-overlays-in-code.md).
"""

import asyncio
import tempfile
from pathlib import Path
from uuid import uuid4

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import MediaClient, MediaImage
from genai_social.agents.schemas.archetypes import FacelessModule
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.overlay import (
    MAX_LABELS,
    MAX_SOURCE_CHARS,
    OverlayTemplate,
    OverlayText,
    fit_source_line,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.media import ffmpeg
from genai_social.media.maps import MapRenderer, Rendered
from genai_social.media.overlay import OverlayCompositor
from genai_social.media.speech import TextToSpeech
from genai_social.media.storage import MediaStorage, extension_of

END_HOLD_S = 0.8
"""The picture stays this long after the voice-over ends."""
CODE_MAPS = "code_maps"
CREDIT_JOIN = " · "


def draws_maps(persona: Persona) -> bool:
    module = persona.module
    return isinstance(module, FacelessModule) and module.render_mode == CODE_MAPS


class CodeMapsMedia:
    def __init__(
        self,
        inner: MediaClient,
        *,
        renderer: MapRenderer,
        storage: MediaStorage,
        speech: TextToSpeech | None = None,
        compositor: OverlayCompositor | None = None,
        assets: Path | None = None,
    ) -> None:
        """`speech`: how a map is narrated; none, and map personas are never narrated.
        `assets` is the folder that personas' file paths start from (their signature
        image)."""
        self._inner = inner
        self._renderer = renderer
        self._storage = storage
        self._speech = speech
        self._compositor = compositor or OverlayCompositor()
        self._assets = assets

    @property
    def inner(self) -> MediaClient:
        """The client every other persona's media goes to."""
        return self._inner

    # --- MediaClient ---

    async def can_narrate(self, persona: Persona) -> bool:
        if not draws_maps(persona):
            return await self._inner.can_narrate(persona)
        voice = persona.module.voice
        return self._speech is not None and voice is not None and bool(voice.clip)

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        return await self._inner.preview(media_uri)

    async def references(self, persona: Persona) -> tuple[MediaImage, ...]:
        return await self._inner.references(persona)

    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str
    ) -> str:
        if not draws_maps(persona):
            return await self._inner.generate(spec, persona=persona, step=step)
        module = persona.module
        assert isinstance(module, FacelessModule)
        if spec.map is None:
            raise StepFailed("a map persona's spec has no map")
        extension = "mp4" if spec.media_type == "video" else "png"
        template = module.overlay_template or OverlayTemplate()
        with (
            self._storage.incoming() as target,
            tempfile.TemporaryDirectory(prefix="map-") as folder,
        ):
            drawn = Path(folder) / f"map.{extension}"
            if spec.narration_script is None:
                rendered = await self._renderer.render(
                    spec.map, spec.duration_s or 0.0, drawn
                )
            else:
                rendered = await self._narrated(spec, persona, step, drawn)
            overlay, template = self._overlay(spec, rendered, template)
            await self._compositor.apply(
                drawn,
                target,
                text=overlay,
                template=template,
                logo=self._logo(template, persona),
            )
            if await asyncio.to_thread(extension_of, target) != extension:
                raise StepFailed("the map isn't the kind of file expected")
            return await asyncio.to_thread(
                self._storage.save, target, f"{uuid4()}.{extension}"
            )

    # --- Pieces ---

    async def _narrated(
        self, spec: GenerationSpec, persona: Persona, step: str, drawn: Path
    ) -> Rendered:
        """Said first, so the video is as long as the words: the picture holds for a
        moment after them."""
        voice = persona.module.voice
        if (
            self._speech is None
            or voice is None
            or spec.narration_script is None
            or spec.map is None
            or spec.media_type != "video"
        ):
            raise StepFailed("this map can't be narrated")
        async with self._speech.speak(
            spec.narration_script, persona=persona, step=step
        ) as audio:
            tempo = ffmpeg.TEMPO.get(voice.speaking_pace, 1.0)
            seconds = max(spec.duration_s or 0.0, audio.duration_s / tempo + END_HOLD_S)
            silent = drawn.with_name("silent.mp4")
            rendered = await self._renderer.render(spec.map, seconds, silent)
            await asyncio.to_thread(
                ffmpeg.mux_narration, silent, audio.path, voice.speaking_pace, drawn
            )
        return rendered

    @staticmethod
    def _overlay(
        spec: GenerationSpec, rendered: Rendered, template: OverlayTemplate
    ) -> tuple[OverlayText, OverlayTemplate]:
        """The post's own title and step, the labels where the map put them, and the
        credit its data's licence needs. OpenStreetMap's must always be on screen, even
        if the persona's template has no source line."""
        base = spec.overlay or OverlayText()
        # The credit is kept whole; the post's own sources give way if they don't both fit.
        line = base.source_line
        if rendered.credit:
            room = MAX_SOURCE_CHARS - len(rendered.credit) - len(CREDIT_JOIN)
            line = fit_source_line(line, room)
        credits = [c for c in (line, rendered.credit) if c]
        text = OverlayText(
            title=base.title,
            labels=(*rendered.labels, *base.labels)[:MAX_LABELS],
            step=base.step,
            source_line=CREDIT_JOIN.join(credits) or None,
        )
        if rendered.credit and template.source_line is None:
            template = template.model_copy(
                update={"source_line": OverlayTemplate().source_line}
            )
        return text, template

    def _logo(self, template: OverlayTemplate, persona: Persona) -> Path | None:
        name = template.signature_image
        if name is None or self._assets is None:
            return None
        root = (self._assets / ASSETS_ROOT / persona.core.handle).resolve()
        path = (self._assets / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise StepFailed(f"{name} isn't one of @{persona.core.handle}'s files")
        return path
