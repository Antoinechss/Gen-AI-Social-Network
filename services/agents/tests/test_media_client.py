"""The paid media clients: never paid twice, costs, our copies, and our voices."""

import asyncio
import base64
import logging
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from temporalio.testing import ActivityEnvironment

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded, TransientError
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON, EmbodiedModule
from genai_social.agents.schemas.loop import (
    GenerationSpec,
    Shot,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.llm.prices import Units, UnknownPrice, load_price_book
from genai_social.media.client import REFERENCE_SIDE, PaidMediaClient
from genai_social.media.config import ProviderName, load_media_config
from genai_social.media.frames import VideoInfo
from genai_social.media.http import DownloadFailed, NoAnswer, NotSent
from genai_social.media.storage import NotOurMedia
from tests.factories import VOICE, embodied_module, make_persona
from tests.helpers import EMBODIED, OTHER_CHARACTER, THIRD_CHARACTER
from tests.media_fakes import (
    KEY,
    MP4,
    PNG,
    REFERENCES,
    FakeProvider,
    MediaLab,
    answer,
    fal_provider,
    replicate_provider,
)

PROVIDERS: list[tuple[ProviderName, Callable[..., FakeProvider]]] = [
    ("fal", fal_provider),
    ("replicate", replicate_provider),
]
both = pytest.mark.parametrize(
    ("name", "provider"), PROVIDERS, ids=["fal", "replicate"]
)


CHARACTER = f"a comet watcher ({FICTIONAL_PERSON})"


def video(**changes: Any) -> GenerationSpec:
    data = {
        "media_type": "video",
        "prompt": CHARACTER,
        "duration_s": 30,
        "audio": "ambient",
        "reference_images": REFERENCES,
    }
    return GenerationSpec.model_validate(data | changes)


def image(**changes: Any) -> GenerationSpec:
    return GenerationSpec.model_validate(
        {"media_type": "image", "prompt": CHARACTER} | changes
    )


def attempt(lab: MediaLab, spec: GenerationSpec) -> str:
    """One attempt of the same activity: its run and activity ids never change."""
    run: Callable[..., Coroutine[Any, Any, str]] = lab.generate
    return asyncio.run(ActivityEnvironment().run(run, spec))


def narrator(**voice: Any) -> Persona:
    handle = make_persona(embodied_module()).core.handle
    clip = {"clip": f"assets/personas/{handle}/voice.mp3"}
    return make_persona(embodied_module(voice=VOICE | clip | voice))


# --- Never paid twice ---


@both
def test_a_video_is_paid_once_and_saved_as_our_own(
    name: ProviderName, provider: Callable[..., FakeProvider], tmp_path: Path
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider(), name)
    seen: list[tuple[int, list[str]]] = []
    lab.provider.on_submit = lambda: seen.append(
        (len(lab.ledger.reservations), list(lab.jobs.history))
    )
    uri = attempt(lab, video())

    assert seen == [(1, ["sending"])]  # reserved and saved before it was sent
    assert lab.jobs.history == ["sending", "sent", "generated", "stored"]
    assert uri.startswith("media://") and uri.endswith(".mp4")
    assert lab.storage.path(uri).read_bytes() == MP4
    assert [p.name for p in (tmp_path / "media").iterdir()] == [uri[8:]]

    [(call_id, reservation)] = lab.ledger.reservations.items()
    assert (reservation.category, reservation.worst_case_usd) == (
        "video",
        Decimal("0.60"),  # 30 s with sound
    )
    assert lab.ledger.settlements[call_id].cost_usd == Decimal("0.60")
    [job] = lab.jobs.jobs.values()
    assert (job.call_id, job.media_uri) == (call_id, uri)

    # A retry after everything worked costs nothing and gives the same file.
    assert attempt(lab, video()) == uri
    assert (len(lab.provider.submits), len(lab.provider.downloads)) == (1, 1)
    assert len(lab.ledger.reservations) == 1


@both
def test_a_retry_continues_the_job_that_was_sent(
    name: ProviderName, provider: Callable[..., FakeProvider], tmp_path: Path
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider(), name)
    working = lab.provider.status
    lab.provider.status = [NoAnswer("timeout")]
    with pytest.raises(TransientError, match="can't be reached"):
        attempt(lab, video())
    assert lab.ledger.settlements == {}  # its worst case still counts

    lab.provider.status = working
    assert attempt(lab, video()).startswith("media://")
    assert len(lab.provider.submits) == len(lab.ledger.reservations) == 1
    assert len(lab.ledger.settlements) == 1


@both
@pytest.mark.parametrize("reply", [NoAnswer("timeout"), answer(502), answer(408)])
def test_a_job_that_may_have_been_sent_is_never_sent_again(
    name: ProviderName,
    provider: Callable[..., FakeProvider],
    reply: Any,
    tmp_path: Path,
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider(submit=[reply]), name)
    for _ in range(2):
        with pytest.raises(StepFailed, match="check"):
            attempt(lab, video())
    assert len(lab.provider.submits) == 1
    assert len(lab.ledger.reservations) == 1
    assert lab.ledger.settlements == {}  # it may be billed: the worst case counts


def test_a_job_whose_answer_could_not_be_saved_is_never_sent_again(
    tmp_path: Path,
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())
    lab.jobs.fail_on = "sent"  # like a crash right after sending it
    with pytest.raises(TransientError):
        attempt(lab, video())
    with pytest.raises(StepFailed, match="may have been sent"):
        attempt(lab, video())
    assert len(lab.provider.submits) == 1


def test_nothing_is_sent_if_the_job_cannot_be_saved_first(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())
    lab.jobs.fail_on = "sending"
    with pytest.raises(TransientError):
        attempt(lab, video())
    assert lab.provider.submits == []


def test_a_database_problem_does_not_lose_a_paid_video(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())
    lab.jobs.fail_on = "generated"
    with pytest.raises(TransientError):
        attempt(lab, video())
    assert attempt(lab, video()).startswith("media://")
    assert len(lab.provider.submits) == len(lab.ledger.settlements) == 1


def test_a_cancelled_attempt_still_saves_the_answer(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())

    async def scenario() -> None:
        submitting, finish = asyncio.Event(), asyncio.Event()

        async def slow() -> None:
            submitting.set()
            await finish.wait()

        lab.provider.on_submit = slow
        environment = ActivityEnvironment()
        run: Callable[..., Awaitable[str]] = lab.generate
        task = asyncio.ensure_future(environment.run(run, video()))
        await submitting.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        finish.set()
        while lab.jobs.history != ["sending", "sent"]:
            await asyncio.sleep(0)
        assert await environment.run(run, video())  # continues it

    asyncio.run(scenario())
    assert len(lab.provider.submits) == len(lab.ledger.reservations) == 1


@both
def test_a_request_that_was_not_sent_is_free_and_can_be_retried(
    name: ProviderName, provider: Callable[..., FakeProvider], tmp_path: Path
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider(), name)
    lab.provider.submit = [NotSent("refused"), answer(429), *lab.provider.submit]
    for _ in range(2):
        with pytest.raises(TransientError):
            attempt(lab, video())
    assert attempt(lab, video())
    costs = [s.cost_usd for s in lab.ledger.settlements.values()]
    assert costs == [0, 0, Decimal("0.60")]  # a new call id each time


def test_another_provider_never_takes_over_a_job(tmp_path: Path) -> None:
    provider = fal_provider(status=[NoAnswer("timeout")])
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider)
    with pytest.raises(TransientError):
        attempt(lab, video())
    lab.prices = MediaLab(tmp_path, OTHER_CHARACTER, provider, "replicate").prices
    lab.client = lab.build("replicate")
    with pytest.raises(StepFailed, match="already has a job at fal"):
        attempt(lab, video())
    assert len(lab.provider.submits) == 1


