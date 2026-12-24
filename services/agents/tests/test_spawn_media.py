"""A spawn run through the real fal client: no persona in the ledger, the 15 s video, no
raw look, and the owner's approval before a voice (ADR 0034, 0020)."""

import hashlib
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.loop import GenerationSpec, Shot
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.schemas.shared import VoiceProfile
from genai_social.llm.gate import SpendCapExceeded, SpendGate
from genai_social.llm.prices import PriceBook
from genai_social.media.client import WORK_KEY
from genai_social.media.config import LoraWeight, load_media_config
from genai_social.media.fal import FalMediaClient
from genai_social.media.storage import LocalMediaStorage
from genai_social.spawn.calls import SpawnCalls
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.expand import build_persona
from genai_social.spawn.fakes import FakeSpawnLLM, PublishingJudge, _draft
from genai_social.spawn.frames import CartoonFrames
from genai_social.spawn.jobs import FileMediaJobs, approve_voice
from genai_social.spawn.pipeline import Spawner
from genai_social.spawn.run import RunStore
from genai_social.spawn.style import load_style
from tests.fakes import FakeLedger, FakePersonas, FakeTracer
from tests.media_fakes import (
    KEY,
    MP4,
    NOW,
    PNG,
    FakeFrames,
    FakeProvider,
    answer,
    fal_provider,
    media_prices,
)
from tests.spawn_helpers import form, run

IMAGE_ANSWER = answer(200, {"images": [{"url": "https://v3.fal.media/out.png"}]})
VIDEO_ANSWER = answer(200, {"video": {"url": "https://v3.fal.media/out.mp4"}})
CLIP = b"RIFF clip WAVE"


class Lab:
    def __init__(
        self,
        folder: Path,
        provider: FakeProvider,
        loras: tuple[LoraWeight, ...] = (),
        gate: SpendGate | None = None,
    ) -> None:
        self.persona: Persona = build_persona(
            form(), _draft(), style_key="house-v1", angle_names=("a", "b", "c")
        )
        self.ledger = FakeLedger()
        self.frames = FakeFrames()
        self.provider = provider
        self.folder = folder / "run"
        self.jobs = FileMediaJobs(self.folder)
        config = load_media_config("fal")
        self.calls = SpawnCalls(
            ledger=self.ledger,
            prices=PriceBook(media_prices("fal")),
            personas=FakePersonas(),
            tracer=FakeTracer(),
            daily_budget_eur=Decimal(100),
            weekly_media_budget_eur=Decimal(100),
            usd_to_eur=Decimal(1),
            clock=lambda: NOW,
            gate=gate,
        )
        self.client = FalMediaClient(
            api_key=SecretStr(KEY),
            video_seconds=15,
            loras=loras,
            config=config.__class__(
                generation=config.generation.model_copy(
                    update={"poll_interval_s": 0.001}
                ),
                provider=config.provider,
            ),
            calls=self.calls,
            jobs=self.jobs,
            storage=LocalMediaStorage(folder / "media"),
            frames=CartoonFrames(self.frames),
            http=provider,
            assets=self.folder,
            clock=lambda: NOW,
        )
        for path in self.persona.module.reference_images:
            self.file(path, PNG)

    def file(self, name: str, content: bytes) -> None:
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def with_voice(self) -> VoiceProfile:
        """The persona has its voice clip: the client only narrates with the persona's own."""
        clip = f"assets/personas/{self.persona.core.handle}/voice.wav"
        voice = self.persona.module.voice.model_copy(update={"clip": clip})
        module = self.persona.module.model_copy(update={"voice": voice})
        self.persona = Persona(core=self.persona.core, module=module)
        self.file(clip, CLIP)
        return voice

    def spec(self, **changes: Any) -> GenerationSpec:
        refs = self.persona.module.reference_images
        data: dict[str, Any] = {
            "media_type": "video",
            "prompt": f"Stylized film, a street\nCharacter ({FICTIONAL_PERSON}): a woman.",
            "duration_s": 15,
            "reference_images": refs,
            "shots": (Shot(prompt="a", duration_s=5), Shot(prompt="b", duration_s=10)),
        }
        return GenerationSpec.model_validate(data | changes)

    def generate(self, spec: GenerationSpec) -> str:
        return run(self.client.generate(spec, persona=self.persona, step="SpawnIntro"))


