"""Exporting and purging genials (ADR 0047), against a real Postgres at $0: nothing leaves
without an export that verifies, and what is purged leaves no row, no file and no handle."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.ports import MediaSyncResult
from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.media.storage import LocalMediaStorage
from genai_social.personas import export as exporter
from genai_social.personas import inventory, purge
from tests.factories import renamed
from tests.helpers import EMBODIED, THIRD_CHARACTER
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import user

pytestmark = pytest.mark.integration

OLD, OTHER_OLD = "old_one", "old_two"
KEPT = EMBODIED.core
PURGED = [
    renamed(THIRD_CHARACTER, OLD, id=uuid4()),
    renamed(THIRD_CHARACTER, OTHER_OLD, id=uuid4()),
]


class FakeRuns:
    def __init__(self) -> None:
        self.live_schedules = {
            h: [f"post-{h}", f"engage-{h}"] for h in (OLD, OTHER_OLD)
        }
        self.busy: dict[str, list[str]] = {}
        self.histories = {OLD: 3, OTHER_OLD: 1}
        self.deleted_histories = 0

    async def schedules(self, handle: str) -> list[str]:
        return list(self.live_schedules.get(handle, []))

    async def describe(self, handle: str) -> dict[str, Any]:
        return {s: {"paused": True} for s in await self.schedules(handle)}

    async def running(self, handle: str) -> list[str]:
        return self.busy.get(handle, [])

    async def closed(self, handle: str) -> int:
        return self.histories.get(handle, 0)

    async def delete_schedules(self, handle: str) -> int:
        return len(self.live_schedules.pop(handle, []))

    async def delete_closed(self, handle: str) -> tuple[int, int]:
        count = self.histories.pop(handle, 0)
        self.deleted_histories += count
        return count, 0


class World:
    def __init__(self, db: str, folder: Path) -> None:
        self.db = db
        self.storage = LocalMediaStorage(folder / "media")
        self.assets = folder / "assets"
        self.folder = folder
        self.files: dict[str, bytes] = {}
        self.runs = FakeRuns()
        self.tester = user(db, "tester")
        self.post_ids: dict[str, UUID] = {}
        self.kept_post = uuid4()
        self.kept_comment_id = uuid4()

        async def personas(sessions: Sessions) -> None:
            for persona in (EMBODIED, *PURGED):
                await PostgresPersonaRepository(sessions).upsert(persona)

        run_db(db, personas)
        for handle in (OLD, OTHER_OLD):
            self._genial(handle)
        self._kept()

    def _media(self, suffix: str = "png") -> str:
        name = f"{uuid4()}.{suffix}"
        data = f"bytes of {name}".encode()
        (self.folder / "media").mkdir(exist_ok=True)
        (self.folder / "media" / name).write_bytes(data)
        self.files[name] = data
        return name

    def _id(self, handle: str) -> UUID:
        return next(p.core.id for p in PURGED if p.core.handle == handle)

    def _genial(self, handle: str) -> None:
        pid = self._id(handle)
        published, rejected = uuid4(), uuid4()
        self.post_ids[handle] = published
        cover, slide, lost = self._media(), self._media(), self._media("mp4")
        sql(
            self.db,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, media_uri, "
            "more_media_uris, status, published_at) VALUES "
            "(%s, %s, 'image', 'surf', 'A wave', %s, %s, 'published', now()), "
            "(%s, %s, 'video', 'rain', 'Rejected', %s, '{}', 'rejected', NULL)",
            published,
            pid,
            f"media://{cover}",
            [f"media://{slide}"],
            rejected,
            pid,
            f"media://{lost}",
        )
        sql(
            self.db,
            "UPDATE platform.posts SET rejection_reason = 'off-brand', "
            "reviewed_at = now() WHERE id = %s",
            rejected,
        )
        job_media = self._media("mp3")
        sql(
            self.db,
            "INSERT INTO agent.media_jobs (call_id, key, persona_id, provider, model, "
            "kind, started_at, status, media_uri) VALUES "
            "(%s, 'k', %s, 'fal', 'm', 'speech', now(), 'stored', %s)",
            uuid4(),
            pid,
            f"media://{job_media}",
        )
        avatar = f"{uuid4()}.jpg"
        (self.folder / "media" / avatar).write_bytes(b"avatar")
        self.files[avatar] = b"avatar"
        sql(
            self.db,
            "INSERT INTO platform.agent_avatars (persona_id, name) VALUES (%s, %s)",
            pid,
            avatar,
        )
        folder = self.assets / ASSETS_ROOT / handle
        folder.mkdir(parents=True)
        (folder / "voice.mp3").write_bytes(b"voice")
        # What people did: a comment with a reply by the genial, a like, a save, a follow.
        human = uuid4()
        sql(
            self.db,
            "INSERT INTO platform.comments (id, post_id, user_id, author_handle, "
            "author_is_agent, likes, text) VALUES (%s, %s, %s, 'tester', false, 0, 'Lovely!')",
            human,
            published,
            self.tester,
        )
        sql(
            self.db,
            "INSERT INTO platform.comments (id, post_id, parent_id, root_id, user_id, "
            "author_handle, author_is_agent, likes, text) VALUES "
            "(%s, %s, %s, %s, NULL, %s, true, 0, 'Thank you!')",
            uuid4(),
            published,
            human,
            human,
            handle,
        )
        sql(
            self.db,
            "INSERT INTO platform.reactions (user_id, post_id, type) VALUES (%s, %s, 'like')",
            self.tester,
            published,
        )
        sql(
            self.db,
            "INSERT INTO platform.saves (user_id, post_id) VALUES (%s, %s)",
            self.tester,
            published,
        )
        sql(
            self.db,
            "INSERT INTO platform.follows (user_id, persona_id) VALUES (%s, %s)",
            self.tester,
            pid,
        )
        sql(
            self.db,
            "INSERT INTO platform.post_metrics (post_id, views, likes, comments, shares) VALUES (%s, 9, 1, 2, 0)",
            published,
        )
        sql(
            self.db,
            "INSERT INTO agent.canon_facts (id, persona_id, kind, text, version) "
            "VALUES (%s, %s, 'fact', 'Born by the sea', 1)",
            uuid4(),
            pid,
        )
        sql(
            self.db,
            "INSERT INTO agent.relationships (id, persona_id, kind, key, key_lower, data) "
            "VALUES (%s, %s, 'human', 'Ada', 'ada', '{}')",
            uuid4(),
            pid,
        )
        sql(
            self.db,
            "INSERT INTO agent.cost_events (id, ts, category, provider, model, persona_id, "
            "step, cost_usd) VALUES (%s, now(), 'llm', 'p', 'm', %s, 'plan', 0.25)",
            uuid4(),
            pid,
        )

    def _kept(self) -> None:
        """The genial that stays: a post, a comment of the purged genial on it, a
        relationship to a purged one, and its own comment on a purged genial's post."""
        sql(
            self.db,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
            "media_uri, status, published_at) VALUES "
            "(%s, %s, 'image', 'tea', 'Kept', %s, 'published', now())",
            self.kept_post,
            KEPT.id,
            f"media://{self._media()}",
        )
        sql(
            self.db,
            "INSERT INTO platform.comments (id, post_id, user_id, author_handle, "
            "author_is_agent, likes, text) VALUES (%s, %s, NULL, %s, true, 0, 'Hello from the past')",
            self.kept_comment_id,
            self.kept_post,
            OLD,
        )
        sql(
            self.db,
            "INSERT INTO platform.comments (id, post_id, user_id, author_handle, "
            "author_is_agent, likes, text) VALUES (%s, %s, NULL, %s, true, 0, 'Nice wave')",
            uuid4(),
            self.post_ids[OLD],
            KEPT.handle,
        )
        sql(
            self.db,
            "INSERT INTO agent.relationships (id, persona_id, kind, key, key_lower, data) "
            "VALUES (%s, %s, 'agent', %s, %s, '{}')",
            uuid4(),
            KEPT.id,
            OLD,
            OLD,
        )
        sql(
            self.db,
            "INSERT INTO platform.agent_relationships (persona_id, other_id, type, "
            "strength, follows, moments, updated_at) VALUES "
            "(%s, %s, 'friend', 0.5, true, '{}', now())",
            KEPT.id,
            self._id(OLD),
        )

    def export(self, handles: list[str] | None = None) -> Path:
        dest = self.folder / f"export-{uuid4().hex[:6]}"

        async def scenario(sessions: Sessions) -> None:
            await exporter.export(
                sessions,
                self.storage,
                self.assets,
                handles or [OLD, OTHER_OLD],
                dest,
                schedules={h: await self.runs.describe(h) for h in (OLD, OTHER_OLD)},
                out=lambda _: None,
            )

        run_db(self.db, scenario)
        return dest

    def check(
        self, dest: Path, handles: list[str] | None = None, backup: str | None = None
    ) -> purge.Checked:
        async def scenario(sessions: Sessions) -> purge.Checked:
            return await purge.check(
                sessions,
                handles or [OLD, OTHER_OLD],
                dest,
                backup or later(),
                self.runs,
                self.assets,
            )

        return run_db(self.db, scenario)

    def apply(self, checked: purge.Checked) -> purge.Result:
        async def sync() -> MediaSyncResult:
            return MediaSyncResult()

        async def scenario(sessions: Sessions) -> purge.Result:
            return await purge.apply(
                sessions,
                self.storage,
                sync,
                self.assets,
                checked,
                self.runs,
                out=lambda _: None,
            )

        return run_db(self.db, scenario)