def test_different_work_is_a_different_job(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())
    asyncio.run(lab.generate(video()))  # outside of an activity: always new
    asyncio.run(lab.generate(video()))
    assert len(lab.provider.submits) == len(lab.ledger.reservations) == 2


# --- Budgets and prices ---


def test_the_weekly_media_budget_stops_a_video_before_it_is_sent(
    tmp_path: Path,
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider(), weekly="1")
    asyncio.run(lab.generate(video()))
    with pytest.raises(BudgetExceeded):
        asyncio.run(lab.generate(video()))
    assert len(lab.provider.submits) == len(lab.jobs.jobs) == 1


@pytest.mark.parametrize(
    ("units", "cost", "mismatch"),
    [
        ("30", "0.60", False),  # 30 x $0.02, like ours
        ("31.2", "0.624", False),  # 4% more: the highest counts
        ("36", "0.72", True),
        ("1", "0.60", True),  # fal says less: ours still counts
        ("0", "0.60", True),
        ("NaN", "0.60", False),  # unusable, so it isn't a report
    ],
)
def test_fals_own_cost_is_checked_and_the_highest_counts(
    units: str, cost: str, mismatch: bool, tmp_path: Path
) -> None:
    model = load_media_config("fal").provider.video
    price = {"endpoint_id": model, "unit_price": 0.02, "currency": "USD"}
    done = {"video": {"url": "https://v3.fal.media/out.mp4"}}
    provider = fal_provider(
        result=[answer(200, done, x_fal_billable_units=units)],
        prices=answer(200, {"prices": [price]}),
    )
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider)
    attempt(lab, video())
    [settlement] = lab.ledger.settlements.values()
    assert (settlement.cost_usd, settlement.mismatch) == (Decimal(cost), mismatch)