def lab(tmp_path: Path, **provider: Any) -> Lab:
    return Lab(tmp_path, fal_provider(**provider))


def test_a_spawn_call_is_in_the_ledger_with_no_persona_and_its_cost_is_kept(
    tmp_path: Path,
) -> None:
    made = lab(tmp_path, result=[IMAGE_ANSWER], files=[PNG])
    made.calls.stage = "looks"
    made.generate(
        GenerationSpec(
            media_type="image",
            prompt=f"a character ({FICTIONAL_PERSON})",
            aspect_ratio="4:5",
        )
    )
    [reservation] = made.ledger.reservations.values()
    assert reservation.persona_id is None  # the ledger's rows point at real personas
    [line] = made.calls.lines
    assert (line.stage, line.step, line.usd) == ("looks", "SpawnIntro", Decimal("0.03"))


def test_the_intro_is_15_seconds_and_the_cartoon_gets_no_raw_look(
    tmp_path: Path,
) -> None:
    made = lab(tmp_path, result=[VIDEO_ANSWER], files=[MP4])
    made.generate(made.spec())
    [submit] = made.provider.submits
    assert submit.body is not None
    assert submit.body["duration"] == 15
    assert [s["duration"] for s in submit.body["multi_prompt"]] == [5, 10]
    assert made.frames.roughened == []  # ADR 0033's look is for photos of people
    [reservation] = made.ledger.reservations.values()
    assert reservation.worst_case_usd == Decimal("0.30")  # 15 s at the fake price


def test_an_agents_video_is_as_long_as_media_toml_says(tmp_path: Path) -> None:
    """25 s (ADR 0043): this client said 30 while posts were 25, and refused them (ADR 0078)."""
    made = lab(tmp_path, result=[VIDEO_ANSWER], files=[MP4])
    with pytest.raises(StepFailed, match="lasts 25 s"):
        run(
            FalMediaClient(
                api_key=SecretStr(KEY),
                config=load_media_config("fal"),
                calls=made.calls,
                jobs=made.jobs,
                storage=made.client._storage,
                frames=made.frames,
                http=made.provider,
                assets=made.folder,
            ).generate(made.spec(), persona=made.persona, step="Generate")
        )


def test_no_voice_is_created_without_the_owners_approval(tmp_path: Path) -> None:
    made = lab(tmp_path, result=[VIDEO_ANSWER], files=[MP4])
    voice = made.with_voice()
    speaking = made.spec(
        voice=voice,
        narration_script="Hello there.",
        shots=(Shot(prompt="a", duration_s=15, says="Hello there."),),
    )
    with pytest.raises(StepFailed, match="approve-voice"):
        made.generate(speaking)
    assert made.provider.submits == []  # nothing was sent, nothing was paid
    assert made.ledger.reservations == {}


def test_an_approval_pays_for_one_voice_of_that_exact_clip(tmp_path: Path) -> None:
    made = lab(
        tmp_path,
        result=[answer(200, {"voice_id": "v1"}), VIDEO_ANSWER],
        files=[MP4],
    )
    voice = made.with_voice()
    sha = hashlib.sha256(CLIP).hexdigest()
    approve_voice(made.folder, made.persona.core.id, "fal", sha, "the owner")
    speaking = made.spec(
        voice=voice,
        narration_script="Hello there.",
        shots=(Shot(prompt="a", duration_s=15, says="Hello there."),),
    )
    made.generate(speaking)
    bodies = [s.body for s in made.provider.submits]
    assert len(bodies) == 2  # the voice, then the video
    assert bodies[1] is not None
    assert bodies[1]["elements"][0]["voice_id"] == "v1"
    assert run(made.jobs.voice("fal", sha)) == "v1"
    # The approval is used: a new clip, or a second voice for this one, needs another.
    assert not run(made.jobs.voice_approved(made.persona.core.id, "fal", sha))


