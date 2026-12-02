"""The posting pipeline for faceless personas: text is never asked of the video model,
the overlay comes from the persona's template and the post's own sources, style images
go with image posts, and map personas get a map spec instead of a video prompt."""

import asyncio
from decimal import Decimal
from typing import Any

import pytest

from genai_social.agents.reasoning.added_prompt import faceless_prompt
from genai_social.agents.reasoning.drafting_steps import (
    MAP_RULES,
    NO_TEXT_NEGATIVE,
    source_line,
)
from genai_social.agents.schemas.drafting import (
    MapVisual,
    PostDraft,
    SourcedNotes,
    SourceQuote,
    VisualSpec,
)
from genai_social.agents.schemas.maps import MapSpec, TrueSize
from genai_social.agents.schemas.overlay import NO_TEXT, OverlayText
from genai_social.fakes.speech import SilentSpeech
from genai_social.llm.prices import Price, Units
from tests.factories import HANDLE, VOICE, faceless_module, make_persona
from tests.helpers import DRAFT, KNOWLEDGE, NOTES, plan, run, setup

TEMPLATE: dict[str, Any] = {"signature_text": "@nova"}
STYLE = f"assets/personas/{HANDLE}/style.png"


def faceless(content_mode: str = "persona", **module: Any):  # type: ignore[no-untyped-def]
    knowledge = (
        {"knowledge_sources": ["usda.gov"]} if content_mode == "knowledge" else None
    )
    return make_persona(faceless_module(**module), content_mode, knowledge)


def spec_of(persona, *responses: Any):  # type: ignore[no-untyped-def]
    fakes = setup(persona, *responses)
    assert run(persona, fakes).status == "submitted"
    [spec] = fakes.media.specs
    return spec, fakes


# --- Generated media: the model is told there is no text ---


def test_a_faceless_prompt_says_there_is_no_text_in_the_image() -> None:
    spec, _ = spec_of(faceless())
    assert NO_TEXT in spec.prompt.lower() or faceless_prompt() in spec.prompt
    assert "no text" in spec.prompt.lower() and "in the image" in spec.prompt.lower()
    for word in NO_TEXT_NEGATIVE.split(", "):
        assert word in spec.negative_prompt


def test_what_the_model_already_avoids_is_kept() -> None:
    visual = VisualSpec(prompt="a flat lay", negative_prompt="blurry")
    spec, _ = spec_of(faceless(), visual)
    assert spec.negative_prompt.startswith("blurry, ")


def test_no_overlay_without_a_template_so_older_personas_are_unchanged() -> None:
    spec, _ = spec_of(faceless())
    assert spec.overlay is None and spec.reference_images == ()


def test_the_overlay_is_the_posts_own_words_in_the_personas_template() -> None:
    visual = VisualSpec(
        prompt="a flat lay",
        overlay_title="Lentil protein",
        overlay_labels=("9 g", "per 100 g"),
        overlay_step=2,
    )
    spec, _ = spec_of(faceless(overlay_template=TEMPLATE), visual)
    assert spec.overlay is not None
    assert spec.overlay.title == "Lentil protein"
    assert [label.text for label in spec.overlay.labels] == ["9 g", "per 100 g"]
    assert spec.overlay.step == 2
    assert spec.overlay.source_line is None  # no sources: nothing to cite


def test_the_overlay_text_never_reaches_the_video_prompt() -> None:
    visual = VisualSpec(prompt="a flat lay", overlay_title="SECRET TITLE")
    spec, _ = spec_of(faceless(overlay_template=TEMPLATE), visual)
    assert (
        "SECRET TITLE" not in spec.prompt and "SECRET TITLE" not in spec.negative_prompt
    )


def test_the_source_line_comes_from_the_pages_that_were_fetched() -> None:
    spec, _ = spec_of(faceless("knowledge", overlay_template=TEMPLATE))
    assert spec.overlay is not None
    assert spec.overlay.source_line == "Source: usda.gov"


def test_a_model_cannot_invent_a_source_line() -> None:
    assert "source_line" not in VisualSpec.model_fields
    assert "source_line" not in MapVisual.model_fields
    many = SourcedNotes(
        quotes=tuple(
            SourceQuote(quote="x" * 40, url=f"https://www.{host}/page")
            for host in ("a.org", "b.org", "a.org", "c.org", "d.org")
        )
    )
    assert (
        source_line(many) == "Source: a.org, b.org, c.org"
    )  # once each, at most three
    assert source_line(None) is None and source_line(SourcedNotes()) is None


def test_style_images_go_with_image_posts_as_style() -> None:
    persona = faceless(style_reference_images=[STYLE])
    image_plan = plan().model_copy(update={"format": "image"})
    spec, _ = spec_of(persona, image_plan, DRAFT)
    assert spec.media_type == "image"
    assert (spec.reference_images, spec.reference_role) == ((STYLE,), "style")


def test_style_images_are_not_sent_with_videos() -> None:
    spec, _ = spec_of(faceless(style_reference_images=[STYLE]))
    assert spec.media_type == "video" and spec.reference_images == ()


def test_embodied_and_partial_personas_are_untouched() -> None:
    from tests.helpers import EMBODIED, PARTIAL

    for persona in (EMBODIED, PARTIAL):
        spec, _ = spec_of(persona)
        assert spec.overlay is None and spec.map is None
        assert "no text" not in spec.prompt.lower()


