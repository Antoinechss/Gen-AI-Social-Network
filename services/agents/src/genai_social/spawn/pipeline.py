"""The spawn steps, one after the other (ADR 0034). Each one saves its result in the run
as soon as it is paid for, and a step that is done is skipped, never paid twice."""

import asyncio
import hashlib
import logging
import shutil
import tempfile
from collections.abc import Awaitable, Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, NamedTuple, Protocol, cast
from uuid import UUID, uuid4

from pydantic import ValidationError

from genai_social.agents.reasoning.added_prompt import identity_prompt
from genai_social.agents.reasoning.ports import MediaClient
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON, clause
from genai_social.agents.schemas.loop import GenerationSpec, Shot
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.schemas.shared import VoiceProfile
from genai_social.agents.voice_words import energetic
from genai_social.media.client import WORK_KEY
from genai_social.media.storage import MediaStorage
from genai_social.music.audio import AudioError
from genai_social.music.config import music_config
from genai_social.music.mixer import Shot as MixShot
from genai_social.music.service import MixRequest, MusicService
from genai_social.spawn.apart import apart
from genai_social.spawn.calls import SpawnsPaused
from genai_social.spawn.check import LookCheck, Problem, avoid
from genai_social.spawn.config import SpawnConfig, View
from genai_social.spawn.expand import (
    REFERENCE_FRONT,
    SpawnLLM,
    build_persona,
    draft_persona,
)
from genai_social.spawn.form import SpawnForm, check_form, who
from genai_social.spawn.intake import Judge, moderate
from genai_social.spawn.intro import IntroPlan, plan_intro, shots_of
from genai_social.spawn.run import (
    AngleImage,
    CostLine,
    IntroRecord,
    LookOption,
    ModerationRecord,
    RunStorage,
    SpawnRun,
    VoiceOption,
    VoiceRecord,
    spawn_uuid,
)
from genai_social.spawn.script import write_monologue
from genai_social.spawn.speech import extract_speech
from genai_social.spawn.style import StyleStep, Subject
from genai_social.spawn.voice_line import (
    clip_line_fits,
    names_accent,
    write_clip_line,
    write_line,
)
from genai_social.spawn.voices import VoiceDesigner

logger = logging.getLogger(__name__)

IMAGE_RATIO: Literal["4:5"] = "4:5"
VIDEO_RATIO: Literal["9:16"] = "9:16"
CLIP_EXTENSIONS = (".mp3", ".wav")
MAX_CLIP_BYTES = 5_000_000
CLIP_SECONDS = (5.0, 30.0)
MIN_VOICE_PROMPT = 20


class StepError(Exception):
    """A step can't run now. The message tells the owner what to do."""


class LooksFailed(StepError):
    """Not enough pictures passed the look check, even after one more try each: the
    ones that did are kept, and nothing unchecked is ever shown."""


class CostSource(Protocol):
    """The paid calls (calls.py): where the lines of cost are collected."""

    stage: str
    lines: list[CostLine]
    spawn_id: UUID | None
    """Which spawn is paying: the ledger counts it in the spawn pool."""


class ClipMedia(Protocol):
    """What a voice from a clip asks of the media client (ADR 0051)."""

    async def voice_clip(
        self, prompt: str, *, start: str, seconds: int, persona: Persona, step: str
    ) -> str: ...

    async def ensure_voice(self, persona: Persona, *, step: str) -> None: ...


class ImageMade(NamedTuple):
    prompt: str
    uri: str
    apart: float | None
    """The distance from its reference (angles only)."""
    too_close: bool
    """Still almost the same as its reference after the one redraw."""


