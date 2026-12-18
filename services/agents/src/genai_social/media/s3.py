"""S3-compatible object storage: Cloudflare R2 on a server, SeaweedFS locally.

Every generated file goes to the private bucket. Only media/publishing.py copies one to
the public bucket, which anyone can read, once its post is published.
"""

import os
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

import boto3
from boto3.exceptions import Boto3Error
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import SecretStr

from genai_social.agents.reasoning.ports import TransientError
from genai_social.media.storage import (
    MEDIA_TYPES,
    NAME,
    SCHEME,
    NotOurMedia,
    media_name,
)

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

CACHE_CONTROL = "public, max-age=31536000, immutable"
"""Public files never change under their name (a UUID, ADR 0018): phones and the CDN keep them for
a year (ADR 0057). A removed post's file is purged from the CDN; a phone that already has it keeps
it until the app drops its own cache."""
THUMBNAILS = "thumbnails/"
"""Public keys of videos' still images: thumbnails/<name>.jpg."""
CACHE_FOR_S = 24 * 3600
CONNECT_TIMEOUT_S = 10
READ_TIMEOUT_S = 60


class StorageUnavailable(TransientError):
    """Object storage failed or couldn't be reached. Worth retrying."""


def thumbnail_key(name: str) -> str:
    return f"{THUMBNAILS}{name}.jpg"


