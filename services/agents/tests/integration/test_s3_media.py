"""Media in a real S3 server, with Postgres: who can load what, from submission to
removal, and the migration of local files.

Needs the `s3` service of docker-compose.yml. Uses its own buckets, which it empties.
"""

import asyncio
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from genai_social.admin.takedown import PostgresTakedowns
from genai_social.agents.reasoning.ports import MediaSyncResult
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.container import build_public_media, build_storage
from genai_social.db.engine import Sessions
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient, PostStateConflict
from genai_social.db.story import PostgresStoryStore
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.media.__main__ import run
from genai_social.media.migration import Migration, migrate
from genai_social.media.s3 import (
    PublicBucket,
    S3MediaStorage,
    StorageUnavailable,
    create_buckets,
)
from genai_social.media.storage import NotOurMedia
from genai_social.settings import Settings
from tests.helpers import OTHER_CHARACTER, plan
from tests.integration.db import run_db, sql

pytestmark = [pytest.mark.integration, pytest.mark.s3]

ENDPOINT = os.environ.get("GENAI_TEST_S3_ENDPOINT", "http://127.0.0.1:8333")
PRIVATE, PUBLIC = "genai-test-private", "genai-test-public"


def make_settings(db: str, tmp_path: Path) -> Settings:
    return Settings(
        database_url=db,
        media_storage="s3",
        s3_endpoint=ENDPOINT,
        s3_private_bucket=PRIVATE,
        s3_public_bucket=PUBLIC,
        media_public_url=f"{ENDPOINT}/{PUBLIC}",
        media_cache_dir=tmp_path / "cache",
        media_dir=tmp_path / "old-media",
    )


def storage_of(settings: Settings) -> S3MediaStorage:
    storage = build_storage(settings)
    assert isinstance(storage, S3MediaStorage)
    return storage


@pytest.fixture(scope="module")
def s3_server() -> None:
    try:
        urllib.request.urlopen(f"{ENDPOINT}/healthz", timeout=3).close()
    except OSError:
        message = "no S3 server (docker compose up -d --wait s3)"
        if os.environ.get("GENAI_REQUIRE_S3") == "1":
            pytest.fail(message, pytrace=False)
        pytest.skip(message)


@pytest.fixture
def settings(s3_server: None, db: str, tmp_path: Path) -> Iterator[Settings]:
    settings = make_settings(db, tmp_path)
    storage = storage_of(settings)
    create_buckets(storage, (PRIVATE, PUBLIC))
    for bucket in (PRIVATE, PUBLIC):
        listed = storage.client.list_objects_v2(Bucket=bucket).get("Contents", [])
        for item in listed:
            storage.client.delete_object(Bucket=bucket, Key=item["Key"])
    yield settings


def anonymous(
    path: str, *, method: str = "GET", headers: dict[str, str] | None = None
) -> tuple[int, dict[str, str], bytes]:
    """As anyone on the internet would ask: no keys."""
    request = urllib.request.Request(
        f"{ENDPOINT}{path}",
        method=method,
        headers=headers or {},
        data=b"x" if method in ("PUT", "POST") else None,
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            found = {k.lower(): v for k, v in response.headers.items()}
            return response.status, found, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, {}, b""


def make_media(folder: Path, extension: str) -> Path:
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg isn't installed")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid4()}.{extension}"
    if extension == "mp4":
        source = "testsrc=size=72x128:rate=10:duration=2"
        arguments = ["-c:v", "mpeg4", "-pix_fmt", "yuv420p"]
    else:
        source = "color=c=red:size=80x100"
        arguments = ["-frames:v", "1"]
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, *arguments]
    subprocess.run([*command, str(path)], check=True)
    return path


def save(storage: S3MediaStorage, source: Path) -> str:
    with storage.incoming() as incoming:
        shutil.copyfile(source, incoming)
        return storage.save(incoming, source.name)


async def submit(sessions: Sessions, media_uri: str) -> UUID:
    await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
    post_id = uuid4()
    await PostgresPlatformClient(sessions).submit_for_review(
        PublishRequest(
            request_id=post_id,
            persona_id=OTHER_CHARACTER.core.id,
            plan=plan("soup"),
            media_uri=media_uri,
            caption="caption",
        )
    )
    return post_id