@pytest.mark.parametrize(
    ("prices", "problem"),
    [
        (
            answer(403, {"error": {"type": "authorization_error", "message": KEY}}),
            "HTTP 403 (authorization_error)",
        ),
        (answer(429, {"error": {"type": "rate_limited"}}), "HTTP 429 (rate_limited)"),
        (answer(502, {}), "HTTP 502"),
        (answer(200, {}), "KeyError"),
        (NoAnswer("timeout"), "NoAnswer"),
    ],
)
def test_without_fals_price_ours_counts_and_the_log_says_why(
    prices: Any, problem: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    done = {"video": {"url": "https://v3.fal.media/out.mp4"}}
    provider = fal_provider(
        result=[answer(200, done, x_fal_billable_units="30")], prices=prices
    )
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider)
    with caplog.at_level(logging.WARNING):
        attempt(lab, video())
    [settlement] = lab.ledger.settlements.values()
    assert (settlement.cost_usd, settlement.reported_usd) == (Decimal("0.60"), None)
    assert f"(30 billable units): price lookup: {problem}" in caplog.text
    leaked = KEY in caplog.text
    assert not leaked


@pytest.mark.parametrize("name", ["fal", "replicate"])
def test_a_backend_without_confirmed_prices_does_not_start(
    name: ProviderName, tmp_path: Path
) -> None:
    provider = FakeProvider()
    with pytest.raises(UnknownPrice) as missing:
        MediaLab(tmp_path, OTHER_CHARACTER, provider, name, prices=[])
    models = load_media_config(name).provider
    for model in (models.video, models.video_with_references, models.image):
        assert model is None or model in str(missing.value)


# --- Failed jobs ---


def failed_job(status: int, kind: str, **headers: str) -> FakeProvider:
    return fal_provider(
        status=[answer(200, {"status": "COMPLETED", "error": "x", "error_type": kind})],
        result=[
            answer(status, {"detail": [{"type": kind, "msg": "a prompt"}]}, **headers)
        ],
    )


def test_a_moderated_video_is_recorded_and_not_retried(tmp_path: Path) -> None:
    lab = MediaLab(
        tmp_path, OTHER_CHARACTER, failed_job(422, "content_policy_violation")
    )
    for _ in range(2):
        with pytest.raises(StepFailed, match="content_policy_violation") as failed:
            attempt(lab, video())
        assert "a prompt" not in str(failed.value)
    [job] = lab.jobs.jobs.values()
    assert (job.status, job.can_retry) == ("moderated", False)
    assert len(lab.provider.submits) == 1
    assert lab.ledger.total == Decimal("0.60")  # fal may bill it: the worst case


@pytest.mark.parametrize(("units", "cost"), [("0", "0"), ("2", "0.04")])
def test_a_failed_job_costs_what_fal_says_it_billed(
    units: str, cost: str, tmp_path: Path
) -> None:
    provider = failed_job(422, "value_error", x_fal_billable_units=units)
    model = load_media_config("fal").provider.video
    price = {"endpoint_id": model, "unit_price": 0.02, "currency": "USD"}
    provider.prices = answer(200, {"prices": [price]})
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider)
    with pytest.raises(StepFailed):
        attempt(lab, video())
    [settlement] = lab.ledger.settlements.values()
    assert settlement.cost_usd == Decimal(cost)
    [job] = lab.jobs.jobs.values()
    assert job.status == "failed"


def test_a_server_error_is_free_and_retried_as_a_new_job(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, failed_job(500, "internal_server_error"))
    with pytest.raises(TransientError):
        attempt(lab, video())
    assert lab.ledger.total == 0

    works = fal_provider()
    lab.provider.status, lab.provider.result = works.status, works.result
    assert attempt(lab, video())
    assert len(lab.provider.submits) == 2
    assert lab.ledger.total == Decimal("0.60")
    assert [job.status for job in lab.jobs.jobs.values()] == ["failed", "stored"]


@pytest.mark.parametrize("status", [401, 429, 500, 502, 504])
def test_a_problem_reading_the_result_is_not_a_failed_job(
    status: int, tmp_path: Path
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())
    lab.provider.status = [answer(200, {"status": "COMPLETED"})]
    lab.provider.result = [answer(status), answer(400), *lab.provider.result]
    assert attempt(lab, video())
    assert len(lab.provider.submits) == 1


@both
def test_a_job_that_takes_too_long_is_cancelled_and_its_worst_case_counts(
    name: ProviderName, provider: Callable[..., FakeProvider], tmp_path: Path
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider(), name)
    lab.provider.status = [lab.provider.status[0]]  # never done
    lab.provider.on_submit = lambda: lab.wait(minutes=41)
    for _ in range(2):
        with pytest.raises(StepFailed, match="not finished after 40 minutes"):
            attempt(lab, video())
    assert (len(lab.provider.submits), lab.provider.cancels) == (1, 1)
    assert lab.ledger.total == Decimal("0.60")


