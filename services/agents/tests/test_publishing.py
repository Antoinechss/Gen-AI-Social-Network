"""The public bucket holds exactly published posts' files (no S3 server)."""

import asyncio
import json
import threading
import urllib.request
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import pytest
from pydantic import SecretStr

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import MediaSyncResult
from genai_social.media.cdn import CloudflarePurger
from genai_social.media.frames import VideoInfo
from genai_social.media.publishing import (
    BucketPublicMedia,
    PublicFile,
    closest_aspect_ratio,
)
from genai_social.media.s3 import PublicBucket, StorageUnavailable, thumbnail_key
from genai_social.media.storage import LocalMediaStorage
from tests.media_fakes import FakeFrames
from tests.timing import wait_until

PUBLIC_URL = "https://media.example.com"


class FakeBucket:
    def __init__(self) -> None:
        self.objects: set[str] = set()

    def copy_from_private(self, name: str) -> None:
        self.objects.add(name)

    def put_thumbnail(self, name: str, jpeg: bytes) -> None:
        self.objects.add(thumbnail_key(name))

    def delete(self, keys: tuple[str, ...]) -> None:
        self.objects -= set(keys)

    def keys(self) -> tuple[str, ...]:
        return tuple(sorted(self.objects))


class FakeIndex:
    def __init__(self) -> None:
        self.shown: set[str] = set()
        """Names that published posts show."""
        self.files: dict[str, PublicFile] = {}
        self.removed_while_uploading: set[str] = set()

    async def published(self) -> frozenset[str]:
        return frozenset(self.shown)

    async def is_published(self, name: str) -> bool:
        return name in self.shown

    async def listed(self) -> frozenset[str]:
        return frozenset(self.files)

    async def add(self, file: PublicFile) -> bool:
        if file.name in self.removed_while_uploading:
            self.shown.discard(file.name)
        if file.name not in self.shown:
            return False
        self.files[file.name] = file
        return True

    async def remove(self, name: str) -> None:
        self.files.pop(name, None)


class FakeCdn:
    def __init__(self) -> None:
        self.purged: list[str] = []
        self.down = False

    def purge(self, urls: Sequence[str]) -> None:
        if self.down:
            raise StorageUnavailable("down")
        self.purged += urls


class Lab:
    def __init__(self, folder: Path) -> None:
        self.storage = LocalMediaStorage(folder)
        self.bucket = FakeBucket()
        self.index = FakeIndex()
        self.cdn = FakeCdn()
        self.frames = FakeFrames()
        self.public = BucketPublicMedia(
            storage=self.storage,
            bucket=cast(PublicBucket, self.bucket),
            index=self.index,
            frames=lambda: self.frames,
            cdn=self.cdn,
            public_url=f"{PUBLIC_URL}/",
        )

    def file(self, extension: str = "mp4", *, published: bool = True) -> str:
        name = f"{uuid4()}.{extension}"
        with self.storage.incoming() as path:
            path.write_bytes(b"media")
            self.storage.save(path, name)
        if published:
            self.index.shown.add(name)
        return name

    def publish(self, name: str) -> None:
        asyncio.run(self.public.publish(f"media://{name}"))

    def withdraw(self, name: str) -> None:
        asyncio.run(self.public.withdraw(f"media://{name}"))

    def sync(self) -> MediaSyncResult:
        return asyncio.run(self.public.sync())


@pytest.fixture
def lab(tmp_path: Path) -> Lab:
    return Lab(tmp_path)


def test_a_video_is_published_with_its_still(lab: Lab) -> None:
    name = lab.file()
    lab.publish(name)
    assert lab.bucket.objects == {name, f"thumbnails/{name}.jpg"}
    assert lab.index.files[name] == PublicFile(name, "9:16", 5.0, 720, 1280)


def test_an_image_is_published_alone(lab: Lab) -> None:
    name = lab.file("png")
    lab.publish(name)
    assert lab.bucket.objects == {name}
    assert lab.index.files[name] == PublicFile(name, "4:5", None, 896, 1152)


@pytest.mark.parametrize("uri", ["fake://media/1.mp4", "https://example.com/a.mp4"])
def test_other_uris_are_ignored(lab: Lab, uri: str) -> None:
    asyncio.run(lab.public.publish(uri))
    asyncio.run(lab.public.withdraw(uri))
    assert (lab.bucket.objects, lab.cdn.purged) == (set(), [])


def test_a_file_no_published_post_shows_is_never_published(lab: Lab) -> None:
    lab.publish(lab.file(published=False))
    assert (lab.bucket.objects, lab.index.files) == (set(), {})


def test_a_post_removed_while_its_file_uploads_leaves_nothing(lab: Lab) -> None:
    name = lab.file()
    lab.index.removed_while_uploading.add(name)
    lab.publish(name)
    assert (lab.bucket.objects, lab.index.files) == (set(), {})
    assert f"{PUBLIC_URL}/{name}" in lab.cdn.purged


def test_a_video_without_a_length_is_not_published(lab: Lab) -> None:
    lab.frames.info = VideoInfo(720, 1280, float("nan"), True)
    with pytest.raises(StepFailed):
        lab.publish(lab.file())
    assert (lab.bucket.objects, lab.index.files) == (set(), {})


def test_a_file_that_cannot_be_listed_is_not_left_public(lab: Lab) -> None:
    name = lab.file()

    async def broken(file: PublicFile) -> bool:
        raise OSError("database is down")

    lab.index.add = broken  # type: ignore[method-assign]
    with pytest.raises(OSError, match="database is down"):
        lab.publish(name)
    assert lab.bucket.objects == set()


