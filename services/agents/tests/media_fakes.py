"""Fakes for the paid media clients: providers, saved jobs and frames."""

import asyncio
import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import SecretStr

from genai_social.agents.reasoning.ports import MediaImage
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Price, PriceBook
from genai_social.media.client import PaidMediaClient
from genai_social.media.config import ProviderName, load_media_config
from genai_social.media.fal import FalMediaClient
from genai_social.media.frames import MAX_SIDE, VideoInfo
from genai_social.media.http import Answer, Auth
from genai_social.media.jobs import MediaJob
from genai_social.media.replicate import ReplicateMediaClient
from genai_social.media.storage import LocalMediaStorage
from tests.factories import HANDLE
from tests.fakes import FakeLedger, FakePersonas, FakeTracer

NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)
KEY = "not-a-real-key"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"video"
PNG = b"\x89PNG\r\n\x1a\n" + b"image"
FAL_QUEUE = "https://queue.fal.run/fal-ai/kling"


@dataclass(frozen=True)
class Sent:
    method: str
    url: str
    body: dict[str, Any] | None
    auth: Auth


def answer(status: int, data: object = None, **headers: str) -> Answer:
    names = {name.replace("_", "-"): value for name, value in headers.items()}
    return Answer(status, json.dumps(data).encode(), names)


Reply = Answer | Exception


