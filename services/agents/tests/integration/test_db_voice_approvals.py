"""Voice approvals in the real database, through the admin command."""

import asyncio
from collections.abc import Callable, Coroutine
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from temporalio.testing import ActivityEnvironment

from genai_social.agents.reasoning.context import StepFailed
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions
from genai_social.db.media import PostgresMediaJobs
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.voice_approvals import PostgresVoiceApprovals
from genai_social.media.jobs import MediaJob
from genai_social.personas.voices import (
    CannotApprove,
    approve_voice,
    find_voice,
    list_approvals,
)
from tests.helpers import FACELESS
from tests.integration.db import run_db, sql
from tests.media_fakes import NOW, MediaLab, answer, fal_provider
from tests.test_media_client import narrated, narrator

pytestmark = pytest.mark.integration

PERSONA = narrator()
HANDLE = PERSONA.core.handle
PID = PERSONA.core.id


def clip_file(folder: Path) -> None:
    assert PERSONA.module.voice and PERSONA.module.voice.clip
    path = folder / PERSONA.module.voice.clip
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"my voice")


async def command(
    sessions: Sessions, folder: Path, typed: str, said: list[str] | None = None
) -> bool:
    output: list[str] = [] if said is None else said
    return await approve_voice(
        sessions, HANDLE, "Antoine", folder, lambda _: typed, output.append
    )


def rows(db: str) -> list[tuple[Any, ...]]:
    return [
        tuple(row)
        for row in sql(
            db, "SELECT approved_by, call_id IS NULL FROM agent.voice_approvals"
        )
    ]


@pytest.mark.parametrize("typed", ["", "yes", "y", HANDLE.upper()])
def test_only_typing_the_handle_approves(db: str, tmp_path: Path, typed: str) -> None:
    clip_file(tmp_path)

    async def scenario(sessions: Sessions) -> bool:
        await PostgresPersonaRepository(sessions).upsert(PERSONA)
        return await command(sessions, tmp_path, typed)

    assert run_db(db, scenario) is False
    assert rows(db) == []


def test_an_approval_is_logged_with_date_and_approver(db: str, tmp_path: Path) -> None:
    clip_file(tmp_path)
    said: list[str] = []

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(PERSONA)
        assert await command(sessions, tmp_path, HANDLE, said)
        assert await command(sessions, tmp_path, "unused", said)  # already approved
        await list_approvals(sessions, said.append)

    run_db(db, scenario)
    assert rows(db) == [("Antoine", True)]
    [(recent,)] = sql(
        db,
        "SELECT approved_at > now() - interval '1 minute' FROM agent.voice_approvals",
    )
    assert recent
    text = "\n".join(said)
    assert "paid call: about USD 0.007" in text and "already approved" in text
    assert f"{HANDLE}  fal" in text and "by Antoine" in text and "not used yet" in text


def test_the_database_refuses_a_second_unused_approval(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(PERSONA)
        approvals = PostgresVoiceApprovals(sessions)
        await approvals.approve(PID, "fal", "a" * 64, "A")
        with pytest.raises(IntegrityError):
            await approvals.approve(PID, "fal", "a" * 64, "B")
        with pytest.raises(IntegrityError):
            await approvals.approve(PID, "fal", "b" * 64, "")

    run_db(db, scenario)


@pytest.mark.parametrize(
    ("status", "can_retry", "reusable"),
    [
        ("sending", False, False),
        ("sent", False, False),
        ("generated", False, False),
        ("failed", False, False),
        ("moderated", False, False),
        ("failed", True, True),
    ],
)
def test_one_approval_pays_for_one_job(
    db: str, status: Any, can_retry: bool, reusable: bool
) -> None:
    job = MediaJob(
        call_id=uuid4(),
        key="run/1/voice",
        persona_id=PID,
        provider="fal",
        model="m",
        kind="voice",
        started_at=NOW,
        status=status,
        can_retry=can_retry,
    )

    async def scenario(sessions: Sessions) -> tuple[list[bool], bool, bool]:
        await PostgresPersonaRepository(sessions).upsert(PERSONA)
        await PostgresVoiceApprovals(sessions).approve(PID, "fal", "a" * 64, "A")
        jobs = PostgresMediaJobs(sessions)
        both = await asyncio.gather(
            jobs.claim_voice_approval(PID, "fal", "a" * 64, job.call_id),
            jobs.claim_voice_approval(PID, "fal", "a" * 64, uuid4()),
        )
        winner = job.call_id
        if not both[0]:
            [(found,)] = sql(db, "SELECT call_id FROM agent.voice_approvals")
            winner = UUID(str(found))
        await jobs.save(MediaJob(**{**job.__dict__, "call_id": winner}))
        approved = await jobs.voice_approved(PID, "fal", "a" * 64)
        again = await jobs.claim_voice_approval(PID, "fal", "a" * 64, uuid4())
        return list(both), approved, again

    both, approved, again = run_db(db, scenario)
    assert sorted(both) == [False, True]
    assert (approved, again) == (reusable, reusable)


@pytest.mark.parametrize(
    ("persona", "synced", "problem"),
    [
        (PERSONA, False, "run `personas sync`"),
        (FACELESS, True, "can't be narrated"),
        (narrator(clip=None), True, "can't be narrated"),
        (PERSONA, True, "there is no file"),
    ],
    ids=["not synced", "faceless", "no clip", "no file"],
)
def test_what_cannot_be_approved(
    db: str, tmp_path: Path, persona: Any, synced: bool, problem: str
) -> None:
    async def scenario(sessions: Sessions) -> None:
        if synced:
            await PostgresPersonaRepository(sessions).upsert(persona)
        await find_voice(sessions, persona.core.handle, tmp_path)

    with pytest.raises(CannotApprove, match=problem):
        run_db(db, scenario)


def test_the_media_client_needs_the_commands_approval(db: str, tmp_path: Path) -> None:
    done = [
        answer(200, {"voice_id": "v-1"}),
        answer(200, {"video": {"url": "https://v3.fal.media/out.mp4"}}),
    ]
    provider = fal_provider(result=done)
    spec = narrated(PERSONA)

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(PERSONA)
        lab = MediaLab(tmp_path, PERSONA, provider)
        lab.jobs = PostgresMediaJobs(sessions)  # type: ignore[assignment]
        lab.client = lab.build("fal")
        lab.client._calls._ledger = PostgresCostLedger(sessions)
        for path in spec.reference_images:
            lab.add_asset(path)
        clip_file(tmp_path)
        run: Callable[..., Coroutine[Any, Any, str]] = lab.generate
        assert not await lab.client.can_narrate(PERSONA)
        with pytest.raises(StepFailed, match="isn't approved"):
            await ActivityEnvironment().run(run, spec)
        assert provider.sent == []
        assert await command(sessions, tmp_path, HANDLE)
        assert await lab.client.can_narrate(PERSONA)
        assert await ActivityEnvironment().run(run, spec)
        # The voice exists now: nothing more to approve.
        assert await lab.client.can_narrate(PERSONA)
        said: list[str] = []
        assert await command(sessions, tmp_path, "unused", said)
        assert "already exists" in said[0]

    run_db(db, scenario)
    assert rows(db) == [("Antoine", False)]
    assert sql(
        db,
        "SELECT e.cost_usd FROM agent.voice_approvals a "
        "JOIN agent.cost_events e ON e.id = a.call_id",
    ) == [(Decimal("0.0100000000"),)]
