"""Agents' avatars: made from a persona's files and made public like posts' files
(issue #161)."""

import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.public_media import PostgresPublicMediaIndex
from genai_social.media.frames import file_info
from genai_social.media.publishing import NoPublicMedia, PublicFile
from genai_social.media.storage import LocalMediaStorage
from genai_social.personas.avatars import Avatars, source_name
from genai_social.personas.manifest import Entry, FileRecord
from tests.helpers import EMBODIED
from tests.integration.db import run_db, sql

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg"),
]

HANDLE = EMBODIED.core.handle


def picture(path: Path, size: str, color: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
         f"color={color}:size={size}", "-frames:v", "1", str(path)],
        check=True,
    )  # fmt: skip


def entry(*names: str) -> Entry:
    record = FileRecord(drive_id="d", sha256="0" * 64, size=1, modified_time="t")
    return Entry.model_construct(files={name: record for name in names})


class Recorder(NoPublicMedia):
    def __init__(self) -> None:
        self.published: list[str] = []
        self.withdrawn: list[str] = []

    async def publish(self, media_uri: str) -> None:
        self.published.append(media_uri)

    async def withdraw(self, media_uri: str) -> None:
        self.withdrawn.append(media_uri)


def test_an_avatar_is_a_square_copy_replaced_when_it_changes(
    db: str, tmp_path: Path
) -> None:
    folder = tmp_path / "assets" / ASSETS_ROOT / HANDLE
    front = "reference_front.png"
    picture(folder / front, "900x1200", "red")
    storage = LocalMediaStorage(tmp_path / "media")
    media = Recorder()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(EMBODIED)
        avatars = Avatars(sessions, storage, media, tmp_path / "assets")
        cropped = await avatars.update(EMBODIED, entry(front))
        assert await avatars.update(EMBODIED, entry(front)) == cropped  # repeatable
        assert cropped is not None
        info = file_info(storage.path(f"media://{cropped}"))
        assert (info.width, info.height) == (512, 512)
        index = PostgresPublicMediaIndex(sessions)
        assert await index.published() == {cropped}
        assert await index.is_published(cropped)
        assert await index.add(PublicFile(cropped, "1:1", None))
        assert not await index.add(PublicFile(f"{uuid4()}.jpg", "1:1", None))

        # No other image stands in for the front one.
        picture(folder / "side.png", "300x300", "green")
        assert source_name(entry("side.png")) is None

        picture(folder / "avatar.png", "300x300", "blue")
        own = await avatars.update(EMBODIED, entry(front, "avatar.png"))
        assert own != cropped
        assert media.withdrawn == [f"media://{cropped}"]
        assert await index.published() == {own}

        # A file left over from an earlier import isn't used, and no image: no avatar.
        assert await avatars.update(EMBODIED, entry()) is None
        assert await index.published() == frozenset()

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM platform.agent_avatars") == [(0,)]
    assert len(set(media.published)) == 2
