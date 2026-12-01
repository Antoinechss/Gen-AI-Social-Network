"""services/agents/personas/: one <handle>.json per persona, copied byte for byte from
Drive, and manifest.json, which says where every file came from. The images and voice
clips are only listed: they never go in Git."""

import hashlib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.agents.schemas.persona import HANDLE_PATTERN

REPO_FOLDER = SERVICE_ROOT / "personas"
FOLDER_IN_REPO = "services/agents/personas"
MANIFEST_NAME = "manifest.json"
PERSONA_FILE = "persona.json"

RIGHTS_STATEMENT = (
    "The team has the right to use these reference images and this voice clip. Each "
    "character is a fictional adult, not based on a real person, and each voice is "
    "synthetic."
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _plain_name(name: str) -> str:
    if name != Path(name).name or name.startswith(".") or "\\" in name:
        raise ValueError(f"not a plain file name: {name!r}")
    return name


FileName = Annotated[str, AfterValidator(_plain_name)]
Handle = Annotated[str, StringConstraints(pattern=HANDLE_PATTERN)]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FileRecord(_Strict):
    drive_id: str
    sha256: str
    size: int = Field(ge=0)
    modified_time: str
    """As Drive says it."""


class Rights(_Strict):
    confirmed_by: str = Field(min_length=1)
    confirmed_at: AwareDatetime
    statement: str


class Entry(_Strict):
    drive_folder_id: str
    drive_folder_name: str
    files: dict[FileName, FileRecord]
    """persona.json, the reference images and the voice clip, by name."""
    rights: Rights
    """For exactly these files: confirmed again when one changes."""


class Manifest(_Strict):
    version: Literal[1] = 1
    personas: dict[Handle, Entry] = {}

    def to_bytes(self) -> bytes:
        ordered = {name: self.personas[name] for name in sorted(self.personas)}
        manifest = self.model_copy(update={"personas": ordered})
        return (manifest.model_dump_json(indent=2) + "\n").encode()


def persona_file_name(handle: str) -> str:
    return f"{handle}.json"