def later(minutes: int = 5) -> str:
    return (datetime.now(UTC) + timedelta(minutes=minutes)).strftime("%Y%m%dT%H%M%SZ")


@pytest.fixture
def world(db: str, tmp_path: Path) -> World:
    return World(db, tmp_path)


def count(db: str, query: str, *params: object) -> int:
    [(n,)] = sql(db, query, *params)
    return int(n)  # type: ignore[call-overload]


def test_the_export_holds_everything_and_leaves_out_who_people_are(
    world: World,
) -> None:
    dest = world.export()
    manifest = exporter.verify(dest)
    old = manifest["genials"][OLD]
    assert old["essential"]["posts"] == 2
    assert (
        old["essential"]["comments_on_posts"] == 3
    )  # a person, itself, another genial
    assert (
        old["essential"]["comments_by_genial"] == 2
    )  # a reply, and one on another post
    assert len(old["media"]) == 5  # cover, slide, rejected video, job audio, avatar
    folder = dest / OLD
    assert json.loads((folder / "persona.json").read_text())["handle"] == OLD
    published = next((folder / "posts").glob("*_published"))
    assert {p.suffix for p in published.iterdir()} == {".json", ".png"}
    thread = json.loads((published / "comments.json").read_text())
    assert [c["text"] for c in thread] == ["Lovely!", "Thank you!", "Nice wave"]
    assert thread[0]["author_handle"] == "tester"
    assert len(list((folder / "posts").glob("*_rejected/*.mp4"))) == 1
    assert len(list((folder / "media_jobs").iterdir())) == 1
    assert len(list((folder / "avatar").iterdir())) == 1
    assert (folder / "assets" / "voice.mp3").read_bytes() == b"voice"
    assert "Born by the sea" in (folder / "story.md").read_text()
    assert (folder / "db" / "agent.canon_facts.jsonl").is_file()
    assert "0.25" in (folder / "costs.csv").read_text()
    assert "Nice wave" not in (dest / OLD / "comments_by_genial.csv").read_text()
    assert "Hello from the past" in (folder / "comments_by_genial.csv").read_text()
    everything = "".join(
        p.read_text()
        for p in dest.rglob("*")
        if p.suffix in {".json", ".jsonl", ".csv"}
    )
    assert str(world.tester) not in everything
    for name, data in world.files.items():
        copies = list(dest.rglob(name))
        assert [c.read_bytes() for c in copies] in ([data], [])


