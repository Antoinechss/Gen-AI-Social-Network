"""A genial's music pool in Postgres: tracks, retired windows, and what a run used (ADR 0046). $0."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.music import PostgresMusicStore
from genai_social.music.service import Track, WindowUse
from tests.integration.db import run_db
from tests.integration.test_db_costs import OID, PID, add_personas

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)


def track(persona=PID, at: datetime = NOW, mood: str = "playful") -> Track:  # type: ignore[no-untyped-def]
    return Track(
        id=uuid4(), persona_id=persona, media_uri=f"media://{uuid4()}.mp3", seconds=142.3, bpm=123.4,
        phase_s=0.321, bar_db=(-20.5, -19.0, -21.25), mood=mood, family="marimba", created_at=at,
    )  # fmt: skip


def use(
    t: Track, start: float, *, state: str = "used", used_for: str | None = "run-1"
) -> WindowUse:
    return WindowUse(
        id=uuid4(), track_id=t.id, persona_id=t.persona_id, start_s=start, length_s=15.5, state=state,
        used_for=used_for if state == "used" else None,
        mixed_uri=f"media://{uuid4()}.mp4" if state == "used" else None,
        master_uri=f"media://{uuid4()}.mp4" if state == "used" else None, created_at=NOW,
    )  # fmt: skip


def test_tracks_come_back_newest_first_with_what_the_windows_need(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        store = PostgresMusicStore(sessions)
        old, new = track(at=NOW), track(at=NOW + timedelta(days=1), mood="calm")
        await store.add_track(old)
        await store.add_track(new)
        await store.add_track(track(OID))  # another genial's
        found = await store.tracks(PID)
        assert [t.id for t in found] == [new.id, old.id]
        assert found[0].mood == "calm" and found[0].bar_db == (-20.5, -19.0, -21.25)
        assert (
            abs(found[0].bpm - 123.4) < 0.01 and abs(found[0].phase_s - 0.321) < 0.001
        )

    run_db(db, scenario)


def test_a_window_is_recorded_once_and_a_run_finds_its_own(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        store = PostgresMusicStore(sessions)
        t = track()
        await store.add_track(t)
        first = use(t, 10.0, used_for="run-1")
        assert await store.add_use(first) is True
        assert (
            await store.add_use(use(t, 10.0, used_for="run-2")) is False
        )  # the same stretch
        assert (
            await store.add_use(use(t, 40.0, used_for="run-1")) is False
        )  # a run uses one window
        found = await store.use_for(PID, "run-1")
        assert (
            found is not None
            and found.id == first.id
            and found.mixed_uri == first.mixed_uri
        )
        assert await store.use_for(PID, "run-9") is None
        assert await store.use_for(OID, "run-1") is None  # another genial's run key

    run_db(db, scenario)


def test_a_failed_window_is_retired_but_belongs_to_no_run(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        store = PostgresMusicStore(sessions)
        t = track()
        await store.add_track(t)
        assert await store.add_use(use(t, 20.0, state="failed")) is True
        assert await store.add_use(use(t, 40.0, state="failed")) is True
        assert await store.use_for(PID, "run-1") is None
        assert [(u.start_s, u.state) for u in await store.uses(PID)] == [
            (20.0, "failed"),
            (40.0, "failed"),
        ]

    run_db(db, scenario)


def test_the_pool_goes_with_its_genial(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        store = PostgresMusicStore(sessions)
        t = track(OID)
        await store.add_track(t)
        await store.add_use(use(t, 5.0))
        from sqlalchemy import delete

        from genai_social.db.agent_tables import PersonaRow

        async with sessions.begin() as session:
            await session.execute(delete(PersonaRow).where(PersonaRow.id == OID))
        assert await store.tracks(OID) == [] and await store.uses(OID) == []

    run_db(db, scenario)
