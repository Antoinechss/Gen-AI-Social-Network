"""Load the repo's personas into the database, and copy their files from Drive into our
assets folder. Never deletes a persona."""

import shutil
import tempfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from genai_social.agents.schemas.persona import Persona
from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.personas.checks import MAX_ASSET_BYTES, VOICE_FILES
from genai_social.personas.drive import Drive, DriveError
from genai_social.personas.manifest import (
    MANIFEST_NAME,
    PERSONA_FILE,
    Entry,
    Manifest,
    persona_file_name,
    sha256,
)

Upsert = Callable[[Persona], Awaitable[None]]
UpdateAvatar = Callable[[Persona, Entry], Awaitable[object]]


class SyncError(RuntimeError):
    """One persona can't be loaded."""


@dataclass
class SyncReport:
    loaded: list[str] = field(default_factory=list)
    copied: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    no_avatar: dict[str, str] = field(default_factory=dict)
    """Loaded, but the avatar couldn't be made or published: why."""
    missing_files: list[str] = field(default_factory=list)
    """In the manifest, but without a JSON file in the repo."""
    only_in_database: list[str] = field(default_factory=list)

    def text(self) -> str:
        lines = [f"loaded: {', '.join(self.loaded) or 'none'}"]
        lines += [f"copied {path}" for path in self.copied]
        lines += [f"FAILED {handle}: {why}" for handle, why in self.failed.items()]
        lines += [
            f"avatar of {handle} not updated: {why}"
            for handle, why in self.no_avatar.items()
        ]
        lines += [
            f"missing: {handle} is in {MANIFEST_NAME} but has no JSON file"
            for handle in self.missing_files
        ]
        if self.only_in_database:
            lines.append(
                "in the database but not in the repo (kept): "
                + ", ".join(self.only_in_database)
            )
        return "\n".join(lines)


async def sync(
    drive: Drive,
    repo_folder: Path,
    assets_dir: Path,
    upsert: Upsert,
    existing: Sequence[Persona],
    avatar: UpdateAvatar | None = None,
) -> SyncReport:
    """Raises SyncError if the manifest can't be read."""
    report = SyncReport()
    path = repo_folder / MANIFEST_NAME
    if not path.is_file():
        raise SyncError(f"there is no {path}: nothing has been imported yet")
    try:
        manifest = Manifest.model_validate_json(path.read_bytes())
    except ValidationError:
        raise SyncError(f"{path} isn't valid") from None
    for handle, entry in sorted(manifest.personas.items()):
        source = repo_folder / persona_file_name(handle)
        if not source.is_file():
            report.missing_files.append(handle)
            continue
        try:
            persona = _with_voice(_persona(handle, entry, source), entry)
            report.copied += await _copy_assets(drive, handle, entry, assets_dir)
            # Only once its files are in place.
            await upsert(persona)
        except (SyncError, DriveError, OSError) as exc:
            report.failed[handle] = str(exc)
            continue
        report.loaded.append(handle)
        if avatar is not None:
            try:
                await avatar(persona, entry)
            except Exception as exc:  # noqa: BLE001  (the persona is loaded without it)
                # The class only: a storage message could quote a setting.
                report.no_avatar[handle] = f"{type(exc).__name__}: run sync again"
    report.only_in_database = sorted(
        p.core.handle for p in existing if p.core.handle not in manifest.personas
    )
    return report


def _persona(handle: str, entry: Entry, source: Path) -> Persona:
    data = source.read_bytes()
    record = entry.files.get(PERSONA_FILE)
    if record is None or sha256(data) != record.sha256:
        raise SyncError(f"{source.name} doesn't match its checksum in the manifest")
    try:
        persona = Persona.model_validate_json(data)
    except ValidationError:
        raise SyncError(f"{source.name} doesn't fit the persona schema") from None
    if persona.core.handle != handle:
        raise SyncError(f"{source.name} is for another handle")
    return persona


def _with_voice(persona: Persona, entry: Entry) -> Persona:
    """The persona as the database gets it: its voice clip is the imported voice file,
    or none, whatever its JSON says. The JSON itself is never changed."""
    if persona.module.voice is None:
        return persona
    name = next((name for name in VOICE_FILES if name in entry.files), None)
    data = persona.model_dump(mode="json")
    data["module"]["voice"]["clip"] = (
        str(ASSETS_ROOT / persona.core.handle / name) if name else None
    )
    return Persona.model_validate(data)


async def _copy_assets(
    drive: Drive, handle: str, entry: Entry, assets_dir: Path
) -> list[str]:
    """Every file is downloaded and checked before any is replaced."""
    folder = assets_dir / ASSETS_ROOT / handle
    wanted = {
        name: record
        for name, record in entry.files.items()
        if name != PERSONA_FILE
        and not (
            (folder / name).is_file()
            and sha256((folder / name).read_bytes()) == record.sha256
        )
    }
    if not wanted:
        return []
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix=".incoming-", dir=folder) as temporary:
        for name, record in wanted.items():
            incoming = Path(temporary) / name
            await drive.download(record.drive_id, incoming, max_bytes=MAX_ASSET_BYTES)
            if sha256(incoming.read_bytes()) != record.sha256:
                raise SyncError(
                    f"{name} in Drive doesn't match the manifest: it changed since "
                    "the import. Import again."
                )
        for name in wanted:
            shutil.move(Path(temporary) / name, folder / name)
    return [str(ASSETS_ROOT / handle / name) for name in wanted]
