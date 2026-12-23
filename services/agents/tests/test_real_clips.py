"""Real clips (ADR 0078): short shots cut like a film scene, one monologue across the cuts,
a frame check that makes a broken video once more, and video days that are big moments."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from genai_social.agents.reasoning.frame_check import RETRY_PART, checked_video
from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.agents.schemas.candidates import PostCandidates
from genai_social.agents.schemas.drafting import FrameCheck, FrameProblem, ShotDraft
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.fakes.video_days import InMemoryVideoDays
from tests.fakes import FakeMedia
from tests.helpers import DRAFT, EMBODIED, IMAGE, setup
from tests.test_improvised import improvised, run_post

FRAMES = (IMAGE,) * 5
VIDEO = GenerationSpec(media_type="video", prompt="a night drive", duration_s=25)


def check(*kinds: str) -> FrameCheck:
    problems = tuple(
        FrameProblem(frame=n, kind=kind, evidence="seen")  # type: ignore[arg-type]
        for n, kind in enumerate(kinds, start=1)
    )
    return FrameCheck(frames=("someone",) * len(FRAMES), problems=problems)


class Parts(FakeMedia):
    def __init__(self, errors: tuple[Exception, ...] = ()) -> None:
        super().__init__(errors=errors)
        self.parts: list[int] = []
        self.previews = FRAMES

    async def generate(self, spec, *, persona, step, part=0):  # type: ignore[no-untyped-def]
        self.parts.append(part)
        return await super().generate(spec, persona=persona, step=step, part=part)


def checked(*answers: FrameCheck, media: Parts | None = None):  # type: ignore[no-untyped-def]
    media = media or Parts()
    fakes = setup(EMBODIED, *answers, media=media)
    kept = asyncio.run(
        checked_video(fakes.deps, EMBODIED, VIDEO, "fake://media/0.mp4", "Generate")
    )
    return kept, media, fakes


def test_a_clean_video_is_kept_and_nothing_is_paid_again() -> None:
    (uri, notes), media, fakes = checked(check())
    assert (uri, notes, media.parts) == ("fake://media/0.mp4", (), [])
    assert fakes.llm.tiers(FrameCheck) == {"frontier"}


def test_a_broken_video_is_made_once_more_and_the_second_is_kept_if_it_passes() -> None:
    (uri, notes), media, _ = checked(check("deformed_hands"), check())
    assert media.parts == [RETRY_PART] and uri == "fake://media/1.mp4"
    assert "deformed_hands" in notes[0] and "it passes" in notes[0]


def test_twice_broken_keeps_the_video_with_fewer_problems_never_a_third() -> None:
    (uri, notes), media, _ = checked(
        check("merged_people"), check("deformed_face", "deformed_body")
    )
    assert media.parts == [RETRY_PART] and uri == "fake://media/0.mp4"
    assert "the first, with fewer, is kept" in notes[0]


def test_a_retry_the_budget_refuses_keeps_the_first_video() -> None:
    media = Parts(errors=(BudgetExceeded("over"),))
    (uri, notes), _, _ = checked(check("deformed_hands"), media=media)
    assert uri == "fake://media/0.mp4" and "BudgetExceeded" in notes[0]


def test_a_video_that_cant_be_seen_is_not_checked() -> None:
    media = Parts()
    media.previews = ()
    (uri, notes), _, fakes = checked(check("deformed_hands"), media=media)
    assert (uri, notes, fakes.llm.count(FrameCheck)) == ("fake://media/0.mp4", (), 0)


def test_the_monologue_runs_on_across_the_cuts() -> None:
    from genai_social.agents.reasoning.drafting_steps import MONOLOGUE, split_narration

    shots = tuple(ShotDraft(prompt="p", duration_s=3) for _ in range(4))
    words = "so I land, grab a taxi, and the city is lit up like it knows, and then"
    parts = [str(s["says"]) for s in split_narration(shots, words + " she calls.")]
    assert " ".join(parts) == words + " she calls."
    assert sum(p.endswith(",") for p in parts) >= 2  # cut at pauses, not sentences
    assert "Never one separate line per shot" in MONOLOGUE


def test_a_video_day_is_a_big_moment_and_a_photo_day_stays_light() -> None:
    friday = datetime(2026, 12, 4, 12, tzinfo=UTC)
    for affordable, wanted in ((True, "big moment"), (False, "can stay light")):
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
    assert body["elements"][1] == {
        "frontal_image_url": "data:image/png;base64,b2RpbGU="
    }
    assert "@Element2 hands her a key" in body["multi_prompt"][0]["prompt"]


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