def test_the_jobs_of_a_run_survive_in_its_folder(tmp_path: Path) -> None:
    made = lab(tmp_path, result=[VIDEO_ANSWER], files=[MP4])
    made.generate(made.spec())
    reopened = FileMediaJobs(made.folder)
    [job] = [j for j in (run(reopened.latest(k)) for k in _keys(made)) if j]
    assert job.status == "stored" and job.media_uri is not None


def _keys(made: Lab) -> list[str]:
    import json

    jobs = json.loads((made.folder / "jobs.json").read_text())
    return [j["key"] for j in jobs.values()]


def spawner_for(made: Lab, folder: Path) -> Spawner:
    """A spawner whose paid work goes through the real fal client of `made`."""
    config = load_spawn_config()
    return Spawner(
        config=config,
        style=load_style(config, "https://example.invalid/test-style.safetensors"),
        llm=FakeSpawnLLM(),
        judge=PublishingJudge(),
        media_for=lambda run_id: made.client,
        storage=LocalMediaStorage(folder / "media"),
        store=RunStore(folder / "runs"),
        costs=made.calls,
    )


def test_a_step_that_is_run_again_never_sends_a_job_that_may_have_been_sent(
    tmp_path: Path,
) -> None:
    made = lab(tmp_path, submit=[answer(500)], result=[IMAGE_ANSWER], files=[PNG])
    spawner = spawner_for(made, tmp_path)
    started = run(spawner.new(form()))
    with pytest.raises(StepFailed):  # fal didn't say if it got the jobs
        run(spawner.looks(started))
    assert len(made.provider.submits) == 3  # the three looks are drawn at once
    for _ in range(2):  # Ctrl-C, a crash, the same command again
        with pytest.raises(StepFailed, match="may have been sent"):
            run(spawner.looks(started))
        assert len(made.provider.submits) == 3
    with pytest.raises(StepFailed):  # --again: a new try, paid for on purpose
        run(spawner.looks(started, again=True))
    assert len(made.provider.submits) == 6


def test_a_job_that_was_sent_is_continued_not_sent_again(tmp_path: Path) -> None:
    made = lab(tmp_path, result=[IMAGE_ANSWER], files=[PNG])
    spawner = spawner_for(made, tmp_path)
    started = run(spawner.new(form()))
    run(spawner.looks(started))
    assert len(made.provider.submits) == 3
    started.looks.pop()  # the third one was paid, but the run lost it
    again = run(spawner.looks(started))
    assert len(made.provider.submits) == 3  # its job is found, and not sent
    assert len(again.looks) == 3


def test_a_failed_call_that_was_billed_is_a_cost_of_the_run(tmp_path: Path) -> None:
    made = lab(
        tmp_path, result=[answer(422, {"detail": [{"type": "no"}]})], files=[PNG]
    )
    made.calls.stage = "looks"
    with pytest.raises(StepFailed):
        made.generate(
            GenerationSpec(
                media_type="image", prompt=f"a character ({FICTIONAL_PERSON})"
            )
        )
    assert [line.usd for line in made.calls.lines] == [Decimal("0.03")]


LORA = LoraWeight("https://v3.fal.media/files/x/lora.safetensors", 0.8)
FLUX = "blackforestlabs/flux-3/klein/base/"


def lora_lab(tmp_path: Path) -> Lab:
    return Lab(tmp_path, fal_provider(result=[IMAGE_ANSWER], files=[PNG]), (LORA,))


def image_spec(**changes: Any) -> GenerationSpec:
    data: dict[str, Any] = {
        "media_type": "image",
        "prompt": f"gnls style, a woman, hand-painted ({FICTIONAL_PERSON})",
        "negative_prompt": "glossy, big round eyes",
        "aspect_ratio": "4:5",
    }
    return GenerationSpec.model_validate(data | changes)


