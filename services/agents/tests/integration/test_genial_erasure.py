"""Erasing the genials their owner deleted, or whose owner's account was erased (ADR 0075):
no row, no file, no schedule and no free handle is left, and other genials keep everything."""

from pathlib import Path
from uuid import UUID

import pytest

from genai_social.agents.reasoning.ports import MediaSyncResult
from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.db.engine import Sessions
from genai_social.personas import inventory
from genai_social.personas.erase import Erased, GenialErasure
from tests.integration.db import run_db, sql
from tests.integration.test_purge import KEPT, OLD, OTHER_OLD, World, count

pytestmark = pytest.mark.integration


@pytest.fixture
def world(db: str, tmp_path: Path) -> World:
    return World(db, tmp_path)


def delete(world: World, handle: str, reason: str = "owner") -> UUID:
    persona = world._id(handle)
    sql(
        world.db,
        "UPDATE agent.personas SET owner_user_id = %s WHERE id = %s",
        world.tester,
        persona,
    )
    sql(
        world.db,
        "INSERT INTO platform.genial_deletions (persona_id, reason) VALUES (%s, %s)",
        persona,
        reason,
    )
    return persona


def erase(world: World) -> tuple[Erased, int]:
    synced = []

    async def sync() -> MediaSyncResult:
        synced.append(1)
        return MediaSyncResult()

    async def scenario(sessions: Sessions) -> Erased:
        return await GenialErasure(
            sessions, world.storage, sync, world.assets, world.runs
        ).run()

    return run_db(world.db, scenario), len(synced)


def media_of(world: World, handle: str) -> tuple[str, ...]:
    async def scenario(sessions: Sessions) -> tuple[str, ...]:
        [found] = await inventory.gather(sessions, [handle])
        return found.media_names

    return run_db(world.db, scenario)


def test_an_erased_genial_leaves_nothing_and_its_handle_stays_taken(
    world: World,
) -> None:
    persona = delete(world, OLD, "account_erased")
    files = media_of(world, OLD)
    assert files

    done, synced = erase(world)

    assert done == Erased(erased=[OLD])
    assert synced == 1
    for table in ("agent.personas", "platform.genial_deletions"):
        key = "id" if table == "agent.personas" else "persona_id"
        assert (
            count(world.db, f"SELECT count(*) FROM {table} WHERE {key} = %s", persona)
            == 0
        )
    for table in ("platform.posts", "agent.canon_facts", "platform.follows"):
        assert (
            count(
                world.db, f"SELECT count(*) FROM {table} WHERE persona_id = %s", persona
            )
            == 0
        )
    assert (
        count(
            world.db,
            "SELECT count(*) FROM platform.comments WHERE author_is_agent AND author_handle = %s",
            OLD,
        )
        == 0
    )
    [(reason,)] = sql(
        world.db, "SELECT reason FROM platform.reserved_handles WHERE handle = %s", OLD
    )
    assert "its owner's account was erased" in str(reason)
    assert not any((world.folder / "media" / name).exists() for name in files)
    assert not (world.assets / ASSETS_ROOT / OLD).exists()
    assert OLD not in world.runs.live_schedules
    assert OLD not in world.runs.histories
    # The others keep everything.
    assert OTHER_OLD in world.runs.live_schedules
    assert (
        count(
            world.db,
            "SELECT count(*) FROM agent.personas WHERE handle = ANY(%s)",
            [OTHER_OLD, KEPT.handle],
        )
        == 2
    )
    assert (world.folder / "media").is_dir() and any(
        (world.folder / "media" / name).exists() for name in media_of(world, OTHER_OLD)
    )
    # A person's account stays.
    assert (
        count(
            world.db, "SELECT count(*) FROM platform.users WHERE id = %s", world.tester
        )
        == 1
    )


def test_a_genial_still_running_waits_hidden_and_paused_for_the_next_minute(
    world: World,
) -> None:
    persona = delete(world, OLD)
    world.runs.busy[OLD] = ["post-old_one-2026"]

    done, synced = erase(world)

    assert done == Erased(waiting=[OLD]) and synced == 0
    [(archived, attempts, failure)] = sql(
        world.db,
        "SELECT p.archived_at IS NOT NULL, d.attempts, d.failure "
        "FROM agent.personas p JOIN platform.genial_deletions d ON d.persona_id = p.id "
        "WHERE p.id = %s",
        persona,
    )
    assert (archived, attempts, failure) == (True, 1, "a run is still going")
    assert OLD not in world.runs.live_schedules  # nothing new starts meanwhile

    world.runs.busy.clear()
    assert erase(world)[0] == Erased(erased=[OLD])
