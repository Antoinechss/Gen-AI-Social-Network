"""The genial becomes part of the network: hidden until its owner approves its intro, the
intro phase, its remake and the second rejection. Real database, fake backends: $0."""

from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from psycopg.types.json import Jsonb
from sqlalchemy import select

from genai_social.db.agent_tables import MediaVoiceRow, PersonaRow
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.media.storage import LocalMediaStorage
from genai_social.spawn.fakes import FakeSpawnMedia
from genai_social.spawn.importing import SpawnImporter
from genai_social.spawn.pg_store import PostgresSpawnStore
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import NOW, row_of, spawn, user
from tests.integration.test_spawn_phases import LIMITS, phases, pick, switch_on

pytestmark = pytest.mark.integration


class Public:
    """The public bucket: remembers what was made public."""

    def __init__(self) -> None:
        self.published: list[str] = []

    async def publish(self, uri: str) -> None:
        self.published.append(uri)


def importer_for(sessions: Sessions, folder: Path) -> SpawnImporter:
    store = PostgresSpawnStore(sessions, folder / "runs")
    return SpawnImporter(
        sessions,
        folder / "assets-root",
        LocalMediaStorage(folder / "media"),
        store.folder,
        clock=lambda: NOW,
    )


async def finished(
    sessions: Sessions, folder: Path, db: str, sid: UUID, importer: SpawnImporter
) -> None:
    await switch_on(sessions)
    await phases(sessions, folder).run(sid, "looks", 0)
    pick(db, sid)
    assert (
        await phases(sessions, folder, importer=importer).run(sid, "finish", 1)
        == "done"
    )


def test_the_genial_is_made_hidden_with_its_owner_files_avatar_and_place(
    db: str, tmp_path: Path
) -> None:
    owner = user(db)
    sid = spawn(db, owner, show_credit=False)

    async def scenario(sessions: Sessions) -> None:
        importer = importer_for(sessions, tmp_path)
        await finished(sessions, tmp_path, db, sid, importer)
        [(persona_id,)] = sql(db, "SELECT persona_id FROM platform.spawns")
        persona = await PostgresPersonaRepository(sessions).get(persona_id)  # type: ignore[arg-type]
        assert persona.core.status == "paused"
        # The files are where the posting pipeline reads them.
        files = tmp_path / "assets-root" / "assets" / "personas" / persona.core.handle
        assert {p.name for p in files.iterdir()} >= {
            "front.png",
            "front_full.png",
            "side.png",
            "back.png",
            "voice.mp3",
        }
        # Doing it again changes nothing.
        again = await importer.import_genial(
            await SpawnQueue(sessions).view(sid),  # type: ignore[arg-type]
            await PostgresSpawnStore(sessions, tmp_path / "runs").load(str(sid)),
        )
        assert again == persona_id

    run_db(db, scenario)
    [(_handle, _status, owner_id, credit, published, data)] = sql(
        db,
        "SELECT handle, status, owner_user_id, owner_show_credit, published_at, data "
        "FROM agent.personas",
    )
    assert owner_id == owner and credit is False
    assert published is None  # hidden: the API shows it to nobody but its owner
    assert data["spawn"]["personality"].startswith("Warm and calm")  # type: ignore[index]
    assert data["spawn"]["story_start"].startswith("Wakes up")  # type: ignore[index]
    assert sql(db, "SELECT count(*) FROM platform.agent_avatars") == [(1,)]
    assert sql(db, "SELECT city, country FROM platform.agent_places") == [
        ("Tokyo", "JP")
    ]
    assert sql(db, "SELECT count(*) FROM agent.voice_approvals") == [
        (0,)
    ]  # never handed over
    assert row_of(db, sid, "status", "queued_phase", "intro_status") == (
        "spawned",
        "intro",
        "making",
    )


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("New York, United States", ("New York City", "US")),
        ("New York city", ("New York City", "US")),
        ("Hollow behind the bakery, Italy", (None, "IT")),
    ],
)
def test_the_pin_is_the_city_however_the_form_wrote_it_and_a_fallback_is_logged(
    db: str,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    typed: str,
    expected: tuple[str | None, str],
) -> None:
    """The first real spawn typed New York and got the United States: GeoNames calls the city
    "New York City"."""
    from tests.integration.spawn_helpers import REQUEST

    sid = spawn(db, user(db), form=REQUEST | {"city": typed})

    async def scenario(sessions: Sessions) -> None:
        await finished(sessions, tmp_path, db, sid, importer_for(sessions, tmp_path))

    run_db(db, scenario)
    assert sql(db, "SELECT city, country FROM platform.agent_places") == [expected]
    assert ("matched no city" in caplog.text) == (expected[0] is None)


