"""PostgresBankStore: tracks keep their analysis, and the same file is never added twice."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.music_bank import PostgresBankStore
from genai_social.music.bank import Analysis, BankTrack
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration


def track(sha: str, mood: str = "party") -> BankTrack:
    return BankTrack(
        id=uuid4(), mood=mood, source_name=f"{sha}.mp3", sha256=sha * 64,
        media_uri=f"media://{uuid4()}.mp3", created_at=datetime.now(UTC),
        analysis=Analysis(
            seconds=120.5, bpm=124.0, phase_s=0.31, lufs=-11.5, true_peak_db=-0.4,
            bar_db=(-20.0, -14.5, -14.0), strong=((8.0, 40.0),), starts=(18.0, 8.0),
        ),
    )  # fmt: skip


def test_a_track_comes_back_as_it_went_in_and_a_checksum_is_added_once(db: str) -> None:
    first, copy = track("a"), track("a")

    async def scenario(sessions: Sessions) -> None:
        store = PostgresBankStore(sessions)
        assert await store.add(first) is True
        assert await store.add(copy) is False
        assert await store.add(track("b", "sunny")) is True
        assert await store.hashes() == {"a" * 64, "b" * 64}
        found = {t.sha256: t for t in await store.tracks()}
        assert found["a" * 64].analysis == first.analysis
        assert found["a" * 64].source_name == "a.mp3"
        assert (await store.counts()) == {"party": 1, "sunny": 1}

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM agent.music_bank") == [(2,)]


def test_a_tracks_energy_is_kept_and_the_owner_can_change_it(db: str) -> None:
    from dataclasses import replace

    async def scenario(sessions: Sessions) -> None:
        store = PostgresBankStore(sessions)
        await store.add(replace(track("c"), energy="high"))
        await store.add(track("d"))  # from before energy: none stored
        found = {t.sha256: t for t in await store.tracks()}
        assert found["c" * 64].energy == "high" and found["d" * 64].energy is None
        assert await store.set_energy("d" * 64, "calm") is True
        assert await store.set_energy("e" * 64, "calm") is False
        found = {t.sha256: t for t in await store.tracks()}
        assert found["d" * 64].energy == "calm"

    run_db(db, scenario)