@pytest.mark.parametrize(
    ("data", "error", "cost"),
    [
        ({"status": "failed", "error": "E1000: x"}, TransientError, "0"),
        ({"status": "failed", "error": "bad prompt"}, StepFailed, "0"),
        ({"status": "aborted"}, StepFailed, "0"),
        ({"status": "canceled"}, StepFailed, "0.60"),
        ({"status": "succeeded", "output": None}, StepFailed, "0.60"),
    ],
)
def test_replicates_final_states(
    data: dict[str, Any], error: type[Exception], cost: str, tmp_path: Path
) -> None:
    provider = replicate_provider(status=[answer(200, data)])
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider, "replicate")
    with pytest.raises(error) as failed:
        attempt(lab, video())
    assert "bad prompt" not in str(failed.value)
    assert lab.ledger.total == Decimal(cost)


# --- Our copy ---


def test_a_failed_download_is_retried_without_paying_again(tmp_path: Path) -> None:
    provider = fal_provider(files=[DownloadFailed("HTTP 503", transient=True), MP4])
    lab = MediaLab(tmp_path, OTHER_CHARACTER, provider)
    with pytest.raises(TransientError, match="couldn't download"):
        attempt(lab, video())
    assert list((tmp_path / "media").iterdir()) == []  # nothing half-saved
    assert attempt(lab, video())
    assert len(lab.provider.submits) == len(lab.ledger.settlements) == 1


@pytest.mark.parametrize("content", [PNG, b"<html>not media</html>"])
def test_only_the_right_kind_of_media_is_saved(content: bytes, tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider(files=[content]))
    with pytest.raises(StepFailed, match="didn't return a video"):
        attempt(lab, video())
    assert list((tmp_path / "media").iterdir()) == []


def test_a_video_that_is_not_720p_is_reported(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())
    with caplog.at_level(logging.WARNING):
        attempt(lab, video())
        assert "short side" not in caplog.text
        lab.frames.info = VideoInfo(1080, 1920, 5.0, True)
        asyncio.run(lab.generate(video()))
    assert "1080x1920, but its short side should be 720" in caplog.text


def test_the_critique_gets_frames_of_a_video_or_the_image(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())
    uri = attempt(lab, video())
    assert len(asyncio.run(lab.client.preview(uri))) == 5  # ADR 0079
    with pytest.raises(NotOurMedia):  # never skipped: it would go unchecked
        asyncio.run(lab.client.preview("https://v3.fal.media/out.mp4"))
    assert asyncio.run(lab.client.preview("fake://media/1.mp4")) == ()

    done = {"images": [{"url": "https://v3.fal.media/out.png"}]}
    lab.provider.result, lab.provider.files = [answer(200, done)], [PNG]
    uri = asyncio.run(lab.generate(image()))
    assert uri.endswith(".png")
    assert len(asyncio.run(lab.client.preview(uri))) == 1
    assert [count for _, count in lab.frames.asked] == [5, 1]


# --- Voices and references: always our files ---


def narrated(persona: Persona) -> GenerationSpec:
    return video(
        prompt=CHARACTER,
        audio="narration",
        narration_script="Look at this fern.",
        voice=VOICE | {"voice_id": "picked-by-a-model"},
        reference_images=persona.module.reference_images,  # type: ignore[union-attr]
    )


def narration_lab(folder: Path) -> tuple[MediaLab, GenerationSpec]:
    persona = narrator()
    voice = answer(200, {"voice_id": "v-123"})
    done = answer(200, {"video": {"url": "https://v3.fal.media/out.mp4"}})
    provider = fal_provider(result=[voice, done])
    lab = MediaLab(folder, persona, provider)
    spec = narrated(persona)
    for path in spec.reference_images:
        lab.add_asset(path, path.encode())
    assert persona.module.voice and persona.module.voice.clip
    lab.add_asset(persona.module.voice.clip, b"my voice")
    lab.jobs.approve(persona, b"my voice")
    return lab, spec


def test_a_voice_job_ends_stored_so_it_is_never_taken_for_unfinished(
    tmp_path: Path,
) -> None:
    """The Generation page flagged Elias's `create-voice` job as stuck for hours: its row stayed
    `generated` (a voice is an id, with no file to save, so nothing moved it on)."""
    lab, spec = narration_lab(tmp_path)
    attempt(lab, spec)
    [voice_job] = [j for j in lab.jobs.jobs.values() if j.kind == "voice"]
    assert voice_job.status == "stored" and voice_job.output == "v-123"
    assert voice_job.media_uri is None  # no file: `stored` only says it is finished
    # Run again, nothing is sent or paid twice.
    before = len(lab.provider.submits)
    attempt(lab, spec)
    assert len(lab.provider.submits) == before


