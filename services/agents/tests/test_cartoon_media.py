"""A cartoon genial posts in its own style (ADR 0042, docs/plans/spawn-wiring.md PR 5b): its
images and videos go through the style step, and everyone else's are untouched."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.drafting_steps import (
    CARTOON_STYLE,
    CARTOON_VIDEO_STYLE,
    PHOTO_STYLE,
    VIDEO_STYLE,
    framings,
)
from genai_social.agents.reasoning.raw_look import NO_PERSON, RAW_LOOK_AVOID
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.loop import GenerationSpec, Shot
from genai_social.agents.schemas.persona import Persona
from genai_social.media.config import LoraWeight
from genai_social.spawn.cartoon_media import (
    CartoonKit,
    CartoonMedia,
    is_cartoon,
    styled_image,
    styled_video,
)
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.expand import build_persona
from genai_social.spawn.fakes import _draft
from genai_social.spawn.style import StyleNotReady, load_style
from tests.helpers import OTHER_CHARACTER
from tests.media_fakes import fal_provider
from tests.spawn_helpers import LORA_URL, form
from tests.test_spawn_media import (
    IMAGE_ANSWER,
    PNG,
    Lab,
)

CONFIG = load_spawn_config()
STYLE = load_style(CONFIG, LORA_URL)


def cartoon() -> Persona:
    return build_persona(
        form(), _draft(), style_key="lora-v2", angle_names=("a", "b", "c")
    )


def image(**changes: Any) -> GenerationSpec:
    data: dict[str, Any] = {
        "media_type": "image",
        "prompt": "she laughs at a tram map upside down",
        "negative_prompt": f"{RAW_LOOK_AVOID}, extra fingers",
        "aspect_ratio": "4:5",
        "reference_images": cartoon().module.reference_images[:2],
    }
    return GenerationSpec.model_validate(data | changes)


# --- The spec ---


def test_an_image_of_the_character_is_in_the_style_with_the_safeguard_in_its_clause() -> (
    None
):
    persona = cartoon()
    styled = styled_image(image(), persona, STYLE)
    prompt = styled.prompt
    assert prompt.startswith(
        f"gnl-style, {persona.module.character_description}, {FICTIONAL_PERSON}, "
    )
    assert "3D" not in prompt and "animated" not in prompt  # no style words (ADR 0045)
    assert "she laughs at a tram map upside down" in prompt  # the scene is the action
    assert "[" not in prompt and ", ," not in prompt  # nothing left unfilled
    assert (
        RAW_LOOK_AVOID not in styled.negative_prompt
    )  # not "no 3D render" on a 3D style
    assert styled.negative_prompt.startswith("big round eyes, baby face")
    assert NO_PERSON not in styled.negative_prompt
    assert styled.reference_images == ()  # the LoRA's edit endpoint stays off
    assert styled.aspect_ratio == "4:5"


def test_an_image_with_nobody_in_it_has_no_character_and_says_so() -> None:
    styled = styled_image(
        image(shows_person=False, prompt="a tram on a hill, nobody in frame"),
        cartoon(),
        STYLE,
    )
    assert FICTIONAL_PERSON not in styled.prompt
    assert "a tram on a hill" in styled.prompt and ", ," not in styled.prompt
    assert styled.negative_prompt.endswith(NO_PERSON)


def test_a_video_gets_the_house_line_in_front_of_a_single_take_only() -> None:
    take = GenerationSpec(media_type="video", prompt="a rainy street", duration_s=25)
    assert styled_video(take, STYLE).prompt.startswith(CONFIG.style.house.video_line)
    assert "gnl-style" not in styled_video(take, STYLE).prompt
    assert RAW_LOOK_AVOID not in styled_video(take, STYLE).negative_prompt
    shots = GenerationSpec(
        media_type="video",
        prompt="a rainy street",
        duration_s=6,
        shots=(Shot(prompt="a", duration_s=3), Shot(prompt="b", duration_s=3)),
    )
    assert (
        styled_video(shots, STYLE).prompt == "a rainy street"
    )  # the shots are the model's


# --- The client ---


class Spy:
    """A media client that remembers what it was asked."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.specs: list[GenerationSpec] = []

    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str, part: int = 0
    ) -> str:
        self.specs.append(spec)
        return f"media://{self.name}"

    async def video_affordable(self, persona: Persona, seconds: float) -> bool:
        return True

    async def can_narrate(self, persona: Persona) -> bool:
        return True

    async def preview(self, uri: str) -> tuple[()]:
        return ()

    async def references(self, persona: Persona) -> tuple[()]:
        return ()


