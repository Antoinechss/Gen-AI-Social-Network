"""A voice from a clip (ADR 0051) through the worker's phases, against the real database with
fake backends: $0. The rows are what the API leaves."""

from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.media.storage import LocalMediaStorage
from genai_social.spawn.fakes import FakeSpawnMedia, fake_speech
from genai_social.spawn.pipeline import Spawner
from genai_social.spawn.sweep import SpawnSweeper
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import (
    NOW,
    FakeImporter,
    fake_spawner,
    row_of,
    spawn,
    user,
)
from tests.integration.test_spawn_phases import count, phases, pick, switch_on

pytestmark = pytest.mark.integration


def clip_spawner(
    sessions: Sessions, folder: Path, seconds: float = 7.2
) -> tuple[Spawner, FakeSpawnMedia]:
    made = fake_spawner(sessions, folder)
    made.voice_kind = "clip"
    made.speech = fake_speech(seconds)
    media = made.media_for("any")
    assert isinstance(media, FakeSpawnMedia)
    return made, media


def choose_look(db: str, spawn_id: UUID) -> None:
    """What `PUT /spawn/genials/{id}/look` does: the look, the next phase."""
    sql(
        db,
        "UPDATE platform.spawns SET status = 'creating', step = 'queued', "
        "expires_at = NULL, queued_phase = 'voices', phase_seq = phase_seq + 1, "
        "claimed_at = NULL, chosen_look_id = (SELECT id FROM platform.spawn_looks "
        "WHERE spawn_id = %s AND position = 2) WHERE id = %s",
        spawn_id,
        spawn_id,
    )


def test_a_clip_is_made_after_the_look_and_the_voice_before_the_angles(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))
    importer = FakeImporter(db)

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        made, media = clip_spawner(sessions, tmp_path)
        worker = phases(sessions, tmp_path, spawner=made, importer=importer, hold="3.1")
        assert await worker.run(sid, "looks", 0) == "done"
        assert row_of(db, sid, "status", "voice_kind") == ("looks_ready", "clip")
        assert count(db, "spawn_voices") == 0 and media.clips == []

        choose_look(db, sid)
        assert await worker.run(sid, "voices", 1) == "done"
        assert await worker.run(sid, "voices", 1) == "stale"
        assert row_of(db, sid, "status", "voice_tries_left") == ("looks_ready", 2)
        [(keepable, video, position)] = sql(
            db, "SELECT keepable, video_uri, position FROM platform.spawn_voices"
        )
        assert keepable and video and position == 1
        assert len(media.clips) == 1 and media.voices == []

        pick(db, sid)  # "Keep this voice"
        assert await worker.run(sid, "finish", 2) == "done"
        assert len(media.voices) == 1

    run_db(db, scenario)
    assert row_of(db, sid, "status") == ("spawned",)
    [run] = importer.imported
    assert run.voice is not None and len(run.angles) == 3


def test_clips_with_too_little_speech_refund_the_spawn_when_none_is_left(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        made, media = clip_spawner(sessions, tmp_path, seconds=3.0)
        worker = phases(sessions, tmp_path, spawner=made)
        queue = SpawnQueue(sessions)
        await worker.run(sid, "looks", 0)
        assert await queue.request_voices(sid, NOW) == "not_ready"  # no look yet
        choose_look(db, sid)
        assert await worker.run(sid, "voices", 1) == "done"
        for seq, outcome in ((2, "done"), (3, "failed")):
            assert await queue.request_voices(sid, NOW) == "queued"  # "New voice"
            assert await worker.run(sid, "voices", seq) == outcome
        assert len(media.clips) == 3

    run_db(db, scenario)
    assert row_of(db, sid, "status", "failure_reason", "ticket") == (
        "failed",
        "provider_error",
        "refunded",
    )


def test_the_videos_of_clips_nobody_kept_are_swept(db: str, tmp_path: Path) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        made, _ = clip_spawner(sessions, tmp_path)
        worker = phases(sessions, tmp_path, spawner=made)
        await worker.run(sid, "looks", 0)
        choose_look(db, sid)
        await worker.run(sid, "voices", 1)
        await SpawnQueue(sessions).request_voices(sid, NOW)
        await worker.run(sid, "voices", 2)
        pick(db, sid)
        sql(
            db,
            "UPDATE platform.spawns SET status = 'spawned', updated_at = %s WHERE id = %s",
            NOW - timedelta(days=8),
            sid,
        )
        storage = LocalMediaStorage(tmp_path / "media")
        swept = await SpawnSweeper(sessions, tmp_path / "runs", storage).sweep(NOW)
        assert swept.files == 4  # two other looks, the other clip's audio and video

    run_db(db, scenario)