def listed(db: str) -> list[tuple[object, ...]]:
    return sql(
        db,
        "SELECT name, aspect_ratio, duration_s FROM platform.public_media "
        "ORDER BY name",
    )


def test_media_is_public_only_while_its_post_is_published(
    settings: Settings, tmp_path: Path
) -> None:
    storage = storage_of(settings)
    video = make_media(tmp_path / "source", "mp4")
    uri = save(storage, video)
    name = video.name
    public_path = f"/{PUBLIC}/{name}"
    still_path = f"/{PUBLIC}/thumbnails/{name}.jpg"

    async def scenario(sessions: Sessions) -> None:
        platform = PostgresPlatformClient(sessions)
        public = build_public_media(settings, sessions, storage)
        post_id = await submit(sessions, uri)

        # Pending: nobody without keys can load it, and publishing it does nothing.
        await public.publish(uri)
        assert await public.sync() == MediaSyncResult()
        for path in (f"/{PRIVATE}/{name}", public_path, still_path):
            assert anonymous(path)[0] in (403, 404), path

        await platform.publish_post(post_id)
        await public.publish(uri)
        await public.publish(uri)  # the hook is retried
        assert listed(settings.database_url) == [(name, "9:16", 2.0)]

        content = video.read_bytes()
        status, headers, body = anonymous(public_path)
        assert (status, body) == (200, content)
        assert headers["content-type"] == "video/mp4"
        assert headers["cache-control"] == "public, max-age=31536000, immutable"
        # What iOS needs to play video.
        status, headers, body = anonymous(public_path, headers={"Range": "bytes=2-5"})
        assert (status, body) == (206, content[2:6])
        assert headers["content-range"] == f"bytes 2-5/{len(content)}"
        status, headers, body = anonymous(still_path)
        assert (status, headers["content-type"]) == (200, "image/jpeg")
        assert body.startswith(b"\xff\xd8\xff")
        assert anonymous(f"/{PRIVATE}/{name}")[0] == 403

        with pytest.raises(PostStateConflict):  # rejecting is for pending posts
            await platform.mark_rejected(post_id, "late")
        takedowns = PostgresTakedowns(
            sessions,
            public,
            PostgresMemoryStore(sessions, FakeEmbedder()),
            PostgresStoryStore(sessions, FakeEmbedder()),
        )
        assert (await takedowns.take_down(post_id, "taken down", "antoine")).done
        assert anonymous(public_path)[0] == 404
        assert anonymous(still_path)[0] == 404
        assert listed(settings.database_url) == []
        # The private copy is kept.
        assert storage.metadata(name) is not None

    run_db(settings.database_url, scenario)


def test_anyone_can_only_read_the_public_bucket(settings: Settings) -> None:
    storage = storage_of(settings)
    name = f"{uuid4()}.png"
    storage.client.put_object(Bucket=PRIVATE, Key=name, Body=b"secret")
    PublicBucket(storage.client, PUBLIC, PRIVATE).copy_from_private(name)
    assert anonymous(f"/{PUBLIC}/{name}")[0] == 200
    for path in ("/", f"/{PUBLIC}", f"/{PUBLIC}?list-type=2", f"/{PRIVATE}"):
        assert anonymous(path)[0] == 403, path
    assert anonymous(f"/{PRIVATE}/{name}")[0] == 403
    assert anonymous(f"/{PUBLIC}/../{PRIVATE}/{name}")[0] in (400, 403)
    assert anonymous(f"/{PUBLIC}/new", method="PUT")[0] == 403
    assert anonymous(f"/{PUBLIC}/{name}", method="DELETE")[0] == 403
    copy = {"x-amz-copy-source": f"/{PRIVATE}/{name}"}
    assert anonymous(f"/{PUBLIC}/leak", method="PUT", headers=copy)[0] == 403
    anonymous(f"/{PUBLIC}?delete", method="POST")
    assert anonymous(f"/{PUBLIC}/{name}")[0] == 200


