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
from genai_social.llm.prices import PriceBook
from genai_social.media.config import load_media_config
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
    def __init__(self, folder: Path, provider: FakeProvider) -> None:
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
        )
        self.client = FalMediaClient(
            api_key=SecretStr(KEY),
            video_seconds=15,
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


def test_an_agents_video_is_still_30_seconds(tmp_path: Path) -> None:
    made = lab(tmp_path, result=[VIDEO_ANSWER], files=[MP4])
    with pytest.raises(StepFailed, match="30 s"):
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
        style=load_style(config),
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
    with pytest.raises(StepFailed):  # fal didn't say if it got the job
        run(spawner.looks(started))
    assert len(made.provider.submits) == 1
    for _ in range(2):  # Ctrl-C, a crash, the same command again
        with pytest.raises(StepFailed, match="may have been sent"):
            run(spawner.looks(started))
        assert len(made.provider.submits) == 1
    with pytest.raises(StepFailed):  # --again: a new try, paid for on purpose
        run(spawner.looks(started, again=True))
    assert len(made.provider.submits) == 2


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
