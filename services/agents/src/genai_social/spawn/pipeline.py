"""The spawn steps, one after the other (ADR 0034). Each one saves its result in the run
as soon as it is paid for, and a step that is done is skipped, never paid twice."""

import hashlib
import shutil
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from pydantic import ValidationError

from genai_social.agents.reasoning.added_prompt import identity_prompt
from genai_social.agents.reasoning.ports import MediaClient
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.schemas.shared import VoiceProfile
from genai_social.media.client import WORK_KEY
from genai_social.media.storage import MediaStorage
from genai_social.spawn.config import SpawnConfig, View
from genai_social.spawn.expand import (
    REFERENCE_FRONT,
    SpawnLLM,
    build_persona,
    draft_persona,
)
from genai_social.spawn.form import SpawnForm, who
from genai_social.spawn.intake import Judge, moderate
from genai_social.spawn.intro import IntroPlan, plan_intro, shots_of
from genai_social.spawn.run import (
    AngleImage,
    CostLine,
    IntroRecord,
    LookOption,
    ModerationRecord,
    RunStore,
    SpawnRun,
    VoiceOption,
    VoiceRecord,
    spawn_uuid,
)
from genai_social.spawn.style import StyleStep, Subject
from genai_social.spawn.voices import VoiceDesigner

IMAGE_RATIO: Literal["4:5"] = "4:5"
VIDEO_RATIO: Literal["9:16"] = "9:16"
CLIP_EXTENSIONS = (".mp3", ".wav")
MAX_CLIP_BYTES = 5_000_000
CLIP_SECONDS = (5.0, 30.0)
MIN_VOICE_PROMPT = 20


class StepError(Exception):
    """A step can't run now. The message tells the owner what to do."""


class CostSource(Protocol):
    """The paid calls (calls.py): where the lines of cost are collected."""

    stage: str
    lines: list[CostLine]
    spawn_id: UUID | None
    """Which spawn is paying: the ledger counts it in the spawn pool."""


