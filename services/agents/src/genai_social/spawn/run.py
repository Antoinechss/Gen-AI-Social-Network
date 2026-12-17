"""A spawn run: its state in one folder, so that every step can be run (and shown) on
its own, and a step that is done is never paid twice.

    <spawn dir>/<run id>/state.json
    <spawn dir>/<run id>/jobs.json        the media jobs (media/jobs.py), saved before sending
    <spawn dir>/<run id>/voice_design.json   the voice design jobs (voices.py)
    <spawn dir>/<run id>/voices/            the voice samples
    <spawn dir>/<run id>/approvals.json   voice approvals: only `spawn approve-voice` adds one
    <spawn dir>/<run id>/assets/personas/<handle>/   the reference images and the voice clip
"""

import json
import os
import re
import secrets
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal, Protocol
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from pydantic import BaseModel, ConfigDict, Field

from genai_social.agents.schemas.loop import Shot
from genai_social.agents.schemas.persona import Persona
from genai_social.spawn.form import SpawnForm
from genai_social.spawn.intro import IntroPlan

RUN_ID = re.compile(
    r"^([0-9]{8}-[0-9]{6}-[0-9a-f]{4}|"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)
"""A CLI run's folder name, or the uuid of a spawn of the API."""


def spawn_uuid(run_id: str) -> UUID:
    """The id the cost ledger knows a run by (`cost_events.spawn_id`): the run's own if it
    is a uuid (a spawn of the API), else one made from its folder's name (the CLI's)."""
    try:
        return UUID(run_id)
    except ValueError:
        return uuid5(NAMESPACE_URL, f"spawn/{run_id}")


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True)


class ModerationRecord(_Record):
    tier: str = Field(description="Always publish: anything else never makes a run.")
    judged_at: datetime = Field(description="When the judge answered.")


class LookOption(_Record):
    id: UUID = Field(default_factory=uuid4, description="The look's id for the API.")
    passed_check: bool = Field(
        default=True,
        description="It passed the look check; one that didn't is never kept.",
    )
    index: int = Field(ge=1, description="1, 2 or 3, as shown to the owner.")
    accent: str = Field(description="The accent colour of this option.")
    prompt: str = Field(description="The prompt that made it.")
    media_uri: str = Field(description="Our own URI for the image.")
    setting: str = Field(
        default="",
        description="Where the character is in this look: the angles follow the one picked.",
    )


class AngleImage(_Record):
    name: str = Field(description="The angle's name; also its file's name.")
    prompt: str = Field(description="The prompt that made it.")
    media_uri: str = Field(description="Our own URI for the image.")
    apart: float | None = Field(
        default=None,
        description="How far it is from the look it was made from (spawn/apart.py), None if "
        "it was not measured.",
    )
    too_close: bool = Field(
        default=False,
        description="Still almost the same as the look after its one redraw: kept, and "
        "flagged in the admin (`spawn.redo_angles` draws it again).",
    )


class VoiceOption(_Record):
    id: UUID = Field(default_factory=uuid4, description="The sample's id for the API.")
    index: int = Field(ge=1, description="1, 2 or 3, as shown to the person picking.")
    model: str = Field(description="The design model that made it (fal's id).")
    clip: str = Field(description="The sample, in the run's folder.")
    media_uri: str = Field(
        default="", description="Our own URI for it, in storage (the API serves it)."
    )
    sha256: str = Field(
        default="", description="Its digest: the voice approval is bound to it."
    )
    seconds: float = Field(description="How long it lasts.")
    preview_id: str = Field(
        default="",
        description="The design model's id of this preview (generated_voice_id), kept to "
        "save the voice later. Never sent to the API or the app.",
    )
    saved_voice_id: str = Field(
        default="",
        description="The design answer's own voice_id (the voice the provider saved), "
        "the same on every sample of one call.",
    )
    video_uri: str = Field(
        default="", description="A clip's video (ADR 0051); empty for a sample."
    )
    keepable: bool = Field(
        default=True,
        description="False: a clip with too little speech, shown and never chosen.",
    )


class ScriptCheck(_Record):
    name: str = Field(
        description="The rule: words, sentence count, sentence 2, linked..."
    )
    ok: bool = Field(description="Whether the script passed it.")
    detail: str = Field(description="Why, in words the model is told.")
    blocking: bool = Field(
        default=True, description="False: a warning, the script is used anyway."
    )


class ScriptAttempt(_Record):
    """One time the intro's script was written: the model's own words, whatever the checks
    said (the owner reads them when the intro stops)."""

    text: str = Field(description="The raw text the model wrote.")
    words: int = Field(description="Its word count.")
    checks: tuple[ScriptCheck, ...] = Field(description="Every check and its verdict.")
    call: int = Field(
        default=1, description="Which call of the model wrote it (3 each)."
    )

    @property
    def accepted(self) -> bool:
        return all(c.ok or not c.blocking for c in self.checks)