@dataclass
class FakeProvider:
    """Http for both providers. Each list is used in order, and its last reply repeats.
    `submits` counts what would be paid."""

    submit: list[Reply] = field(default_factory=list)
    status: list[Reply] = field(default_factory=list)
    result: list[Reply] = field(default_factory=list)
    """fal only: replicate's status has the result."""
    prices: Reply = field(default_factory=lambda: answer(500))
    files: list[bytes | Exception] = field(default_factory=lambda: [MP4])
    sent: list[Sent] = field(default_factory=list)
    downloads: list[str] = field(default_factory=list)
    on_submit: Callable[[], Any] | None = None

    @property
    def submits(self) -> list[Sent]:
        return [
            s for s in self.sent if s.method == "POST" and not s.url.endswith("cancel")
        ]

    @property
    def cancels(self) -> int:
        return sum(s.url.endswith("cancel") for s in self.sent)

    async def request(
        self,
        method: str,
        url: str,
        auth: Auth,
        *,
        body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Answer:
        self.sent.append(Sent(method, url, dict(body) if body else None, auth))
        if url.endswith("cancel"):
            return answer(202)
        if url.startswith("https://api.fal.ai/"):
            return self._reply([self.prices])
        if method == "POST":
            if self.on_submit:
                result = self.on_submit()
                if asyncio.iscoroutine(result):
                    await result
            return self._reply(self.submit)
        if url.endswith("/status") or url.startswith("https://api.replicate.com/"):
            return self._reply(self.status)
        return self._reply(self.result)

    @staticmethod
    def _reply(replies: list[Reply]) -> Answer:
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def download(
        self, url: str, to: Path, *, hosts: tuple[str, ...], max_bytes: int
    ) -> None:
        self.downloads.append(url)
        content = self.files.pop(0) if len(self.files) > 1 else self.files[0]
        if isinstance(content, Exception):
            raise content
        to.write_bytes(content)


def fal_provider(**changes: Any) -> FakeProvider:
    """Works by default."""
    refs = {
        "request_id": "r1",
        "status_url": f"{FAL_QUEUE}/requests/r1/status",
        "response_url": f"{FAL_QUEUE}/requests/r1",
        "cancel_url": f"{FAL_QUEUE}/requests/r1/cancel",
    }
    provider = FakeProvider(
        submit=[answer(200, refs)],
        status=[
            answer(202, {"status": "IN_QUEUE"}),
            answer(200, {"status": "COMPLETED"}),
        ],
        result=[answer(200, {"video": {"url": "https://v3.fal.media/out.mp4"}})],
    )
    return replace(provider, **changes)


def replicate_provider(**changes: Any) -> FakeProvider:
    done = {"status": "succeeded", "output": "https://replicate.delivery/out.mp4"}
    provider = FakeProvider(
        submit=[answer(201, {"id": "abc123def456", "status": "starting"})],
        status=[answer(200, {"status": "processing"}), answer(200, done)],
    )
    return replace(provider, **changes)


class FakeMediaJobs:
    def __init__(self) -> None:
        self.jobs: dict[UUID, MediaJob] = {}
        self.voices: dict[tuple[str, str], str] = {}
        self.approvals: list[tuple[tuple[UUID, str, str], UUID | None]] = []
        """(persona, provider, clip), and the job that used it."""
        self.history: list[str] = []
        self.fail_on: str | None = None
        """Fail once when saving this status."""

    async def latest(self, key: str) -> MediaJob | None:
        found = [job for job in self.jobs.values() if job.key == key]
        return found[-1] if found else None

    async def save(self, job: MediaJob) -> None:
        if job.status == self.fail_on:
            self.fail_on = None
            raise ConnectionError("database unavailable")
        self.jobs[job.call_id] = job
        self.history.append(job.status)

    async def voice(self, provider: str, clip_sha256: str) -> str | None:
        return self.voices.get((provider, clip_sha256))

    async def save_voice(self, provider: str, clip_sha256: str, voice_id: str) -> None:
        self.voices[provider, clip_sha256] = voice_id

    def approve(self, persona: Persona, clip: bytes, provider: str = "fal") -> None:
        """What the admin command does."""
        voice = (persona.core.id, provider, hashlib.sha256(clip).hexdigest())
        self.approvals.append((voice, None))

    def _usable(self, voice: tuple[UUID, str, str]) -> int | None:
        for index, (approved, call_id) in enumerate(self.approvals):
            job = self.jobs.get(call_id) if call_id else None
            free = call_id is None or (
                job is not None
                and job.status in ("failed", "moderated")
                and job.can_retry
            )
            if approved == voice and free:
                return index
        return None

    async def voice_approved(
        self, persona_id: UUID, provider: str, clip_sha256: str
    ) -> bool:
        return self._usable((persona_id, provider, clip_sha256)) is not None

    async def claim_voice_approval(
        self, persona_id: UUID, provider: str, clip_sha256: str, call_id: UUID
    ) -> bool:
        voice = (persona_id, provider, clip_sha256)
        if (index := self._usable(voice)) is None:
            return False
        self.approvals[index] = (voice, call_id)
        return True


class FakeFrames:
    def __init__(self) -> None:
        self.info = VideoInfo(720, 1280, 5.0, True)
        self.asked: list[tuple[str, int]] = []
        self.roughened: list[tuple[bytes, bool, UUID]] = []

    async def video_info(self, path: Path) -> VideoInfo:
        return self.info

    async def roughen(self, path: Path, video: bool, persona_id: UUID) -> None:
        self.roughened.append((path.read_bytes(), video, persona_id))

    async def of_video(self, path: Path, count: int) -> tuple[MediaImage, ...]:
        self.asked.append((path.name, count))
        return tuple(MediaImage("image/jpeg", b"%d" % n) for n in range(count))

    async def of_image(self, path: Path, max_side: int = MAX_SIDE) -> MediaImage:
        self.asked.append((path.name, 1))
        return MediaImage("image/jpeg", b"image", max_side)

    async def still(self, video: Path, at_s: float, max_side: int) -> MediaImage:
        return MediaImage("image/jpeg", b"still", max_side)

    async def image_size(self, path: Path) -> tuple[int, int]:
        return 896, 1152

    async def silences(
        self, video: Path, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...]:
        return ()

    async def splice(
        self, video: Path, part: Path, start_s: float, end_s: float, out: Path
    ) -> None:
        out.write_bytes(video.read_bytes()[:16] + part.read_bytes()[:16])


def media_prices(name: ProviderName) -> list[Price]:
    """Made-up prices, for every model in config/media.toml."""
    models = load_media_config(name).provider
    start = date(2026, 11, 1)
    video = {"seconds": Decimal("0.015"), "audio_seconds": Decimal("0.02")}
    per_model: dict[str, dict[str, Decimal]] = {
        models.video: video,
        models.video_with_references: video,
    }
    for model in (
        models.image,
        models.image_with_references,
        models.image_lora,
        models.image_lora_with_references,
    ):
        if model:
            per_model[model] = {"images": Decimal("0.03")}
    if models.voice:
        per_model[models.voice] = {"requests": Decimal("0.01")}
    if models.music:
        per_model[models.music] = {"requests": Decimal("0.15")}
    return [
        Price.model_validate(
            {"provider": name, "model": model, "effective_from": start, **prices}
        )
        for model, prices in per_model.items()
    ]


REFERENCES = tuple(f"assets/personas/{HANDLE}/{name}.png" for name in ("front", "side"))
"""What a test video is made with: Kling 4.0 always gets the character's images."""


class MediaLab:
    """A paid media client with fakes around it."""

    def __init__(
        self,
        folder: Path,
        persona: Persona,
        provider: FakeProvider,
        name: ProviderName = "fal",
        *,
        weekly: str = "5",
        prices: list[Price] | None = None,
    ) -> None:
        self.now = NOW
        self.persona = persona
        self.provider = provider
        self.ledger = FakeLedger()
        self.jobs = FakeMediaJobs()
        self.frames = FakeFrames()
        self.storage = LocalMediaStorage(folder / "media")
        self.assets = folder
        self.prices = media_prices(name) if prices is None else prices
        self.weekly = weekly
        self.client = self.build(name)

    def build(self, name: ProviderName) -> PaidMediaClient:
        config = load_media_config(name)
        generation = config.generation.model_copy(update={"poll_interval_s": 0.001})
        clients: dict[ProviderName, type[PaidMediaClient]] = {
            "fal": FalMediaClient,
            "replicate": ReplicateMediaClient,
        }
        make: Callable[..., PaidMediaClient] = clients[name]
        # These tests' videos are 30 s: the agents' posts are media.toml's 25.
        length = {"video_seconds": 30} if name == "fal" else {}
        return make(
            **length,
            api_key=SecretStr(KEY),
            config=replace(config, generation=generation),
            calls=PaidCalls(
                ledger=self.ledger,
                prices=PriceBook(self.prices),
                personas=FakePersonas(self.persona),
                tracer=FakeTracer(),
                daily_budget_eur=Decimal(100),
                weekly_media_budget_eur=Decimal(self.weekly),
                usd_to_eur=Decimal(1),
                clock=self.clock,
            ),
            jobs=self.jobs,
            storage=self.storage,
            frames=self.frames,
            http=self.provider,
            assets=self.assets,
            clock=self.clock,
        )

    def clock(self) -> datetime:
        return self.now

    def wait(self, **time: float) -> None:
        self.now += timedelta(**time)

    async def generate(self, spec: GenerationSpec) -> str:
        for name in spec.reference_images:
            if name in REFERENCES and not (self.assets / name).exists():
                self.add_asset(name)
        return await self.client.generate(spec, persona=self.persona, step="Generate")

    def add_asset(self, name: str, content: bytes = b"a file") -> None:
        path = self.assets / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