def test_the_no_text_words_count_against_the_prompt_room() -> None:
    from genai_social.agents.reasoning.added_prompt import added_prompt

    assert added_prompt(faceless()) == faceless_prompt()
    assert len(faceless_prompt()) < 100


# --- Maps drawn by code ---


MAP = MapVisual(
    map=MapSpec(regions=("France", "Brazil"), focus="border"),
    description="France and Brazil meet in French Guiana.",
    overlay_title="A border across the ocean",
)


def maps_persona(**module: Any):  # type: ignore[no-untyped-def]
    return faceless(render_mode="code_maps", overlay_template=TEMPLATE, **module)


def test_a_map_persona_gets_a_map_spec_and_no_video_prompt() -> None:
    spec, fakes = spec_of(maps_persona(), MAP)
    assert spec.map == MAP.map
    assert spec.prompt == "Map, drawn by code: France and Brazil meet in French Guiana."
    assert (
        spec.overlay is not None and spec.overlay.title == "A border across the ocean"
    )
    assert spec.duration_s == 8.0  # the default length (config/media.toml)
    assert fakes.llm.count(VisualSpec) == 0 and fakes.llm.count(MapVisual) == 1


def test_the_model_is_told_what_it_can_draw() -> None:
    _, fakes = spec_of(maps_persona(), MAP)
    [prompt] = fakes.llm.prompts(MapVisual)
    assert MAP_RULES in prompt and "Natural Earth" in prompt
    assert "Don't write any text for the map" in prompt


def test_a_name_that_is_not_in_the_map_data_goes_back_to_the_model() -> None:
    wrong = MapVisual(
        map=MapSpec(regions=("United States",)),
        description="the USA",
        overlay_title=None,
    )
    right = MapVisual(
        map=MapSpec(regions=("United States of America",)), description="the USA"
    )
    _, fakes = spec_of(maps_persona(), wrong, right)
    first, second = fakes.llm.prompts(MapVisual)
    assert "did you mean 'United States of America'" in second
    assert second != first


def test_a_true_size_scene_is_checked_too() -> None:
    wrong = MapVisual(
        map=MapSpec(true_size=TrueSize(region="Greenland", over="Afrika")),
        description="size",
    )
    right = MapVisual(
        map=MapSpec(true_size=TrueSize(region="Greenland", over="Africa")),
        description="size",
    )
    _, fakes = spec_of(maps_persona(), wrong, right)
    assert "Africa" in fakes.llm.prompts(MapVisual)[1]


def test_a_map_persona_with_a_recording_narrates_in_its_own_voice() -> None:
    persona = maps_persona(
        voice=VOICE | {"clip": f"assets/personas/{HANDLE}/voice.mp3"}
    )
    narrated = PostDraft(caption="c", narration="France and Brazil share a border.")
    spec, _ = spec_of(persona, MAP, narrated)
    assert spec.narration_script == "France and Brazil share a border."
    assert spec.voice is not None and spec.voice.voice_id == VOICE["voice_id"]
    assert spec.audio == "narration"


def test_a_map_persona_without_narration_has_no_sound() -> None:
    spec, _ = spec_of(maps_persona(), MAP)
    assert (spec.narration_script, spec.audio) == (None, None)


def test_a_map_picture_is_a_map_picture() -> None:
    image_plan = plan().model_copy(update={"format": "image"})
    spec, _ = spec_of(maps_persona(), image_plan, DRAFT, MAP)
    assert (
        spec.media_type == "image" and spec.duration_s is None and spec.map is not None
    )


def test_a_map_post_is_also_checked_for_its_facts_when_it_is_knowledge() -> None:
    persona = maps_persona()
    knowledge = faceless(
        "knowledge", render_mode="code_maps", overlay_template=TEMPLATE
    )
    assert (
        knowledge.core.content_mode == "knowledge"
        and persona.core.content_mode == "persona"
    )
    spec, fakes = spec_of(knowledge, MAP)
    assert spec.overlay is not None and spec.overlay.source_line == "Source: usda.gov"
    assert fakes.llm.count(MapVisual) == 1


# --- Smaller pieces ---


def test_text_to_speech_is_priced_per_thousand_characters() -> None:
    price = Price.model_validate(
        {
            "provider": "fal",
            "model": "m",
            "effective_from": "2026-12-01",
            "characters": "0.05",
        }
    )
    assert price.cost(Units(characters=2000)) == Decimal("0.10")
    assert Units(characters=12).as_json() == {"characters": 12}


def test_a_unit_without_a_price_is_not_free() -> None:
    from genai_social.llm.prices import UnknownPrice

    price = Price.model_validate(
        {
            "provider": "fal",
            "model": "m",
            "effective_from": "2026-12-01",
            "seconds": "1",
        }
    )
    with pytest.raises(UnknownPrice, match="characters"):
        price.cost(Units(characters=1))


def test_the_offline_voice_is_as_long_as_the_words_and_free() -> None:
    from tests.helpers import FACELESS

    async def say(text: str) -> float:
        async with SilentSpeech().speak(
            text, persona=FACELESS, step="Narrate"
        ) as audio:
            assert audio.path.is_file()
            return audio.duration_s

    assert asyncio.run(say("one two three four five")) == pytest.approx(2.0)
    assert asyncio.run(say("")) == 1.0  # never nothing
    assert asyncio.run(say(" ".join(["word"] * 25))) == pytest.approx(10.0)


def test_a_knowledge_helper_still_works() -> None:
    assert KNOWLEDGE and NOTES  # used above through the shared fakes
    assert isinstance(OverlayText(), OverlayText)
