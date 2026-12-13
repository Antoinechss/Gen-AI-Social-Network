"""A spawn as the API leaves it, and a worker's spawner with fakes around it: for the tests of
the queue, the phases and the workflows, all against a real Postgres at $0."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from genai_social.db.engine import Sessions
from genai_social.media.storage import LocalMediaStorage
from genai_social.spawn.check import LookCheck
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.fakes import (
    Costs,
    FakeSpawnLLM,
    FakeSpawnMedia,
    FakeVoiceDesigner,
    PublishingJudge,
    ScriptedCheck,
)
from genai_social.spawn.importer import Importer
from genai_social.spawn.pg_store import PostgresSpawnStore
from genai_social.spawn.pipeline import Spawner
from genai_social.spawn.run import SpawnRun
from genai_social.spawn.style import load_style
from tests.integration.db import sql
from tests.spawn_helpers import LORA_URL

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)

REQUEST: dict[str, Any] = {
    "name": "Mochi",
    "age": 31,
    "gender": "non-binary",
    "look": "A round cat in a yellow scarf, soft cartoon style.",
    "personality": "Warm and calm, endlessly curious about people and their small rituals.",
    "voice": "Soft and poetic",
    "story": "Wakes up in a tea shop in Tokyo with no memory of the night before.",
    "city": "Tokyo, Japan",
    "confirmed": True,
}
"""What the API keeps in `spawns.form`: its `clean_form`, which is a `SpawnForm` (`city`,
`confirmed`), not the public request (`home_city`, `confirmed_original`). The first real run
found the phases parsing it as the request."""


def user(db: str, name: str = "ada") -> UUID:
    user_id = uuid4()
    sql(db, "INSERT INTO platform.users (id, username) VALUES (%s, %s)", user_id, name)
    return user_id


def spawn(db: str, user_id: UUID, **values: Any) -> UUID:
    """A spawn row as `POST /spawn/genials` leaves it: queued for its first phase."""
    spawn_id = uuid4()
    row: dict[str, Any] = {
        "id": spawn_id,
        "user_id": user_id,
        "name": "Mochi",
        "form": REQUEST,
        "verdict": "publish",
        "judged_at": NOW,
    } | values
    if isinstance(row.get("form"), dict):
        row["form"] = Jsonb(row["form"])
    marks = ", ".join(["%s"] * len(row))
    sql(
        db,
        f"INSERT INTO platform.spawns ({', '.join(row)}) VALUES ({marks})",
        *row.values(),
    )
    return spawn_id


def row_of(db: str, spawn_id: UUID, *columns: str) -> tuple[object, ...]:
    [found] = sql(
        db, f"SELECT {', '.join(columns)} FROM platform.spawns WHERE id = %s", spawn_id
    )
    return found


class FakeImporter:
    """Makes a bare persona row (a spawn points at one) and remembers the run."""

    def __init__(self, db: str) -> None:
        self._db = db
        self.imported: list[SpawnRun] = []
        self.published: list[UUID] = []

    async def import_genial(self, spawn: object, run: SpawnRun) -> UUID:
        self.imported.append(run)
        persona_id = uuid4()
        sql(
            self._db,
            "INSERT INTO agent.personas (id, handle, status, archetype, data, schema_version) "
            "VALUES (%s, %s, 'paused', 'embodied', %s, 1)",
            persona_id,
            f"made_{persona_id.hex[:12]}",
            Jsonb({}),
        )
        return persona_id

    async def publish_genial(self, persona_id: UUID, public: object) -> bool:
        self.published.append(persona_id)
        return True


def fake_spawner(
    sessions: Sessions,
    folder: Path,
    *,
    check: LookCheck | None = None,
    voices: int = 3,
) -> Spawner:
    """A spawner as the worker builds one, with the fake backends around it."""
    config = load_spawn_config()
    storage = LocalMediaStorage(folder / "media")
    store = PostgresSpawnStore(sessions, folder / "runs")
    media = FakeSpawnMedia(storage)
    return Spawner(
        config=config,
        style=load_style(config, LORA_URL),
        llm=FakeSpawnLLM(),
        judge=PublishingJudge(),
        media_for=lambda run_id: media,
        storage=storage,
        store=store,
        costs=Costs(),
        designer=lambda run_id: FakeVoiceDesigner(store.folder(run_id), count=voices),
        look_check=(lambda run_id: check or ScriptedCheck()),
    )


__all__ = ["FakeImporter", "Importer", "fake_spawner", "row_of", "spawn", "user"]
