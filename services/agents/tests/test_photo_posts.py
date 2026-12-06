"""Photo posts of 1 to 4 images (ADR 0028, contract 0.8.0)."""

import pytest
from pydantic import ValidationError

from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.drafting import VisualSpec
from genai_social.agents.schemas.loop import GenerationSpec, Slide
from tests.helpers import (
    DRAFT,
    EMBODIED,
    IMAGE,
    VISUAL,
    character_inspection,
    plan,
    run,
    setup,
)

SLIDES = (
    Slide(prompt="the market stall", alt_text="A stall full of fruit."),
    Slide(prompt="the walk home", alt_text="A narrow street at dusk."),
)
PHOTOS = VisualSpec(
    prompt="breakfast on a balcony", alt_text="Coffee.", more_slides=SLIDES
)
IMAGE_POST = plan().model_copy(update={"format": "image"})


def test_every_image_of_a_photo_post_is_made_checked_and_submitted() -> None:
    fakes = setup(EMBODIED, IMAGE_POST, DRAFT, PHOTOS, character_inspection(images=3))
    fakes.media.previews = (IMAGE,)

    assert run(EMBODIED, fakes).status == "submitted"

    assert len(fakes.media.specs) == 3
    assert all(FICTIONAL_PERSON in s.prompt for s in fakes.media.specs)
    assert [s.prompt.split("\n")[0] for s in fakes.media.specs] == [
        "breakfast on a balcony",
        "the market stall",
        "the walk home",
    ]
    [request] = fakes.platform.submitted
    assert len(request.more_media_uris) == 2
    assert len({request.media_uri, *request.more_media_uris}) == 3
    assert request.image_alts == (
        "Coffee.",
        "A stall full of fruit.",
        "A narrow street at dusk.",
    )


def test_a_video_never_has_slides() -> None:
    fakes = setup(EMBODIED, PHOTOS.model_copy(update={"shots": VISUAL.shots}))
    assert run(EMBODIED, fakes).status == "submitted"
    assert len(fakes.media.specs) == 1 and fakes.media.specs[0].more_slides == ()
    with pytest.raises(ValidationError, match="a video has no slides"):
        GenerationSpec(
            media_type="video", prompt="p", duration_s=30, more_slides=SLIDES
        )


def test_a_photo_post_has_at_most_4_images() -> None:
    with pytest.raises(ValidationError, match="more_slides"):
        VisualSpec(prompt="p", more_slides=SLIDES * 2)