def s3_client(
    *,
    endpoint: str,
    region: str,
    access_key_id: SecretStr,
    secret_access_key: SecretStr,
) -> "S3Client":
    """Path-style addresses and checksums only when required: what every S3-compatible
    server understands. Keys are passed explicitly, never read from ~/.aws."""
    return boto3.session.Session().client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=access_key_id.get_secret_value(),
        aws_secret_access_key=secret_access_key.get_secret_value(),
        config=Config(
            connect_timeout=CONNECT_TIMEOUT_S,
            read_timeout=READ_TIMEOUT_S,
            retries={"max_attempts": 3, "mode": "standard"},
            s3={"addressing_style": "path"},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def _missing(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey")


def call[T](what: str, operation: Callable[[], T]) -> T:
    """Run one S3 operation. Raises NotOurMedia for a missing object, otherwise
    StorageUnavailable, without the provider's error attached."""
    problem: str
    try:
        return operation()
    except ClientError as exc:
        if _missing(exc):
            problem = ""
        else:
            problem = str(exc.response.get("Error", {}).get("Code", "unknown error"))
    except (BotoCoreError, Boto3Error) as exc:
        problem = type(exc).__name__
    if not problem:
        raise NotOurMedia(f"not in our media storage: {what}")
    raise StorageUnavailable(f"object storage failed on {what}: {problem}")


class S3MediaStorage:
    """MediaStorage on the private bucket, with a local cache of the files it hands
    out as paths (to ffmpeg, a provider's upload, or the admin tool)."""

    def __init__(self, client: "S3Client", bucket: str, cache: Path) -> None:
        self._client = client
        self._bucket = bucket
        self._cache = cache

    @property
    def client(self) -> "S3Client":
        return self._client

    @contextmanager
    def incoming(self) -> Iterator[Path]:
        self._cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        # In the cache, so that keeping the saved file is a single, atomic step.
        handle, name = tempfile.mkstemp(prefix=".incoming-", dir=self._cache)
        os.close(handle)
        path = Path(name)
        try:
            yield path
        finally:
            path.unlink(missing_ok=True)

    def save(self, incoming: Path, name: str) -> str:
        if not NAME.match(name):
            raise ValueError(f"not a media name: {name!r}")
        self.upload(incoming, name)
        # We have it already: no need to download it again to look at it.
        incoming.replace(self._cache / name)
        return f"{SCHEME}{name}"

    def upload(
        self, path: Path, name: str, metadata: dict[str, str] | None = None
    ) -> None:
        extra: dict[str, Any] = {"ContentType": MEDIA_TYPES[name.rsplit(".", 1)[-1]]}
        if metadata:
            extra["Metadata"] = metadata
        call(
            name,
            lambda: self._client.upload_file(
                str(path), self._bucket, name, ExtraArgs=extra
            ),
        )

    def delete(self, uri: str) -> None:
        name = media_name(uri)
        if name is None:
            return
        (self._cache / name).unlink(missing_ok=True)
        call(
            name,
            lambda: self._client.delete_object(Bucket=self._bucket, Key=name),
        )

    def metadata(self, name: str) -> tuple[int, dict[str, str]] | None:
        """Size and metadata of the stored file; None if there is none."""
        try:
            head = call(
                name,
                lambda: self._client.head_object(Bucket=self._bucket, Key=name),
            )
        except NotOurMedia:
            return None
        return head["ContentLength"], head.get("Metadata", {})

    def path(self, uri: str) -> Path:
        name = media_name(uri)
        if name is None:
            raise NotOurMedia(f"not in our media storage: {uri}")
        path = self._cache / name
        try:
            os.utime(path)  # cached, and still in use
            return path
        except FileNotFoundError:  # not cached, or just dropped by another process
            pass
        with self.incoming() as incoming:
            call(
                uri,
                lambda: self._client.download_file(self._bucket, name, str(incoming)),
            )
            incoming.replace(path)
        self._forget_old_files()
        return path

    def _forget_old_files(self) -> None:
        """The cache only saves downloads: drop what wasn't used for a day."""
        oldest = time.time() - CACHE_FOR_S
        for file in self._cache.iterdir():
            try:
                if NAME.match(file.name) and file.stat().st_mtime < oldest:
                    file.unlink()
            except FileNotFoundError:  # another process was first
                pass


def create_buckets(storage: S3MediaStorage, names: tuple[str, ...]) -> tuple[str, ...]:
    """Create the missing buckets, and return their names. Who can read them is the
    storage server's configuration, never set from here."""
    created = []
    for name in names:
        try:
            storage.client.head_bucket(Bucket=name)
        except ClientError as exc:
            if not _missing(exc):
                raise StorageUnavailable(f"can't check the bucket {name}") from None
            call(name, lambda: storage.client.create_bucket(Bucket=name))  # noqa: B023
            created.append(name)
        except (BotoCoreError, Boto3Error):
            raise StorageUnavailable(f"can't reach the storage for {name}") from None
    return tuple(created)


class PublicBucket:
    """The bucket anyone can read. It only holds published posts' files."""

    def __init__(self, client: "S3Client", bucket: str, private_bucket: str) -> None:
        if bucket == private_bucket:
            raise ValueError("the public and private buckets must be different")
        self._client = client
        self._bucket = bucket
        self._private = private_bucket

    def copy_from_private(self, name: str) -> None:
        call(
            name,
            lambda: self._client.copy_object(
                Bucket=self._bucket,
                Key=name,
                CopySource={"Bucket": self._private, "Key": name},
                MetadataDirective="REPLACE",
                ContentType=MEDIA_TYPES[name.rsplit(".", 1)[-1]],
                CacheControl=CACHE_CONTROL,
            ),
        )

    def put_thumbnail(self, name: str, jpeg: bytes) -> None:
        call(
            name,
            lambda: self._client.put_object(
                Bucket=self._bucket,
                Key=thumbnail_key(name),
                Body=jpeg,
                ContentType="image/jpeg",
                CacheControl=CACHE_CONTROL,
            ),
        )

    def delete(self, keys: tuple[str, ...]) -> None:
        for key in keys:  # deleting a missing key succeeds
            call(
                key,
                lambda key=key: self._client.delete_object(  # type: ignore[misc]
                    Bucket=self._bucket, Key=key
                ),
            )

    def keys(self) -> tuple[str, ...]:
        def listing() -> tuple[str, ...]:
            pages = self._client.get_paginator("list_objects_v2")
            return tuple(
                item["Key"]
                for page in pages.paginate(Bucket=self._bucket)
                for item in page.get("Contents", ())
            )

        return call(self._bucket, listing)
