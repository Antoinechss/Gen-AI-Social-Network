"""Every paid media job (a post's image, video, voice or music; a spawn's looks, angles,
voices, intro or music) as one line: what it is, who it is for, how it went, what it cost, how
long it took, and whether it is stuck. Read-only: it reads `agent.media_jobs` and
`platform.spawn_jobs` (written before the job is sent, so a job that never came back is there) and
the cost event with the job's id."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID

from sqlalchemy import select

from genai_social.db.agent_tables import CostEventRow, MediaJobRow, PersonaRow
from genai_social.db.engine import Sessions
from genai_social.db.spawn_tables import SpawnJobRow, SpawnRow
from genai_social.generation.config import MonitorConfig, monitor_config

Status = Literal["queued", "running", "done", "failed"]
OPEN = ("sending", "sent", "generated")
"""A job in one of these has not finished: it is waiting, or at the provider, or being saved."""
FAILED = ("failed", "moderated")

STEP_LABELS = {
    "SpawnLook": "spawn: a look",
    "SpawnAngle": "spawn: an angle",
    "SpawnIntro": "spawn: the intro video",
    "SpawnVoice": "spawn: voice samples",
    "SpawnVoiceClip": "spawn: a voice clip",
    "CreateVoice": "create a voice",
    "Music": "music",
}

ERRORS: tuple[tuple[str, str], ...] = (
    (r"moderat|content_policy|safety|nsfw", "The provider's safety filter refused it."),
    (
        r"403|forbidden|permission|not allowed|restricted",
        "The API key is not allowed to use this model.",
    ),
    (
        r"401|unauthori[sz]ed|invalid api key|api key",
        "The provider refused our API key.",
    ),
    (r"429|rate.?limit|too many", "The provider is limiting how fast we send."),
    (r"timed? ?out|deadline|took too long", "The provider took too long."),
    (
        r"422|validation|string_too_long|too long|invalid|unprocessable",
        "The provider rejected the request as invalid.",
    ),
    (r"budget|cap\b|spend", "A budget or the spend cap stopped it."),
    (
        r"\b5\d\d\b|unavailable|overloaded|internal",
        "The provider had an error on its side.",
    ),
    (r"download|storage|save|s3|bucket", "The file could not be saved on our side."),
)


def plain_error(raw: str | None) -> str | None:
    """What went wrong, for a person: a short sentence, never the provider's own text (it
    can quote a request)."""
    if not raw:
        return None
    text = raw.lower()
    for pattern, sentence in ERRORS:
        if re.search(pattern, text):
            return sentence
    return "It failed, and the reason was not kept."


@dataclass(frozen=True)
class GenJob:
    call_id: UUID
    source: Literal["spawn", "post"]
    kind: str
    step: str
    """What it is for, in words."""
    model: str
    raw_status: str
    status: Status
    started_at: datetime
    finished_at: datetime | None
    cost_usd: Decimal | None
    error: str | None
    """In plain language (`plain_error`)."""
    who: str
    """The genial's handle, or the spawn's name."""
    genial: str | None
    spawn_id: UUID | None
    stuck: bool
    expected_s: float

    def seconds(self, now: datetime) -> float:
        end = self.finished_at or now
        return max(0.0, (end - self.started_at).total_seconds())

    @property
    def href(self) -> str | None:
        if self.genial:
            return f"/agents/{self.genial}"
        return "/spawns" if self.source == "spawn" else None


def status_of(raw: str, kind: str = "") -> Status:
    if raw == "sending":
        return "queued"
    if raw == "generated" and kind == "voice":
        return "done"  # a voice is an id, with no file to save: `generated` is its end
    if raw in ("sent", "generated"):
        return "running"
    if raw in FAILED:
        return "failed"
    return "done"


def label(kind: str, step: str | None, key: str, source: str) -> str:
    if step and step in STEP_LABELS:
        return STEP_LABELS[step]
    if source == "spawn":
        found = re.search(r"/(looks|angles|voices|intro)\d*/", key)
        if found:
            return f"spawn: {found[1]}"
        return f"spawn: {kind}"
    return f"post {kind}"


def make_job(
    *,
    call_id: UUID,
    source: Literal["spawn", "post"],
    kind: str,
    key: str,
    model: str,
    raw_status: str,
    started_at: datetime,
    step: str | None,
    cost: Decimal | None,
    settled_at: datetime | None,
    error: str | None,
    who: str,
    genial: str | None,
    spawn_id: UUID | None,
    now: datetime,
    config: MonitorConfig,
) -> GenJob:
    status = status_of(raw_status, kind)
    expected = config.expected_s.seconds(kind)
    finished = settled_at if status in ("done", "failed") else None
    stuck = status in ("queued", "running") and now - started_at > timedelta(
        seconds=expected
    )
    return GenJob(
        call_id=call_id,
        source=source,
        kind=kind,
        step=label(kind, step, key, source),
        model=model,
        raw_status=raw_status,
        status=status,
        started_at=started_at,
        finished_at=finished,
        cost_usd=cost,
        error=plain_error(error) if status == "failed" else None,
        who=who,
        genial=genial,
        spawn_id=spawn_id,
        stuck=stuck,
        expected_s=expected,
    )


class GenerationStore(Protocol):
    async def jobs(
        self, now: datetime, *, since: datetime, limit: int = 300
    ) -> list[GenJob]:
        """The jobs started since then, newest first."""
        ...


class PostgresGenerationStore:
    def __init__(self, sessions: Sessions, config: MonitorConfig | None = None) -> None:
        self._sessions = sessions
        self._config = config or monitor_config()

    async def jobs(
        self, now: datetime, *, since: datetime, limit: int = 300
    ) -> list[GenJob]:
        media = (
            select(
                MediaJobRow.call_id,
                MediaJobRow.kind,
                MediaJobRow.key,
                MediaJobRow.model,
                MediaJobRow.status,
                MediaJobRow.started_at,
                MediaJobRow.error,
                CostEventRow.step,
                CostEventRow.cost_usd,
                CostEventRow.settled_at,
                PersonaRow.handle,
            )
            .outerjoin(CostEventRow, CostEventRow.id == MediaJobRow.call_id)
            .outerjoin(PersonaRow, PersonaRow.id == MediaJobRow.persona_id)
            .where(MediaJobRow.started_at >= since)
            .order_by(MediaJobRow.started_at.desc())
            .limit(limit)
        )
        spawned = (
            select(
                SpawnJobRow.call_id,
                SpawnJobRow.kind,
                SpawnJobRow.key,
                SpawnJobRow.model,
                SpawnJobRow.status,
                SpawnJobRow.started_at,
                SpawnJobRow.error,
                CostEventRow.step,
                CostEventRow.cost_usd,
                CostEventRow.settled_at,
                SpawnRow.name,
                PersonaRow.handle,
                SpawnRow.id,
            )
            .join(SpawnRow, SpawnRow.id == SpawnJobRow.spawn_id)
            .outerjoin(CostEventRow, CostEventRow.id == SpawnJobRow.call_id)
            .outerjoin(PersonaRow, PersonaRow.id == SpawnRow.persona_id)
            .where(SpawnJobRow.started_at >= since)
            .order_by(SpawnJobRow.started_at.desc())
            .limit(limit)
        )
        async with self._sessions() as session:
            posts = (await session.execute(media)).all()
            spawns = (await session.execute(spawned)).all()
        found = [
            make_job(
                call_id=r.call_id, source="post", kind=r.kind, key=r.key, model=r.model,
                raw_status=r.status, started_at=r.started_at, step=r.step, cost=r.cost_usd,
                settled_at=r.settled_at, error=r.error, who=f"@{r.handle}" if r.handle else "a genial",
                genial=r.handle, spawn_id=None, now=now, config=self._config,
            )
            for r in posts
        ] + [
            make_job(
                call_id=r.call_id, source="spawn", kind=r.kind, key=r.key, model=r.model,
                raw_status=r.status, started_at=r.started_at, step=r.step, cost=r.cost_usd,
                settled_at=r.settled_at, error=r.error, who=r.name, genial=r.handle,
                spawn_id=r.id, now=now, config=self._config,
            )
            for r in spawns
        ]  # fmt: skip
        return sorted(found, key=lambda j: j.started_at, reverse=True)[:limit]


def needs_a_look(jobs: list[GenJob]) -> list[GenJob]:
    """Failed and stuck jobs, stuck first, then the newest failures."""
    return sorted(
        (j for j in jobs if j.stuck or j.status == "failed"),
        key=lambda j: (not j.stuck, -j.started_at.timestamp()),
    )