def test_a_style_lora_gets_the_flux_request_not_klings(tmp_path: Path) -> None:
    made = lora_lab(tmp_path)
    made.generate(image_spec())
    [submit] = made.provider.submits
    assert submit.url.endswith(f"{FLUX}text-to-image/lora")
    body = submit.body or {}
    assert body["loras"] == [{"path": LORA.url, "scale": 0.8}]
    assert body["image_size"] == {"width": 832, "height": 1040}  # 4:5, under 1 MP
    assert body["negative_prompt"] == "glossy, big round eyes"  # native, not "Avoid:"
    assert (
        body["enable_prompt_expansion"] is False
    )  # fal would rewrite the trigger away
    assert body["prompt"].startswith("gnls style")
    assert "Avoid" not in body["prompt"]
    for kling in ("aspect_ratio", "resolution", "result_type", "image_urls"):
        assert kling not in body


@pytest.mark.parametrize(
    ("ratio", "size"),
    [("1:1", (1024, 1024)), ("9:16", (576, 1024)), ("16:9", (1024, 576))],
)
def test_every_lora_size_stays_within_one_megapixel(
    tmp_path: Path, ratio: str, size: tuple[int, int]
) -> None:
    made = lora_lab(tmp_path)
    made.generate(image_spec(aspect_ratio=ratio))
    body = made.provider.submits[0].body or {}
    width, height = size
    assert body["image_size"] == {"width": width, "height": height}
    assert width * height <= 1024 * 1024 and width % 16 == height % 16 == 0


def test_the_references_of_a_lora_image_are_named_the_first_image(
    tmp_path: Path,
) -> None:
    made = lora_lab(tmp_path)
    refs = made.persona.module.reference_images
    made.generate(image_spec(reference_images=refs[:1]))
    made.generate(image_spec(reference_images=refs[:3]))
    one, three = (s.body or {} for s in made.provider.submits)
    assert made.provider.submits[0].url.endswith(f"{FLUX}edit-image/lora")
    assert len(one["image_urls"]) == 1 and len(three["image_urls"]) == 3
    assert "as in the first image" in one["prompt"] and "@Image" not in one["prompt"]
    assert "the 3 images" in three["prompt"]


def test_no_negative_prompt_is_sent_when_there_is_none(tmp_path: Path) -> None:
    made = lora_lab(tmp_path)
    made.generate(image_spec(negative_prompt=""))
    assert "negative_prompt" not in (made.provider.submits[0].body or {})


def test_a_lora_image_is_priced_per_image_and_a_video_is_still_kling(
    tmp_path: Path,
) -> None:
    made = Lab(
        tmp_path,
        fal_provider(result=[IMAGE_ANSWER, VIDEO_ANSWER], files=[PNG, MP4]),
        (LORA,),
    )
    made.generate(image_spec())
    [reservation] = made.ledger.reservations.values()
    assert reservation.worst_case_usd == Decimal(
        "0.03"
    )  # one image, at the test's price
    made.generate(made.spec())
    assert made.provider.submits[1].url.endswith("kling/v4/reference-to-video")


def test_at_most_three_loras(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="at most 3"):
        Lab(tmp_path, fal_provider(), (LORA,) * 4)


def test_a_fal_call_above_the_cap_is_refused_before_anything_is_sent(
    tmp_path: Path,
) -> None:
    made = Lab(
        tmp_path, fal_provider(result=[IMAGE_ANSWER], files=[PNG]), gate=SpendGate(0)
    )
    with pytest.raises(SpendCapExceeded, match="--max-usd"):
        made.generate(image_spec())
    assert made.provider.submits == [] and made.ledger.reservations == {}
    # With room under the cap it goes through, and the gate has counted it.
    gate = SpendGate("0.05", out=lambda line: None)
    paid = Lab(
        tmp_path / "b", fal_provider(result=[IMAGE_ANSWER], files=[PNG]), gate=gate
    )
    paid.generate(image_spec())
    assert len(paid.provider.submits) == 1
    assert gate.calls == 1 and gate.total_usd == Decimal("0.03")