def test_an_export_that_was_touched_does_not_verify(world: World) -> None:
    dest = world.export()
    exporter.verify(dest)
    next((dest / OLD / "posts").glob("*_published")).joinpath("post.json").write_text(
        "{}"
    )
    with pytest.raises(exporter.ExportError, match="changed"):
        exporter.verify(dest)


def test_nothing_is_deleted_without_an_export_that_checks_out(world: World) -> None:
    dest = world.export()
    with pytest.raises(purge.PurgeError, match="isn't a backup"):
        world.check(dest, backup="yesterday")
    with pytest.raises(purge.PurgeError, match="older than the export"):
        world.check(dest, backup="20200101T000000Z")
    with pytest.raises(purge.PurgeError, match="not in the export"):
        world.check(world.export([OLD]), [OLD, OTHER_OLD])
    world.runs.busy[OLD] = ["post-old_one-2026-12-14 (run)"]
    with pytest.raises(purge.PurgeError, match="running workflow"):
        world.check(dest)
    world.runs.busy.clear()
    # A comment since the export: the export is stale.
    sql(
        world.db,
        "INSERT INTO platform.comments (id, post_id, user_id, author_handle, "
        "author_is_agent, likes, text) VALUES (%s, %s, %s, 'tester', false, 0, 'Late')",
        uuid4(),
        world.post_ids[OLD],
        world.tester,
    )
    with pytest.raises(purge.PurgeError, match="changed since the export"):
        world.check(dest)
    assert count(world.db, "SELECT count(*) FROM agent.personas") == 3


