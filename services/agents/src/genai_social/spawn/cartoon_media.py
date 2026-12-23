"""A cartoon genial posts in its own style (docs/plans/spawn-wiring.md, PR 5b).

The posting pipeline is written for photos of people: its prompts ask for a phone-camera
look, code adds "no CGI, no 3D render" to every negative prompt, and every file gets the
raw look of ADR 0033. A cartoon genial's files are none of that. This client is put in front of
the agents' media client and changes nothing for the others:

- **Images** of a cartoon genial are made by the style step (ADR 0034): the trained LoRA's
  template with the trigger word, its negative prompt, FLUX 3 Klein's LoRA endpoint, with no
  raw look. The scene the model wrote is the template's action; the character is the one in
  the persona file, the fictional-person safeguard inside the clause (ADR 0014). **No
  reference images are sent**: the LoRA's edit endpoint has no price of its own yet, so it stays off
  the live path, and a picture of the character rests on its description and the LoRA.
- **Videos** are Kling's, from the persona's reference images as always, with the style's
  line in front of a single take and the style's negative, and no raw look.
- Everything else (affordability, narration, previews, the references) is the plain client's.

If the style can't be used (no weights URL), a cartoon genial's file fails like any step
(`StepFailed`) and nothing is paid; the others are untouched."""

from collections.abc import Callable
from dataclasses import dataclass

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.overuse import look_without
from genai_social.agents.reasoning.portraits import FRAMING
from genai_social.agents.reasoning.ports import MediaClient, MediaImage
from genai_social.agents.reasoning.raw_look import NO_PERSON
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON, clause
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona
from genai_social.spawn.style import StyleNotReady, StyleStep, Subject


@dataclass(frozen=True)
class CartoonKit:
    """What a cartoon genial's files are made with."""

    style: StyleStep
    images: MediaClient
    """With the style's LoRA, and no raw look."""
    videos: MediaClient
    """Kling, and no raw look."""


def is_cartoon(persona: Persona) -> bool:
    return persona.module.art_style == "cartoon"


def styled_image(
    spec: GenerationSpec, persona: Persona, style: StyleStep
) -> GenerationSpec:
    """The spec of one image, in the style: its prompt and negative are the style's, and
    the character's references are dropped (see the module's note)."""
    person = spec.shows_person
    character = (
        f"{clause(look_without(persona.module.character_description, spec.leave_out))}, "
        f"{FICTIONAL_PERSON}"
        if person
        else f"{clause(spec.portrait_of)}, {FICTIONAL_PERSON}"
        if spec.portrait_of  # someone of the story, not the genial (ADR 0078)
        else ""
    )
    # A cartoon still sends no reference images: the people who came back are told by
    # the look their portrait was made from.
    looks = " ".join(f"{c.name} is {c.look}." for c in spec.cast)
    styled = style.image(
        Subject(
            character=character,
            action=FRAMING
            if spec.portrait_of
            else f"{spec.prompt.strip()} {looks}".strip(),
            setting="",
            shot_size="",
        )
    )
    someone = person or bool(spec.portrait_of) or bool(spec.cast)
    negative = styled.negative if someone else f"{styled.negative}, {NO_PERSON}"
    return spec.model_copy(
        update={
            "prompt": styled.prompt,
            "negative_prompt": negative,
            "reference_images": (),
            "more_slides": (),
        }
    )


def styled_video(spec: GenerationSpec, style: StyleStep) -> GenerationSpec:
    """A video: the style's line in front of a single take's prompt, and the style's
    negative. A shot's own prompts are the model's."""
    prompt = spec.prompt if spec.shots else f"{style.video_line()}. {spec.prompt}"
    negative = style.image(Subject("", "", "", "")).negative
    return spec.model_copy(update={"prompt": prompt, "negative_prompt": negative})


class CartoonMedia:
    def __init__(self, plain: MediaClient, kit: Callable[[], CartoonKit]) -> None:
        """`kit` is called when the first cartoon file is asked for (it needs the style's
        weights URL): a worker for the other genials starts without it."""
        self._plain = plain
        self._kit_of = kit
        self._kit: CartoonKit | None = None

    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str, part: int = 0
    ) -> str:
        if not is_cartoon(persona):
            return await self._plain.generate(
                spec, persona=persona, step=step, part=part
            )
        kit = self._ready()
        if spec.media_type == "image":
            return await kit.images.generate(
                styled_image(spec, persona, kit.style),
                persona=persona,
                step=step,
                part=part,
            )
        return await kit.videos.generate(
            styled_video(spec, kit.style), persona=persona, step=step, part=part
        )

    @property
    def plain(self) -> MediaClient:
        """Everyone else's client."""
        return self._plain

    def _ready(self) -> CartoonKit:
        if self._kit is None:
            try:
                self._kit = self._kit_of()
            except StyleNotReady as exc:
                raise StepFailed(f"a cartoon genial can't post yet: {exc}") from None
        return self._kit

    async def video_affordable(self, persona: Persona, seconds: float) -> bool:
        return await self._plain.video_affordable(persona, seconds)

    async def can_narrate(self, persona: Persona) -> bool:
        return await self._plain.can_narrate(persona)

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        return await self._plain.preview(media_uri)

    async def references(self, persona: Persona) -> tuple[MediaImage, ...]:
        return await self._plain.references(persona)

    async def silences(
        self, media_uri: str, *, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...] | None:
        return await self._plain.silences(media_uri, noise_db=noise_db, min_s=min_s)

    async def splice(
        self, media_uri: str, part_uri: str, start_s: float, end_s: float
    ) -> str:
        return await self._plain.splice(media_uri, part_uri, start_s, end_s)
