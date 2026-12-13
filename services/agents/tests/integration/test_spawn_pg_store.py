"""The server's store of a run: platform.spawns.state, and the look and voice rows the
API reads, kept in step."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from genai_social.db.engine import Sessions
from genai_social.spawn.pg_store import PostgresSpawnStore
from genai_social.spawn.run import NoSuchRun
from tests.integration.db import run_db, sql
from tests.spawn_helpers import Lab, form, run

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)


def make_spawn(db: str, spawn_id: UUID) -> None:
    user = uuid4()
    sql(db, "INSERT INTO platform.users (id, username) VALUES (%s, 'ada')", user)
    sql(
        db,
        "INSERT INTO platform.spawns (id, user_id, name, verdict, judged_at) "
        "VALUES (%s, %s, 'Livia', 'publish', %s)",
        spawn_id,
        user,
        NOW,
    )


def test_a_run_is_saved_and_loaded_with_the_rows_the_api_reads(
    db: str, tmp_path: Path
) -> None:
    spawn_id = uuid4()
    make_spawn(db, spawn_id)
    lab = Lab(tmp_path)
    from tests.test_spawn_voices import FakeVoiceDesigners

    lab.spawner.designer = FakeVoiceDesigners(lab).for_run
    made = run(lab.spawner.begin(str(spawn_id), form(), NOW))

    async def scenario(sessions: Sessions) -> None:
        store = PostgresSpawnStore(sessions, tmp_path / "server")
        lab.spawner.store = store
        await lab.spawner.looks(made)
        await lab.spawner.voices(made)
        loaded = await store.load(str(spawn_id))
        assert loaded == made and loaded.persona.core.handle == "test_genial"
        with pytest.raises(NoSuchRun):
            await store.load(str(uuid4()))
        with pytest.raises(NoSuchRun):
            made.run_id = str(uuid4())
            await store.save(made)

    run_db(db, scenario)
    looks = sql(
        db,
        "SELECT set_number, position, passed_check, current FROM platform.spawn_looks "
        "ORDER BY position",
    )
    assert looks == [(1, 1, True, True), (1, 2, True, True), (1, 3, True, True)]
    voices = sql(
        db, "SELECT position, model, clip_sha256 FROM platform.spawn_voices ORDER BY 1"
    )
    assert [v[0] for v in voices] == [1, 2, 3] and all(len(v[2]) == 64 for v in voices)  # type: ignore[arg-type]
    assert sql(db, "SELECT state IS NOT NULL FROM platform.spawns") == [(True,)]


def test_a_new_set_of_looks_makes_the_old_ones_not_current(
    db: str, tmp_path: Path
) -> None:
    spawn_id = uuid4()
    make_spawn(db, spawn_id)
    lab = Lab(tmp_path)
    made = run(lab.spawner.begin(str(spawn_id), form(), NOW))

    async def scenario(sessions: Sessions) -> None:
        lab.spawner.store = PostgresSpawnStore(sessions, tmp_path / "server")
        await lab.spawner.looks(made)
        await lab.spawner.looks(made, redo=True)  # "try again": three new looks

    run_db(db, scenario)
    assert sql(
        db,
        "SELECT set_number, current, count(*) FROM platform.spawn_looks "
        "GROUP BY 1, 2 ORDER BY 1",
    ) == [(1, False, 3), (2, True, 3)]


def test_new_voice_samples_replace_the_old_ones(db: str, tmp_path: Path) -> None:
    spawn_id = uuid4()
    make_spawn(db, spawn_id)
    lab = Lab(tmp_path)
    from tests.test_spawn_voices import FakeVoiceDesigners

    lab.spawner.designer = FakeVoiceDesigners(lab).for_run
    made = run(lab.spawner.begin(str(spawn_id), form(), NOW))

    async def scenario(sessions: Sessions) -> None:
        lab.spawner.store = PostgresSpawnStore(sessions, tmp_path / "server")
        await lab.spawner.voices(made)
        await lab.spawner.voices(made, again=True)

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM platform.spawn_voices") == [(3,)]


def test_a_folder_is_only_ever_made_for_a_uuid(db: str, tmp_path: Path) -> None:
    store = PostgresSpawnStore(None, tmp_path)  # type: ignore[arg-type]
    assert store.folder(str(uuid4())).is_dir()
    with pytest.raises(ValueError):
        store.folder("../escape")
