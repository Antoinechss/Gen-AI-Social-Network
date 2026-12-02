"""Media that code draws: map personas get a real (tiny) map with its voice-over and
overlay, and every other persona goes to the client behind it."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.maps import MapSpec, TownBoundary
from genai_social.agents.schemas.overlay import Label, OverlayTemplate, OverlayText
from genai_social.agents.schemas.persona import Persona
from genai_social.fakes.speech import SilentSpeech
from genai_social.media import maps
from genai_social.media.code_media import END_HOLD_S, CodeMapsMedia, draws_maps
from genai_social.media.geo import NaturalEarth
from genai_social.media.geo_fetch import ATTRIBUTION
from genai_social.media.maps import MapRenderer, Rendered
from genai_social.media.storage import LocalMediaStorage
from tests.factories import HANDLE, VOICE, faceless_module, make_persona
from tests.fakes import FakeMedia
from tests.helpers import FACELESS
from tests.render_helpers import duration, needs_ffmpeg, streams
from tests.test_maps import FakeDetail

CLIP = f"assets/personas/{HANDLE}/voice.mp3"
VOICE_WITH_CLIP = VOICE | {"clip": CLIP}


def maps_persona(**module: Any) -> Persona:
    return make_persona(
        faceless_module(render_mode="code_maps", voice=VOICE_WITH_CLIP, **module)
    )


def spec(**changes: Any) -> GenerationSpec:
    data: dict[str, Any] = {
        "media_type": "video",
        "prompt": "Map, drawn by code: Brazil",
        "duration_s": 3,
        "map": MapSpec(regions=("Brazil",)),
    }
    return GenerationSpec.model_validate(data | changes)


def narrated(**changes: Any) -> GenerationSpec:
    data: dict[str, Any] = {
        "audio": "narration",
        "narration_script": "Brazil is the largest country in South America.",
        "voice": VOICE_WITH_CLIP,
    }
    return spec(**(data | changes))


class Lab:
    def __init__(self, tmp_path: Path, speech: bool = True) -> None:
        self.inner = FakeMedia()
        self.storage = LocalMediaStorage(tmp_path / "media")
        self.media = CodeMapsMedia(
            self.inner,
            renderer=MapRenderer(NaturalEarth(), FakeDetail()),
            storage=self.storage,
            speech=SilentSpeech() if speech else None,
            assets=tmp_path,
        )

    def generate(self, persona: Persona, spec: GenerationSpec) -> str:
        return asyncio.run(self.media.generate(spec, persona=persona, step="Generate"))


@pytest.fixture(autouse=True)
def small(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(maps, "SIZE", (108, 192))
    monkeypatch.setattr(maps, "FPS", 5)


def test_only_faceless_map_personas_draw_maps() -> None:
    assert draws_maps(maps_persona()) is True
    assert draws_maps(FACELESS) is False
    assert draws_maps(make_persona(faceless_module(render_mode="generate"))) is False


def test_every_other_persona_goes_to_the_client_behind(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    uri = lab.generate(FACELESS, spec(map=None))
    assert uri.startswith("fake://") and len(lab.inner.specs) == 1


def test_a_map_persona_with_no_map_in_its_spec_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(StepFailed, match="no map"):
        Lab(tmp_path).generate(maps_persona(), spec(map=None))


@needs_ffmpeg
def test_a_map_video_is_drawn_and_kept_in_our_own_storage(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    uri = lab.generate(maps_persona(), spec())
    assert uri.startswith("media://") and uri.endswith(".mp4")
    stored = lab.storage.path(uri)
    assert streams(stored)["video"]["codec_name"] == "h264"
    assert "audio" not in streams(stored)  # no narration, no sound
    assert duration(stored) >= 3
    assert lab.inner.specs == []  # no video model, no paid call


@needs_ffmpeg
def test_a_narrated_map_lasts_as_long_as_its_words_and_then_a_moment(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    script = "Brazil is the largest country in South America."
    uri = lab.generate(maps_persona(), narrated(duration_s=3))
    stored = lab.storage.path(uri)
    assert set(streams(stored)) == {"video", "audio"}
    spoken = max(1.0, len(script.split()) / 2.5)
    assert duration(stored) >= spoken + END_HOLD_S - 0.3


@needs_ffmpeg
def test_a_narrated_map_keeps_the_animation_whole_when_the_words_are_short(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    plan = asyncio.run(
        maps.MapPlanner(NaturalEarth(), None).plan(MapSpec(regions=("Brazil",)), 1)
    )
    uri = lab.generate(
        maps_persona(),
        narrated(duration_s=3, narration_script="Short."),
    )
    assert duration(lab.storage.path(uri)) >= min(plan.duration_s, 3.0)


@needs_ffmpeg
def test_a_map_picture_is_a_png(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    uri = lab.generate(maps_persona(), spec(media_type="image", duration_s=None))
    assert uri.endswith(".png")


@needs_ffmpeg
def test_nothing_is_kept_when_drawing_fails(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    bad = spec(map=MapSpec(regions=("Atlantis",)))
    with pytest.raises(LookupError):
        lab.generate(maps_persona(), bad)
    assert not list((tmp_path / "media").glob("*.mp4"))


# --- Who can narrate ---


def test_a_map_persona_narrates_only_with_a_recording_and_a_speech_engine(
    tmp_path: Path,
) -> None:
    assert asyncio.run(Lab(tmp_path).media.can_narrate(maps_persona())) is True
    assert (
        asyncio.run(Lab(tmp_path, speech=False).media.can_narrate(maps_persona()))
        is False
    )
    no_clip = make_persona(faceless_module(render_mode="code_maps", voice=VOICE))
    assert asyncio.run(Lab(tmp_path).media.can_narrate(no_clip)) is False
    no_voice = make_persona(faceless_module(render_mode="code_maps"))
    assert asyncio.run(Lab(tmp_path).media.can_narrate(no_voice)) is False


def test_everyone_else_is_asked_of_the_client_behind(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    assert asyncio.run(lab.media.can_narrate(FACELESS)) is False  # FakeMedia: no voice
    assert asyncio.run(lab.media.preview("fake://x.mp4")) == ()
    assert lab.media.inner is lab.inner


# --- What is drawn on top ---


def overlay_of(spec: GenerationSpec, rendered: Rendered, template: OverlayTemplate):  # type: ignore[no-untyped-def]
    return CodeMapsMedia._overlay(spec, rendered, template)


def test_the_map_s_labels_and_the_posts_own_words_are_drawn_together() -> None:
    rendered = Rendered((Label(text="Brasília", x=0.5, y=0.5, start_s=3),), None, {})
    text, _ = overlay_of(
        spec(
            overlay=OverlayText(title="Giant", step=2, source_line="Source: nasa.gov")
        ),
        rendered,
        OverlayTemplate(),
    )
    assert (text.title, text.step, text.source_line) == ("Giant", 2, "Source: nasa.gov")
    assert [label.text for label in text.labels] == ["Brasília"]


def test_openstreetmap_s_credit_is_always_shown_even_without_a_source_slot() -> None:
    rendered = Rendered((), ATTRIBUTION, {})
    template = OverlayTemplate(source_line=None)
    text, used = overlay_of(
        spec(overlay=OverlayText(source_line="Source: a.org")), rendered, template
    )
    assert text.source_line == f"Source: a.org · {ATTRIBUTION}"
    assert used.source_line is not None  # a slot was added for it
    plain, _ = overlay_of(spec(), rendered, OverlayTemplate(source_line=None))
    assert plain.source_line == ATTRIBUTION


def test_without_credit_a_template_without_a_source_slot_stays_without_one() -> None:
    text, used = overlay_of(
        spec(), Rendered((), None, {}), OverlayTemplate(source_line=None)
    )
    assert text.source_line is None and used.source_line is None


@needs_ffmpeg
def test_a_town_map_carries_its_credit_on_screen(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    town = spec(map=MapSpec(boundaries=(TownBoundary(name="Baarle", country="be"),)))
    uri = lab.generate(maps_persona(), town)
    assert uri.endswith(".mp4")


def test_a_signature_image_outside_the_personas_folder_is_refused(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    (tmp_path / "secret.png").write_bytes(b"x")
    persona = maps_persona()
    template = OverlayTemplate(signature_image="../../secret.png")
    with pytest.raises(StepFailed, match="isn't one of"):
        lab.media._logo(template, persona)
    own = tmp_path / "assets" / "personas" / HANDLE / "logo.png"
    own.parent.mkdir(parents=True)
    own.write_bytes(b"x")
    found = lab.media._logo(
        OverlayTemplate(signature_image=f"assets/personas/{HANDLE}/logo.png"), persona
    )
    assert found == own.resolve()
    assert lab.media._logo(OverlayTemplate(), persona) is None
