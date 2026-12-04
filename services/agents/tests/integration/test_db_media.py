"""PostgresMediaJobs: jobs and voice ids, and a paid job across two workers."""

from collections.abc import Callable, Coroutine
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from temporalio.testing import ActivityEnvironment

from genai_social.agents.reasoning.ports import TransientError
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions
from genai_social.db.media import PostgresMediaJobs
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.media.http import NoAnswer
from genai_social.media.jobs import MediaJob
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql
from tests.media_fakes import NOW, FakeProvider, MediaLab, fal_provider
from tests.test_media_client import video

pytestmark = pytest.mark.integration

JOB = MediaJob(
    call_id=uuid4(),
    key="run/1/media",
    persona_id=OTHER_CHARACTER.core.id,
    provider="fal",
    model="fal-ai/x",
    kind="video",
    started_at=NOW,
)


def test_jobs_are_saved_updated_and_found_by_key(db: str) -> None:
    sent = replace(JOB, status="sent", ref={"request_id": "r1"})
    done = replace(
        sent, status="stored", output="x", reported_usd=Decimal("0.5"), media_uri="m"
    )
    newer = replace(JOB, call_id=uuid4(), started_at=NOW + timedelta(seconds=1))

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        jobs = PostgresMediaJobs(sessions)
        assert await jobs.latest(JOB.key) is None
        for job in (JOB, sent, done):
            await jobs.save(job)
            assert await jobs.latest(JOB.key) == job
        await jobs.save(newer)
        assert await jobs.latest(JOB.key) == newer
        assert await jobs.latest("other") is None

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM agent.media_jobs") == [(2,)]


def test_voices_are_cached_per_provider_and_clip(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        jobs = PostgresMediaJobs(sessions)
        assert await jobs.voice("fal", "a" * 64) is None
        await jobs.save_voice("fal", "a" * 64, "v1")
        await jobs.save_voice("fal", "a" * 64, "v2")
        assert await jobs.voice("fal", "a" * 64) == "v2"
        assert await jobs.voice("fal", "b" * 64) is None
        assert await jobs.voice("replicate", "a" * 64) is None

    run_db(db, scenario)


def test_another_worker_continues_a_paid_job(db: str, tmp_path: Path) -> None:
    """With the real tables, as after a crash: one job, one cost event."""

    def worker(sessions: Sessions, provider: FakeProvider) -> MediaLab:
        lab = MediaLab(tmp_path, OTHER_CHARACTER, provider)
        lab.jobs = PostgresMediaJobs(sessions)  # type: ignore[assignment]
        lab.client = lab.build("fal")
        lab.client._calls._ledger = PostgresCostLedger(sessions)
        return lab

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        first = worker(sessions, fal_provider(status=[NoAnswer("timeout")]))
        run: Callable[..., Coroutine[Any, Any, str]] = first.generate
        with pytest.raises(TransientError):
            await ActivityEnvironment().run(run, video())
        second = worker(sessions, fal_provider())
        run = second.generate
        assert await ActivityEnvironment().run(run, video())
        assert (len(first.provider.submits), len(second.provider.submits)) == (1, 0)

    run_db(db, scenario)
    assert sql(
        db,
        "SELECT j.status, e.cost_usd, e.units FROM agent.media_jobs j "
        "JOIN agent.cost_events e ON e.id = j.call_id WHERE e.settled_at IS NOT NULL",
    ) == [("stored", Decimal("0.6000000000"), {"audio_seconds": 30.0})]
    assert sql(db, "SELECT count(*) FROM agent.cost_events") == [(1,)]
