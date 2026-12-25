"""What every paid media provider shares: the budget, saved jobs, our storage, previews.

A job is saved before it's sent, so a retried activity continues it instead of paying
again. If we can't tell whether the provider got a job, it's never sent again.
"""

import asyncio
import hashlib
import logging
import math
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from temporalio import activity

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import MediaImage, TransientError
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona
from genai_social.llm.gateway import FailedCall
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units, UnknownPrice
from genai_social.llm.tracing import Usage
from genai_social.media.config import MediaConfig
from genai_social.media.frames import Frames
from genai_social.media.http import DownloadFailed, Http, NoAnswer, NotSent
from genai_social.media.jobs import JobKind, MediaJob, MediaJobs
from genai_social.media.storage import MediaStorage, extension_of, media_name

logger = logging.getLogger(__name__)

PLACEHOLDER_SCHEME = "fake://"
REFERENCE_SIDE = 768
"""In pixels, for the critique: enough for a face, and cheaper than full size."""
AFTER_VIDEO_EUR = Decimal("0.30")
"""Kept free in the daily caps for what follows a video: its critique."""
MAX_POLL_PROBLEMS = 5
"""In a row, before leaving it to Temporal's retry, which continues the job."""
ONE_SECOND = Decimal(1)


def find_asset(bases: list[Path], name: str, handle: str) -> Path | None:
    """The first of these base folders that has the persona's file, or None. A file is only ever
    one of the persona's own (`assets/personas/<handle>/`), whatever the name says."""
    for base in bases:
        root = (base / "assets" / "personas" / handle).resolve()
        path = (base / name).resolve()
        if not path.is_relative_to(root):
            raise StepFailed(f"{name} isn't one of @{handle}'s files")
        if path.is_file():
            return path
    return None


@dataclass(frozen=True)
class Asset:
    """One of our own files, sent with each request."""

    path: Path
    data: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@dataclass(frozen=True)
class Request:
    """A paid job, ready to send."""

    kind: JobKind
    model: str
    """The provider's own id."""
    body: Mapping[str, Any]
    units: Units
    """What it will use: also its worst case."""
    clip_sha256: str | None = None
    """For voice jobs: the clip the owner's approval must be for."""


@dataclass(frozen=True)
class Done:
    output: str
    """The generated file's URL, or the voice id."""
    reported_usd: Decimal | None = None


class JobFailed(Exception):
    """The provider's final answer: the job didn't work."""

    def __init__(
        self,
        message: str,
        *,
        billed: bool,
        moderated: bool = False,
        can_retry: bool = False,
        cost_usd: Decimal | None = None,
    ) -> None:
        """`billed` is False only if it definitely wasn't; `cost_usd` is the cost, if
        the provider says it. `can_retry`: only for failures that can pass."""
        super().__init__(message)
        self.billed = billed
        self.moderated = moderated
        self.can_retry = can_retry
        self.cost_usd = cost_usd


def _utcnow() -> datetime:
    return datetime.now(UTC)


WORK_KEY: ContextVar[str | None] = ContextVar("media_work_key", default=None)
"""Set by a caller that isn't an activity and needs the same key on every attempt of its
work, such as a command that is run again (the spawn pipeline, ADR 0034)."""


def _work_key() -> str:
    """The same for every attempt of an activity, and different for any other."""
    if fixed := WORK_KEY.get():
        return fixed
    if not activity.in_activity():
        return str(uuid4())
    info = activity.info()
    return f"{info.workflow_run_id}/{info.activity_id}"


SEEDS = 2**31
JOB: ContextVar[str | None] = ContextVar("media_job", default=None)
"""The media job being built (its name has the image's part): its seed is its own."""


def work_seed() -> int:
    """A seed for the work being done, from its key: the same for every attempt of it, and
    another for any other work. A model that is given the same prompt and no seed can give
    the same picture back (the spawn's new looks did, on 2026-12-24); a new try of a step,
    or a redraw, has its own key and so its own seed. Inside `generate` it is the job's name:
    a post's images (and an image's second try) share a work key, not a seed."""
    digest = hashlib.sha256((JOB.get() or _work_key()).encode()).digest()
    return int.from_bytes(digest[:8], "big") % SEEDS


