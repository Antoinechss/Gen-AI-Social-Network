"""Spawning a genial (docs/plans/spawn-wiring.md): the form's row, the spawner's two
actions, and what a spawn shows its owner.

Postgres is the state. This service writes a spawn when its form was judged `publish` and
queues the next phase for the agents' dispatcher (`queued_phase`, `phase_seq`); it never
talks to Temporal. The workers move the spawn along and write its looks and voices.
Everything here is the owner's: a spawn that isn't yours is a 404.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.context import UserContext
from platform_api.problems import (
    active_spawn,
    no_tries_left,
    not_found,
    rate_limited,
    spawn_blocked,
    spawn_expired,
    spawn_limit_reached,
    spawn_not_ready,
    spawner_code_required,
    spawns_paused,
    validation_failed,
)
from platform_api.queries import scores, spawners
from platform_api.queries.agents import avatar_columns, core_field, summary
from platform_api.tables import (
    PersonaRow,
    SpawnApprovalRow,
    SpawnAttemptRow,
    SpawnLookRow,
    SpawnRow,
    SpawnTicketEventRow,
    SpawnVoiceRow,
    SwitchRow,
    UserRow,
)

ACTIVE = ("creating", "looks_ready", "spawning")
"""A user has at most one spawn in these (a partial unique index says so too)."""
VOICES_SHOWN = 3
"""Voice samples a spawner chooses between: the database may hold a few more."""
VOICE_PROVIDER = "fal"
"""Who the voice is made with (`create-voice`): what the approval is for. The same value
as services/agents' personas/voices.py PROVIDER."""
DAY = timedelta(hours=24)