def test_a_file_is_downloaded_once_into_the_cache(
    settings: Settings, tmp_path: Path
) -> None:
    storage = storage_of(settings)
    name = f"{uuid4()}.png"
    storage.client.put_object(Bucket=PRIVATE, Key=name, Body=b"image")
    path = storage.path(f"media://{name}")
    assert path == tmp_path / "cache" / name and path.read_bytes() == b"image"
    storage.client.delete_object(Bucket=PRIVATE, Key=name)
    assert storage.path(f"media://{name}") == path
    with pytest.raises(NotOurMedia):
        storage.path(f"media://{uuid4()}.png")
    with pytest.raises(NotOurMedia):
        storage.path("media://../secret.png")
    assert [p.name for p in path.parent.iterdir()] == [name]  # nothing half-written


def test_unreachable_storage_is_worth_retrying_and_leaks_no_key(
    tmp_path: Path,
) -> None:
    settings = Settings(
        media_storage="s3",
        s3_endpoint="http://127.0.0.1:1",
        s3_secret_access_key="test-secret-key",  # type: ignore[arg-type]
        media_cache_dir=tmp_path,
    )
    with pytest.raises(StorageUnavailable) as error:
        storage_of(settings).path(f"media://{uuid4()}.png")
    assert "test-secret-key" not in str(error.value)
    assert error.value.__context__ is None


def test_local_media_is_migrated_once_and_published(
    settings: Settings, tmp_path: Path
) -> None:
    folder = settings.media_dir
    published = make_media(folder, "mp4")
    pending = make_media(folder, "png")
    (folder / ".incoming-half").write_bytes(b"half")
    (folder / "notes.txt").write_text("not media")
    (folder / f"{uuid4()}.png").symlink_to(pending)
    storage = storage_of(settings)
    lines: list[str] = []

    async def posts(sessions: Sessions) -> None:
        post_id = await submit(sessions, f"media://{published.name}")
        await PostgresPlatformClient(sessions).publish_post(post_id)
        await submit(sessions, f"media://{pending.name}")

    run_db(settings.database_url, posts)
    command = ["migrate", "--apply"]

    assert asyncio.run(run(settings, ["migrate"], lines.append)) == 0  # dry run
    assert storage.metadata(published.name) is None
    assert asyncio.run(run(settings, command, lines.append)) == 0
    assert lines[-2] == "2 uploaded, 0 already stored, 0 conflicts"
    assert lines[-1] == "public media: 1 published, 0 removed, 0 failed"
    assert anonymous(f"/{PUBLIC}/{published.name}")[0] == 200
    assert anonymous(f"/{PUBLIC}/{pending.name}")[0] == 404
    assert published.is_file() and pending.is_file()  # never deleted

    assert asyncio.run(run(settings, command, lines.append)) == 0
    assert lines[-2] == "0 uploaded, 2 already stored, 0 conflicts"

    # A different file under a stored name is reported, never overwritten.
    original = pending.read_bytes()
    pending.write_bytes(b"\x89PNG\r\n\x1a\n other")
    again = migrate(folder, storage, apply=True, out=lines.append)
    assert again == Migration(already_there=1, conflicts=1)
    stored = storage.client.get_object(Bucket=PRIVATE, Key=pending.name)
    assert stored["Body"].read() == original


def test_the_remove_command_takes_a_post_down(
    settings: Settings, tmp_path: Path
) -> None:
    image = make_media(tmp_path / "source", "png")
    uri = save(storage_of(settings), image)
    lines: list[str] = []
    ids: list[UUID] = []

    async def posts(sessions: Sessions) -> None:
        ids.append(await submit(sessions, uri))

    run_db(settings.database_url, posts)
    remove = ["remove", str(ids[0]), "--reason", "complaint"]
    assert asyncio.run(run(settings, remove, lines.append)) == 1  # still pending
    sql(
        settings.database_url,
        "UPDATE platform.posts SET status = 'published', published_at = now()",
    )
    assert asyncio.run(run(settings, ["sync"], lines.append)) == 0
    assert anonymous(f"/{PUBLIC}/{image.name}")[0] == 200
    for _ in range(2):  # safe to repeat
        assert asyncio.run(run(settings, remove, lines.append)) == 0
    assert anonymous(f"/{PUBLIC}/{image.name}")[0] == 404
    assert sql(
        settings.database_url,
        "SELECT status, published_at, rejection_reason FROM platform.posts",
    ) == [("rejected", None, "complaint")]
