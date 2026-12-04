"""A fake Drive folder of personas, and a fake ffprobe."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.context import StepFailed
from genai_social.media.frames import FileInfo
from genai_social.personas.checks import Candidate, Limits, read_folders
from genai_social.personas.drive import FOLDER_TYPE, DriveError, DriveFile
from tests.factories import HANDLE, VOICE, embodied_module, make_persona

ROOT = "root-folder"
PERSONA_ID = "8c6f4a21-9d73-4b2e-a851-2f6d8c3e7109"
LIMITS = Limits(load_video_limits(), Decimal("1.5"))
PNG = b"\x89PNG\r\n\x1a\n"
IMAGES = ("front.png", "side.png", "kitchen.png")
CLIP = f"assets/personas/{HANDLE}/voice.mp3"


def persona_json(
    *, module: dict[str, Any] | None = None, clip: str | None = CLIP, **core: Any
) -> bytes:
    module = module or embodied_module(voice=VOICE | {"clip": clip})
    data = make_persona(module).model_dump(mode="json")
    data["core"] |= {"id": PERSONA_ID} | core
    if handle := core.get("handle"):  # its files move with it
        text = json.dumps(data["module"])
        data["module"] = json.loads(
            text.replace(f"assets/personas/{HANDLE}/", f"assets/personas/{handle}/")
        )
    return json.dumps(data, indent=2).encode() + b"\n"


def folder_files(**changes: bytes | None) -> dict[str, bytes]:
    """A complete persona folder; None removes a file. "voice_mp3" is voice.mp3."""
    files: dict[str, bytes] = {"persona.json": persona_json()}
    files |= {name: PNG + name.encode() for name in IMAGES}
    files["voice.mp3"] = b"12.5"
    for key, content in changes.items():
        name = ".".join(key.rsplit("_", 1))
        if content is None:
            del files[name]
        else:
            files[name] = content
    return files


class FakeDrive:
    def __init__(self, folders: dict[str, dict[str, bytes]]) -> None:
        self.folders = folders
        self.broken: set[str] = set()
        self.downloads: list[str] = []

    async def children(self, folder_id: str) -> list[DriveFile]:
        if folder_id in self.broken:
            raise DriveError("Drive answered HTTP 403")
        if folder_id == ROOT:
            return [DriveFile(f"id-{n}", n, FOLDER_TYPE, "") for n in self.folders]
        name = folder_id.removeprefix("id-")
        return [
            DriveFile(f"{folder_id}.{file}", file, "text/plain", "2026-12-01T10:00:00Z")
            for file in self.folders[name]
        ]

    async def download(self, file_id: str, to: Path, *, max_bytes: int) -> None:
        folder, name = file_id.removeprefix("id-").split(".", 1)
        content = self.folders[folder][name]
        if len(content) > max_bytes:
            raise DriveError("the file is too large")
        self.downloads.append(file_id)
        to.write_bytes(content)


def probe(path: Path) -> FileInfo:
    """Images are 768x1024; a voice file's content is its duration."""
    if path.suffix == ".png":
        return FileInfo("png_pipe", None, 768, 1024, False)
    try:
        duration = float(path.read_bytes())
    except ValueError:
        raise StepFailed("unreadable") from None
    return FileInfo(path.suffix[1:], duration, None, None, True)


async def check(
    drive: FakeDrive, work: Path, limits: Limits = LIMITS
) -> list[Candidate]:
    work.mkdir(parents=True, exist_ok=True)
    return await read_folders(drive, ROOT, work, limits, probe)
