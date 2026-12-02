"""What every paid media provider shares: the budget, saved jobs, our storage, previews.

A job is saved before it's sent, so a retried activity continues it instead of paying
again. If we can't tell whether the provider got a job, it's never sent again.
"""

import asyncio
import hashlib
import logging
import math
import shutil
import tempfile
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from temporalio import activity

from genai_social.agents.reasoning.added_prompt import safeguard
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import MediaImage, TransientError
from genai_social.agents.schemas.archetypes import (
    EmbodiedModule,
    FacelessModule,
    PartialModule,
)
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona
from genai_social.llm.gateway import FailedCall
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units, UnknownPrice
from genai_social.llm.tracing import Usage
from genai_social.media import ffmpeg
from genai_social.media.config import MediaConfig
from genai_social.media.frames import Frames
from genai_social.media.http import DownloadFailed, Http, NoAnswer, NotSent
from genai_social.media.jobs import JobKind, MediaJob, MediaJobs
from genai_social.media.overlay import OverlayCompositor
from genai_social.media.speech import AMBIENT_AUDIO, MAX_SPEECH_CHARS, SpokenAudio
from genai_social.media.storage import MediaStorage, extension_of, media_name

logger = logging.getLogger(__name__)

PLACEHOLDER_SCHEME = "fake://"
REFERENCE_SIDE = 768
"""In pixels, for the critique: enough for a face, and cheaper than full size."""
SPEECH_MAX_BYTES = 30_000_000
MAX_POLL_PROBLEMS = 5
"""In a row, before leaving it to Temporal's retry, which continues the job."""
ONE_SECOND = Decimal(1)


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


