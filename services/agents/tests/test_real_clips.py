"""Real clips (ADR 0078): short shots cut like a film scene, one monologue across the cuts,
a frame check that makes a broken video once more, and video days that are big moments."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from genai_social.agents.reasoning.frame_check import (
    GAP_FIX,
    RETRY_PART,
    checked_video,
    retake_spec,
)
from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.agents.schemas.candidates import PostCandidates
from genai_social.agents.schemas.drafting import FrameCheck, FrameProblem, ShotDraft
from genai_social.agents.schemas.loop import GenerationSpec, Shot
from genai_social.fakes.video_days import InMemoryVideoDays
from tests.fakes import FakeMedia
from tests.helpers import DRAFT, EMBODIED, IMAGE, setup
from tests.test_improvised import improvised, run_post

FRAMES = (IMAGE,) * 5
LENGTHS = (3, 3, 3, 3, 3, 3, 3, 4)
SHOTS = tuple(
    Shot(prompt=f"shot {n}", duration_s=s, says=f"line {n}")
    for n, s in enumerate(LENGTHS, start=1)
)
VIDEO = GenerationSpec(
    media_type="video",
    prompt="a night drive",
    duration_s=25,
    shots=SHOTS,
    voice=EMBODIED.module.voice,
    narration_script=" ".join(s.says for s in SHOTS),
    audio="narration",
)
FIRST = "fake://media/0.mp4"


def check(*problems: tuple[int, str]) -> FrameCheck:
    found = tuple(
        FrameProblem(frame=frame, kind=kind, evidence="seen", fix=f"fix {kind}")  # type: ignore[arg-type]
        for frame, kind in problems
    )
    return FrameCheck(frames=("someone",) * len(FRAMES), problems=found)


class Parts(FakeMedia):
    """Fake media that shows the clip's frames (FakeMedia keeps each job's part)."""

    def __init__(self, errors: tuple[Exception, ...] = ()) -> None:
        super().__init__(errors=errors)
        self.previews = FRAMES


def checked(*answers: FrameCheck, media: Parts | None = None):  # type: ignore[no-untyped-def]
    media = media or Parts()
    fakes = setup(EMBODIED, *answers, media=media)
    kept = asyncio.run(checked_video(fakes.deps, EMBODIED, VIDEO, FIRST, "Generate"))
    return kept, media, fakes


def test_a_clean_video_is_kept_and_nothing_is_paid_again() -> None:
    (uri, notes), media, fakes = checked(check())
    assert (uri, notes, media.parts) == (FIRST, (), [])
    assert fakes.llm.tiers(FrameCheck) == {"frontier"}
    prompt = fakes.llm.prompts(FrameCheck)[0]
    # Each frame is placed in its shot: 5 frames of 25 s, at 2.5, 7.5, 12.5, 17.5, 22.5.
    assert (
        'Frame 3, at 12 s, is in shot 5 of 8, which shows: shot 5; the line said: "line 5"'
        in prompt
    )
    assert "wrong_seat" in prompt and "look_changes" in prompt


def test_only_the_bad_shot_is_made_again_and_spliced_into_the_clip() -> None:
    (uri, notes), media, _ = checked(check((3, "wrong_seat")), check())
    assert media.parts == [RETRY_PART + 4]  # shot 5, not a new clip
    [retake] = media.specs
    assert retake.retake and not retake.shots and retake.duration_s == 3
    assert "shot 5. fix wrong_seat" in retake.prompt
    assert retake.narration_script == "line 5" and retake.voice is not None
    assert media.spliced == [(FIRST, "fake://media/1.mp4", 12.0, 15.0)]
    assert uri == "fake://media/spliced-1.mp4"
    assert "shot 5 (frame 3), wrong_seat" in notes[0] and "it passes" in notes[0]


def test_a_new_clip_with_no_fewer_problems_is_not_kept() -> None:
    (uri, notes), _, _ = checked(
        check((1, "merged_people")), check((2, "deformed_face"))
    )
    assert uri == FIRST and "the first video is kept" in notes[0]
    (uri, notes), _, _ = checked(
        check((1, "merged_people"), (4, "object_jumps")), check((2, "deformed_face"))
    )
    assert uri == "fake://media/spliced-2.mp4" and "with fewer, is kept" in notes[0]


def test_at_most_two_shots_are_made_again_the_worst_first() -> None:
    problems = check(
        (1, "look_changes"),
        (3, "wrong_place"),
        (3, "object_jumps"),
        (5, "deformed_hands"),
    )
    (_, _), media, _ = checked(problems, check())
    assert media.parts == [RETRY_PART + 4, RETRY_PART + 0]
    assert media.spliced[1][0] == "fake://media/spliced-1.mp4"  # one clip, both fixes


def test_a_retake_the_budget_refuses_keeps_the_first_video() -> None:
    media = Parts(errors=(BudgetExceeded("over"),))
    (uri, notes), _, _ = checked(check((2, "deformed_hands")), media=media)
    assert uri == FIRST and "BudgetExceeded" in notes[0] and media.spliced == []


def test_a_video_that_cant_be_seen_or_heard_is_not_checked() -> None:
    media = Parts()
    media.previews = ()
    (uri, notes), _, fakes = checked(check((1, "deformed_hands")), media=media)
    assert (uri, notes, fakes.llm.count(FrameCheck)) == (FIRST, (), 0)


def test_speech_that_stops_or_ends_early_makes_its_shot_again() -> None:
    """The owner heard 3 s of silence mid-clip and 4 s at the end (ADR 0079)."""
    media = Parts()
    media.previews = ()
    media.quiet[FIRST] = ((0.0, 0.9), (11.8, 14.8), (16.0, 17.2), (20.8, 25.0))
    (uri, notes), _, _ = checked(media=media)
    assert media.parts == [RETRY_PART + 4, RETRY_PART + 7]  # shots 5 and 8
    assert all(GAP_FIX in s.prompt for s in media.specs)
    assert "shot 5: 3.0 s with no speech from 11.8 s" in notes[0]
    assert "shot 8: 4.2 s with no speech at the end" in notes[0]
    assert "couldn't be checked" in notes[0] and uri == "fake://media/spliced-2.mp4"
    media = Parts()
    media.previews = ()
    media.quiet[FIRST] = ((24.5, 25.0),)  # a breath after the last word
    assert checked(media=media)[0] == (FIRST, ())


def test_a_two_second_shot_is_made_in_three_and_a_silent_video_has_no_gaps() -> None:
    short = VIDEO.model_copy(
        update={
            "shots": (
                *SHOTS[:7],
                SHOTS[7].model_copy(update={"duration_s": 2}),
                Shot(prompt="end", duration_s=2, says="bye"),
            )
        }
    )
    assert retake_spec(short, 7, ("x",)).duration_s == 3
    media = Parts()
    media.previews = ()
    media.quiet[FIRST] = ((0.0, 25.0),)
    ambient = VIDEO.model_copy(update={"narration_script": None, "voice": None})
    fakes = setup(EMBODIED, media=media)
    kept = asyncio.run(checked_video(fakes.deps, EMBODIED, ambient, FIRST, "Generate"))
    assert kept == (FIRST, ())


def test_the_monologue_runs_on_across_the_cuts() -> None:
    from genai_social.agents.reasoning.drafting_steps import MONOLOGUE, split_narration

    shots = tuple(ShotDraft(prompt="p", duration_s=3) for _ in range(4))
    words = "so I land, grab a taxi, and the city is lit up like it knows, and then"
    parts = [str(s["says"]) for s in split_narration(shots, words + " she calls.")]
    assert " ".join(parts) == words + " she calls."
    assert sum(p.endswith(",") for p in parts) >= 2  # cut at pauses, not sentences
    assert "Never one separate line per shot" in MONOLOGUE


def test_a_video_day_is_a_big_moment_and_a_photo_day_a_smaller_one() -> None:
    friday = datetime(2026, 12, 4, 12, tzinfo=UTC)
    for affordable, wanted in (
        (True, "big moment"),
        (False, "a smaller moment than a video"),
    ):
        fakes, _ = improvised(*([] if affordable else [DRAFT]))
        fakes.media.affordable = affordable
        fakes.deps = replace(
            fakes.deps, video_days=InMemoryVideoDays(), clock=lambda: friday
        )
        run_post(fakes)
        [prompt] = fakes.llm.prompts(PostCandidates)
        assert wanted in prompt


def test_the_shots_are_written_as_a_film_scene() -> None:
    from genai_social.agents.reasoning.drafting_steps import CLIP_RULES

    for kind in ("wide shot", "detail", "aerial", "close-ups", "reveal"):
        assert kind in CLIP_RULES
    assert "never a move forced on every shot" in CLIP_RULES


def test_someone_who_comes_back_gets_one_portrait_then_it_is_reused() -> None:
    from genai_social.agents.reasoning.context import PipelineContext
    from genai_social.agents.reasoning.portraits import PortraitLook, portraits_for
    from genai_social.agents.schemas.memory import PostNote, StoryState
    from genai_social.fakes.story import InMemoryStoryStore
    from tests.helpers import plan

    store = InMemoryStoryStore()
    pid = EMBODIED.core.id
    first = StoryState(recent_posts=(PostNote(people=("Odile",)),))
    asyncio.run(store.save_story_state(pid, first, "test", "a post with Odile"))
    fakes = setup(EMBODIED, PortraitLook(look="a woman of sixty, grey bun, red coat"))
    fakes.deps = replace(fakes.deps, story=store)
    ctx = PipelineContext(
        persona=EMBODIED, plan=plan().model_copy(update={"people": ("Odile", "Max")})
    )

    cast = asyncio.run(portraits_for(fakes.deps, ctx))
    assert [c.name for c in cast] == ["Odile"]  # Max is new: no portrait yet
    [portrait] = fakes.media.specs
    assert portrait.portrait_of == "a woman of sixty, grey bun, red coat"
    assert not portrait.shows_person and not portrait.reference_images
    again = asyncio.run(portraits_for(fakes.deps, ctx))
    assert again == cast and len(fakes.media.specs) == 1  # made once


def test_a_long_look_is_cut_at_a_word_not_refused() -> None:
    """Models wrote looks of about 200 characters: refused at 160, the person got no
    portrait (the first improvised bench run, 12 times)."""
    from genai_social.agents.reasoning.portraits import LOOK_CHARS, PortraitLook, cut

    long = (
        "Woman in her early thirties, tall and lean, sharp cheekbones, dark hair in a low "
        "knot, small gold hoops, a camel coat over a black turtleneck and dark tailored trousers."
    )
    assert len(long) > LOOK_CHARS and PortraitLook(look=long).look == long
    short = cut(long)
    assert len(short) <= LOOK_CHARS and long.startswith(short)
    assert long[len(short)] == " " and not short.endswith(",")
    assert cut("  a man of forty, grey beard ") == "a man of forty, grey beard"


def test_a_portrait_goes_with_the_clip_as_an_element(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from genai_social.agents.schemas.loop import CastLook, Shot
    from tests.test_media_client import attempt, narration_lab

    lab, spec = narration_lab(tmp_path)
    (tmp_path / "media").mkdir(exist_ok=True)
    picture = tmp_path / "odile.png"
    picture.write_bytes(b"odile")
    uri = lab.storage.save(picture, f"{uuid4()}.png")
    shots = (
        Shot(prompt="Odile hands her a key", duration_s=10, says="Look at this."),
        Shot(prompt="a car pulls away", duration_s=12, says="We go."),
        Shot(prompt="she turns back", duration_s=8, says=""),
    )
    odile = CastLook(name="Odile", look="a woman of sixty", uri=uri)
    attempt(lab, spec.model_copy(update={"shots": shots, "cast": (odile,)}))

    body = lab.provider.submits[-1].body or {}
    assert len(body["elements"]) == 2
    odile_seen = "data:image/png;base64,b2RpbGU="
    assert body["elements"][
        1
    ] == {  # Kling wants 1 to 3 more views: the portrait itself
        "frontal_image_url": odile_seen,
        "reference_image_urls": [odile_seen],
    }
    assert "@Element2 hands her a key" in body["multi_prompt"][0]["prompt"]


def test_a_clip_with_two_side_characters_is_what_kling_v4_accepts(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Every post with named side characters was refused with HTTP 422 (2026-12-26: Mira and
    Tomas, Margaux): their elements had no `reference_image_urls`."""
    from genai_social.agents.schemas.loop import CastLook, Shot
    from tests.fal_kling_v4 import V4ReferenceToVideoInput
    from tests.test_media_client import attempt, narration_lab

    lab, spec = narration_lab(tmp_path)
    (tmp_path / "media").mkdir(exist_ok=True)
    cast = []
    for name in ("Mira", "Tomas"):
        picture = tmp_path / f"{name}.png"
        picture.write_bytes(name.encode())
        uri = lab.storage.save(picture, f"{uuid4()}.png")
        cast.append(CastLook(name=name, look=f"{name}, a friend", uri=uri))
    shots = (
        Shot(prompt="Mira pours the coffee", duration_s=10, says="Look at this."),
        Shot(prompt="Tomas laughs at the counter", duration_s=12, says="We go."),
        Shot(prompt="she turns back to them", duration_s=8, says=""),
    )
    attempt(lab, spec.model_copy(update={"shots": shots, "cast": tuple(cast)}))

    body = lab.provider.submits[-1].body or {}
    V4ReferenceToVideoInput.model_validate(body)  # raises on anything fal refuses
    assert len(body["elements"]) == 3
    assert "@Element2 pours" in body["multi_prompt"][0]["prompt"]
    assert "@Element3 laughs" in body["multi_prompt"][1]["prompt"]