@dataclass
class Spawner:
    config: SpawnConfig
    style: StyleStep
    llm: SpawnLLM
    judge: Judge
    media_for: Callable[[str], MediaClient]
    """The media client of a run (by its id): its jobs and files are in its folder."""
    storage: MediaStorage
    store: RunStore
    costs: CostSource
    taken_handles: Collection[str] = field(default_factory=tuple)
    clip_seconds: Callable[[Path], float | None] = lambda path: None
    """How long a voice clip is, if it can be told (ffprobe): None skips the check."""
    designer: Callable[[str], VoiceDesigner] | None = None
    """The voice designer of a run (by its id), with its jobs in its folder."""

    # --- 1 to 3: the form, moderation, the persona file ---

    async def new(self, form: SpawnForm) -> SpawnRun:
        """Raises Refused (intake.py) for anything but a clear `publish`: no run is
        made, and nothing the person wrote is kept."""
        run_id = self.store.new_id()
        self.costs.spawn_id = spawn_uuid(run_id)
        self.costs.stage = "moderation"
        await moderate(form, self.config.form, self.judge)
        self.costs.stage = "persona"
        draft = await draft_persona(self.llm, form)
        persona = build_persona(
            form,
            draft,
            style_key=self.style.key,
            angle_names=tuple(a.name for a in self.config.angles),
            taken_handles=self.taken_handles,
        )
        run = SpawnRun(
            run_id=run_id,
            created_at=datetime.now(UTC),
            form=form,
            moderation=ModerationRecord(tier="publish", judged_at=datetime.now(UTC)),
            persona=persona,
        )
        self._settle(run)
        return run

    # --- 4: three options, front view ---

    async def looks(
        self, run: SpawnRun, *, redo: bool = False, again: bool = False
    ) -> SpawnRun:
        """`redo` makes all three again; `again` only makes a new try of the ones that
        are missing, whose last job failed or may have been billed (a step that is run
        again continues its jobs and never sends one twice)."""
        if run.picked is not None and not redo:
            raise StepError("a look is already picked: pass --redo to start over")
        if redo:
            run.looks, run.picked, run.angles = [], None, []
        if redo or again:
            self._new_attempt(run, "looks")
        self._paying(run, "looks")
        try:
            for number, view in enumerate(self.config.looks, start=1):
                if any(look.index == number for look in run.looks):
                    continue
                prompt, negative = self._image_prompt(run.persona, view, "looks")
                spec = GenerationSpec(
                    media_type="image",
                    prompt=prompt,
                    negative_prompt=negative,
                    aspect_ratio=IMAGE_RATIO,
                )
                with self._keyed(run, "looks", str(number)):
                    uri = await self.media_for(run.run_id).generate(
                        spec, persona=run.persona, step="SpawnLook"
                    )
                run.looks.append(
                    LookOption(
                        index=number, accent=view.accent, prompt=prompt, media_uri=uri
                    )
                )
                self._settle(run)
        finally:
            self._settle(run)
        return run

    def pick(self, run: SpawnRun, number: int) -> SpawnRun:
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
        self.store.save(run)
        return run

    # --- 5: the reference set ---

    async def angles(self, run: SpawnRun, *, again: bool = False) -> SpawnRun:
        if run.picked is None:
            raise StepError("pick a look first: `spawn pick N`")
        if again:
            self._new_attempt(run, "angles")
        self._paying(run, "angles")
        front = self._reference(run.persona, REFERENCE_FRONT)
        try:
            for view in self.config.angles:
                if any(a.name == view.name for a in run.angles):
                    continue
                prompt, negative = self._image_prompt(run.persona, view, "angles")
                spec = GenerationSpec(
                    media_type="image",
                    prompt=prompt,
                    negative_prompt=negative,
                    aspect_ratio=IMAGE_RATIO,
                    reference_images=(front,),
                )
                with self._keyed(run, "angles", view.name):
                    uri = await self.media_for(run.run_id).generate(
                        spec, persona=run.persona, step="SpawnAngle"
                    )
                self._copy_into_assets(run, uri, view.name)
                run.angles.append(
                    AngleImage(name=view.name, prompt=prompt, media_uri=uri)
                )
                self._settle(run)
        finally:
            self._settle(run)
        return run

    # --- 6: the voice: samples to pick from, or a clip of one's own ---

    async def voices(self, run: SpawnRun, *, again: bool = False) -> SpawnRun:
        """Samples of a voice made from the form's one-line description (ADR 0036):
        eleven-v3, up to `voice.samples` from one call, and Qwen only if it fails. The
        spawner listens and picks one (`pick_voice`). `again` pays for a new call; a
        step that is done is never paid twice."""
        if self.designer is None:
            raise StepError("this backend can't design a voice")
        if run.voice is not None:
            raise StepError("a voice is picked already")
        if run.voice_options and not again:
            raise StepError("the samples are made: pick one, or pass --again")
        if again:
            self._new_attempt(run, "voices")
        self._paying(run, "voices")
        voice = self.config.voice
        try:
            made = await self.designer(run.run_id).design(
                self._voice_prompt(run),
                voice.text,
                attempt=run.attempts.get("voices", 0),
                limit=voice.samples,
            )
            run.voice_options = [
                VoiceOption(index=number, model=m.model, clip=m.clip, seconds=m.seconds)
                for number, m in enumerate(made, start=1)
            ]
            run.voice_picked = None
        finally:
            self._settle(run)
        return run

    def pick_voice(self, run: SpawnRun, number: int) -> SpawnRun:
        """The spawner's choice: the sample becomes the persona's own voice clip, like
        `spawn voice`. It creates nothing at the provider: that still needs the owner's
        approval (`spawn approve-voice`, ADR 0020)."""
        option = next((o for o in run.voice_options if o.index == number), None)
        if option is None:
            raise StepError(f"there is no sample {number}: `spawn voices` makes them")
        self.attach_voice(
            run,
            self.store.folder(run.run_id) / option.clip,
            f"designed by {option.model}, sample {number}",
        )
        run.voice_picked = number
        self.store.save(run)
        return run

    @staticmethod
    def _voice_prompt(run: SpawnRun) -> str:
        """The age and gender, then the person's own voice line; the persona file's
        longer description is added when that is too short for the model (20
        characters)."""
        lead = who(run.form)
        line = run.form.voice.strip()
        prompt = f"{lead}. {line}" if lead else line
        if len(prompt) < MIN_VOICE_PROMPT:
            prompt = f"{prompt}. {run.persona.module.voice.voice_description}"
        return prompt

    def attach_voice(self, run: SpawnRun, clip: Path, source: str) -> SpawnRun:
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
        self.store.save(run)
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
                made = await plan_intro(self.llm, run.persona, config, silent=silent)
                run.intro_plan, run.intro_plan_silent = made, silent
                self._settle(run)  # kept: running the step again doesn't pay for it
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
            run.intro = IntroRecord(
                silent=silent,
                seconds=config.seconds,
                shots=shots,
                prompt=prompt,
                media_uri=uri,
            )
        finally:
            self._settle(run)
        return run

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

    def _image_prompt(
        self, persona: Persona, view: View, where: str
    ) -> tuple[str, str]:
        backdrop = getattr(self.config.backdrop, where)
        subject = Subject(
            character=persona.module.character_description,
            action=view.action,
            setting=backdrop,
            shot_size=view.shot_size,
            accent=view.accent,
        )
        styled = self.style.image(subject)
        # Paid media clients refuse a prompt that doesn't say it (ADR 0014).
        return f"{styled.prompt} ({FICTIONAL_PERSON})", styled.negative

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

    def _settle(self, run: SpawnRun) -> None:
        """Move what was paid since the last save into the run, and save it."""
        run.costs.extend(self.costs.lines)
        self.costs.lines.clear()
        self.store.save(run)