@dataclass
class Spawner:
    config: SpawnConfig
    style: StyleStep
    llm: SpawnLLM
    judge: Judge
    media_for: Callable[[str], MediaClient]
    """The media client of a run (by its id): its jobs and files are in its folder."""
    storage: MediaStorage
    store: RunStorage
    costs: CostSource
    taken_handles: Collection[str] = field(default_factory=tuple)
    clip_seconds: Callable[[Path], float | None] = lambda path: None
    """How long a voice clip is, if it can be told (ffprobe): None skips the check."""
    voice_kind: Literal["samples", "clip"] = "samples"
    """What a new run's voice is made from (GENAI_SPAWN_VOICE). A run keeps its own."""
    speech: Callable[[Path, Path], float] = extract_speech
    """Takes a clip's speech out of its video, and says how many seconds there are."""
    designer: Callable[[str], VoiceDesigner] | None = None
    """The voice designer of a run (by its id), with its jobs in its folder."""
    look_check: Callable[[str], LookCheck] | None = None
    persona_assets: Path | None = None
    """Where an existing persona's own files are (settings.assets_dir): read first for the
    references (a container that has no run folders still finds them) and where a redrawn angle
    is put. None: the run's folder only."""
    """The look check of a run (by its id): it judges every look and angle before it is
    kept (ADR 0040). None: nothing is checked (runs that don't pay)."""
    lighten: Callable[[str], Awaitable[str]] | None = None
    """Encodes the intro once for phones, after the music (ADR 0057); never raises. None: as made."""
    music_for: Callable[[str], MusicService] | None = None
    """The music of a run (by its id): the intro goes out with music under it (ADR 0046). None:
    no music (runs that don't pay, and while GENAI_MUSIC_ENABLED is off)."""
    _saving: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)

    # --- 1 to 3: the form, moderation, the persona file ---

    async def new(self, form: SpawnForm) -> SpawnRun:
        """Raises Refused (intake.py) for anything but a clear `publish`: no run is
        made, and nothing the person wrote is kept."""
        run_id = self.store.new_id()
        self.costs.spawn_id = spawn_uuid(run_id)
        self.costs.stage = "moderation"
        await moderate(form, self.config.form, self.judge)
        return await self._written(run_id, form, datetime.now(UTC))

    async def begin(
        self,
        run_id: str,
        form: SpawnForm,
        judged_at: datetime,
        *,
        taken: Collection[str] = (),
        reserve: Callable[[str], Awaitable[bool]] | None = None,
    ) -> SpawnRun:
        """The server's first step. The API already judged the form (the `spawn` kind, fail
        closed) and recorded the `publish` verdict and its time: the workers refuse a spawn
        without one and never judge twice. Only the free checks run again here."""
        check_form(form, self.config.form)
        self.costs.spawn_id = spawn_uuid(run_id)
        return await self._written(run_id, form, judged_at, taken, reserve)

    async def _written(
        self,
        run_id: str,
        form: SpawnForm,
        judged_at: datetime,
        taken: Collection[str] = (),
        reserve: Callable[[str], Awaitable[bool]] | None = None,
    ) -> SpawnRun:
        """`taken`: handles that can't be used (agents', people's, other spawns'); `reserve`:
        keeps the one chosen for this spawn and says no if another spawn took it meanwhile,
        and then the next number is tried."""
        self.costs.stage = "persona"
        draft = await draft_persona(self.llm, form)
        refused: set[str] = set()
        while True:
            persona = build_persona(
                form,
                draft,
                style_key=self.style.key,
                angle_names=tuple(a.name for a in self.config.angles),
                taken_handles={*self.taken_handles, *taken, *refused},
            )
            if reserve is None or await reserve(persona.core.handle):
                break
            refused.add(persona.core.handle)
        run = SpawnRun(
            run_id=run_id,
            created_at=datetime.now(UTC),
            form=form,
            moderation=ModerationRecord(tier="publish", judged_at=judged_at),
            persona=persona,
            look_settings=list(draft.look_settings),
            voice_kind=self.voice_kind,
        )
        await self._settle(run)
        return run

    # --- 4: three options, front view ---

    async def looks(
        self, run: SpawnRun, *, redo: bool = False, again: bool = False
    ) -> SpawnRun:
        """`redo` makes all three again; `again` only makes a new try of the ones that
        are missing, whose last job failed or may have been billed (a step that is run
        again continues its jobs and never sends one twice). The looks are drawn at the
        same time; each one is checked (ADR 0040) and, if it fails, drawn once more and
        dropped if it fails again. Raises LooksFailed if there aren't enough that
        passed: the ones that did are kept."""
        if run.picked is not None and not redo:
            raise StepError("a look is already picked: pass --redo to start over")
        if redo:
            run.looks, run.picked, run.angles = [], None, []
        if redo or again:
            self._new_attempt(run, "looks")
        self._paying(run, "looks")

        async def one(number: int, view: View) -> LookOption | None:
            self._paying(run, "looks")  # this task's own context
            made = await self._image(
                run,
                step="looks",
                item=str(number),
                ledger_step="SpawnLook",
                view=view,
                setting=self._look_setting(run, number),
            )
            if made is None:
                return None
            prompt, uri = made.prompt, made.uri
            return LookOption(
                index=number,
                accent=view.accent,
                prompt=prompt,
                media_uri=uri,
                passed_check=True,
                setting=self._look_setting(run, number),
            )

        wanted = [
            (number, view)
            for number, view in enumerate(self.config.looks, start=1)
            if not any(look.index == number for look in run.looks)
        ]
        results = await asyncio.gather(
            *(one(n, v) for n, v in wanted), return_exceptions=True
        )
        failure = await self._keep(run, results, run.looks)
        run.looks.sort(key=lambda look: look.index)
        await self._settle(run)
        if failure is not None:
            raise failure
        if len(run.looks) < len(self.config.looks):
            raise LooksFailed(
                f"{len(run.looks)} of {len(self.config.looks)} looks passed the check"
            )
        return run

    async def pick(self, run: SpawnRun, number: int) -> SpawnRun:
        """The owner's choice. It becomes the front reference image."""
        look = next((o for o in run.looks if o.index == number), None)
        if look is None:
            raise StepError(f"there is no option {number}: `spawn looks` makes them")
        if run.angles:
            raise StepError(
                "the angles are made from a pick: `spawn looks --redo` first"
            )
        self._copy_into_assets(run, look.media_uri, REFERENCE_FRONT)
        run.picked = number
        await self.store.save(run)
        return run

    # --- 5: the reference set ---

    async def angles(self, run: SpawnRun, *, again: bool = False) -> SpawnRun:
        if run.picked is None:
            raise StepError("pick a look first: `spawn pick N`")
        if again:
            self._new_attempt(run, "angles")
        self._paying(run, "angles")
        front = self._reference(run.persona, REFERENCE_FRONT)
        setting = self._look_setting(run, run.picked)
        wanted = [
            view
            for view in self.config.angles
            if not any(a.name == view.name for a in run.angles)
        ]
        results = await asyncio.gather(
            *(self._angle(run, v, front, setting) for v in wanted),
            return_exceptions=True,
        )
        failure = await self._keep(run, results, run.angles)
        order = [view.name for view in self.config.angles]
        run.angles.sort(key=lambda angle: order.index(angle.name))
        await self._settle(run)
        if failure is not None:
            raise failure
        if len(run.angles) < len(self.config.angles):
            raise LooksFailed(
                f"{len(run.angles)} of {len(self.config.angles)} angles passed the check"
            )
        return run

    async def _angle(
        self,
        run: SpawnRun,
        view: View,
        front: str,
        setting: str,
        *,
        copy: bool = True,
    ) -> AngleImage | None:
        self._paying(run, "angles")
        made = await self._image(
            run,
            step="angles",
            item=view.name,
            ledger_step="SpawnAngle",
            view=view,
            setting=setting,
            references=(front,),
        )
        if made is None:
            return None
        if copy:
            self._copy_into_assets(run, made.uri, view.name)
        return AngleImage(
            name=view.name,
            prompt=made.prompt,
            media_uri=made.uri,
            apart=made.apart,
            too_close=made.too_close,
        )

    # --- the owner's tool: some angles of a genial that exists, drawn again ---

    def _own_folder(self, run: SpawnRun) -> Path:
        """Where the persona's reference files are put: its own assets folder if there is one
        (the persona exists), else the run's folder."""
        base = self.persona_assets or self.store.assets(run.run_id)
        return base / "assets" / "personas" / run.persona.core.handle

    def _reference_file(self, run: SpawnRun, name: str) -> Path:
        """A reference file by the path the persona lists: the persona's own assets first, then
        the run's folder (the same order as the media client reads them)."""
        for base in (self.persona_assets, self.store.assets(run.run_id)):
            if base is not None and (base / name).is_file():
                return base / name
        return self.store.assets(run.run_id) / name

    def preflight(self, run: SpawnRun, names: Sequence[str]) -> list[str]:
        """What would stop a redraw, found before anything is sent or changed: one line each, empty
        if it can go. Every reference file must open the way a paid call opens it (the video
        reads all of them), and the folder the new pictures go to must take a file."""
        found: list[str] = []
        views = {view.name for view in self.config.angles}
        for name in names:
            if name not in views or not any(a.name == name for a in run.angles):
                found.append(f"{name} is not one of this genial's angles")
        if run.picked is None:
            found.append("no look was picked")
        media = self.media_for(run.run_id)
        unreadable = getattr(media, "unreadable", None)
        if callable(unreadable):
            found += [f"can't read {n}" for n in unreadable(run.persona)]
        folder = self._own_folder(run)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=folder, prefix=".writable-"):
                pass
        except OSError as problem:
            found.append(f"can't write in {folder} ({problem.strerror})")
        return found

    async def redraw_angles(
        self, run: SpawnRun, names: Sequence[str]
    ) -> tuple[list[AngleImage], BaseException | None]:
        """Draw only these angles again. Nothing is sent or changed if `preflight` finds a
        problem (StepError). Each angle is drawn with its one automatic redraw under new job keys;
        only the ones that were made REPLACE the old ones, and only after they were made: the
        old picture goes to `run.angles_replaced`, and its reference file is kept next to the
        new one as `<name>.replaced-N.png`. Returns what was made and the first failure, if
        any: the others are not lost to it."""
        if problems := self.preflight(run, names):
            raise StepError("; ".join(problems))
        assert run.picked is not None
        views = {view.name: view for view in self.config.angles}
        self._new_attempt(run, "angles")
        self._paying(run, "angles")
        front = self._reference(run.persona, REFERENCE_FRONT)
        setting = self._look_setting(run, run.picked)
        results = await asyncio.gather(
            *(self._angle(run, views[n], front, setting, copy=False) for n in names),
            return_exceptions=True,
        )
        made: list[AngleImage] = []
        failure = await self._keep(run, results, made)
        folder = self._own_folder(run)
        for new in made:
            self._install(folder, new)
            index = next(i for i, a in enumerate(run.angles) if a.name == new.name)
            run.angles_replaced.append(run.angles[index])
            run.angles[index] = new
        await self._settle(run)
        return made, failure

    def _install(self, folder: Path, angle: AngleImage) -> None:
        """The new picture is the angle's reference file; the old file is kept next to it."""
        target = folder / f"{angle.name}.png"
        folder.mkdir(parents=True, exist_ok=True)
        if target.is_file():
            kept = len(list(folder.glob(f"{angle.name}.replaced-*.png"))) + 1
            target.rename(folder / f"{angle.name}.replaced-{kept}.png")
        shutil.copyfile(self.storage.path(angle.media_uri), target)

    async def _image(
        self,
        run: SpawnRun,
        *,
        step: str,
        item: str,
        ledger_step: str,
        view: View,
        setting: str,
        references: tuple[str, ...] = (),
    ) -> ImageMade | None:
        """One picture, made and checked, or None if it failed the check twice. A failed check
        draws it once more, under its own job key (`.r1`): the only paid retry of a look (ADR
        0040), its prompt and negative prompt told to avoid what the check found. A check that can't run raises: the picture is never shown unchecked, and its job
        is continued, not paid again, when the step is run again.

        An angle (it has a `retry`) is also measured against the look it was made from
        (`spawn/apart.py`): a copy of it, the failure of the edit model that keeps its reference,
        is drawn once more with the view said more strongly, and the same single redraw covers
        both reasons. If it is still too close it is KEPT and flagged (`too_close`), never
        blocking the spawn."""
        negative = ""
        floor = self.config.angle_check.min_apart
        reference = (
            self._reference_file(run, references[0])
            if references and view.retry and floor > 0
            else None
        )
        failed: tuple[Problem, ...] = ()
        for redraw in ("", ".r1"):
            drawn = view
            if redraw and view.retry:
                drawn = view.model_copy(
                    update={"action": f"{view.action}. {view.retry}"}
                )
            prompt, negative = self._image_prompt(run.persona, drawn, setting)
            if failed:
                # The redraw learns from the check: what it found is said not to be there.
                clause, terms = avoid(failed)
                prompt = f"{prompt.rstrip(' .')}. {clause}"
                negative = f"{negative}, {terms}" if negative else terms
            spec = GenerationSpec(
                media_type="image",
                prompt=prompt,
                negative_prompt=negative,
                aspect_ratio=IMAGE_RATIO,
                reference_images=references,
            )
            with self._keyed(run, step, f"{item}{redraw}"):
                uri = await self.media_for(run.run_id).generate(
                    spec, persona=run.persona, step=ledger_step
                )
            if self.look_check is not None:
                verdict = await self.look_check(run.run_id).check(run.persona, uri)
                if not verdict.passed:
                    # The problems are never kept in the run, so the log is the only place
                    # they are seen: a picture that fails twice leaves no other trace of why.
                    logger.warning(
                        "look check failed %s %s%s: %s",
                        step,
                        item,
                        redraw,
                        ", ".join(verdict.problems),
                    )
                    failed = verdict.problems
                    continue
            if reference is None:
                return ImageMade(prompt, uri, None, False)
            try:
                distance = apart(self.storage.path(uri), reference)
            except (OSError, ValueError) as problem:
                # A picture that can't be measured is not a reason to stop: it is kept unmeasured.
                logger.warning(
                    "angle %s%s could not be measured: %s", item, redraw, problem
                )
                return ImageMade(prompt, uri, None, False)
            if distance >= floor:
                return ImageMade(prompt, uri, distance, False)
            logger.warning(
                "angle %s%s is %.1f from its reference (at least %.1f)%s",
                item,
                redraw,
                distance,
                floor,
                "" if redraw else ": drawn once more",
            )
            if redraw:
                return ImageMade(prompt, uri, distance, True)
        return None

    async def _keep[T](
        self,
        run: SpawnRun,
        results: list[T | None | BaseException],
        into: list[T],
    ) -> BaseException | None:
        """Keep what was made (and paid for) before anything is raised."""
        failure: BaseException | None = None
        for result in results:
            if isinstance(result, BaseException):
                failure = failure or result
            elif result is not None:
                into.append(result)
        await self._settle(run)
        return failure

    # --- 6: the voice: samples to pick from, or a clip of one's own ---

    async def voices(
        self, run: SpawnRun, *, again: bool = False, attempt: int | None = None
    ) -> SpawnRun:
        """Samples of a voice made from the form's one-line description (ADR 0036):
        eleven-v3, up to `voice.samples` from one call, and Qwen only if it fails. The
        spawner listens and picks one (`pick_voice`). `again` pays for a new call; a
        step that is done is never paid twice. `attempt` (the server's phase number) is the
        attempt itself instead of one more than the last: the phase that asks for new voices
        can be run again by Temporal and then continues the same job.

        A `clip` run makes one clip instead (ADR 0051), and keeps the earlier ones."""
        if run.voice_kind == "clip":
            return await self._clip(run, again=again, attempt=attempt)
        if self.designer is None:
            raise StepError("this backend can't design a voice")
        if run.voice is not None:
            raise StepError("a voice is picked already")
        if run.voice_options and not again:
            raise StepError("the samples are made: pick one, or pass --again")
        if attempt is not None:
            run.attempts["voices"] = attempt
        elif again:
            self._new_attempt(run, "voices")
        self._paying(run, "voices")
        voice = self.config.voice
        try:
            if not run.voice_text:
                run.voice_text = await write_line(
                    self.llm, run.persona, run.form, voice
                )
                await self._settle(run)  # paid for: never written (and paid) twice
            made = await self.designer(run.run_id).design(
                self._voice_prompt(run),
                run.voice_text,
                attempt=run.attempts.get("voices", 0),
                limit=voice.samples,
            )
            options = []
            for number, sample in enumerate(made, start=1):
                option = VoiceOption(
                    index=number,
                    model=sample.model,
                    clip=sample.clip,
                    seconds=sample.seconds,
                    preview_id=sample.preview_id,
                    saved_voice_id=sample.saved_voice_id,
                )
                options.append(self._stored(run, option))
            run.voice_options = options
            run.voice_picked = None
        finally:
            await self._settle(run)
        return run

    async def _clip(
        self, run: SpawnRun, *, again: bool, attempt: int | None
    ) -> SpawnRun:
        """One video of the genial saying one line, from its picked look, and the speech
        taken out of it. Each new one has the next delivery, and there are `tries` in all.
        Run again for the same attempt, it continues that clip and never pays twice."""
        config = self.config.voice.clip
        if run.picked is None:
            raise StepError("a clip is made from the picked look: `spawn pick N` first")
        if run.voice is not None:
            raise StepError("a voice is picked already")
        if attempt is not None:
            run.attempts["voices"] = attempt
        elif again:
            self._new_attempt(run, "voices")
        elif run.voice_options:
            raise StepError("the clip is made: pick it, or pass --again")
        number = run.attempts.get("voices", 0)
        if number not in run.clip_attempts:
            if len(run.clip_attempts) >= config.tries:
                raise StepError(f"there are {config.tries} clips in all")
            run.clip_attempts.append(number)
        position = run.clip_attempts.index(number) + 1
        if any(option.index == position for option in run.voice_options):
            return run  # made already
        self._paying(run, "voices")
        try:
            if run.voice_text and not clip_line_fits(run.voice_text, self.config.voice):
                # Written under an older range (the 6 s clips): it can't give a clip
                # that can be kept, so it is written again before a clip is paid for.
                logger.warning("the run's clip line doesn't fit: it is written again")
                run.voice_text = ""
            if not run.voice_text:
                run.voice_text = await write_clip_line(
                    self.llm, run.persona, run.form, self.config.voice
                )
            if not clip_line_fits(run.voice_text, self.config.voice):
                raise StepError("the clip's line can't give enough speech")
            await self._settle(
                run
            )  # the line and the attempt, before the video is paid
            delivery = config.deliveries[(position - 1) % len(config.deliveries)]
            look = next(o for o in run.looks if o.index == run.picked)
            media = cast(ClipMedia, self.media_for(run.run_id))
            with self._keyed(run, "voices", "clip"):
                video = await media.voice_clip(
                    self._clip_prompt(run, delivery),
                    start=look.media_uri,
                    seconds=config.seconds,
                    persona=run.persona,
                    step="SpawnVoiceClip",
                )
            run.voice_options = [
                *run.voice_options,
                await self._heard(run, position, video),
            ]
        finally:
            await self._settle(run)
        return run

    async def _heard(self, run: SpawnRun, position: int, video: str) -> VoiceOption:
        """The clip's speech, kept as the candidate voice."""
        option_id = uuid4()
        name = f"voices/clip{position}.mp3"
        target = self.store.folder(run.run_id) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            seconds = await asyncio.to_thread(
                self.speech, self.storage.path(video), target
            )
        except AudioError as problem:
            raise StepError(f"the clip's sound can't be read: {problem}") from problem
        return self._stored(
            run,
            VoiceOption(
                id=option_id,
                index=position,
                model="kling-clip",
                clip=name,
                seconds=seconds,
                video_uri=video,
                keepable=seconds >= self.config.voice.clip.min_speech_s,
            ),
        )

    def _clip_prompt(self, run: SpawnRun, delivery: str) -> str:
        return (
            f"{self.style.video_line()}. The character in the first image "
            f"({FICTIONAL_PERSON}) looks into the camera and says: "
            f'"{run.voice_text}"\n'
            f"Voice: {self._voice_prompt(run, pace=delivery)}\n"
            "A clean recording: this one voice only, no music, no other sounds. "
            "The camera does not move."
        )

    async def ensure_voice(self, run: SpawnRun) -> None:
        """A clip's voice is created right after the pick, before anything else is paid
        for (ADR 0051): from the audio the person kept, once."""
        if run.voice_kind != "clip" or run.voice is None:
            return
        self._paying(run, "voices")
        try:
            with self._keyed(run, "voice", "create"):
                media = cast(ClipMedia, self.media_for(run.run_id))
                await media.ensure_voice(run.persona, step="SpawnVoice")
        finally:
            await self._settle(run)

    def _stored(self, run: SpawnRun, option: VoiceOption) -> VoiceOption:
        """Keep the sample in our media storage (the API serves it from there), and its
        digest: the voice approval is bound to exactly these bytes."""
        source = self.store.folder(run.run_id) / option.clip
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        with self.storage.incoming() as incoming:
            shutil.copyfile(source, incoming)
            uri = self.storage.save(incoming, f"{option.id}.mp3")
        return option.model_copy(update={"media_uri": uri, "sha256": digest})

    async def remake_intro(self, run: SpawnRun) -> SpawnRun:
        """The owner rejected the intro: a new plan and a new video (a new job key, paid on
        purpose: the remake's allowance is on the spawn's cap)."""
        run.intro = None
        run.intro_plan = None
        self._new_attempt(run, "intro")
        await self._settle(run)
        return run

    async def pick_if_needed(self, run: SpawnRun, look_id: UUID) -> SpawnRun:
        """The server's pick: by id (the API recorded which one). Done once."""
        if run.picked is None:
            look = next(o for o in run.looks if o.id == look_id)
            await self.pick(run, look.index)
        return run

    async def pick_voice_if_needed(self, run: SpawnRun, voice_id: UUID) -> SpawnRun:
        if run.voice is None:
            option = next(o for o in run.voice_options if o.id == voice_id)
            await self.pick_voice(run, option.index)
        return run

    async def pick_voice(self, run: SpawnRun, number: int) -> SpawnRun:
        """The spawner's choice: the sample becomes the persona's own voice clip, like
        `spawn voice`. It creates nothing at the provider: that still needs the owner's
        approval (`spawn approve-voice`, ADR 0020)."""
        option = next((o for o in run.voice_options if o.index == number), None)
        if option is None:
            raise StepError(f"there is no sample {number}: `spawn voices` makes them")
        if not option.keepable:
            raise StepError("this clip has too little speech: ask for a new one")
        await self.attach_voice(
            run,
            self.store.folder(run.run_id) / option.clip,
            f"designed by {option.model}, sample {number}",
        )
        run.voice_picked = number
        await self.store.save(run)
        return run

    def _voice_prompt(self, run: SpawnRun, pace: str = "") -> str:
        """The age and gender, then the person's own voice line without the words that
        make a voice low, slow or calm (ADR 0052: its timbre and accent stay); the persona
        file's longer description is added when that is too short for the model (20
        characters). Always states an accent (the person's own if the voice line names one,
        else the default: eleven-v3 picks one at random, and gave an Indian accent to the
        first real spawn) and a fast, engaging delivery: a clip's `pace`, or the default."""
        voice = self.config.voice
        lead = who(run.form)
        line = energetic(run.form.voice)
        prompt = ". ".join(part.rstrip(". ") for part in (lead, line) if part)
        if len(prompt) < MIN_VOICE_PROMPT:
            description = energetic(run.persona.module.voice.voice_description)
            prompt = ". ".join(p for p in (prompt.rstrip(". "), description) if p)
        if names_accent(line, voice):
            prompt = f"{prompt.rstrip('. ')}. The accent stays light."
        else:
            prompt = (
                f"{prompt.rstrip('. ')}. Speaks with a light "
                f"{voice.default_accent} accent."
            )
        prompt = f"{prompt.rstrip('. ')}. {pace or voice.default_pace}"
        if voice.steady:
            prompt = f"{prompt.rstrip('. ')}. {voice.steady}"
        return prompt

    async def attach_voice(self, run: SpawnRun, clip: Path, source: str) -> SpawnRun:
        """A 5 to 30 s mp3 or wav of the voice: the persona's own, the only one its
        videos will use. Creating the provider's voice from it still needs the owner's
        approval (`spawn approve-voice`)."""
        if clip.suffix.lower() not in CLIP_EXTENSIONS or not clip.is_file():
            raise StepError("the voice clip must be an mp3 or wav file")
        if clip.stat().st_size > MAX_CLIP_BYTES:
            raise StepError("the voice clip is over 5 MB")
        seconds = self.clip_seconds(clip)
        if seconds is not None and not CLIP_SECONDS[0] <= seconds <= CLIP_SECONDS[1]:
            raise StepError(
                f"the voice clip lasts {seconds:.0f} s: it must be "
                f"{CLIP_SECONDS[0]:.0f} to {CLIP_SECONDS[1]:.0f} s"
            )
        handle = run.persona.core.handle
        name = f"voice{clip.suffix.lower()}"
        folder = self.store.assets(run.run_id) / "assets" / "personas" / handle
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(clip, folder / name)
        path = f"assets/personas/{handle}/{name}"
        voice = run.persona.module.voice.model_copy(update={"clip": path})
        self._with_voice(run, voice)
        run.voice = VoiceRecord(clip=path, source=source)
        await self.store.save(run)
        return run

    def clip_sha256(self, run: SpawnRun) -> str:
        if run.voice is None:
            raise StepError("there is no voice clip yet: `spawn voice`")
        data = (self.store.assets(run.run_id) / run.voice.clip).read_bytes()
        return hashlib.sha256(data).hexdigest()

    # --- 7: the 15 s intro ---

    async def intro(
        self,
        run: SpawnRun,
        *,
        silent: bool = False,
        again: bool = False,
        plan: IntroPlan | None = None,
    ) -> SpawnRun:
        """`plan`: shots written by a person (`--plan FILE`) instead of the model's. It
        must fit the limits of config/spawn.toml, like the model's."""
        if run.intro is not None:
            raise StepError("the intro is made already")
        if len(run.angles) < len(self.config.angles):
            raise StepError("make the reference set first: `spawn angles`")
        media = self.media_for(run.run_id)
        if run.voice is None and not silent:
            raise StepError(
                "there is no voice: attach a clip (`spawn voice`), or pass --silent"
            )
        # Before the plan is paid for: a voice that can't be created ends it here.
        if not silent and not await media.can_narrate(run.persona):
            raise StepError(
                "the voice isn't approved yet: the owner runs `spawn approve-voice`"
            )
        if again:
            self._new_attempt(run, "intro")
        config = self.config.intro
        self._paying(run, "intro")
        try:
            if plan is not None:
                try:
                    plan = IntroPlan.model_validate(
                        plan.model_dump(), context={"intro": config}
                    )
                except ValidationError as problem:
                    raise StepError(
                        f"the plan doesn't fit: {problem.errors()[0]['msg']}"
                    )
                if silent:  # nobody speaks without a voice
                    plan = plan.model_copy(
                        update={
                            "shots": tuple(
                                x.model_copy(update={"says": ""}) for x in plan.shots
                            )
                        }
                    )
                run.intro_plan, run.intro_plan_silent = plan, silent
            elif run.intro_plan is None or run.intro_plan_silent != silent:
                if not silent and not run.intro_script:
                    # The words first, whole, by a better model and checked: only then the
                    # shots, which they are spread over (spawn/script.py).
                    try:
                        # Every attempt is kept in the run, accepted or not; a script that is
                        # refused every time stops the intro here, before any video is paid.
                        run.intro_script = await write_monologue(
                            self.llm, run.persona, config, run.intro_script_attempts
                        )
                    finally:
                        await self._settle(run)
                    await self._settle(
                        run
                    )  # kept: running the step again doesn't pay again
                made = await plan_intro(
                    self.llm,
                    run.persona,
                    config,
                    silent=silent,
                    script=run.intro_script,
                )
                run.intro_plan, run.intro_plan_silent = made, silent
                await self._settle(
                    run
                )  # kept: running the step again doesn't pay for it
            plan = run.intro_plan
            prompt = (
                f"{self.style.video_line()}. {plan.setting}\n"
                f"{identity_prompt(run.persona.module)}"
            )
            shots = shots_of(plan)
            narration = " ".join(s.says.strip() for s in shots if s.says.strip())
            voice = run.persona.module.voice if narration else None
            spec = GenerationSpec(
                media_type="video",
                prompt=prompt,
                negative_prompt=self.style_negative(),
                duration_s=config.seconds,
                aspect_ratio=VIDEO_RATIO,
                reference_images=run.persona.module.reference_images,
                voice=voice,
                narration_script=narration or None,
                shots=shots,
            )
            with self._keyed(run, "intro", "video"):
                uri = await media.generate(spec, persona=run.persona, step="SpawnIntro")
            master = ""
            if self.music_for is not None:
                uri, master = await self._with_music(run, uri, shots, bool(narration))
            if self.lighten is not None:
                uri = await self.lighten(uri)  # the last step (ADR 0057)
            run.intro = IntroRecord(
                silent=silent,
                seconds=config.seconds,
                shots=shots,
                prompt=prompt,
                media_uri=uri,
                master_uri=master,
            )
        finally:
            await self._settle(run)
        return run

    async def _with_music(
        self, run: SpawnRun, uri: str, shots: tuple[Shot, ...], speaks: bool
    ) -> tuple[str, str]:
        """The intro with music under it, and the video without it (ADR 0046). The video is paid
        for and saved first. A mix the QA refuses (after its retries, and another window), or a
        music model that fails, never fails the spawn: the intro is the video without music."""
        assert self.music_for is not None
        start, plan = 0.0, []
        for shot in shots:
            plan.append(MixShot(start, float(shot.duration_s), bool(shot.says.strip())))
            start += shot.duration_s
        attempt = run.attempts.get("intro", 0)
        request = MixRequest(
            persona=run.persona,
            video_uri=uri,
            shots=tuple(plan),
            speaks=speaks,
            mood=music_config().mood_for_beat("reveal"),
            work_key=f"spawn/{run.run_id}/intro/{attempt}",
            bank_mood=music_config().bank.intro_mood,
        )
        with self._keyed(run, "intro", "music"):
            try:
                mixed = await self.music_for(run.run_id).add_music(request)
            except SpawnsPaused:
                raise  # the switch is off: the phase waits, and makes the music when it is on
            except Exception as exc:  # noqa: BLE001  (music never fails a spawn)
                # The QA refused the mix (after its retries and another window), or the music
                # model failed or was refused by the cap: the intro is the video without music.
                logger.warning(
                    "spawn %s: the intro goes without music (%s): %s",
                    run.run_id,
                    type(exc).__name__,
                    exc,
                )
                return uri, ""
        return mixed.uri, mixed.master_uri

    # --- helpers ---

    def _paying(self, run: SpawnRun, stage: str) -> None:
        """What the next paid calls are for: the pipeline step, and the spawn that pays
        (its calls are in the spawn pool of the cost ledger)."""
        self.costs.stage = stage
        self.costs.spawn_id = spawn_uuid(run.run_id)

    @staticmethod
    def _new_attempt(run: SpawnRun, step: str) -> None:
        run.attempts[step] = run.attempts.get(step, 0) + 1

    @contextmanager
    def _keyed(self, run: SpawnRun, step: str, item: str) -> Iterator[None]:
        """The paid job's key: the same whenever this work is run again, so the client
        finds the earlier job and never sends it twice (media/client.py)."""
        attempt = run.attempts.get(step, 0)
        token = WORK_KEY.set(f"spawn/{run.run_id}/{step}{attempt}/{item}")
        try:
            yield
        finally:
            WORK_KEY.reset(token)

    def style_negative(self) -> str:
        return self.style.image(Subject("", "", "", "")).negative

    @staticmethod
    def _look_setting(run: SpawnRun, number: int) -> str:
        """Where look `number` is set: its own place (the angles use the picked look's, so
        that the reference set is one place); the persona's home setting for a run made
        before the places existed."""
        if 1 <= number <= len(run.look_settings):
            return run.look_settings[number - 1]
        return run.persona.module.home_setting

    def _image_prompt(
        self, persona: Persona, view: View, setting: str
    ) -> tuple[str, str]:
        subject = Subject(
            # The safeguard (ADR 0014) follows the description inside the clause, where the
            # LoRA's prompt was tested; paid media clients refuse a prompt without it.
            character=f"{clause(persona.module.character_description)}, {FICTIONAL_PERSON}",
            action=view.action,
            setting=setting,
            shot_size=view.shot_size,
            accent=view.accent,
        )
        styled = self.style.image(subject)
        return styled.prompt, styled.negative

    def _reference(self, persona: Persona, name: str) -> str:
        return next(
            p for p in persona.module.reference_images if p.endswith(f"/{name}.png")
        )

    def _copy_into_assets(self, run: SpawnRun, uri: str, name: str) -> None:
        source = self.storage.path(uri)
        handle = run.persona.core.handle
        folder = self.store.assets(run.run_id) / "assets" / "personas" / handle
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, folder / f"{name}.png")

    @staticmethod
    def _with_voice(run: SpawnRun, voice: VoiceProfile) -> None:
        module = run.persona.module.model_copy(update={"voice": voice})
        run.persona = Persona(core=run.persona.core, module=module)

    async def _settle(self, run: SpawnRun) -> None:
        """Move what was paid since the last save into the run, and save it."""
        async with self._saving:  # steps run at the same time save one at a time
            run.costs.extend(self.costs.lines)
            self.costs.lines.clear()
            await self.store.save(run)