def test_a_genial_is_never_visible_at_any_moment_of_its_import(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        importer = importer_for(sessions, tmp_path)
        await finished(sessions, tmp_path, db, sid, importer)
        async with sessions() as session:
            rows = (await session.execute(select(PersonaRow.published_at))).all()
        assert rows == [(None,)]

    run_db(db, scenario)


def test_publishing_makes_it_visible_publishes_the_avatar_and_hands_over_the_voice(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))
    public = Public()

    async def scenario(sessions: Sessions) -> None:
        importer = importer_for(sessions, tmp_path)
        await finished(sessions, tmp_path, db, sid, importer)
        [(persona_id,)] = sql(db, "SELECT persona_id FROM platform.spawns")
        [(sha,)] = sql(db, "SELECT clip_sha256 FROM platform.spawn_approvals")
        # The `create-voice` job made the provider's voice for the sample.
        sql(
            db,
            "INSERT INTO platform.spawn_media_voices (provider, clip_sha256, voice_id) "
            "VALUES ('fal', %s, 'voice-42'), ('fal', %s, 'someone elses')",
            sha,
            "f" * 64,
        )
        assert await importer.publish_genial(persona_id, public)  # type: ignore[arg-type]
        assert not await importer.publish_genial(persona_id, public)  # type: ignore[arg-type]
        async with sessions() as session:
            voices = (await session.scalars(select(MediaVoiceRow))).all()
        assert [(v.clip_sha256, v.voice_id) for v in voices] == [(sha, "voice-42")]

    run_db(db, scenario)
    [(published,)] = sql(db, "SELECT published_at FROM agent.personas")
    assert published == NOW
    # Active in the column AND in the persona file, which `get` loads and the reply schedules
    # read (it said "paused" after the approval, and his first post was refused over it).
    assert sql(
        db, "SELECT status, data -> 'core' ->> 'status' FROM agent.personas"
    ) == [("active", "active")]
    # The avatar and the whole picture, made public (twice: publishing it again is safe).
    assert len(public.published) == 4 and all(
        u.endswith(".jpg") for u in public.published
    )
    assert len(set(public.published)) == 2
    [(avatar, picture)] = sql(
        db, "SELECT name, picture_name FROM platform.agent_avatars"
    )
    assert picture is not None and avatar != picture
    assert {f"media://{avatar}", f"media://{picture}"} == set(public.published)
    assert sql(db, "SELECT count(*) FROM agent.voice_approvals") == [(0,)]


def test_the_owner_gets_the_whole_pictures_and_the_profile_a_whole_public_one(
    db: str, tmp_path: Path
) -> None:
    """The handoff of 2026-12-15: the genial's picture was a square crop of a full-length look."""
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await finished(sessions, tmp_path, db, sid, importer_for(sessions, tmp_path))

    run_db(db, scenario)
    rows = sql(
        db,
        "SELECT position, label, media_uri FROM platform.genial_pictures ORDER BY position",
    )
    # The chosen look whole, then the angles in turning order, all private `media://` files.
    assert [(n, label) for n, label, _ in rows] == [
        (0, "Front"), (1, "Full length"), (2, "Side"), (3, "Back"),
    ]  # fmt: skip
    assert all(str(uri).startswith("media://") for _, _, uri in rows)
    assert len({uri for _, _, uri in rows}) == 4
    [(picture,)] = sql(db, "SELECT picture_name FROM platform.agent_avatars")
    assert picture and str(picture).endswith(".jpg")
    # The whole picture is in our storage (the crop is tested on a tall picture, in test_frames).
    assert (
        LocalMediaStorage(tmp_path / "media").path(f"media://{picture}").stat().st_size
        > 0
    )


def test_the_command_makes_the_whole_picture_of_a_genial_made_before_it_existed(
    db: str, tmp_path: Path
) -> None:
    from genai_social.spawn import pictures

    sid = spawn(db, user(db))
    public = Public()
    lines: list[str] = []

    async def scenario(sessions: Sessions) -> None:
        importer = importer_for(sessions, tmp_path)
        await finished(sessions, tmp_path, db, sid, importer)
        sql(
            db, "UPDATE platform.agent_avatars SET picture_name = NULL"
        )  # as an older genial
        sql(db, "UPDATE agent.personas SET published_at = now()")  # and a public one
        assert await pictures.run(sessions, importer, public, [], lines.append) == 0  # type: ignore[arg-type]
        assert sql(db, "SELECT picture_name FROM platform.agent_avatars") == [(None,)]
        assert "Nothing was made" in "\n".join(lines) and public.published == []
        assert (
            await pictures.run(sessions, importer, public, ["--go"], lines.append)  # type: ignore[arg-type]
            == 0
        )
        assert await pictures.run(sessions, importer, public, [], lines.append) == 0  # type: ignore[arg-type]

    run_db(db, scenario)
    [(picture,)] = sql(db, "SELECT picture_name FROM platform.agent_avatars")
    assert picture and public.published == [f"media://{picture}"]
    assert "every spawned genial has its whole picture" in lines[-1]