def test_narration_uses_the_personas_own_clip_and_images(tmp_path: Path) -> None:
    lab, spec = narration_lab(tmp_path)
    attempt(lab, spec)

    models = load_media_config("fal").provider
    voice, made = lab.provider.submits
    assert voice.url.endswith(str(models.voice))
    assert made.url.endswith(models.video_with_references)
    clip = base64.b64encode(b"my voice").decode()
    assert (voice.body or {})["voice_url"] == f"data:audio/mpeg;base64,{clip}"

    body = made.body or {}
    [element] = body["elements"]
    assert element["voice_id"] == "v-123"
    images = [element["frontal_image_url"], *element["reference_image_urls"]]
    expected = [base64.b64encode(p.encode()).decode() for p in spec.reference_images]
    assert [uri.split(",")[1] for uri in images] == expected[:4]
    assert '@Element1 says: "Look at this fern."' in body["prompt"]
    assert "\nDelivery: speaks fast and engagingly" in body["prompt"]  # a single take
    assert "picked-by-a-model" not in str(body)
    costs = sorted(s.cost_usd for s in lab.ledger.settlements.values())
    assert costs == [Decimal("0.01"), Decimal("0.60")]
    assert {r.step for r in lab.ledger.reservations.values()} == {
        "CreateVoice",
        "Generate",
    }


def test_a_provider_voice_is_only_a_cache_of_our_clip(tmp_path: Path) -> None:
    lab, spec = narration_lab(tmp_path)
    asyncio.run(lab.generate(spec))
    done = lab.provider.result
    asyncio.run(lab.generate(spec))
    assert len(lab.provider.submits) == 3  # the voice was only made once

    def again(voice_id: str) -> None:
        lab.wait(days=1)  # for the persona's daily budget
        lab.provider.result = [answer(200, {"voice_id": voice_id}), *done]
        asyncio.run(lab.generate(spec))
        [element] = (lab.provider.submits[-1].body or {})["elements"]
        assert element["voice_id"] == voice_id

    lab.jobs.voices.clear()  # lost: made again, with a new approval
    with pytest.raises(StepFailed, match="isn't approved"):
        asyncio.run(lab.generate(spec))
    lab.jobs.approve(lab.persona, b"my voice")
    again("v-456")
    voice = lab.persona.module.voice
    assert voice and voice.clip
    lab.add_asset(voice.clip, b"a new recording")
    with pytest.raises(StepFailed, match="isn't approved"):
        asyncio.run(lab.generate(spec))
    lab.jobs.approve(lab.persona, b"a new recording")
    again("v-789")
    assert len(lab.provider.submits) == 7


def test_only_characters_with_their_own_clip_can_be_narrated(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, FakeProvider())
    replicate = MediaLab(tmp_path, OTHER_CHARACTER, FakeProvider(), "replicate").client
    with_voice = make_persona(embodied_module(voice=VOICE))
    persona = narrator()
    assert persona.module.voice and persona.module.voice.clip
    lab.add_asset(persona.module.voice.clip, b"my voice")

    def can(client: PaidMediaClient, who: Persona) -> bool:
        return asyncio.run(client.can_narrate(who))

    assert not can(lab.client, persona)  # its voice isn't approved
    lab.jobs.approve(persona, b"my voice")
    assert can(lab.client, persona)
    assert not can(replicate, persona)
    for other in (
        EMBODIED,
        THIRD_CHARACTER,
        OTHER_CHARACTER,
        with_voice,
        narrator(clip=None),
    ):
        assert not can(lab.client, other)


@pytest.mark.parametrize(
    "persona", [EMBODIED, THIRD_CHARACTER], ids=["no clip", "no images"]
)
def test_another_voice_is_never_used(persona: Persona, tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, persona, fal_provider())
    spec = video(
        prompt=CHARACTER, audio="narration", narration_script="Hello.", voice=VOICE
    )
    with pytest.raises(StepFailed, match="own voice"):
        attempt(lab, spec)
    assert lab.provider.sent == [] and lab.ledger.reservations == {}


def test_only_the_personas_own_files_are_sent(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, EMBODIED, fal_provider())
    handle = EMBODIED.core.handle
    lab.add_asset("assets/personas/someone_else/front.png")
    (tmp_path / "assets/personas" / handle).mkdir(parents=True)
    (tmp_path / "assets/personas" / handle / "link.png").symlink_to("/etc/hosts")
    for path in ("someone_else/front.png", f"{handle}/link.png", f"{handle}/none.png"):
        with pytest.raises(StepFailed):
            attempt(
                lab,
                image(prompt=CHARACTER, reference_images=[f"assets/personas/{path}"]),
            )
    assert lab.provider.sent == [] and lab.ledger.reservations == {}


def test_an_embodied_prompt_must_say_the_person_is_fictional(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, EMBODIED, fal_provider())
    for spec in (video(prompt="a comet"), image(prompt="a fictional person")):
        with pytest.raises(StepFailed, match="doesn't say that the character is fict"):
            attempt(lab, spec)
    assert lab.provider.sent == [] and lab.ledger.reservations == {}


