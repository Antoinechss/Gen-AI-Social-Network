"""What spawns leave behind is cleaned up: an erased account's files, candidates after 7
days, and the form's text after 30."""

from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.db.engine import Sessions
from genai_social.media.storage import LocalMediaStorage
from genai_social.spawn.sweep import SpawnSweeper
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import NOW, row_of, spawn, user
from tests.integration.test_spawn_phases import phases, pick, switch_on

pytestmark = pytest.mark.integration


def made_files(root: Path) -> set[str]:
    return {p.name for p in root.iterdir() if not p.name.startswith(".")}


def test_an_erased_accounts_files_and_folder_are_swept(db: str, tmp_path: Path) -> None:
    ada = user(db)
    sid = spawn(db, ada)

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        await phases(sessions, tmp_path).run(sid, "looks", 0)
        storage = LocalMediaStorage(tmp_path / "media")
        sweeper = SpawnSweeper(sessions, tmp_path / "runs", storage)
        assert (await sweeper.sweep(NOW)).folders == 0  # the spawn is alive: nothing
        assert len(made_files(tmp_path / "media")) == 6  # three looks, three voices
        sql(
            db, "DELETE FROM platform.users WHERE id = %s", ada
        )  # the account is erased
        swept = await sweeper.sweep(NOW)
        assert (swept.folders, swept.files) == (1, 6)
        assert made_files(tmp_path / "media") == set()
        assert not (tmp_path / "runs" / str(sid)).exists()
        assert await sweeper.sweep(NOW) == type(swept)()  # again: nothing to do

    run_db(db, scenario)


def test_candidates_go_a_week_after_the_end_but_the_picked_ones_stay(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        await phases(sessions, tmp_path).run(sid, "looks", 0)
        look, voice = pick(db, sid)
        sql(db, "UPDATE platform.spawns SET status = 'spawned' WHERE id = %s", sid)
        storage = LocalMediaStorage(tmp_path / "media")
        sweeper = SpawnSweeper(sessions, tmp_path / "runs", storage)
        sql(
            db,
            "UPDATE platform.spawns SET updated_at = %s WHERE id = %s",
            NOW - timedelta(days=6),
            sid,
        )
        assert (await sweeper.sweep(NOW)).files == 0  # not yet
        sql(
            db,
            "UPDATE platform.spawns SET updated_at = %s WHERE id = %s",
            NOW - timedelta(days=8),
            sid,
        )
        assert (
            await sweeper.sweep(NOW)
        ).files == 4  # two other looks, two other voices
        assert (await sweeper.sweep(NOW)).files == 0  # once
        kept = sql(
            db,
            "SELECT id FROM platform.spawn_looks WHERE deleted_at IS NULL "
            "UNION ALL SELECT id FROM platform.spawn_voices WHERE deleted_at IS NULL",
        )
        assert {row[0] for row in kept} == {look, voice}
        assert len(made_files(tmp_path / "media")) == 2

    run_db(db, scenario)


def test_the_text_of_a_form_that_made_no_genial_is_blanked_after_30_days(
    db: str, tmp_path: Path
) -> None:
    gone = spawn(
        db,
        user(db, "ada"),
        status="failed",
        failure_reason="timed_out",
        queued_phase=None,
    )
    recent = spawn(
        db,
        user(db, "bob"),
        status="failed",
        failure_reason="timed_out",
        queued_phase=None,
    )
    active = spawn(db, user(db, "cyd"))
    for spawn_id, age in ((gone, 31), (recent, 5), (active, 40)):
        sql(
            db,
            "UPDATE platform.spawns SET updated_at = %s WHERE id = %s",
            NOW - timedelta(days=age),
            spawn_id,
        )

    async def scenario(sessions: Sessions) -> None:
        sweeper = SpawnSweeper(sessions, tmp_path / "runs", LocalMediaStorage(tmp_path))
        assert (await sweeper.sweep(NOW)).forms == 1

    run_db(db, scenario)
    assert row_of(db, gone, "form IS NULL", "state IS NULL", "form_blanked_at") == (
        True,
        True,
        NOW,
    )
    assert row_of(db, recent, "form IS NULL") == (False,)
    assert row_of(db, active, "form IS NULL") == (False,)  # still being made


def test_a_folder_that_is_not_a_spawns_is_never_touched(
    db: str, tmp_path: Path
) -> None:
    other = tmp_path / "runs" / "not-a-uuid"
    other.mkdir(parents=True)
    (other / "keep.txt").write_text("mine")
    stray = tmp_path / "runs" / str(uuid4())
    stray.mkdir()
    (stray / "uris.json").write_text(f'["media://{uuid4()}.png", 3, "bad"]')

    async def scenario(sessions: Sessions) -> None:
        sweeper = SpawnSweeper(
            sessions, tmp_path / "runs", LocalMediaStorage(tmp_path / "m")
        )
        assert (
            await sweeper.sweep(NOW)
        ).folders == 1  # the uuid one, whose spawn is gone

    run_db(db, scenario)
    assert (other / "keep.txt").read_text() == "mine" and not stray.exists()
