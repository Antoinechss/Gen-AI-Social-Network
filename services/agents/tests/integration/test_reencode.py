"""The re-encode command over real rows (ADR 0057): a dry run changes nothing, --apply replaces
the post's file and keeps the original, and a second run does nothing."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.media.publishing import NoPublicMedia
from genai_social.media.reencode import reencode
from genai_social.media.storage import LocalMediaStorage
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql
from tests.test_video_encode import heavy, stored

pytestmark = pytest.mark.integration


def test_the_command_replaces_a_posts_video_and_keeps_the_original(
    db: str, tmp_path: Path
) -> None:
    storage = LocalMediaStorage(tmp_path / "media")
    original = stored(storage, heavy(tmp_path / "kling.mp4"))
    post = uuid4()
    run_db(
        db, lambda sessions: PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
    )
    sql(
        db,
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, media_uri, hashtags, "
        "status, published_at, created_at) VALUES (%s, %s, 'video', 'tram', 'c', %s, %s, "
        "'published', %s, %s)",
        post, OTHER_CHARACTER.core.id, original, [], datetime.now(UTC), datetime.now(UTC),
    )  # fmt: skip

    def run(apply: bool) -> tuple[int, list[str]]:
        said: list[str] = []

        async def scenario(sessions: Sessions) -> int:
            return await reencode(
                sessions, storage, NoPublicMedia(), apply=apply, say=said.append
            )

        return run_db(db, scenario), said

    code, said = run(apply=False)
    assert (
        code == 0 and any("would" in line for line in said) and "a dry run" in said[-1]
    )
    assert sql(db, "SELECT media_uri FROM platform.posts") == [(original,)]
    assert sql(db, "SELECT count(*) FROM agent.video_encodes") == [(0,)]

    code, said = run(apply=True)
    assert code == 0 and any("encoded " in line for line in said)
    [(now,)] = sql(db, "SELECT media_uri FROM platform.posts")
    assert isinstance(now, str) and now != original and storage.path(now).is_file()
    assert storage.path(original).is_file()  # kept, privately
    assert sql(db, "SELECT original_uri, encoded_uri FROM agent.video_encodes") == [
        (original, now)
    ]

    code, said = run(apply=True)
    assert code == 0 and any("already encoded" in line for line in said)
    assert sql(db, "SELECT media_uri FROM platform.posts") == [(now,)]