def test_the_schema_refuses_the_request_that_kling_refused() -> None:
    import pytest
    from pydantic import ValidationError

    from tests.fal_kling_v4 import V4ReferenceToVideoInput

    shot = {"prompt": "@Element1: she waves", "duration": 30}
    me = {
        "frontal_image_url": "data:a",
        "reference_image_urls": ["data:b"],
        "voice_id": "v",
    }
    good = {"duration": 30, "multi_prompt": [shot], "elements": [me]}
    V4ReferenceToVideoInput.model_validate(good)
    alone = {"frontal_image_url": "data:c"}
    with pytest.raises(ValidationError, match="1 to 3 more views"):
        V4ReferenceToVideoInput.model_validate(good | {"elements": [me, alone]})
    with pytest.raises(ValidationError, match="add up"):
        V4ReferenceToVideoInput.model_validate(good | {"duration": 20})


def test_a_cartoon_still_tells_the_look_and_a_portrait_is_no_scene() -> None:
    from genai_social.agents.reasoning.portraits import portrait_spec, with_cast
    from genai_social.agents.schemas.loop import CastLook
    from genai_social.spawn.cartoon_media import styled_image
    from genai_social.spawn.config import load_spawn_config
    from genai_social.spawn.style import load_style

    style = load_style(load_spawn_config(), "https://weights.example/lora.safetensors")
    made = styled_image(portrait_spec("a woman of sixty"), EMBODIED, style)
    assert "a woman of sixty" in made.prompt and "no people" not in made.negative_prompt
    odile = CastLook(name="Odile", look="a woman of sixty", uri="media://o.png")
    still = GenerationSpec(
        media_type="image", prompt="Odile laughs at the bar", cast=(odile,)
    )
    assert "Odile is a woman of sixty" in styled_image(still, EMBODIED, style).prompt
    assert with_cast(still, "the empty bar").cast == ()