# The same free checks as services/agents' spawn/form.py (`check_form`): a form that
# would fail there is refused here, before anything is paid for or made.
_URL = re.compile(
    r"https?://|www\.|\b[a-z0-9-]+\.(?:com|net|org|io|app|me|co)\b", re.IGNORECASE
)
_EMAIL = re.compile(r"\S+@\S+\.\S+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_HANDLE_AT = re.compile(r"(?:^|\s)@\w{2,}")

_FIELDS = (  # (form key, request field): the order the judge reads them in
    ("name", "name"),
    ("age", "age"),
    ("gender", "gender"),
    ("look", "look"),
    ("personality", "personality"),
    ("voice", "voice"),
    ("story", "story"),
    ("city", "home_city"),
)
_ONE_LINE = ("name", "voice", "gender")


def clean_form(body: schemas.CreateSpawnRequest) -> dict[str, Any]:
    """The form as the pipeline keeps it (`SpawnForm`): text trimmed, one line where it
    must be, and none of the things a form may not carry. Raises a 422."""
    form: dict[str, Any] = {}
    errors: list[tuple[str, str]] = []
    for key, field in _FIELDS:
        value = getattr(body, field)
        if isinstance(value, str):
            value = value.strip()
            if not value or (field == "name" and len(value) < 2):
                errors.append((f"/{field}", "Write something here."))
            elif field in _ONE_LINE and "\n" in value:
                errors.append((f"/{field}", "Use one line."))
            elif _URL.search(value) or _EMAIL.search(value) or _HANDLE_AT.search(value):
                errors.append((f"/{field}", "No links, addresses or handles."))
            elif _PHONE.search(value):
                errors.append((f"/{field}", "No phone numbers."))
        form[key] = value
    if errors:
        raise validation_failed(*errors)
    form["confirmed"] = True
    return form


def judged_text(form: dict[str, Any]) -> str:
    """Everything the form says, as the judge reads a spawn form (the agents' own
    `text_for_judge`: the same fields, the same order, the age as text)."""
    return json.dumps({key: str(form[key]) for key, _ in _FIELDS}, ensure_ascii=False)


async def existing(
    session: AsyncSession, user_id: UUID, key: UUID | None
) -> UUID | None:
    """The spawn this user already made with this `Idempotency-Key`."""
    if key is None:
        return None
    return await session.scalar(
        select(SpawnRow.id).where(
            SpawnRow.user_id == user_id, SpawnRow.idempotency_key == key
        )
    )


async def precheck(
    session: AsyncSession,
    user_id: UUID,
    key: UUID | None,
    *,
    paused: bool,
    per_day: int,
) -> UUID | None:
    """What costs nothing, before the form is judged (a paid call): the spawn an earlier
    request with this key made (returned: nothing more is done), the answer to a form
    with this key that was blocked (given again, not judged again or counted again), the
    spawner check (a tester code, ADR 0048), the kill switch (`paused`, the setting
    `API_SPAWNS_PAUSED`, as a fallback, or the switch in the database), the one active spawn,
    the genial left to spawn, and the forms already
    sent today. Raises a Problem."""
    if (spawn_id := await existing(session, user_id, key)) is not None:
        return spawn_id
    if key is not None:
        refusal = await session.scalar(
            select(SpawnAttemptRow.refusal)
            .where(
                SpawnAttemptRow.user_id == user_id,
                SpawnAttemptRow.idempotency_key == key,
                SpawnAttemptRow.refusal.is_not(None),
            )
            .order_by(SpawnAttemptRow.created_at.desc())
            .limit(1)
        )
        if refusal is not None:
            raise spawn_blocked(refusal)
    is_spawner, left = await spawners.spawns_left(session, user_id)
    if not is_spawner:
        raise spawner_code_required()
    if paused or not await spawns_enabled(session):
        raise spawns_paused()
    if (active := await _active(session, user_id)) is not None:
        raise active_spawn(active)
    if left < 1:
        raise spawn_limit_reached()
    now = datetime.now(UTC)
    sent = list(
        await session.scalars(
            select(SpawnAttemptRow.created_at)
            .where(
                SpawnAttemptRow.user_id == user_id,
                SpawnAttemptRow.created_at > now - DAY,
            )
            .order_by(SpawnAttemptRow.created_at)
        )
    )
    if len(sent) >= per_day:
        # The day's count drops when the oldest form still counted turns 24 hours old.
        frees = sent[len(sent) - per_day] + DAY
        raise rate_limited(max(1, int((frees - now).total_seconds()) + 1))
    return None


async def spawns_enabled(session: AsyncSession) -> bool:
    """The owner's kill switch, `platform.switches` row `spawns`. Off, or no row, is off:
    nothing is made (and nothing is judged, which is paid) until it is switched on. Only
    the admin tool and the agents' command write it."""
    return bool(
        await session.scalar(
            select(SwitchRow.enabled).where(SwitchRow.name == "spawns")
        )
    )


async def _active(session: AsyncSession, user_id: UUID) -> UUID | None:
    return await session.scalar(
        select(SpawnRow.id).where(
            SpawnRow.user_id == user_id, SpawnRow.status.in_(ACTIVE)
        )
    )


async def record_attempt(
    session: AsyncSession,
    user_id: UUID,
    *,
    key: UUID | None,
    refusal: str | None,
) -> UUID:
    """One form reached the judge: counted for the day whatever it said. No text. A
    refused form keeps its key and the fixed sentence it was refused with: the same key
    again gets that answer (`precheck`)."""
    attempt = uuid4()
    await session.execute(
        insert(SpawnAttemptRow).values(
            id=attempt,
            user_id=user_id,
            blocked=refusal is not None,
            idempotency_key=key,
            refusal=refusal,
        )
    )
    return attempt


async def create(
    ctx: UserContext,
    form: dict[str, Any],
    *,
    show_credit: bool,
    key: UUID | None,
    attempt: UUID | None,
) -> schemas.Spawn:
    """Keep a form the judge let through, and queue its first phase. The unique indexes
    decide a race: the same key returns the same spawn, a second active spawn is a 409."""
    session = ctx.session
    spawn_id = uuid4()
    made = await session.scalar(
        insert(SpawnRow)
        .values(
            id=spawn_id,
            user_id=ctx.me,
            idempotency_key=key,
            name=form["name"],
            form=form,
            show_credit=show_credit,
            verdict="publish",
            judged_at=func.now(),
        )  # queued for the dispatcher: the column defaults say `creating`, `queued`, `looks`
        .on_conflict_do_nothing()
        .returning(SpawnRow.id)
    )
    if made is None:
        if (same := await existing(session, ctx.me, key)) is not None:
            return await view(ctx, same)
        active = await _active(session, ctx.me)
        raise active_spawn(active) if active is not None else spawn_not_ready()
    await _ticket(session, spawn_id, "held", "The spawn started.")
    if attempt is not None:
        await session.execute(
            update(SpawnAttemptRow)
            .where(SpawnAttemptRow.id == attempt)
            .values(spawn_id=spawn_id)
        )
    return await view(ctx, spawn_id)


async def _ticket(
    session: AsyncSession, spawn_id: UUID, state: str, reason: str
) -> None:
    await session.execute(
        insert(SpawnTicketEventRow).values(
            id=uuid4(), spawn_id=spawn_id, state=state, reason=reason
        )
    )


async def _mine(
    session: AsyncSession, user_id: UUID, spawn_id: UUID, *, lock: bool = False
) -> SpawnRow:
    query = select(SpawnRow).where(SpawnRow.id == spawn_id, SpawnRow.user_id == user_id)
    if lock:
        query = query.with_for_update()
    # Read afresh: an update in this request changed the row behind the loaded copy.
    row = await session.scalar(query.execution_options(populate_existing=True))
    if row is None:
        raise not_found("No spawn with this id.")
    return row


async def _candidates(
    session: AsyncSession, spawn_id: UUID
) -> tuple[list[SpawnLookRow], list[SpawnVoiceRow]]:
    """The current looks (checked, and with their file) and the voices on offer."""
    looks = list(
        await session.scalars(
            select(SpawnLookRow)
            .where(
                SpawnLookRow.spawn_id == spawn_id,
                SpawnLookRow.current,
                SpawnLookRow.passed_check,
                SpawnLookRow.deleted_at.is_(None),
            )
            .order_by(SpawnLookRow.position)
        )
    )
    voices = list(
        await session.scalars(
            select(SpawnVoiceRow)
            .where(
                SpawnVoiceRow.spawn_id == spawn_id, SpawnVoiceRow.deleted_at.is_(None)
            )
            .order_by(SpawnVoiceRow.position)
            .limit(VOICES_SHOWN)
        )
    )
    return looks, voices


def _expired(row: SpawnRow) -> bool:
    return row.expires_at is not None and row.expires_at <= datetime.now(UTC)


async def view(ctx: UserContext, spawn_id: UUID) -> schemas.Spawn:
    """A spawn as its owner sees it. Files are links that work for ten minutes."""
    session = ctx.session
    row = await _mine(session, ctx.me, spawn_id)
    looks: list[schemas.SpawnLook] = []
    voices: list[schemas.SpawnVoice] = []
    if row.status in ("looks_ready", "spawning", "spawned"):
        candidates, offered = await _candidates(session, spawn_id)
        if row.chosen_look_id is not None:  # after a pick, only what was picked
            candidates = [c for c in candidates if c.id == row.chosen_look_id]
        if row.status != "looks_ready":
            offered = [v for v in offered if v.id == row.chosen_voice_id]
        links, origin = ctx.services.spawn_links, ctx.media.origin
        for look in candidates:
            if (url := links.url(origin, look.media_uri)) is not None:
                looks.append(schemas.SpawnLook(id=look.id, image_url=url))
        for voice in offered:
            if (url := links.url(origin, voice.media_uri)) is not None:
                video = voice.video_uri
                voices.append(
                    schemas.SpawnVoice(
                        id=voice.id,
                        audio_url=url,
                        duration_s=float(voice.seconds),
                        video_url=links.url(origin, video) if video else None,
                        keepable=voice.keepable,
                    )
                )
    return schemas.Spawn(
        id=row.id,
        status=row.status,  # type: ignore[arg-type]  # a CHECK keeps it to the contract's
        step=row.step,  # type: ignore[arg-type]
        failure_reason=row.failure_reason,  # type: ignore[arg-type]
        expires_at=row.expires_at,
        name=row.name,
        voice_kind=row.voice_kind,  # type: ignore[arg-type]
        looks=looks,
        voices=voices,
        tries_used=row.tries_used,
        tries_max=row.tries_max,
        new_voices_left=row.voice_tries_left,
        chosen_look_id=row.chosen_look_id,
        chosen_voice_id=row.chosen_voice_id,
        ticket=row.ticket,  # type: ignore[arg-type]
        genial=await _genial(ctx, row) if row.status == "spawned" else None,
        created_at=row.created_at,
    )


async def _genial(ctx: UserContext, row: SpawnRow) -> schemas.AgentSummary | None:
    if row.persona_id is None:
        return None
    found = (
        await ctx.session.execute(
            select(
                PersonaRow.handle,
                core_field(PersonaRow, "display_name").label("display_name"),
                *avatar_columns(PersonaRow),
            ).where(PersonaRow.id == row.persona_id)
        )
    ).one_or_none()
    if found is None:
        return None
    credit = None
    if row.show_credit:
        user = await ctx.session.get(UserRow, ctx.me)
        if user is not None:
            credit = schemas.PublicUser(
                id=user.id, username=user.username, created_at=user.created_at
            )
    return summary(
        ctx.media,
        found.handle,
        found.display_name,
        found.avatar,
        found.avatar_listed,
        (True, credit),
        await scores.board(ctx.session),
    )


async def request_looks(ctx: UserContext, spawn_id: UUID) -> schemas.Spawn:
    """Try again: three new looks (the voices are kept). Queues the `looks` phase again."""
    session = ctx.session
    row = await _mine(session, ctx.me, spawn_id, lock=True)
    if row.status == "expired" or (row.status == "looks_ready" and _expired(row)):
        raise spawn_expired()
    if row.status != "looks_ready" or (
        row.voice_kind == "clip" and row.chosen_look_id is not None
    ):  # the clips are made from the picked look: it is final
        raise spawn_not_ready()
    if row.tries_used >= row.tries_max:
        raise no_tries_left()
    await _queue(session, row.id, "looks", status="creating")
    return await view(ctx, spawn_id)


async def request_voices(ctx: UserContext, spawn_id: UUID) -> schemas.Spawn:
    """Try again: three new voices, or for a `clip` spawn one new clip (the looks are
    kept). Queues the `voices` phase, and uses one of the spawn's `voice_tries_left`; what
    the phase pays is on the spawn's cap."""
    session = ctx.session
    row = await _mine(session, ctx.me, spawn_id, lock=True)
    if row.status == "expired" or (row.status == "looks_ready" and _expired(row)):
        raise spawn_expired()
    if row.status != "looks_ready" or (
        row.voice_kind == "clip" and row.chosen_look_id is None
    ):  # a clip needs a look first
        raise spawn_not_ready()
    if row.voice_tries_left <= 0:
        raise no_tries_left()
    await _queue(
        session,
        row.id,
        "voices",
        status="creating",
        voice_tries_left=row.voice_tries_left - 1,
    )
    return await view(ctx, spawn_id)


async def choose_look(
    ctx: UserContext, spawn_id: UUID, body: schemas.ChooseSpawnLookRequest
) -> tuple[schemas.Spawn, bool]:
    """Pick the look of a `clip` spawn (ADR 0051) and queue its first clip. The same look
    again is the same answer (False: nothing was queued)."""
    session = ctx.session
    row = await _mine(session, ctx.me, spawn_id, lock=True)
    if row.voice_kind != "clip":
        raise spawn_not_ready()
    if row.chosen_look_id == body.look_id and row.status != "expired":
        return await view(ctx, spawn_id), False  # a double tap
    if row.status == "expired" or (row.status == "looks_ready" and _expired(row)):
        raise spawn_expired()
    if row.status != "looks_ready" or row.chosen_look_id is not None:
        raise spawn_not_ready()
    looks, _ = await _candidates(session, spawn_id)
    if body.look_id not in {look.id for look in looks}:
        raise validation_failed(("/look_id", "This isn't one of your looks."))
    await _queue(
        session, row.id, "voices", status="creating", chosen_look_id=body.look_id
    )
    return await view(ctx, spawn_id), True


async def choose(
    ctx: UserContext, spawn_id: UUID, body: schemas.ChooseSpawnRequest
) -> schemas.Spawn:
    """Pick a look and a voice. Choosing the voice approves it (ADR 0039): the approval is
    bound to that sample's sha256, for one `create-voice` job. The same pick twice is
    the same answer; the row is locked, so two taps can't both win."""
    session = ctx.session
    row = await _mine(session, ctx.me, spawn_id, lock=True)
    if row.status in ("spawning", "spawned"):
        if (row.chosen_look_id, row.chosen_voice_id) == (body.look_id, body.voice_id):
            return await view(ctx, spawn_id)  # a double tap
        raise spawn_not_ready()
    if row.status == "expired" or (row.status == "looks_ready" and _expired(row)):
        raise spawn_expired()
    if row.status != "looks_ready":
        raise spawn_not_ready()
    looks, voices = await _candidates(session, spawn_id)
    errors: list[tuple[str, str]] = []
    if body.look_id not in {look.id for look in looks} or (
        row.voice_kind == "clip" and body.look_id != row.chosen_look_id
    ):
        errors.append(("/look_id", "This isn't one of your looks."))
    voice = next((v for v in voices if v.id == body.voice_id), None)
    if voice is None:
        errors.append(("/voice_id", "This isn't one of your voices."))
    elif not voice.keepable:
        errors.append(
            ("/voice_id", "There isn't enough speech in this one. Ask for a new voice.")
        )
    if errors or voice is None:
        raise validation_failed(*errors)
    await _ticket(session, row.id, "consumed", "The look and the voice were picked.")
    await session.execute(
        insert(SpawnApprovalRow)
        .values(
            id=uuid4(),
            spawn_id=row.id,
            user_id=ctx.me,
            provider=VOICE_PROVIDER,
            clip_sha256=voice.clip_sha256,
        )
        .on_conflict_do_nothing()
    )
    await _queue(
        session,
        row.id,
        "finish",
        status="spawning",
        chosen_look_id=body.look_id,
        chosen_voice_id=body.voice_id,
        ticket="consumed",
    )
    return await view(ctx, spawn_id)


async def _queue(
    session: AsyncSession,
    spawn_id: UUID,
    phase: str,
    *,
    status: str,
    **more: object,
) -> None:
    """Hand the spawn to the dispatcher: the next phase is queued, and the sequence number
    that makes its workflow id changes. One statement, since a CHECK ties `expires_at` to
    the status; `more` are the columns the same change sets."""
    await session.execute(
        update(SpawnRow)
        .where(SpawnRow.id == spawn_id)
        .values(
            status=status,
            step="queued",
            expires_at=None,
            queued_phase=phase,
            phase_seq=SpawnRow.phase_seq + 1,
            claimed_at=None,
            updated_at=func.now(),
            **more,
        )
        .execution_options(synchronize_session=False)
    )