def test_the_critique_gets_the_personas_own_references(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, EMBODIED, fal_provider())
    with pytest.raises(StepFailed, match="can't be read"):
        asyncio.run(lab.client.references(EMBODIED))
    assert isinstance(EMBODIED.module, EmbodiedModule)
    paths = EMBODIED.module.reference_images
    for path in paths:
        lab.add_asset(path)
    images = asyncio.run(lab.client.references(EMBODIED))
    assert [image.max_side for image in images] == [REFERENCE_SIDE] * len(paths)


def test_a_voice_clip_must_be_the_personas_own() -> None:
    for clip in ("/etc/passwd", "assets/personas/../x.mp3", "assets/personas/a/v.mp3"):
        with pytest.raises(ValueError, match="voice clip"):
            narrator(clip=clip)


# --- Requests ---


def test_images_follow_the_spec_and_show_the_character(tmp_path: Path) -> None:
    done = {"images": [{"url": "https://v3.fal.media/out.png"}]}
    provider = fal_provider(result=[answer(200, done)], files=[PNG])
    lab = MediaLab(tmp_path, EMBODIED, provider)
    path = f"assets/personas/{EMBODIED.core.handle}/front.png"
    lab.add_asset(path)
    attempt(
        lab,
        image(
            prompt=CHARACTER,
            aspect_ratio="4:5",
            negative_prompt="logos",
            reference_images=[path],
        ),
    )
    [sent] = lab.provider.submits
    body = sent.body or {}
    models = load_media_config("fal").provider
    assert sent.url == f"https://queue.fal.run/{models.image_with_references}"
    assert (body["aspect_ratio"], body["num_images"]) == ("3:4", 1)
    assert body["image_urls"][0].startswith("data:image/png;base64,")
    assert "@Image1" in body["prompt"] and body["prompt"].endswith("Avoid: logos")
    assert body["enable_safety_checker"] is True
    [settlement] = lab.ledger.settlements.values()
    assert (settlement.units.images, settlement.cost_usd) == (1, Decimal("0.03"))


def test_every_video_request_pins_what_kling_4_would_otherwise_choose(
    tmp_path: Path,
) -> None:
    """Left out, fal makes 1080p (a higher price) and 16:9: every field is sent, even
    when the spec asks for something else, and never a video input."""
    lab, spec = narration_lab(tmp_path)

    attempt(lab, spec.model_copy(update={"aspect_ratio": "16:9"}))

    sent = lab.provider.submits[-1]
    assert sent.url == "https://queue.fal.run/kling/v4/reference-to-video"
    body = sent.body or {}
    assert set(body) == {
        *("prompt", "duration", "resolution", "aspect_ratio"),
        *("hdr", "keep_audio", "elements"),
    }
    assert (body["duration"], body["resolution"], body["aspect_ratio"]) == (
        30,
        "720p",
        "9:16",
    )
    assert body["hdr"] is False and body["keep_audio"] is False
    [element] = body["elements"]
    assert element["frontal_image_url"].startswith("data:image/png;base64,")
    assert 1 <= len(element["reference_image_urls"]) <= 3
    assert element["voice_id"] == "v-123"
    assert body["prompt"].startswith("@Element1 is the main character. One continuous")
    assert '@Element1 says: "Look at this fern."' in body["prompt"]


def test_a_video_with_shots_is_sent_as_multi_prompt_at_the_same_length(
    tmp_path: Path,
) -> None:
    lab, spec = narration_lab(tmp_path)
    shots = (
        Shot(prompt="close on her face", duration_s=10, says="Look at this."),
        Shot(prompt="a fern, wide", duration_s=12, says="A fern."),
        Shot(prompt="she walks away", duration_s=8, says=""),
    )

    attempt(lab, spec.model_copy(update={"shots": shots}))

    body = lab.provider.submits[-1].body or {}
    assert "prompt" not in body and body["duration"] == 30
    sent = body["multi_prompt"]
    assert [s["duration"] for s in sent] == [10, 12, 8]
    assert sent[0]["prompt"].startswith("@Element1 (fictional person")
    assert '@Element1 says: "Look at this."' in sent[0]["prompt"]
    assert "says" not in sent[2]["prompt"] and sent[1]["prompt"].startswith(
        "@Element1:"
    )


@pytest.mark.parametrize(
    "spec",
    [
        video(duration_s=15),
        video(reference_images=()),
        video(reference_images=REFERENCES[:1]),
    ],
    ids=["another length", "no references", "one reference"],
)
def test_kling_4_refuses_before_paying(spec: GenerationSpec, tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, FakeProvider())
    with pytest.raises(StepFailed):
        attempt(lab, spec)
    assert lab.provider.sent == [] and lab.ledger.reservations == {}