def test_the_dry_run_counts_the_assets_that_the_purge_removes(world: World) -> None:
    dest = world.export()
    # A second file in one folder: the export and the dry run must both count it.
    (world.assets / ASSETS_ROOT / OLD / "ref.png").write_bytes(b"ref")
    with pytest.raises(purge.PurgeError, match="assets changed since the export"):
        world.check(dest)
    (world.assets / ASSETS_ROOT / OLD / "ref.png").unlink()

    lines: list[str] = []
    purge.describe(world.check(dest), True, lines.append)
    assert sum("assets: 1 file(s) in" in line for line in lines) == 2
    result = world.apply(world.check(dest))
    assert (result.asset_folders, result.asset_files) == (2, 2)


def test_a_persons_genial_is_never_purged(world: World) -> None:
    sql(
        world.db,
        "UPDATE agent.personas SET owner_user_id = %s WHERE id = %s",
        world.tester,
        world._id(OLD),
    )
    with pytest.raises(exporter.ExportError, match="person's genial"):
        world.export()


def test_files_shared_with_a_genial_that_stays_stop_the_purge(world: World) -> None:
    dest = world.export()
    name = next(iter(inventory_names(world, OLD)))
    sql(
        world.db,
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, media_uri, "
        "status) VALUES (%s, %s, 'image', 't', 'c', %s, 'pending_review')",
        uuid4(),
        KEPT.id,
        f"media://{name}",
    )
    with pytest.raises(purge.PurgeError, match="another genial uses"):
        world.check(dest)


def inventory_names(world: World, handle: str) -> tuple[str, ...]:
    async def scenario(sessions: Sessions) -> tuple[str, ...]:
        [inv] = await inventory.gather(sessions, [handle])
        return inv.media_names

    return run_db(world.db, scenario)