def test_the_migration_fills_the_pictures_of_the_genials_already_made(db: str) -> None:
    """From the state the spawn saved: the picked look, then the angles. And a voice job that was
    left `generated` is `stored`."""
    import importlib.util

    from sqlalchemy import create_engine as sync_engine

    from tests.integration.db import ROOT, libpq

    spec = importlib.util.spec_from_file_location(
        "m0050", ROOT / "migrations" / "versions" / "0050_whole_pictures.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)

    run_db(db, scenario)
    look, angle = f"media://{uuid4()}.png", f"media://{uuid4()}.png"
    state = {
        "picked": 2,
        "looks": [
            {"index": 1, "media_uri": f"media://{uuid4()}.png"},
            {"index": 2, "media_uri": look},
        ],
        "angles": [{"name": "front_full", "media_uri": angle}],
    }
    sql(db, "UPDATE platform.spawns SET persona_id = %s, state = %s WHERE id = %s",
        OTHER_CHARACTER.core.id, Jsonb(state), sid)  # fmt: skip
    engine = sync_engine(libpq(db).replace("postgresql://", "postgresql+psycopg://"))
    with engine.begin() as connection:
        module._backfill(connection)
        module._backfill(connection)  # safe to repeat
    assert sql(db, "SELECT position, label, media_uri FROM platform.genial_pictures ORDER BY position") == [
        (0, "Front", look), (1, "Full length", angle),
    ]  # fmt: skip


def test_an_archived_genial_is_never_published(db: str, tmp_path: Path) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        importer = importer_for(sessions, tmp_path)
        await finished(sessions, tmp_path, db, sid, importer)
        sql(
            db,
            "UPDATE agent.personas SET archived_at = now(), archived_by = 'me', "
            "archived_reason = 'test'",
        )
        [(persona_id,)] = sql(db, "SELECT persona_id FROM platform.spawns")
        assert not await importer.publish_genial(persona_id, Public())  # type: ignore[arg-type]

    run_db(db, scenario)
    assert sql(db, "SELECT published_at IS NULL FROM agent.personas") == [(True,)]


# --- The handle ---


def test_a_genial_never_takes_a_name_that_is_taken(db: str, tmp_path: Path) -> None:
    ada = user(db, "test_genial")  # a person already has the name the model would pick
    first = spawn(db, user(db, "bob"))
    second = spawn(db, user(db, "cyd"), queued_phase=None)

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        await phases(sessions, tmp_path).run(first, "looks", 0)
        sql(
            db,
            "UPDATE platform.spawns SET queued_phase = 'looks' WHERE id = %s",
            second,
        )
        await phases(sessions, tmp_path).run(second, "looks", 0)

    run_db(db, scenario)
    handles = sql(db, "SELECT handle FROM platform.spawns ORDER BY created_at")
    assert handles == [
        ("test_genial_2",),
        ("test_genial_3",),
    ]  # never the person's, never twice
    assert ada


# --- The intro ---


async def made_genial(
    sessions: Sessions, folder: Path, db: str, sid: UUID
) -> SpawnImporter:
    importer = importer_for(sessions, folder)
    await finished(sessions, folder, db, sid, importer)
    return importer


def test_the_intro_is_made_after_the_genial_and_goes_to_review(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        importer = await made_genial(sessions, tmp_path, db, sid)
        outcome = await phases(sessions, tmp_path, importer=importer).run(
            sid, "intro", 2
        )
        assert outcome == "done"
        run = await PostgresSpawnStore(sessions, tmp_path / "runs").load(str(sid))
        assert (
            run.intro is not None and run.intro.seconds == 15 and not run.intro.silent
        )

    run_db(db, scenario)
    assert row_of(db, sid, "status", "intro_status", "queued_phase") == (
        "spawned",
        "in_review",
        None,
    )


def test_a_failed_intro_stays_without_one_and_is_never_sent_again(
    db: str, tmp_path: Path
) -> None:
    from genai_social.agents.reasoning.context import StepFailed

    sid = spawn(db, user(db))

    class Broken(FakeSpawnMedia):
        async def generate(self, *args: object, **kwargs: object) -> str:
            raise StepFailed("the provider failed")

    async def scenario(sessions: Sessions) -> None:
        importer = await made_genial(sessions, tmp_path, db, sid)
        from tests.integration.spawn_helpers import fake_spawner

        made = fake_spawner(sessions, tmp_path)
        broken = Broken(LocalMediaStorage(tmp_path / "media"))
        made.media_for = lambda run_id: broken
        assert (
            await phases(sessions, tmp_path, importer=importer, spawner=made).run(
                sid, "intro", 2
            )
            == "failed"
        )

    run_db(db, scenario)
    assert row_of(db, sid, "status", "intro_status", "queued_phase", "ticket") == (
        "spawned",
        "pending",
        None,
        "consumed",
    )


def test_the_owner_resumes_a_failed_intro_from_its_stored_video_without_paying_it_again(
    db: str, tmp_path: Path
) -> None:
    """Elias: the video was made and paid, then the intro failed. The command shows what was
    paid, checks the video is stored, and queues the phase; it never queues one that has no
    stored video (that would pay again)."""
    from genai_social.agents.reasoning.context import StepFailed
    from genai_social.spawn import redo_intro
    from tests.integration.spawn_helpers import fake_spawner

    sid = spawn(db, user(db))
    storage = LocalMediaStorage(tmp_path / "media")
    lines: list[str] = []

    class Broken(FakeSpawnMedia):
        async def generate(self, *args: object, **kwargs: object) -> str:
            raise StepFailed("the provider failed")

    async def command(sessions: Sessions, *argv: str) -> int:
        return await redo_intro.run(
            sessions, storage, [str(sid), *argv], lines.append, lambda: NOW
        )

    async def scenario(sessions: Sessions) -> None:
        importer = await made_genial(sessions, tmp_path, db, sid)
        made = fake_spawner(sessions, tmp_path)
        broken = Broken(storage)
        made.media_for = lambda run_id: broken
        runner = phases(sessions, tmp_path, importer=importer, spawner=made)
        assert await runner.run(sid, "intro", 2) == "failed"
        # No stored video: it would have to be paid again, so nothing is queued.
        assert await command(sessions, "--go") == 1
        assert "No stored intro video" in "\n".join(lines)
        assert row_of(db, sid, "intro_status", "queued_phase") == ("pending", None)
        # The video was made and stored (as the media client leaves it).
        with storage.incoming() as incoming:
            incoming.write_bytes(b"mp4")
            uri = storage.save(incoming, f"{uuid4()}.mp4")
        sql(
            db,
            "INSERT INTO platform.spawn_jobs (call_id, spawn_id, key, provider, model, kind, "
            "started_at, status, media_uri) VALUES (%s, %s, 'k', 'fal', 'kling', 'video', %s, "
            "'stored', %s)",
            uuid4(),
            sid,
            NOW,
            uri,
        )
        assert await command(sessions) == 0  # the report only
        assert "does not send Kling again" in "\n".join(lines)
        assert row_of(db, sid, "queued_phase") == (None,)
        assert await command(sessions, "--go") == 0
        assert await command(sessions, "--go") == 1  # already queued: not twice
        assert row_of(db, sid, "intro_status", "queued_phase", "phase_seq") == (
            "making",
            "intro",
            3,
        )
        # The worker's phase, with the media that works: the intro goes to review.
        outcome = await phases(sessions, tmp_path, importer=importer).run(
            sid, "intro", 3
        )
        assert outcome == "done"

    run_db(db, scenario)
    assert row_of(db, sid, "status", "intro_status", "ticket") == (
        "spawned",
        "in_review",
        "consumed",
    )


def test_an_intro_stopped_by_its_script_keeps_the_texts_and_the_owner_resumes_it(
    db: str, tmp_path: Path
) -> None:
    """The script was refused every time: nothing after it was paid, the attempts are in the
    state, the phase leaves the intro pending (nothing queued), and the owner's command shows
    every text and queues it again, though no video was ever sent."""
    from genai_social.spawn import redo_intro
    from genai_social.spawn.fakes import FakeSpawnLLM
    from tests.integration.spawn_helpers import fake_spawner

    sid = spawn(db, user(db))
    storage = LocalMediaStorage(tmp_path / "media")
    lines: list[str] = []
    refused = [
        "To get lost in Lisbon. To find a bakery. To eat a pastry.",
        "Getting lost. Wrong tram, wrong city. Always the wrong way.",
        "Lost again. Pastry. Lisbon rain.",
    ]

    async def scenario(sessions: Sessions) -> None:
        importer = await made_genial(sessions, tmp_path, db, sid)
        made = fake_spawner(sessions, tmp_path)
        assert isinstance(made.llm, FakeSpawnLLM)
        made.llm.scripts = list(refused)
        runner = phases(sessions, tmp_path, importer=importer, spawner=made)
        assert await runner.run(sid, "intro", 2) == "failed"
        assert made.llm.calls.count("SpawnIntroScript") == 3
        assert row_of(db, sid, "intro_status", "queued_phase") == ("pending", None)
        assert (
            await redo_intro.run(
                sessions, storage, [str(sid)], lines.append, lambda: NOW
            )
            == 0
        )
        report = "\n".join(lines)
        assert all(text in report for text in refused)  # every attempt, in full
        assert "BAD" in report and "words" in report
        assert "only the script stopped it" in report
        assert row_of(db, sid, "queued_phase") == (None,)  # the report queues nothing
        assert (
            await redo_intro.run(
                sessions, storage, [str(sid), "--go"], lines.append, lambda: NOW
            )
            == 0
        )
        assert row_of(db, sid, "intro_status", "queued_phase") == ("making", "intro")

    run_db(db, scenario)


def test_a_first_rejection_means_a_free_remake_and_a_second_archives_and_refunds(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        importer = await made_genial(sessions, tmp_path, db, sid)
        run = phases(sessions, tmp_path, importer=importer)
        await run.run(sid, "intro", 2)
        queue = SpawnQueue(sessions)
        assert await queue.intro_rejected(sid, NOW, 2.5) == "remake"
        assert await queue.intro_rejected(sid, NOW, 2.5) == "stale"  # not in review now
        assert row_of(
            db, sid, "intro_status", "queued_phase", "phase_seq", "extra_cap_usd"
        ) == (
            "remake",
            "intro",
            3,
            Decimal("2.5"),
        )
        # The hold the finish kept is topped up by the remake's allowance, and the remake
        # is made: the new video is a new job (an attempt more), the old plan is gone.
        ledger = PostgresCostLedger(sessions)
        await ledger.hold(sid, Decimal("2.6"), NOW, LIMITS)  # asked once: kept
        assert await run.run(sid, "intro", 3) == "done"
        loaded = await PostgresSpawnStore(sessions, tmp_path / "runs").load(str(sid))
        assert loaded.attempts.get("intro") == 1 and loaded.intro is not None
        assert await queue.intro_rejected(sid, NOW, 2.5) == "final"
        assert await queue.intro_rejected(sid, NOW, 2.5) == "stale"

    run_db(db, scenario)
    assert row_of(db, sid, "intro_status", "ticket") == ("rejected", "refunded")
    assert sql(
        db, "SELECT state FROM platform.spawn_ticket_events ORDER BY created_at"
    ) == [("refunded",)]


def test_a_remake_that_the_pool_cannot_hold_waits(db: str, tmp_path: Path) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        importer = await made_genial(sessions, tmp_path, db, sid)
        run = phases(sessions, tmp_path, importer=importer)
        await run.run(sid, "intro", 2)
        await SpawnQueue(sessions).intro_rejected(sid, NOW, 2.5)
        from tests.integration.test_spawn_pool_ledger import spawn_call

        ledger = PostgresCostLedger(sessions)
        for _ in range(6):  # the pool is filled by others: 24 of 30, and a hold of 2.6
            await ledger.reserve(spawn_call("4", uuid4(), limits=LIMITS, ts=NOW))
        await ledger.reserve(spawn_call("3", uuid4(), limits=LIMITS, ts=NOW))
        assert await run.run(sid, "intro", 3) == "waiting"

    run_db(db, scenario)
    assert row_of(db, sid, "intro_status", "queued_phase") == ("remake", "intro")


def test_the_migration_fixes_the_persona_file_of_genials_approved_before(
    db: str, tmp_path: Path
) -> None:
    """Elias: published and active in the column, "paused" in his persona file."""
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        importer = await made_genial(sessions, tmp_path, db, sid)
        [(persona_id,)] = sql(db, "SELECT persona_id FROM platform.spawns")
        await importer.publish_genial(persona_id, Public())  # type: ignore[arg-type]

    run_db(db, scenario)
    sql(
        db,
        "UPDATE agent.personas SET data = jsonb_set(data, '{core,status}', '\"paused\"')",
    )
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine

    migration = import_module("migrations.versions.0051_approved_genials_active")
    engine = create_engine(db)
    with (
        engine.begin() as connection,
        Operations.context(MigrationContext.configure(connection)),
    ):
        migration.upgrade()
    engine.dispose()
    assert sql(db, "SELECT data -> 'core' ->> 'status' FROM agent.personas") == [
        ("active",)
    ]