class VoiceRecord(_Record):
    clip: str = Field(description="The clip, under assets/personas/<handle>/.")
    source: str = Field(
        description="Where it came from: a file the owner gave, or a design."
    )


class IntroRecord(_Record):
    silent: bool = Field(description="Made without a voice.")
    seconds: int = Field(description="Length of the video.")
    shots: tuple[Shot, ...] = Field(description="The shots, with what each one says.")
    prompt: str = Field(description="The video's shared prompt.")
    media_uri: str = Field(description="Our own URI for the video.")
    master_uri: str = Field(
        default="",
        description="The video without its music (ADR 0046), kept; empty without music.",
    )


class CostLine(_Record):
    stage: str = Field(description="The pipeline step that paid for it.")
    step: str = Field(description="The ledger's step name.")
    model: str = Field(description="provider/model.")
    usd: Decimal = Field(description="What it cost, in US dollars.")


class SpawnRun(BaseModel):
    model_config = ConfigDict(frozen=False)

    run_id: str
    created_at: datetime
    form: SpawnForm
    moderation: ModerationRecord
    persona: Persona
    look_settings: list[str] = Field(
        default_factory=list,
        description="The three places of the looks, written with the persona (ADR 0045); "
        "empty in a run made before they existed.",
    )
    looks: list[LookOption] = Field(default_factory=list)
    picked: int | None = None
    angles: list[AngleImage] = Field(default_factory=list)
    voice_kind: Literal["samples", "clip"] = "samples"
    """Set when the run is made and never changed: three designed samples (ADR 0036), or
    clips of the genial speaking, made once the look is picked (ADR 0051)."""
    clip_attempts: list[int] = Field(default_factory=list)
    """Every clip asked for, saved before it is paid: its place is its delivery."""
    voice_options: list[VoiceOption] = Field(default_factory=list)
    voice_picked: int | None = None
    voice_text: str = ""
    """The line every voice sample says, written for this character when the samples are first
    made (spawn/voice_line.py), and the same in every new set. Empty in a run made before."""
    voice: VoiceRecord | None = None
    intro_plan: IntroPlan | None = None
    angles_replaced: list[AngleImage] = Field(default_factory=list)
    """The angles that `spawn.redo_angles` replaced (their files are kept)."""
    intro_script: str = ""
    intro_script_attempts: list[ScriptAttempt] = Field(default_factory=list)
    """Every script the model wrote, the refused ones too (kept when the intro stops)."""
    """What the genial says in its intro, written whole before the shots are planned
    (spawn/script.py); empty in a run made before, or for a silent intro."""
    intro_plan_silent: bool = False
    intro: IntroRecord | None = None
    attempts: dict[str, int] = Field(default_factory=dict)
    """Per step: raised by --again. It is part of each paid job's key, so that a step
    that is run again continues its job and only an attempt asked for pays again."""
    costs: list[CostLine] = Field(default_factory=list)

    @property
    def total_usd(self) -> Decimal:
        return sum((line.usd for line in self.costs), Decimal(0))

    def cost_of(self, stage: str) -> Decimal:
        return sum((c.usd for c in self.costs if c.stage == stage), Decimal(0))


class NoSuchRun(LookupError):
    pass


class RunStorage(Protocol):
    """Where a run's state is kept: files for the CLI (`RunStore`), Postgres for the
    server (`PostgresSpawnStore`). A step saves a run as soon as it is paid for, so that
    work is never paid twice."""

    def new_id(self) -> str: ...

    def folder(self, run_id: str) -> Path:
        """The run's working folder on this machine: jobs, assets, samples."""
        ...

    def assets(self, run_id: str) -> Path:
        """What the media client calls its assets folder."""
        ...

    async def save(self, run: "SpawnRun") -> None: ...

    async def load(self, run_id: str) -> "SpawnRun": ...


class RunStore:
    """The CLI's store: one folder a run, `state.json` in it."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def new_id(self) -> str:
        return f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"

    def folder(self, run_id: str) -> Path:
        if not RUN_ID.match(run_id):
            raise NoSuchRun(f"not a run id: {run_id!r}")
        return self._root / run_id

    def assets(self, run_id: str) -> Path:
        """What the media client calls its assets folder."""
        return self.folder(run_id)

    async def save(self, run: SpawnRun) -> None:
        folder = self.folder(run.run_id)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = folder / "state.json"
        temporary = folder / ".state.json.tmp"
        temporary.write_text(run.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temporary, target)

    async def load(self, run_id: str) -> SpawnRun:
        path = self.folder(run_id) / "state.json"
        try:
            return SpawnRun.model_validate(json.loads(path.read_text("utf-8")))
        except FileNotFoundError:
            raise NoSuchRun(f"no run {run_id}") from None

    def latest(self) -> str:
        ids = (
            sorted(p.name for p in self._root.glob("*") if RUN_ID.match(p.name))
            if self._root.exists()
            else []
        )
        if not ids:
            raise NoSuchRun("there is no run yet: `spawn new` makes one")
        return ids[-1]