def _not_approved(persona: Persona) -> str:
    handle = persona.core.handle
    return (
        f"creating @{handle}'s voice is a paid call that isn't approved: the owner "
        f"runs `uv run personas approve-voice {handle} --by NAME`"
    )


def whole_seconds(spec: GenerationSpec) -> int:
    """Providers only take whole seconds: rounded up, so that the narration fits."""
    if spec.duration_s is None:
        raise StepFailed("a video needs a duration")
    return math.ceil(spec.duration_s)


class PaidMediaClient(ABC):
    """MediaClient for a paid provider. Subclasses translate requests and answers."""

    provider: str

    def __init__(
        self,
        *,
        config: MediaConfig,
        calls: PaidCalls,
        jobs: MediaJobs,
        storage: MediaStorage,
        frames: Frames,
        http: Http,
        assets: Path,
        personal_assets: Path | None = None,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        """`assets` is the folder that personas' file paths start from. `personal_assets` is the
        same layout for a persona that exists (the imported copies of its files: the persona's
        own, where the owner's tools put a redrawn angle): it is read first, and `assets` (a
        spawn's run folder, which not every container has) after it. Raises UnknownPrice if
        prices.toml can't price one of the models."""
        self._config = config.provider
        self._generation = config.generation
        self._calls = calls
        self._jobs = jobs
        self._storage = storage
        self._frames = frames
        self._http = http
        self._assets = assets
        self._personal = personal_assets
        self._clock = clock
        self._check_prices()

    def _check_prices(self) -> None:
        models = self._config
        both = (Units(seconds=ONE_SECOND), Units(audio_seconds=ONE_SECOND))
        needed = [
            (model, units)
            for model in (models.video, models.video_with_references)
            for units in both
        ]
        needed += [
            (model, units)
            for model, units in (
                (models.image, Units(images=1)),
                (models.image_with_references, Units(images=1)),
                (models.image_lora, Units(images=1)),
                (models.image_lora_with_references, Units(images=1)),
                (models.voice, Units(requests=1)),
                (models.music, Units(requests=1)),
            )
            if model
        ]
        problems = []
        for model, units in needed:
            try:
                self._calls.check_price(f"{self.provider}/{model}", units)
            except UnknownPrice as exc:
                problems.append(str(exc))
        if problems:
            raise UnknownPrice("; ".join(dict.fromkeys(problems)))

    # --- What each provider does ---

    @abstractmethod
    def _build(
        self,
        spec: GenerationSpec,
        references: list[Asset],
        voice_id: str | None,
        cast: Sequence[tuple[str, Asset]] = (),
    ) -> Request:
        """Raises StepFailed for what the provider can't do. Nothing is sent yet. `cast`:
        the portraits of the recurring people in it, by name (ADR 0078)."""

    def _build_voice(self, clip: Asset) -> Request:
        raise StepFailed(f"{self.provider} can't make voices")

    def _build_music(self, prompt: str) -> Request:
        raise StepFailed(f"{self.provider} can't make music")

    def _build_clip(self, prompt: str, start: Asset, seconds: int) -> Request:
        raise StepFailed(f"{self.provider} can't make voice clips")

    @abstractmethod
    async def _submit(self, request: Request) -> dict[str, str]:
        """Send it, and return how to find it. Raises NotSent or NoAnswer, or
        JobFailed if the provider refused it."""

    @abstractmethod
    async def _poll(self, job: MediaJob) -> Done | None:
        """None while it's running. Raises JobFailed, NotSent or NoAnswer."""

    @abstractmethod
    async def _cancel(self, job: MediaJob) -> None:
        """Raises NotSent or NoAnswer."""

    # --- MediaClient ---

    async def video_affordable(self, persona: Persona, seconds: float) -> bool:
        model = f"{self.provider}/{self._config.video_with_references}"
        units = Units(audio_seconds=Decimal(math.ceil(seconds)))
        return await self._calls.affords(
            persona.core.id, model, units, margin_eur=AFTER_VIDEO_EUR
        )

    async def can_narrate(self, persona: Persona) -> bool:
        """Only with a voice that exists already, or that the owner approved creating."""
        voice = persona.module.voice
        if not self._supports_narration(persona) or voice is None or not voice.clip:
            return False
        clip = self._asset(voice.clip, persona)
        if await self._jobs.voice(self.provider, clip.sha256):
            return True
        return await self._jobs.voice_approved(
            persona.core.id, self.provider, clip.sha256
        )

    def _supports_narration(self, persona: Persona) -> bool:
        """Providers bind a voice to a character with reference images: it takes our
        recording of the voice, and those images."""
        voice = persona.module.voice
        return self._config.voice is not None and voice.clip is not None

    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str, part: int = 0
    ) -> str:
        # An image with nobody in it has no character to say it of (ADR 0032).
        nobody = not spec.shows_person and not spec.reference_images
        if not nobody and FICTIONAL_PERSON not in spec.prompt:
            raise StepFailed("the prompt doesn't say that the character is fictional")
        key = _work_key()
        name = f"{key}/media/{part}" if part else f"{key}/media"
        references = [self._asset(path, persona) for path in spec.reference_images]
        cast = await self._cast(spec)
        clip = self._voice_clip(spec, persona)
        # With any voice id, to refuse what can't be done before paying for a voice.
        self._check(self._build(spec, references, "0" if clip else None, cast))
        voice_id = await self._voice_id(key, clip, persona, step) if clip else None
        token = JOB.set(name)
        try:
            request = self._build(spec, references, voice_id, cast)
        finally:
            JOB.reset(token)
        self._check(request)
        job = await self._run(name, request, persona, step)
        if job.media_uri is None:
            job = await self._store(job, video=spec.media_type == "video")
        assert job.media_uri is not None  # just stored
        return job.media_uri

    async def _cast(self, spec: GenerationSpec) -> list[tuple[str, Asset]]:
        """The portraits a spec names, read from our storage; one that can't be read is
        left out (the file is made as before)."""
        found = []
        for person in spec.cast:
            try:
                path = await asyncio.to_thread(self._storage.path, person.uri)
                found.append(
                    (person.name, Asset(path, await asyncio.to_thread(path.read_bytes)))
                )
            except Exception:
                logger.warning(
                    "%s's portrait can't be read", person.name, exc_info=True
                )
        return found

    async def music(self, prompt: str, *, persona: Persona, step: str, key: str) -> str:
        """One music track (ADR 0046) as our own `media://` mp3: a paid job like any other, saved
        before it is sent and never sent twice. `key` is the work it is for (the same key gets
        the same job back). Raises StepFailed if the provider can't make music."""
        request = self._build_music(prompt)
        job = await self._run(f"{_work_key()}/music/{key}", request, persona, step)
        if job.media_uri is None:
            job = await self._store_audio(job)
        assert job.media_uri is not None  # just stored
        return job.media_uri

    async def voice_clip(
        self, prompt: str, *, start: str, seconds: int, persona: Persona, step: str
    ) -> str:
        """A short video of a character speaking, from its picture (`start`, our own URI),
        in a voice the model makes from the prompt: what its voice is then taken from
        (ADR 0051). A paid job like any other: saved before it is sent, never sent twice."""
        if FICTIONAL_PERSON not in prompt:
            raise StepFailed("the prompt doesn't say that the character is fictional")
        path = await asyncio.to_thread(self._storage.path, start)
        image = Asset(path, await asyncio.to_thread(path.read_bytes))
        request = self._build_clip(prompt, image, seconds)
        self._check(request)
        job = await self._run(f"{_work_key()}/clip", request, persona, step)
        if job.media_uri is None:
            job = await self._store(job, video=True)
        assert job.media_uri is not None  # just stored
        return job.media_uri

    async def ensure_voice(self, persona: Persona, *, step: str) -> None:
        """Make the persona's voice from its clip now, if there is none yet (it needs the
        approval, like any creation)."""
        voice = persona.module.voice
        if voice is None or voice.clip is None or self._config.voice is None:
            raise StepFailed(
                f"{self.provider} can't make @{persona.core.handle}'s voice"
            )
        clip = self._asset(voice.clip, persona)
        await self._voice_id(_work_key(), clip, persona, step)

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        if media_uri.startswith(PLACEHOLDER_SCHEME):  # from before real media
            return ()
        path = await asyncio.to_thread(self._storage.path, media_uri)
        if path.suffix == ".mp4":
            return await self._frames.of_video(path, self._generation.frames)
        return (await self._frames.of_image(path),)

    async def silences(
        self, media_uri: str, *, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...] | None:
        if media_uri.startswith(PLACEHOLDER_SCHEME):
            return None
        path = await asyncio.to_thread(self._storage.path, media_uri)
        if path.suffix != ".mp4":
            return None
        return await self._frames.silences(path, noise_db, min_s)

    async def splice(
        self, media_uri: str, part_uri: str, start_s: float, end_s: float
    ) -> str:
        video = await asyncio.to_thread(self._storage.path, media_uri)
        part = await asyncio.to_thread(self._storage.path, part_uri)
        # The same splice gets the same name: a retried activity replaces, never adds.
        name = uuid5(NAMESPACE_URL, f"{media_uri}|{part_uri}|{start_s:g}|{end_s:g}")
        with self._storage.incoming() as path:
            await self._frames.splice(video, part, start_s, end_s, path)
            return await asyncio.to_thread(self._storage.save, path, f"{name}.mp4")

    async def references(self, persona: Persona) -> tuple[MediaImage, ...]:
        paths = [self._asset(p, persona).path for p in persona.module.reference_images]
        return tuple([await self._frames.of_image(p, REFERENCE_SIDE) for p in paths])

    # --- Our files ---

    def _asset(self, name: str, persona: Persona) -> Asset:
        handle = persona.core.handle
        bases = [b for b in (self._personal, self._assets) if b is not None]
        path = find_asset(bases, name, handle)
        if path is None:
            raise StepFailed(
                f"@{handle}'s file can't be read: {name} (looked in "
                f"{' and then in '.join(str(b) for b in bases)})"
            )
        try:
            return Asset(path, path.read_bytes())
        except OSError:
            raise StepFailed(f"@{handle}'s file can't be read: {name}") from None

    def unreadable(self, persona: Persona) -> list[str]:
        """The persona's reference files that this client could not read, found the way a
        paid call finds them (nothing is sent)."""
        found = []
        for name in persona.module.reference_images:
            try:
                self._asset(name, persona)
            except StepFailed:
                found.append(name)
        return found

    def _voice_clip(self, spec: GenerationSpec, persona: Persona) -> Asset | None:
        """Always the persona's own, whatever the spec says."""
        if spec.narration_script is None:
            return None
        voice = persona.module.voice
        if not self._supports_narration(persona) or voice is None or voice.clip is None:
            raise StepFailed(
                f"{self.provider} can't narrate in @{persona.core.handle}'s own voice"
            )
        return self._asset(voice.clip, persona)

    async def _voice_id(
        self, key: str, clip: Asset, persona: Persona, step: str
    ) -> str:
        """The provider's id is only a cache: it's made again from our clip if it's
        unknown, or if the clip changes. Each creation needs the owner's approval."""
        known = await self._jobs.voice(self.provider, clip.sha256)
        if known:
            return known
        request = replace(self._build_voice(clip), clip_sha256=clip.sha256)
        previous = await self._jobs.latest(f"{key}/voice")
        # A job that was approved and sent is continued; a new one needs approval.
        # Checked here so that nothing is reserved, and again when it's sent.
        continuing = previous and previous.status not in ("failed", "moderated")
        if not continuing and not await self._jobs.voice_approved(
            persona.core.id, self.provider, clip.sha256
        ):
            raise StepFailed(_not_approved(persona))
        job = await self._run(f"{key}/voice", request, persona, step)
        assert job.output is not None  # it's generated
        await self._jobs.save_voice(self.provider, clip.sha256, job.output)
        # A voice has no file to save, so the job is finished here: left `generated`, the
        # Generation page took it for a job that never came back (and the alerts told it).
        if job.status == "generated":
            await self._jobs.save(replace(job, status="stored"))
        return job.output

    def _check(self, request: Request) -> None:
        shots = request.body.get("multi_prompt") or []
        prompt = str(request.body.get("prompt", "")) + "".join(
            str(s.get("prompt", "")) for s in shots
        )
        most = self._config.max_prompt_chars
        if len(prompt) > most:
            raise StepFailed(
                f"the prompt has {len(prompt)} characters, but {self.provider} "
                f"accepts {most}"
            )

    # --- Paid jobs ---

    async def _run(
        self, key: str, request: Request, persona: Persona, step: str
    ) -> MediaJob:
        """The job with this key, generated or stored: continued if there's already
        one, sent otherwise."""
        previous = await self._jobs.latest(key)
        if (
            previous
            and previous.status in ("sending", "sent")
            and previous.provider != self.provider
        ):
            raise StepFailed(
                f"this work already has a job at {previous.provider}, so it isn't "
                f"sent to {self.provider} (call {previous.call_id})"
            )
        if previous and previous.status == "sending":
            raise StepFailed(
                f"a {previous.provider} job may have been sent by an earlier attempt. "
                "It isn't sent again, so that it can't be paid twice: check the "
                f"provider's dashboard (call {previous.call_id})"
            )
        if previous and previous.status in ("failed", "moderated"):
            if not previous.can_retry:
                raise StepFailed(previous.error or f"the job {previous.status}")
            previous = None
        job = previous or MediaJob(
            call_id=uuid4(),
            key=key,
            persona_id=persona.core.id,
            provider=self.provider,
            model=request.model,
            kind=request.kind,
            started_at=self._clock(),
        )
        return await self._calls.run(
            category="image"
            if job.kind == "image"
            else "video",  # music counts as video
            persona_id=persona.core.id,
            tier=None,
            step="CreateVoice" if job.kind == "voice" else step,
            model=f"{job.provider}/{job.model}",
            worst_case=request.units,
            # A finished job comes here too, in case its cost wasn't settled.
            send=lambda: self._finish(job, request),
            usage_of=lambda done: Usage(request.units, done.reported_usd),
            call_id=job.call_id,
            count_highest=True,
        )

    async def _finish(self, job: MediaJob, request: Request) -> MediaJob:
        """Raises FailedCall."""
        problem = ""
        try:
            if job.status == "sending":
                # Even if this attempt is cancelled, the provider's answer is saved.
                job = await asyncio.shield(
                    asyncio.ensure_future(self._send(job, request))
                )
            if job.status == "sent":
                job = await self._wait(job)
            return job
        except FailedCall:
            raise
        except Exception as exc:  # noqa: BLE001 - e.g. our database can't be reached
            problem = type(exc).__name__
        # Safe to retry: it continues the saved job, and never sends it twice.
        raise FailedCall(
            TransientError(f"couldn't follow a {self.provider} job: {problem}"),
            billed=True,
        )

    async def _send(self, job: MediaJob, request: Request) -> MediaJob:
        # The only place a job is sent: no voice is created without claiming one.
        if job.kind == "voice" and not (
            request.clip_sha256
            and await self._jobs.claim_voice_approval(
                job.persona_id, job.provider, request.clip_sha256, job.call_id
            )
        ):
            message = "the approval to create this voice is missing or already used"
            raise FailedCall(StepFailed(message), billed=False)
        await self._jobs.save(job)
        failure: JobFailed | None = None
        unknown: str | None = None
        ref: dict[str, str] = {}
        try:
            ref = await self._submit(request)
        except JobFailed as exc:
            failure = exc
        except NotSent as exc:
            failure = JobFailed(f"not sent: {exc}", billed=False, can_retry=True)
        except NoAnswer as exc:
            unknown = str(exc)
        if failure:
            raise await self._failed(job, failure)
        if unknown is not None:
            # It stays "sending", so it's never sent again.
            raise FailedCall(
                StepFailed(
                    f"{job.provider} may have received the job, but didn't answer "
                    f"({unknown}). It isn't sent again: check its dashboard "
                    f"(call {job.call_id})"
                ),
                billed=True,
            )
        job = replace(job, status="sent", ref=ref)
        await self._jobs.save(job)
        return job

    async def _wait(self, job: MediaJob) -> MediaJob:
        problems = 0
        while True:
            done: Done | None = None
            failure: JobFailed | None = None
            problem: str | None = None
            try:
                done = await self._poll(job)
            except JobFailed as exc:
                failure = exc
            except (NotSent, NoAnswer) as exc:
                problem = str(exc)
            if failure:
                raise await self._failed(job, failure)
            if done:
                job = replace(
                    job,
                    status="generated",
                    output=done.output,
                    reported_usd=done.reported_usd,
                )
                await self._jobs.save(job)
                return job
            age_s = (self._clock() - job.started_at).total_seconds()
            if age_s > self._generation.job_timeout_s:
                raise await self._timed_out(job)
            problems = problems + 1 if problem else 0
            if problems >= MAX_POLL_PROBLEMS:
                raise FailedCall(
                    TransientError(f"{job.provider} can't be reached: {problem}"),
                    billed=True,
                )
            await asyncio.sleep(self._generation.poll_interval_s)

    async def _timed_out(self, job: MediaJob) -> FailedCall:
        try:
            await self._cancel(job)
        except (NotSent, NoAnswer) as exc:
            logger.warning("couldn't cancel %s's job: %s", job.provider, exc)
        # It can still finish, and be billed.
        minutes = self._generation.job_timeout_s / 60
        message = f"not finished after {minutes:g} minutes"
        return await self._failed(job, JobFailed(message, billed=True))

    async def _failed(self, job: MediaJob, failure: JobFailed) -> FailedCall:
        """Save the failure. The ledger has its cost, with the same call id."""
        error = f"{job.provider}/{job.model}: {failure}"
        can_retry = failure.can_retry and not failure.billed
        await self._jobs.save(
            replace(
                job,
                status="moderated" if failure.moderated else "failed",
                error=error,
                can_retry=can_retry,
            )
        )
        logger.warning("media job %s failed: %s", job.call_id, error)
        return FailedCall(
            TransientError(error) if can_retry else StepFailed(error),
            billed=failure.billed,
            cost_usd=failure.cost_usd,
        )

    # --- Our copy ---

    async def _store(self, job: MediaJob, *, video: bool) -> MediaJob:
        assert job.output is not None  # it's generated
        error: StepFailed | TransientError | None = None
        with self._storage.incoming() as path:
            try:
                await self._http.download(
                    job.output,
                    path,
                    hosts=self._config.output_hosts,
                    max_bytes=self._generation.max_file_mb * 1_000_000,
                )
            except DownloadFailed as exc:
                message = f"couldn't download {job.provider}'s file: {exc}"
                error = (
                    TransientError(message) if exc.transient else StepFailed(message)
                )
            if error:
                raise error
            extension = await asyncio.to_thread(extension_of, path)
            if extension is None or (extension == "mp4") != video:
                kind = "video" if video else "image"
                raise StepFailed(f"{job.provider} didn't return a {kind}")
            if video:
                await self._check_video(job, path)
            # Before it's saved, so the critique sees what will be published.
            await self._frames.roughen(path, video, job.persona_id)
            uri = await asyncio.to_thread(
                self._storage.save, path, f"{job.call_id}.{extension}"
            )
        assert media_name(uri)  # ours, never the provider's
        job = replace(job, status="stored", media_uri=uri)
        await self._jobs.save(job)
        return job

    async def _store_audio(self, job: MediaJob) -> MediaJob:
        """A music track: downloaded from the provider's hosts and saved as our own mp3. No raw
        look and no critique: it is only ever heard under a video that is."""
        assert job.output is not None  # it's generated
        error: StepFailed | TransientError | None = None
        with self._storage.incoming() as path:
            try:
                await self._http.download(
                    job.output,
                    path,
                    hosts=self._config.output_hosts,
                    max_bytes=self._generation.max_file_mb * 1_000_000,
                )
            except DownloadFailed as exc:
                message = f"couldn't download {job.provider}'s track: {exc}"
                error = (
                    TransientError(message) if exc.transient else StepFailed(message)
                )
            if error:
                raise error
            if await asyncio.to_thread(extension_of, path) != "mp3":
                raise StepFailed(f"{job.provider} didn't return an mp3 track")
            uri = await asyncio.to_thread(
                self._storage.save, path, f"{job.call_id}.mp3"
            )
        job = replace(job, status="stored", media_uri=uri)
        await self._jobs.save(job)
        return job

    async def _check_video(self, job: MediaJob, path: Path) -> None:
        info = await self._frames.video_info(path)
        expected = self._generation.video_short_side
        if min(info.width, info.height) != expected:
            logger.warning(
                "%s's video is %dx%d, but its short side should be %d",
                job.model,
                info.width,
                info.height,
                expected,
            )