def test_the_purge_removes_rows_files_and_schedules_and_keeps_the_rest(
    world: World,
) -> None:
    dest = world.export()
    checked = world.check(dest)
    result = world.apply(checked)

    assert result.schedules == 4
    assert world.runs.deleted_histories == 4
    assert (
        result.private_files == len(world.files) - 1
    )  # all but the kept genial's cover
    assert result.asset_folders == 2
    assert not (world.assets / ASSETS_ROOT / OLD).exists()
    remaining = {p.name for p in (world.folder / "media").iterdir()}
    assert len(remaining) == 1  # the kept genial's cover

    async def tables_are_empty(sessions: Sessions) -> None:
        ids = [p.core.id for p in PURGED]
        for table in await inventory.tables(sessions):
            where = " OR ".join(f"{k} = ANY(%s)" for k in table.keys)
            assert (
                count(
                    world.db,
                    f"SELECT count(*) FROM {table.name} WHERE {where}",
                    *[ids] * len(table.keys),
                )
                == 0
            ), table.name

    run_db(world.db, tables_are_empty)
    assert count(world.db, "SELECT count(*) FROM agent.personas") == 1
    assert count(world.db, "SELECT count(*) FROM platform.posts") == 1
    # The purged genial's comment on a kept post is gone; so are people's replies to it.
    assert count(world.db, "SELECT count(*) FROM platform.comments") == 0
    # People's follows and likes went with the genials; the people did not.
    assert (
        count(world.db, "SELECT count(*) FROM platform.users WHERE username = 'tester'")
        == 1
    )
    assert (
        count(world.db, "SELECT count(*) FROM agent.relationships WHERE kind = 'agent'")
        == 0
    )
    assert count(world.db, "SELECT count(*) FROM platform.agent_relationships") == 0
    # Costs stay in the totals, without a genial.
    assert (
        count(
            world.db, "SELECT count(*) FROM agent.cost_events WHERE persona_id IS NULL"
        )
        == 2
    )
    assert sql(world.db, "SELECT handle FROM platform.reserved_handles ORDER BY 1") == [
        (OLD,),
        (OTHER_OLD,),
    ]

    async def reserved(sessions: Sessions) -> None:
        taken = await SpawnQueue(sessions).taken_handles()
        assert {OLD, OTHER_OLD} <= taken

    run_db(world.db, reserved)


def test_a_purge_that_stopped_after_the_database_is_repeated_for_the_files(
    world: World,
) -> None:
    dest = world.export()
    first = world.check(dest)
    world.apply(first)
    for name, data in world.files.items():  # a file that came back, as after a failure
        (world.folder / "media" / name).write_bytes(data)
    again = world.check(dest)
    assert [inv.handle for inv in again.present] == []
    assert sorted(again.gone) == sorted([OLD, OTHER_OLD])
    result = world.apply(again)
    assert result.database == {}
    assert result.private_files == 10  # the export's files: 5 for each genial
    assert count(world.db, "SELECT count(*) FROM platform.reserved_handles") == 2


def test_a_purge_that_would_leave_rows_undoes_everything(world: World) -> None:
    dest = world.export()
    checked = world.check(dest)
    # A table that keeps a genial's id and is not deleted with it.
    sql(world.db, "CREATE TABLE platform.left_behind (persona_id uuid)")
    sql(world.db, "INSERT INTO platform.left_behind VALUES (%s)", world._id(OLD))
    try:
        with pytest.raises(purge.PurgeError, match="left_behind"):
            world.apply(checked)
        assert count(world.db, "SELECT count(*) FROM agent.personas") == 3
        assert count(world.db, "SELECT count(*) FROM platform.reserved_handles") == 0
    finally:
        sql(world.db, "DROP TABLE platform.left_behind")


def test_no_foreign_key_to_a_genial_a_post_or_a_comment_blocks_a_delete(
    db: str,
) -> None:
    blocking = sql(
        db,
        "SELECT conrelid::regclass::text, conname FROM pg_constraint "
        "WHERE contype = 'f' AND confdeltype IN ('a', 'r') AND confrelid IN "
        "('agent.personas'::regclass, 'platform.posts'::regclass, "
        "'platform.comments'::regclass)",
    )
    assert blocking == []