def test_replicate_makes_720p_videos_with_references(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, EMBODIED, replicate_provider(), "replicate")
    path = f"assets/personas/{EMBODIED.core.handle}/front.png"
    lab.add_asset(path)
    attempt(lab, video(prompt=CHARACTER, reference_images=[path]))
    body = (lab.provider.submits[0].body or {})["input"]
    assert (body["mode"], body["duration"], body["aspect_ratio"]) == (
        "standard",
        30,
        "9:16",
    )
    assert "<<<image_1>>>" in body["prompt"] and len(body["reference_images"]) == 1


@pytest.mark.parametrize(
    ("name", "spec"),
    [
        ("fal", video(duration_s=8)),
        ("fal", video(prompt="x" * 2501)),
        ("replicate", image()),
        ("replicate", video(aspect_ratio="4:5")),
    ],
)
def test_what_a_provider_cannot_do_is_refused_before_paying(
    name: ProviderName, spec: GenerationSpec, tmp_path: Path
) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, FakeProvider(), name)
    with pytest.raises(StepFailed):
        attempt(lab, spec)
    assert lab.provider.sent == [] and lab.ledger.reservations == {}


def test_replicate_refuses_large_references_before_paying(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, EMBODIED, FakeProvider(), "replicate")
    path = f"assets/personas/{EMBODIED.core.handle}/front.png"
    lab.add_asset(path, b"x" * 256_001)
    with pytest.raises(StepFailed, match="256 KB"):
        attempt(lab, video(prompt=CHARACTER, reference_images=[path]))
    assert lab.provider.sent == []


