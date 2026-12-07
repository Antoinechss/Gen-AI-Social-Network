"""Photo posts of 1 to 4 images (ADR 0028, contract 0.8.0)."""

from typing import Any

import pytest
from pydantic import ValidationError

from genai_social.agents.reasoning.drafting_steps import photo_plan
from genai_social.agents.reasoning.raw_look import NO_PERSON, RAW_LOOK_AVOID
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.drafting import (
    PHOTO_PLAN_KEY,
    SlideProblem,
    VisualSpec,
)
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

TOPIC = next(
    t for t in (f"meal prep {n}" for n in range(99)) if len(photo_plan(t)) == 3
)
IMAGE_POST = plan().model_copy(update={"format": "image", "topic": TOPIC})
WHO = photo_plan(TOPIC)  # whether the character is in each image
SLIDES = (
    Slide(
        prompt="the market stall",
        alt_text="A stall full of fruit.",
        shows_person=WHO[1],
    ),
    Slide(
        prompt="the walk home", alt_text="A narrow street at dusk.", shows_person=WHO[2]
    ),
)
PHOTOS = VisualSpec(
    prompt="breakfast on a balcony",
    alt_text="Coffee.",
    shows_person=WHO[0],
    more_slides=SLIDES,
)


def test_every_image_of_a_photo_post_is_made_checked_and_submitted() -> None:
    fakes = setup(EMBODIED, IMAGE_POST, DRAFT, PHOTOS, character_inspection(images=3))
    fakes.media.previews = (IMAGE,)

    assert run(EMBODIED, fakes).status == "submitted"

    assert len(fakes.media.specs) == 3
    assert [s.prompt.split("\n")[0] for s in fakes.media.specs] == [
        "breakfast on a balcony",
        "the market stall",
        "the walk home",
    ]
    # Only an image with the character in it has their look and their photos.
    for spec, person in zip(fakes.media.specs, WHO, strict=False):
        assert (FICTIONAL_PERSON in spec.prompt) is person
        assert bool(spec.reference_images) is person
        assert spec.shows_person is person
        assert (NO_PERSON in spec.negative_prompt) is not person
        assert RAW_LOOK_AVOID.split(",")[0] in spec.negative_prompt
    assert sum(WHO) <= 1  # at least half of the images show something else
    [request] = fakes.platform.submitted
    assert len(request.more_media_uris) == 2
    assert len({request.media_uri, *request.more_media_uris}) == 3
    assert request.image_alts == (
        "Coffee.",
        "A stall full of fruit.",
        "A narrow street at dusk.",
    )


def test_the_model_cannot_put_the_character_in_an_image_meant_to_be_a_scene() -> None:
    wrong = PHOTOS.model_copy(update={"shows_person": not WHO[0]})
    fakes = setup(
        EMBODIED, IMAGE_POST, DRAFT, wrong, PHOTOS, character_inspection(images=3)
    )
    fakes.media.previews = (IMAGE,)
    assert run(EMBODIED, fakes).status == "submitted"
    [first, *_] = fakes.llm.prompts(VisualSpec)
    assert "nobody in it" in first and "shows_person" in first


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


# --- A second try, then dropped (ADR 0032) ---


def problem(image: int, kind: str = "impossible_anatomy") -> SlideProblem:
    return SlideProblem(image=image, kind=kind, evidence="torso lying, legs sitting")  # type: ignore[arg-type]


def flagged(*problems: SlideProblem, images: int = 3) -> Any:
    return character_inspection(images=images).model_copy(update={"problems": problems})


def media_critique_of(fakes: Any) -> Any:
    context = fakes.platform.contexts[0]
    assert context is not None and context.critique.media is not None
    return context.critique.media


def media_notes(fakes: Any) -> tuple[str, ...]:
    return media_critique_of(fakes).issues  # type: ignore[no-any-return]


def photo_run(*inspections: Any) -> Any:
    fakes = setup(EMBODIED, IMAGE_POST, DRAFT, PHOTOS, *inspections)
    fakes.media.previews = (IMAGE,)
    assert run(EMBODIED, fakes).status == "submitted"
    return fakes


def test_an_image_with_a_blocking_problem_is_made_again_once_and_kept_if_it_passes() -> (
    None
):
    fakes = photo_run(flagged(problem(2)), character_inspection(images=1))

    assert len(fakes.media.specs) == 4  # the second try of image 2
    again = fakes.media.specs[3]
    assert again.prompt.split("\n")[0] == "the market stall"
    assert "deformed anatomy" in again.negative_prompt
    assert fakes.media.paid_by[3][1] == "MediaCritique"  # its cost has its own step
    [request] = fakes.platform.submitted
    assert len(request.more_media_uris) == 2
    assert request.more_media_uris[0].endswith("4.png")
    assert any("made again once" in n for n in media_notes(fakes))


def test_an_image_that_fails_twice_is_dropped_and_the_alt_texts_follow() -> None:
    fakes = photo_run(flagged(problem(2)), flagged(problem(1), images=1))

    [request] = fakes.platform.submitted
    assert len(request.more_media_uris) == 1
    assert request.image_alts == ("Coffee.", "A narrow street at dusk.")


def test_when_every_image_fails_twice_the_cover_is_kept_for_the_admin() -> None:
    every = flagged(problem(1), problem(2), problem(3))
    fakes = photo_run(every, flagged(problem(1), images=1))

    [request] = fakes.platform.submitted
    assert request.more_media_uris == () and request.image_alts == ("Coffee.",)
    assert not media_critique_of(fakes).passed


def test_how_many_images_and_who_is_in_them_comes_from_code() -> None:
    sizes = {len(photo_plan(f"topic {n}")) for n in range(200)}
    assert sizes == {1, 3, 4}
    short = IMAGE_POST.model_copy(update={"topic": "meal prep 1"})
    wrong = (
        PHOTOS.model_copy(update={"more_slides": ()})
        if len(photo_plan(short.topic)) > 1
        else PHOTOS
    )
    with pytest.raises(ValidationError, match="exactly"):
        VisualSpec.model_validate(
            wrong.model_dump(), context={PHOTO_PLAN_KEY: (False, True, False, True)}
        )
