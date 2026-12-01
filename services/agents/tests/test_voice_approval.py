"""Creating a voice is paid: nothing creates one without the owner's approval."""

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import TransientError
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.db.media import PostgresMediaJobs
from genai_social.media.http import NoAnswer, NotSent
from genai_social.media.jobs import MediaJobs
from genai_social.personas import __main__ as commands
from genai_social.settings import Settings
from tests.media_fakes import FakeProvider, MediaLab, answer, fal_provider
from tests.test_media_client import attempt, narrated, narrator

VOICE_DONE = answer(200, {"voice_id": "v-1"})
VIDEO_DONE = answer(200, {"video": {"url": "https://v3.fal.media/out.mp4"}})


def lab_for(
    folder: Path, provider: FakeProvider | None = None
) -> tuple[MediaLab, GenerationSpec]:
    """A narrated video, with its files in place and no approval."""
    persona = narrator()
    provider = provider or fal_provider(result=[VOICE_DONE, VIDEO_DONE])
    lab = MediaLab(folder, persona, provider)
    spec = narrated(persona)
    for path in spec.reference_images:
        lab.add_asset(path)
    assert persona.module.voice and persona.module.voice.clip
    lab.add_asset(persona.module.voice.clip, b"my voice")
    return lab, spec


def voices_sent(lab: MediaLab) -> int:
    return sum(request.url.endswith("create-voice") for request in lab.provider.submits)


def test_without_approval_nothing_is_sent_or_reserved(tmp_path: Path) -> None:
    lab, spec = lab_for(tmp_path)
    with pytest.raises(StepFailed, match="isn't approved.*approve-voice nova_chef"):
        attempt(lab, spec)
    assert lab.provider.sent == [] and lab.ledger.reservations == {}
    assert lab.jobs.jobs == {}


@pytest.mark.parametrize("wrong", ["persona", "clip", "provider"])
def test_an_approval_is_for_one_persona_clip_and_provider(
    wrong: str, tmp_path: Path
) -> None:
    lab, spec = lab_for(tmp_path)
    persona, clip, provider = lab.persona, b"my voice", "fal"
    if wrong == "persona":
        core = persona.core.model_copy(update={"id": uuid4()})
        persona = persona.model_copy(update={"core": core})
    elif wrong == "clip":
        clip = b"another recording"
    else:
        provider = "replicate"
    lab.jobs.approve(persona, clip, provider)
    with pytest.raises(StepFailed, match="isn't approved"):
        attempt(lab, spec)
    assert lab.provider.sent == []


def test_an_approval_creates_the_voice_once_and_is_used_up(tmp_path: Path) -> None:
    lab, spec = lab_for(tmp_path)
    lab.jobs.approve(lab.persona, b"my voice")
    attempt(lab, spec)
    assert voices_sent(lab) == 1
    [(_, used_by)] = lab.jobs.approvals
    assert used_by is not None and lab.jobs.jobs[used_by].kind == "voice"


def test_after_a_job_that_may_have_been_paid_a_new_approval_is_needed(
    tmp_path: Path,
) -> None:
    lab, spec = lab_for(tmp_path, fal_provider(submit=[NoAnswer("timeout")]))
    lab.jobs.approve(lab.persona, b"my voice")
    with pytest.raises(StepFailed, match="may have received"):
        asyncio.run(lab.generate(spec))
    with pytest.raises(StepFailed, match="isn't approved"):
        asyncio.run(lab.generate(spec))  # another activity: another job
    assert voices_sent(lab) == 1


def test_a_free_failure_that_can_be_retried_keeps_the_approval(
    tmp_path: Path,
) -> None:
    accepted = fal_provider().submit[0]
    lab, spec = lab_for(
        tmp_path,
        fal_provider(
            submit=[NotSent("down"), accepted], result=[VOICE_DONE, VIDEO_DONE]
        ),
    )
    lab.jobs.approve(lab.persona, b"my voice")
    with pytest.raises(TransientError):
        attempt(lab, spec)
    attempt(lab, spec)
    assert voices_sent(lab) == 2 and lab.jobs.voices


def test_a_job_already_sent_is_continued_without_a_new_approval(
    tmp_path: Path,
) -> None:
    down = [NotSent("down")] * 5
    done = answer(200, {"status": "COMPLETED"})
    provider = fal_provider(status=[*down, done], result=[VOICE_DONE, VIDEO_DONE])
    lab, spec = lab_for(tmp_path, provider)
    lab.jobs.approve(lab.persona, b"my voice")
    with pytest.raises(TransientError, match="can't be reached"):
        attempt(lab, spec)
    attempt(lab, spec)
    assert voices_sent(lab) == 1


def test_an_approval_taken_before_sending_stops_the_job_for_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another worker used it between the check and the send."""
    lab, spec = lab_for(tmp_path)
    lab.jobs.approve(lab.persona, b"my voice")

    async def taken(*_: object) -> bool:
        return False

    monkeypatch.setattr(lab.jobs, "claim_voice_approval", taken)
    with pytest.raises(StepFailed, match="missing or already used"):
        attempt(lab, spec)
    assert lab.provider.sent == []
    assert [s.cost_usd for s in lab.ledger.settlements.values()] == [0]


def test_workers_have_no_way_to_approve() -> None:
    for jobs in (MediaJobs, PostgresMediaJobs):
        assert not [name for name in dir(jobs) if name.startswith("approve")]


def test_only_a_person_at_a_terminal_can_approve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(commands.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(commands, "create_engine", pytest.fail)  # never reached
    args = commands.parse_args(["approve-voice", "nova_chef", "--by", "Antoine"])
    with pytest.raises(commands.NotReady, match="in a terminal"):
        asyncio.run(commands.run_voices(args, Settings()))


def test_approving_needs_a_name_and_has_no_shortcut() -> None:
    for words in (["nova_chef"], ["nova_chef", "--by", " "], ["--by", "A"]):
        with pytest.raises(SystemExit):
            commands.parse_args(["approve-voice", *words])
    with pytest.raises(SystemExit):
        commands.parse_args(["approve-voice", "nova_chef", "--by", "A", "--yes"])