def test_the_key_only_goes_to_the_providers_api(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    elsewhere = {
        "request_id": "r1",
        "status_url": "https://evil.example/status",
        "response_url": "https://queue.fal.run/x",
        "cancel_url": "https://queue.fal.run/x/cancel",
    }
    lab = MediaLab(
        tmp_path, OTHER_CHARACTER, fal_provider(submit=[answer(200, elsewhere)])
    )
    with (
        caplog.at_level(logging.DEBUG),
        pytest.raises(StepFailed, match="aren't on fal's queue") as failed,
    ):
        attempt(lab, video())
    assert [s.url.split("/")[2] for s in lab.provider.sent] == ["queue.fal.run"]
    leaks = [
        KEY in text for text in (caplog.text, str(failed.value), repr(lab.provider))
    ]
    assert not any(leaks)


def test_only_providers_the_owner_confirmed_have_real_prices() -> None:
    book, at = load_price_book(), datetime(2026, 12, 3, tzinfo=UTC)
    fal = load_media_config("fal").provider
    assert fal.video == fal.video_with_references == "kling/v4/reference-to-video"
    second = Decimal(1)
    for model, units, price in (
        (fal.video, Units(seconds=second), "0.157"),
        (fal.video, Units(audio_seconds=second), "0.157"),
        (fal.image, Units(images=1), "0.028"),
        (fal.image_with_references, Units(images=1), "0.028"),
        (fal.voice, Units(requests=1), "0.007"),
    ):
        assert book.cost(f"fal/{model}", units, at).usd == Decimal(price)
    thirty = book.cost(f"fal/{fal.video}", Units(audio_seconds=30 * second), at)
    assert thirty.usd == Decimal("4.710")

    replicate = load_media_config("replicate").provider
    with pytest.raises(UnknownPrice):
        book.cost(f"replicate/{replicate.video}", Units(seconds=second), at)


def test_a_stored_copy_can_replace_another(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())
    attempt(lab, video())
    [job] = lab.jobs.jobs.values()
    # A crash after saving the file, but before saving that it was.
    lab.jobs.jobs[job.call_id] = replace(job, status="generated", media_uri=None)
    assert attempt(lab, video()) == job.media_uri
    assert len(list((tmp_path / "media").iterdir())) == 1
    assert len(lab.provider.submits) == 1


def test_every_shot_prompt_fits_fals_512_characters_even_for_the_longest_look() -> None:
    """The 422 (string_too_long) of Mike's first multi-shot video: his look is 1,100
    characters, and was in the first shot. Now it's in the element only."""
    import json

    from genai_social.agents.reasoning.added_prompt import identity_prompt
    from genai_social.agents.schemas.persona import Persona
    from genai_social.media.fal import SHOT_PROMPT_CHARS, FalMediaClient

    data = json.loads(
        (
            Path(__file__).parent / "fixtures" / "personas" / "mike_bali_surf.json"
        ).read_text()
    )
    look = identity_prompt(Persona.model_validate(data).module)  # type: ignore[arg-type]
    assert len(look) > 900
    # The most a model may write, and the most words a 10 s shot says.
    says = " ".join(["surfing"] * 35)
    shots = tuple(Shot(prompt="x" * 120, duration_s=10, says=says) for _ in range(3))
    spec = video(
        prompt=f"{'s' * 100}\n{look}", shots=shots, negative_prompt="no logos, no text"
    )

    sent = FalMediaClient.__new__(FalMediaClient)._shots(spec)

    assert [len(s["prompt"]) for s in sent] and all(
        len(s["prompt"]) <= SHOT_PROMPT_CHARS - 32 for s in sent
    )
    assert all(look[:40] not in s["prompt"] for s in sent)
    assert "@Element1 says" in sent[0]["prompt"] and says in sent[0]["prompt"]
    # The delivery is optional: with this many words it doesn't fit, and is left out.
    assert "Delivery:" not in sent[0]["prompt"]
    # What can't fit is refused here, before anything is sent or paid.
    too_long = spec.model_copy(
        update={"shots": (Shot(prompt="x y", duration_s=30, says="word " * 120),)}
    )
    with pytest.raises(StepFailed, match="512"):
        FalMediaClient.__new__(FalMediaClient)._shots(too_long)


def test_every_spoken_shot_is_told_to_deliver_quickly_and_a_silent_one_is_not() -> None:
    """Models make a voice's low or calm slow and sleepy, so every speaking shot says how it
    is delivered (config/media.toml, ADR 0052), after the words, which
    keep their `@Element1 says: "..."` form. The music-only shot says nothing about speech."""
    from genai_social.agents.media_limits import load_video_limits
    from genai_social.media.fal import SHOT_PROMPT_CHARS, FalMediaClient

    delivery = load_video_limits().delivery
    assert "fast" in delivery and "engaging" in delivery
    client = FalMediaClient.__new__(FalMediaClient)
    client._delivery = delivery
    shots = (
        Shot(prompt="x" * 120, duration_s=5, says="Look at this fern, it is huge."),
        Shot(prompt="y" * 120, duration_s=5, says=""),
    )
    first, last = client._shots(
        video(prompt="a rainy street", shots=shots, duration_s=10)
    )
    assert first["prompt"].endswith(
        f'@Element1 says: "Look at this fern, it is huge."\nDelivery: {delivery}.'
    )
    assert "Delivery" not in last["prompt"] and "says" not in last["prompt"]
    assert all(len(s["prompt"]) <= SHOT_PROMPT_CHARS - 32 for s in (first, last))


def test_a_clip_whose_prompts_add_up_past_the_limit_drops_later_deliveries_first() -> (
    None
):
    """8 shots that each speak go over fal's whole prompt (2551 of 2500 characters in the
    first real clip test, ADR 0078): the delivery goes from the later shots, the first
    keeps it, then the setting, so the clip is sent rather than refused."""
    from genai_social.agents.media_limits import load_video_limits
    from genai_social.media.fal import FalMediaClient

    client = FalMediaClient.__new__(FalMediaClient)
    client._delivery = load_video_limits().delivery
    client._prompt_budget = 2500
    setting = "Brooklyn rooftop party at night, tense mood, warm string lights, skyline"
    shots = tuple(
        Shot(prompt="y" * 120, duration_s=3, says="the man who took my job, he")
        for _ in range(8)
    )
    spec = video(prompt=setting, shots=shots, duration_s=24)
    unlimited = FalMediaClient.__new__(FalMediaClient)
    unlimited._delivery = client._delivery
    assert sum(len(s["prompt"]) for s in unlimited._shots(spec)) > 2500

    sent = client._shots(spec)

    assert sum(len(s["prompt"]) for s in sent) <= 2500
    assert "Delivery:" in sent[0]["prompt"] and "Delivery:" not in sent[-1]["prompt"]
    assert all(setting in s["prompt"] for s in sent)  # dropping deliveries was enough
    assert all('says: "the man who took my job, he"' in s["prompt"] for s in sent)
    client._prompt_budget = 1700
    tight = client._shots(spec)
    assert setting in tight[0]["prompt"] and setting not in tight[-1]["prompt"]
    assert sum(len(s["prompt"]) for s in tight) <= 1700


def test_generated_media_gets_the_raw_look_before_it_is_saved(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, OTHER_CHARACTER, fal_provider())
    attempt(lab, video())
    [(_, is_video, persona_id)] = lab.frames.roughened
    assert is_video and persona_id == OTHER_CHARACTER.core.id


def test_a_refusal_says_where_in_the_request_but_never_what_was_sent() -> None:
    import json

    from genai_social.media.fal import FalMediaClient
    from genai_social.media.http import Answer

    refused = Answer(
        422,
        json.dumps(
            {
                "detail": [
                    {
                        "loc": ["body", "elements", 1, "reference_image_urls"],
                        "msg": "Field required for @Element2 Mira, 34, red scarf",
                        "type": "value_error",
                        "input": {"frontal_image_url": "data:image/png;base64,AAAA"},
                    },
                    {
                        "loc": ["body", "prompt with words in it"],
                        "type": "string_too_long",
                    },
                ]
            }
        ).encode(),
    )
    said = FalMediaClient._describe(refused)
    assert said == (
        "HTTP 422 (value_error, string_too_long; at elements.1.reference_image_urls)"
    )
    assert "Mira" not in said and "base64" not in said and "words" not in said