def _work_key() -> str:
    """The same for every attempt of an activity, and different for any other."""
    if not activity.in_activity():
        return str(uuid4())
    info = activity.info()
    return f"{info.workflow_run_id}/{info.activity_id}"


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
        clock: Callable[[], datetime] = _utcnow,
        compositor: OverlayCompositor | None = None,
    ) -> None:
        """`assets` is the folder that personas' file paths start from. `compositor`
        draws overlays. Raises UnknownPrice if prices.toml can't price one of the
        models."""
        self._config = config.provider
        self._generation = config.generation
        self._calls = calls
        self._jobs = jobs
        self._storage = storage
        self._frames = frames
        self._http = http
        self._assets = assets
        self._clock = clock
        self._compositor = compositor or OverlayCompositor()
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
                (models.voice, Units(requests=1)),
                (models.tts, Units(characters=1000)),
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
        self, spec: GenerationSpec, references: list[Asset], voice_id: str | None
    ) -> Request:
        """Raises StepFailed for what the provider can't do. Nothing is sent yet."""

    def _build_voice(self, clip: Asset) -> Request:
        raise StepFailed(f"{self.provider} can't make voices")

    def _build_speech(self, text: str, clip: Asset) -> Request:
        raise StepFailed(f"{self.provider} has no text-to-speech model configured")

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

    async def can_narrate(self, persona: Persona) -> bool:
        """Only with a voice that exists already, or that the owner approved creating."""
        voice = persona.module.voice
        if self._can_speak(persona):
            return True
        if not self._supports_narration(persona) or voice is None or not voice.clip:
            return False
        clip = self._asset(voice.clip, persona)
        if await self._jobs.voice(self.provider, clip.sha256):
            return True
        return await self._jobs.voice_approved(
            persona.core.id, self.provider, clip.sha256
        )

    @property
    def speaks(self) -> bool:
        """Whether a tts model is configured, so text to speech can be used at all."""
        return self._config.tts is not None

    def _can_speak(self, persona: Persona) -> bool:
        """Text to speech from the persona's own recording: for every persona the
        provider can't narrate (it only narrates embodied ones, with their images).
        No approval: it makes no voice, and each call is paid like any other."""
        voice = persona.module.voice
        return (
            self._config.tts is not None
            and voice is not None
            and voice.clip is not None
            and not isinstance(persona.module, EmbodiedModule)  # the provider's job
        )

    def _supports_narration(self, persona: Persona) -> bool:
        """Providers bind a voice to a character with reference images: it takes our
        recording of the voice, and those images."""
        voice = persona.module.voice
        return (
            self._config.voice is not None
            and voice is not None
            and voice.clip is not None
            and isinstance(persona.module, EmbodiedModule)
        )

    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str
    ) -> str:
        module = persona.module
        words = (
            safeguard(module)
            if isinstance(module, EmbodiedModule | PartialModule)
            else None
        )
        if words is not None and words not in spec.prompt:
            raise StepFailed("the prompt doesn't say that the character is fictional")
        key = _work_key()
        # What the provider is sent. A persona it can't narrate is narrated by code
        # afterwards (_finish): its videos are made with ambient sound only.
        sent = self._provider_spec(spec, persona)
        references = [self._asset(path, persona) for path in sent.reference_images]
        clip = self._voice_clip(sent, persona)
        # With any voice id, to refuse what can't be done before paying for a voice.
        self._check(self._build(sent, references, "0" if clip else None))
        voice_id = await self._voice_id(key, clip, persona, step) if clip else None
        request = self._build(sent, references, voice_id)
        self._check(request)
        job = await self._run(f"{key}/media", request, persona, step)
        if job.media_uri is None:
            job = await self._store(job, spec, persona, key, step)
        assert job.media_uri is not None  # just stored
        return job.media_uri

    def _provider_spec(self, spec: GenerationSpec, persona: Persona) -> GenerationSpec:
        if spec.narration_script is None or not self._can_speak(persona):
            return spec
        return spec.model_copy(
            update={
                "narration_script": None,
                "voice": None,
                "audio": "ambient",
                # So that the provider doesn't speak over the voice-over added later.
                "prompt": f"{spec.prompt}\n{AMBIENT_AUDIO}",
            }
        )

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        if media_uri.startswith(PLACEHOLDER_SCHEME):  # from before real media
            return ()
        path = await asyncio.to_thread(self._storage.path, media_uri)
        if path.suffix == ".mp4":
            return await self._frames.of_video(path, self._generation.frames)
        return (await self._frames.of_image(path),)

    async def references(self, persona: Persona) -> tuple[MediaImage, ...]:
        if not isinstance(persona.module, EmbodiedModule):
            return ()
        paths = [self._asset(p, persona).path for p in persona.module.reference_images]
        return tuple([await self._frames.of_image(p, REFERENCE_SIDE) for p in paths])

    # --- Our files ---

    def _asset(self, name: str, persona: Persona) -> Asset:
        handle = persona.core.handle
        root = (self._assets / "assets" / "personas" / handle).resolve()
        path = (self._assets / name).resolve()
        if not path.is_relative_to(root):
            raise StepFailed(f"{name} isn't one of @{handle}'s files")
        try:
            return Asset(path, path.read_bytes())
        except OSError:
            problem = f"@{handle}'s file can't be read: {name}"
        raise StepFailed(problem)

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
        return job.output

    def _check(self, request: Request) -> None:
        prompt = str(request.body.get("prompt", ""))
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
            category="image" if job.kind == "image" else "video",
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

    async def _store(
        self, job: MediaJob, spec: GenerationSpec, persona: Persona, key: str, step: str
    ) -> MediaJob:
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
            if extension is None or (extension == "mp4") != (
                spec.media_type == "video"
            ):
                raise StepFailed(f"{job.provider} didn't return a {spec.media_type}")
            if spec.media_type == "video":
                await self._check_video(job, path)
            await self._compose(path, spec, persona, key, step)
            if await asyncio.to_thread(extension_of, path) != extension:
                raise StepFailed("the finished file isn't the kind of file expected")
            uri = await asyncio.to_thread(
                self._storage.save, path, f"{job.call_id}.{extension}"
            )
        assert media_name(uri)  # ours, never the provider's
        job = replace(job, status="stored", media_uri=uri)
        await self._jobs.save(job)
        return job

    async def _compose(
        self, path: Path, spec: GenerationSpec, persona: Persona, key: str, step: str
    ) -> None:
        """What code adds to the provider's file, in place: the persona's overlay (text
        drawn from its template, never by the model) and, for a persona the provider
        can't narrate, its voice-over. Nothing changes the file until both are done."""
        module = persona.module
        speak = spec.narration_script is not None and self._can_speak(persona)
        template = (
            module.overlay_template if isinstance(module, FacelessModule) else None
        )
        if spec.overlay is None and not speak:
            return
        kind = ".mp4" if spec.media_type == "video" else ".png"
        with tempfile.TemporaryDirectory(prefix="finish-") as folder:
            current = path
            if spec.overlay is not None and template is not None:
                drawn = Path(folder) / f"overlay{kind}"
                await self._compositor.apply(
                    current,
                    drawn,
                    text=spec.overlay,
                    template=template,
                    logo=self._logo(template.signature_image, persona),
                )
                current = drawn
            if speak and spec.narration_script is not None and module.voice is not None:
                async with self._speech(
                    key, spec.narration_script, persona, step
                ) as audio:
                    narrated = Path(folder) / "narrated.mp4"
                    await asyncio.to_thread(
                        ffmpeg.mux_narration,
                        current,
                        audio.path,
                        module.voice.speaking_pace,
                        narrated,
                    )
                current = narrated
            if current != path:
                await asyncio.to_thread(shutil.copyfile, current, path)

    def _logo(self, name: str | None, persona: Persona) -> Path | None:
        return self._asset(name, persona).path if name else None

    # --- Text to speech ---

    @asynccontextmanager
    async def speak(
        self, text: str, *, persona: Persona, step: str
    ) -> AsyncIterator[SpokenAudio]:
        """TextToSpeech: the text in the persona's own voice, cloned from its recording.
        The file lives until the `with` ends. A retry of the activity continues the same
        paid job: never a second one."""
        async with self._speech(_work_key(), text, persona, step) as audio:
            yield audio

    @asynccontextmanager
    async def _speech(
        self, key: str, text: str, persona: Persona, step: str
    ) -> AsyncIterator[SpokenAudio]:
        voice = persona.module.voice
        if not self._can_speak(persona) or voice is None or voice.clip is None:
            raise StepFailed(
                f"@{persona.core.handle} can't be narrated with text to speech: it needs "
                "a voice recording, and a tts model in config/media.toml"
            )
        if len(text) > MAX_SPEECH_CHARS:
            raise StepFailed(
                f"the narration has {len(text)} characters, but at most "
                f"{MAX_SPEECH_CHARS} are spoken"
            )
        request = self._build_speech(text, self._asset(voice.clip, persona))
        job = await self._run(f"{key}/speech", request, persona, step)
        assert job.output is not None  # it's generated
        error: StepFailed | TransientError | None = None
        with tempfile.TemporaryDirectory(prefix="speech-") as folder:
            path = Path(folder) / "speech.audio"
            try:
                await self._http.download(
                    job.output,
                    path,
                    hosts=self._config.output_hosts,
                    max_bytes=SPEECH_MAX_BYTES,
                )
            except DownloadFailed as exc:
                message = f"couldn't download {job.provider}'s speech: {exc}"
                error = (
                    TransientError(message) if exc.transient else StepFailed(message)
                )
            if error:
                raise error
            seconds = await asyncio.to_thread(ffmpeg.duration_s, path)
            yield SpokenAudio(path, seconds)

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
