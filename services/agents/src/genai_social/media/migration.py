"""Uploading the media made before object storage to the private bucket."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from genai_social.media.s3 import S3MediaStorage
from genai_social.media.storage import NAME

CHECKSUM = "sha256"
"""Object metadata that says what we uploaded."""


@dataclass(frozen=True)
class Migration:
    uploaded: int = 0
    """Or, in a dry run, to upload."""
    already_there: int = 0
    conflicts: int = 0
    """Stored with other content: left alone, to be looked at."""


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def migrate(
    folder: Path,
    storage: S3MediaStorage,
    *,
    apply: bool,
    out: Callable[[str], None] = print,
) -> Migration:
    """Upload every media file in `folder` that isn't stored yet. Safe to run again.
    Nothing is deleted or overwritten."""
    if not folder.is_dir():
        raise FileNotFoundError(f"no media folder at {folder}")
    uploaded = already_there = conflicts = 0
    for path in sorted(folder.iterdir()):
        # Only our media: not half-written downloads, nor anything a link points to.
        if not NAME.match(path.name) or path.is_symlink() or not path.is_file():
            continue
        size, checksum = path.stat().st_size, _sha256(path)
        stored = storage.metadata(path.name)
        if stored is not None:
            stored_size, metadata = stored
            # Files the worker saved have no checksum: their size must do.
            if stored_size == size and metadata.get(CHECKSUM, checksum) == checksum:
                already_there += 1
            else:
                out(f"conflict: {path.name} is stored with other content")
                conflicts += 1
            continue
        if apply:
            storage.upload(path, path.name, {CHECKSUM: checksum})
            stored = storage.metadata(path.name)
            if stored is None or stored[0] != size:
                raise RuntimeError(f"{path.name} wasn't stored completely")
        out(f"{'uploaded' if apply else 'would upload'}: {path.name} ({size} bytes)")
        uploaded += 1
    return Migration(uploaded, already_there, conflicts)