@pytest.mark.parametrize("removed", [False, True], ids=["published", "removed"])
def test_giving_up_on_a_slow_upload_still_finishes_it(lab: Lab, removed: bool) -> None:
    """The approval hook times out, but the copy can't be stopped."""
    name = lab.file()
    release = threading.Event()
    copy = lab.bucket.copy_from_private

    def slow(name: str) -> None:
        assert release.wait(30)
        copy(name)

    lab.bucket.copy_from_private = slow  # type: ignore[method-assign]

    async def main() -> None:
        caller = asyncio.create_task(lab.public.publish(f"media://{name}"))

        async def uploading() -> bool:
            return thumbnail_key(name) in lab.bucket.objects

        async def finished() -> bool:
            return not lab.public._uploads

        await wait_until(uploading, "the upload to start")
        caller.cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
        if removed:
            lab.index.shown.discard(name)
            await lab.public.withdraw(f"media://{name}")
        release.set()
        await wait_until(finished, "the upload to finish")

    asyncio.run(main())
    expected = set() if removed else {name, thumbnail_key(name)}
    assert lab.bucket.objects == expected
    assert set(lab.index.files) == (set() if removed else {name})


def test_withdrawing_deletes_the_files_and_purges_the_cdn(lab: Lab) -> None:
    name = lab.file()
    lab.publish(name)
    lab.withdraw(name)  # still shown by a published post
    assert name in lab.bucket.objects

    lab.index.shown.remove(name)
    lab.withdraw(name)
    assert (lab.bucket.objects, lab.index.files) == (set(), {})
    assert lab.cdn.purged == [
        f"{PUBLIC_URL}/{name}",
        f"{PUBLIC_URL}/thumbnails/{name}.jpg",
    ]


def test_a_failed_purge_is_retried_by_the_next_sync(lab: Lab) -> None:
    name = lab.file()
    lab.publish(name)
    lab.index.shown.remove(name)
    lab.cdn.down = True
    with pytest.raises(StorageUnavailable):
        lab.withdraw(name)
    assert name in lab.index.files  # so it isn't forgotten
    assert lab.sync() == MediaSyncResult(failed=1)

    lab.cdn.down = False
    assert lab.sync() == MediaSyncResult(removed=1)
    assert lab.index.files == {}
    assert f"{PUBLIC_URL}/{name}" in lab.cdn.purged


def test_sync_publishes_what_is_missing_and_removes_the_rest(lab: Lab) -> None:
    missing, lost, kept = lab.file(), lab.file("png"), lab.file("jpg")
    lab.publish(lost)
    lab.publish(kept)
    lab.bucket.objects.remove(lost)  # listed, but gone from the bucket
    stray = lab.file(published=False)
    lab.bucket.objects.add(stray)  # in the bucket, but never listed
    lab.bucket.objects.add(thumbnail_key(f"{uuid4()}.mp4"))
    lab.bucket.objects.add("someone-elses.txt")

    assert lab.sync() == MediaSyncResult(published=2, removed=2)
    assert lab.bucket.objects == {
        missing,
        thumbnail_key(missing),
        lost,
        kept,
        "someone-elses.txt",  # not ours to delete: only logged
    }
    assert set(lab.index.files) == {missing, lost, kept}
    assert lab.sync() == MediaSyncResult()


def test_one_missing_file_does_not_stop_the_sync(lab: Lab) -> None:
    gone, fine = f"{uuid4()}.png", lab.file("png")
    lab.index.shown.add(gone)
    assert lab.sync() == MediaSyncResult(published=1, failed=1)
    assert lab.bucket.objects == {fine}


@pytest.mark.parametrize(
    ("width", "height", "ratio"),
    [(720, 1280, "9:16"), (1280, 720, "16:9"), (900, 900, "1:1"), (896, 1152, "4:5")],
)
def test_the_closest_aspect_ratio(width: int, height: int, ratio: str) -> None:
    assert closest_aspect_ratio(width, height) == ratio


def test_the_public_bucket_is_never_the_private_one() -> None:
    with pytest.raises(ValueError, match="different"):
        PublicBucket(cast(Any, None), "same", "same")


# --- CDN ---


def test_the_cdn_is_purged_30_urls_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[urllib.request.Request] = []

    def urlopen(request: urllib.request.Request, timeout: float) -> BytesIO:
        sent.append(request)
        return BytesIO(b'{"success": true}')

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    urls = [f"{PUBLIC_URL}/{n}" for n in range(31)]
    CloudflarePurger("zone1", SecretStr("test-token")).purge(urls)
    assert [r.full_url for r in sent] == [
        "https://api.cloudflare.com/client/v4/zones/zone1/purge_cache"
    ] * 2
    bodies = [json.loads(cast(bytes, r.data))["files"] for r in sent]
    assert bodies == [urls[:30], urls[30:]]
    sent_with = sent[0].unredirected_hdrs.get("Authorization")
    assert sent_with == "Bearer test-token"
    assert "Authorization" not in sent[0].headers


@pytest.mark.parametrize("answer", [b'{"success": false}', b"not json", OSError()])
def test_a_failed_purge_raises_without_the_token(
    answer: bytes | OSError, monkeypatch: pytest.MonkeyPatch
) -> None:
    def urlopen(request: urllib.request.Request, timeout: float) -> BytesIO:
        if isinstance(answer, OSError):
            raise answer
        return BytesIO(answer)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    purger = CloudflarePurger("zone1", SecretStr("test-token"))
    with pytest.raises(StorageUnavailable) as error:
        purger.purge([f"{PUBLIC_URL}/a"])
    assert "test-token" not in str(error.value)
    assert error.value.__context__ is None
