"""Our own copies of generated media.

Posts store our URI (media://<name>), which never depends on a provider, or on where the
files are: a local folder for now, object storage later behind the same interface.
"""

import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Protocol

SCHEME = "media://"
MEDIA_TYPES = {
    "mp4": "video/mp4",
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
    "mp3": "audio/mpeg",
}
NAME = re.compile(rf"^[0-9a-f-]{{36}}\.(?:{'|'.join(MEDIA_TYPES)})$")


class NotOurMedia(ValueError):
    """The URI isn't one of ours, or its file doesn't exist."""


def media_name(uri: str) -> str | None:
    """The name in one of our URIs; None for any other."""
    name = uri.removeprefix(SCHEME)
    return name if name != uri and NAME.match(name) else None


def extension_of(path: Path) -> str | None:
    """From its content, not from what a provider says; None if it isn't media."""
    with path.open("rb") as file:
        start = file.read(12)
    if start[4:8] == b"ftyp":
        return "mp4"
    if start.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if start.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if start[:4] == b"RIFF" and start[8:12] == b"WEBP":
        return "webp"
    if start[:3] == b"ID3" or (
        len(start) > 1 and start[0] == 0xFF and start[1] & 0xE0 == 0xE0
    ):
        return "mp3"
    return None


class MediaStorage(Protocol):
    def incoming(self) -> AbstractContextManager[Path]:
        """A place to download a file to. It's deleted on exit, unless it was saved."""
        ...

    def save(self, incoming: Path, name: str) -> str:
        """Keep the file under this name, and return our URI. Saving the same name
        again replaces it, so a retry is safe."""
        ...

    def path(self, uri: str) -> Path:
        """A local file with this content. Raises NotOurMedia."""
        ...

    def delete(self, uri: str) -> None:
        """Remove our copy (and anything cached of it). Deleting a file that is not there
        succeeds, so that a clean-up can be repeated. Never a published file: it is only
        for what was never shown (spawn candidates)."""
        ...


class LocalMediaStorage:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    @contextmanager
    def incoming(self) -> Iterator[Path]:
        self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        # In the same folder, so that saving it is a single, atomic step.
        handle, name = tempfile.mkstemp(prefix=".incoming-", dir=self._folder)
        os.close(handle)
        path = Path(name)
        try:
            yield path
        finally:
            path.unlink(missing_ok=True)

    def save(self, incoming: Path, name: str) -> str:
        if not NAME.match(name):
            raise ValueError(f"not a media name: {name!r}")
        incoming.replace(self._folder / name)
        return f"{SCHEME}{name}"

    def delete(self, uri: str) -> None:
        name = media_name(uri)
        if name is not None:
            (self._folder / name).unlink(missing_ok=True)

    def path(self, uri: str) -> Path:
        name = media_name(uri)
        path = self._folder / name if name else None
        if path is None or not path.is_file():
            raise NotOurMedia(f"not in our media storage: {uri}")
        return path