def test_cartoon_frames_pass_every_frames_method_through() -> None:
    """ADR 0079's sound check and splice reach ffmpeg through the cartoon wrapper (#630)."""
    import asyncio
    import inspect

    from genai_social.media.frames import Frames
    from genai_social.spawn.frames import CartoonFrames

    wanted = {
        name
        for name, _ in inspect.getmembers(Frames, inspect.isfunction)
        if not name.startswith("_")
    }
    missing = {name for name in wanted if not hasattr(CartoonFrames, name)}
    assert not missing, f"CartoonFrames lacks {sorted(missing)}"

    class Inner:
        def __init__(self) -> None:
            self.calls: list[str] = []

        async def silences(
            self, video: Path, noise_db: float, min_s: float
        ) -> tuple[tuple[float, float], ...]:
            self.calls.append("silences")
            return ((1.0, 2.0),)

        async def splice(
            self, video: Path, part: Path, start_s: float, end_s: float, out: Path
        ) -> None:
            self.calls.append("splice")

    inner = Inner()
    frames = CartoonFrames(inner)  # type: ignore[arg-type]
    assert asyncio.run(frames.silences(Path("v"), -35, 0.8)) == ((1.0, 2.0),)
    asyncio.run(frames.splice(Path("v"), Path("p"), 1, 2, Path("o")))
    assert inner.calls == ["silences", "splice"]


def test_a_lora_image_has_the_seed_of_its_work(tmp_path: Path) -> None:
    """The same work keeps its seed; other work has another one."""
    seeds: list[object] = []
    for key in ("spawn/x/looks0/1", "spawn/x/looks0/1", "spawn/x/looks1/1"):
        made = lora_lab(tmp_path / str(len(seeds)))
        token = WORK_KEY.set(key)
        try:
            made.generate(image_spec())
        finally:
            WORK_KEY.reset(token)
        seeds.append((made.provider.submits[0].body or {})["seed"])
    assert seeds[0] == seeds[1] != seeds[2]
    assert all(isinstance(seed, int) and 0 <= seed < 2**31 for seed in seeds)


def test_a_posts_images_and_their_second_tries_each_have_a_seed(tmp_path: Path) -> None:
    """A post's images share their activity's work key: each job has its own seed, or a
    second try of the same prompt brings back the same picture."""
    made = Lab(
        tmp_path,
        fal_provider(result=[IMAGE_ANSWER] * 3, files=[PNG] * 3),
        (LORA,),
    )
    token = WORK_KEY.set("run/post/activity")
    try:
        for part in (0, 1, 11):
            run(
                made.client.generate(
                    image_spec(), persona=made.persona, step="Generate", part=part
                )
            )
    finally:
        WORK_KEY.reset(token)
    seeds = [(submit.body or {})["seed"] for submit in made.provider.submits]
    assert len(seeds) == 3 and len(set(seeds)) == 3


def test_new_looks_are_drawn_with_new_seeds_from_the_same_prompts(
    tmp_path: Path,
) -> None:
    """The lab's "Try new looks" brought back the same three pictures: the same prompts and
    no seed. A new try sends the same prompts with seeds of its own."""
    made = Lab(
        tmp_path,
        fal_provider(submit=[answer(500)], result=[IMAGE_ANSWER], files=[PNG]),
        (LORA,),
    )
    spawner = spawner_for(made, tmp_path)
    started = run(spawner.new(form()))
    with pytest.raises(StepFailed):  # fal didn't say if it got them: enough to see them
        run(spawner.looks(started))
    with pytest.raises(StepFailed):
        run(spawner.looks(started, again=True))
    bodies = [submit.body or {} for submit in made.provider.submits]
    first, second = bodies[:3], bodies[3:]
    assert len(second) == 3
    assert sorted(b["prompt"] for b in first) == sorted(b["prompt"] for b in second)
    assert len({b["seed"] for b in bodies}) == 6