def media() -> tuple[CartoonMedia, Spy, Spy, Spy, list[int]]:
    plain, images, videos = Spy("plain"), Spy("images"), Spy("videos")
    made: list[int] = []

    def kit() -> CartoonKit:
        made.append(1)
        return CartoonKit(STYLE, images, videos)  # type: ignore[arg-type]

    return CartoonMedia(plain, kit), plain, images, videos, made  # type: ignore[arg-type]


def test_only_a_cartoon_genials_files_go_through_the_style() -> None:
    client, plain, images, _videos, made = media()
    persona = cartoon()
    assert is_cartoon(persona) and not is_cartoon(OTHER_CHARACTER)
    spec = image()
    assert (
        asyncio.run(client.generate(spec, persona=OTHER_CHARACTER, step="Generate"))
        == "media://plain"
    )
    assert plain.specs == [spec] and made == []  # untouched, and no style needed
    uri = asyncio.run(client.generate(image(), persona=persona, step="Generate"))
    assert uri == "media://images" and images.specs[0].prompt.startswith("gnl-style")
    video = GenerationSpec(media_type="video", prompt="a street", duration_s=25)
    assert (
        asyncio.run(client.generate(video, persona=persona, step="Generate"))
        == "media://videos"
    )
    assert made == [1]  # the style was made once, for both


def test_a_cartoon_genial_cannot_post_without_the_weights_url() -> None:
    def kit() -> CartoonKit:
        raise StyleNotReady("style kind 'lora' needs the weights' URL")

    plain = Spy("plain")
    client = CartoonMedia(plain, kit)  # type: ignore[arg-type]
    with pytest.raises(StepFailed, match="can't post yet"):
        asyncio.run(client.generate(image(), persona=cartoon(), step="Generate"))
    # The others post as before.
    asyncio.run(client.generate(image(), persona=OTHER_CHARACTER, step="Generate"))
    assert len(plain.specs) == 1


def test_an_image_of_a_cartoon_genial_reaches_fal_as_the_loras_request(
    tmp_path: Path,
) -> None:
    lora = LoraWeight(LORA_URL, 1.0)
    made = Lab(tmp_path, fal_provider(result=[IMAGE_ANSWER], files=[PNG]), (lora,))
    made.persona = cartoon()
    client = CartoonMedia(
        Spy("plain"),  # type: ignore[arg-type]
        lambda: CartoonKit(STYLE, made.client, Spy("videos")),  # type: ignore[arg-type]
    )
    asyncio.run(client.generate(image(), persona=made.persona, step="Generate"))
    [submit] = made.provider.submits
    body = submit.body or {}
    assert submit.url.endswith("flux-3/klein/base/text-to-image/lora")
    assert body["prompt"].startswith("gnl-style, A 24-year-old woman")
    assert body["loras"] == [{"path": LORA_URL, "scale": 1.0}]
    assert body["negative_prompt"].startswith("big round eyes, baby face")
    assert "image_urls" not in body  # no references: the edit endpoint is off
    assert made.frames.roughened == []  # no raw look on a cartoon


# --- What the model is told ---


def test_a_cartoon_is_never_asked_for_a_phone_camera_look() -> None:
    for cartoon_text in (CARTOON_STYLE, CARTOON_VIDEO_STYLE):
        for photographic in ("phone", "grain", "unretouched", "handheld"):
            assert photographic not in cartoon_text.replace(
                "a camera, a lens, film, grain", ""
            )
    assert "Raw phone-camera look" in PHOTO_STYLE and "phone video" in VIDEO_STYLE


def test_a_cartoon_has_no_phone_to_hold_at_arms_length() -> None:
    plan = (True, True, True, True)
    photo = " ".join(framings("a topic", plan))
    drawn = " ".join(framings("a topic", plan, cartoon=True))
    assert "selfie" in photo or "selfie" not in drawn  # only the swaps differ
    assert "selfie" not in drawn and "arm's length" not in drawn


def test_a_character_line_with_a_final_stop_leaves_no_stray_period_in_a_post() -> None:
    from genai_social.agents.reasoning.added_prompt import identity_prompt
    from genai_social.agents.schemas.persona import Persona

    persona = cartoon()
    module = persona.module.model_copy(
        update={"character_description": persona.module.character_description + "."}
    )
    persona = Persona(core=persona.core, module=module)
    prompt = styled_image(image(), persona, STYLE).prompt
    assert ".," not in prompt and ".." not in prompt
    assert f"canvas tote bag, {FICTIONAL_PERSON}" in prompt
    assert ".." not in identity_prompt(persona.module)
