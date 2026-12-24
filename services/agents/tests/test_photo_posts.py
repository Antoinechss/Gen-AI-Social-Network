"""Photo posts of 1 to 4 images (ADR 0028, contract 0.8.0)."""

from typing import Any

import pytest
from pydantic import ValidationError

from genai_social.agents.reasoning.drafting_steps import photo_plan
from genai_social.agents.reasoning.raw_look import NO_PERSON, RAW_LOOK_AVOID
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.drafting import (
    PHOTO_SPECS,
    Carousel3,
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
    photo_answer,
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
    Slide(prompt="the market stall", alt_text="A stall full of fruit."),
    Slide(prompt="the walk home", alt_text="A narrow street at dusk."),
)
PHOTOS = photo_answer(
    Carousel3,
    ("breakfast on a balcony", "Coffee."),
    *((s.prompt, s.alt_text) for s in SLIDES),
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


def test_each_image_is_a_required_field_so_the_model_cannot_skip_it() -> None:
    schema = Carousel3.model_json_schema()
    assert {"image_1", "image_2", "image_3"} <= set(schema["required"])
    fakes = photo_run(character_inspection(images=3))
    [prompt] = fakes.llm.prompts(Carousel3)
    assert "nobody in it" in prompt and "image_1 (the cover) to image_3" in prompt


def test_a_video_never_has_slides() -> None:
    fakes = setup(
        EMBODIED,
        VisualSpec(prompt="breakfast", shots=VISUAL.shots, more_slides=SLIDES),
    )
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
    assert again.prompt.split("\n")[0] == (
        "the market stall. A natural body in a natural, possible pose."
    )  # what it must be, said in its prompt too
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


GENIAL = WHO.index(True) + 1  # the image the genial is in


def test_when_the_genials_image_fails_twice_another_post_is_planned() -> None:
    """Salomé's post (2026-12-24) went to review with only its scenery: never again."""
    text = problem(GENIAL, "readable_text")
    fakes = setup(
        EMBODIED, IMAGE_POST, DRAFT, PHOTOS,
        flagged(text), flagged(problem(1, "readable_text"), images=1),
        character_inspection(images=3),
    )  # fmt: skip
    fakes.media.previews = (IMAGE,)

    assert run(EMBODIED, fakes).status == "submitted"

    assert (
        len(fakes.media.specs) == 3 + 1 + 3
    )  # a post, its one second try, another post
    second_try = fakes.media.specs[3]
    assert "a screen is seen from behind or switched off" in second_try.prompt
    assert "signs, lettering" in second_try.negative_prompt
    assert fakes.media.parts == [
        0,
        1,
        2,
        10 + GENIAL - 1,
        100,
        101,
        102,
    ]  # jobs of its own
    assert fakes.llm.count(type(IMAGE_POST)) == 2  # planned again
    [request] = fakes.platform.submitted
    assert {request.media_uri, *request.more_media_uris} == {
        f"fake://media/{n}.png" for n in (5, 6, 7)
    }  # only the new post's images
    [replan] = [p for p in fakes.llm.prompts(type(IMAGE_POST))[1:]]
    assert "no image of the genial passed the check" in replan


def test_a_post_whose_genial_never_passes_is_dropped_within_its_retries() -> None:
    rounds = (
        flagged(problem(GENIAL, "brand_lookalike")),
        flagged(problem(1), images=1),
    )
    fakes = setup(EMBODIED, IMAGE_POST, DRAFT, PHOTOS, *(rounds * 3))
    fakes.media.previews = (IMAGE,)

    result = run(EMBODIED, fakes)

    assert result.status == "dropped" and "no image of the genial" in (
        result.reason or ""
    )
    assert fakes.platform.submitted == []
    assert len(fakes.media.specs) == 3 * 4  # 3 posts and 3 second tries, never more


def test_a_scenery_image_that_fails_twice_is_dropped_and_the_genial_post_goes_on() -> (
    None
):
    scenery = next(n for n in (1, 2, 3) if n != GENIAL)
    fakes = photo_run(flagged(problem(scenery)), flagged(problem(1), images=1))
    [request] = fakes.platform.submitted
    assert len(request.more_media_uris) == 1  # 2 of 3 images, the genial's among them
    assert fakes.llm.count(type(IMAGE_POST)) == 1


def test_every_photo_pattern_has_the_genial_in_it() -> None:
    from genai_social.agents.reasoning.drafting_steps import PHOTO_PATTERNS

    assert all(any(pattern) for pattern in PHOTO_PATTERNS)


def test_the_image_spec_and_its_critique_keep_props_without_writing() -> None:
    from genai_social.agents.reasoning.drafting_steps import PROPS_WITHOUT_TEXT
    from genai_social.agents.schemas.drafting import TextCritique

    fakes = photo_run(character_inspection(images=3))
    [prompt] = fakes.llm.prompts(Carousel3)
    assert PROPS_WITHOUT_TEXT in prompt
    assert "a screen is seen from behind or switched off" in prompt
    [critique] = fakes.llm.prompts(TextCritique)
    assert "laptop's lid with a logo" in critique and "Choose respec" in critique


def test_how_many_images_and_who_is_in_them_comes_from_code() -> None:
    assert {len(photo_plan(f"topic {n}")) for n in range(200)} == set(PHOTO_SPECS)
    visual = PHOTOS.to_visual((False, True, False))
    assert [visual.shows_person, *(s.shows_person for s in visual.more_slides)] == [
        False,
        True,
        False,
    ]
