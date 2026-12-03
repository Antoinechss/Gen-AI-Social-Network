"""Read every persona folder in Drive and check it. Changes nothing."""

import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path, PurePosixPath

from pydantic import ValidationError

from genai_social.agents.media_limits import VideoLimits
from genai_social.agents.reasoning.added_prompt import added_prompt
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.schemas.archetypes import EmbodiedModule, FacelessModule
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.media.fal import MAX_BODY_BYTES
from genai_social.media.frames import FileInfo
from genai_social.media.storage import extension_of
from genai_social.personas.drive import Drive, DriveError, DriveFile
from genai_social.personas.manifest import PERSONA_FILE, FileRecord, sha256

VOICE_FILES = ("voice.mp3", "voice.wav")
AVATAR_FILE = "avatar.png"
"""Optional: the agent's square avatar. Without it, one is cropped from its images."""
VOICE_SECONDS = (5.0, 30.0)
MAX_JSON_BYTES = 1_000_000
MAX_ASSET_BYTES = 20_000_000
RESERVED_HANDLES = {"manifest"}
"""It would overwrite manifest.json."""
IMAGE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_. -]*\.png")

Probe = Callable[[Path], FileInfo]


@dataclass
class Candidate:
    """One persona folder, and everything found out about it."""

    folder_name: str
    folder_id: str
    persona: Persona | None = None
    json_bytes: bytes = b""
    files: dict[str, FileRecord] = field(default_factory=dict)
    details: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def handle(self) -> str | None:
        return self.persona.core.handle if self.persona else None

    @property
    def ok(self) -> bool:
        return self.persona is not None and not self.errors


@dataclass(frozen=True)
class Limits:
    video: VideoLimits
    daily_budget_eur: Decimal
    """The global daily cap."""


async def read_folders(
    drive: Drive, root_id: str, work: Path, limits: Limits, probe: Probe
) -> list[Candidate]:
    """`work` is an empty folder for the downloads. Raises DriveError if the list of
    folders can't be read; a problem with one persona is reported on it."""
    folders = [f for f in await drive.children(root_id) if f.is_folder]
    candidates = []
    for number, folder in enumerate(folders):
        candidate = Candidate(folder.name, folder.id)
        into = work / str(number)
        into.mkdir()
        try:
            await _check(drive, candidate, into, limits, probe)
        except DriveError as exc:
            candidate.errors.append(str(exc))
        candidates.append(candidate)
    _check_duplicates(candidates)
    return candidates


async def _check(
    drive: Drive, candidate: Candidate, into: Path, limits: Limits, probe: Probe
) -> None:
    listed = await drive.children(candidate.folder_id)
    counts = Counter(f.name for f in listed if not f.is_folder)
    files = {f.name: f for f in listed if not f.is_folder}

    if PERSONA_FILE not in files:
        candidate.errors.append(f"no {PERSONA_FILE}")
        return
    if counts[PERSONA_FILE] > 1:
        candidate.errors.append(f"several files are called {PERSONA_FILE}")
        return
    path = into / PERSONA_FILE
    await drive.download(files[PERSONA_FILE].id, path, max_bytes=MAX_JSON_BYTES)
    candidate.json_bytes = path.read_bytes()
    try:
        persona = Persona.model_validate_json(candidate.json_bytes)
    except ValidationError as exc:
        candidate.errors += [
            f"schema: {'.'.join(map(str, e['loc'])) or 'persona'}: {e['msg']}"
            for e in exc.errors(include_input=False, include_url=False)
        ]
        return
    candidate.persona = persona
    candidate.files[PERSONA_FILE] = _record(files[PERSONA_FILE], candidate.json_bytes)
    candidate.details.append("schema: valid")
    if persona.core.handle in RESERVED_HANDLES:
        candidate.errors.append(f"the handle {persona.core.handle!r} is reserved")

    _check_prompt(candidate, persona, limits.video)
    _check_budget(candidate, persona, limits.daily_budget_eur)
    used = {PERSONA_FILE}
    used |= await _check_images(drive, candidate, persona, files, counts, into, probe)
    used |= await _check_voice(drive, candidate, persona, files, counts, into, probe)
    used |= await _check_avatar(drive, candidate, files, counts, into, probe, used)
    if unused := sorted(set(counts) - used):
        candidate.warnings.append(
            f"not imported: {', '.join(repr(name) for name in unused)}"
        )


def _record(file: DriveFile, data: bytes) -> FileRecord:
    return FileRecord(
        drive_id=file.id,
        sha256=sha256(data),
        size=len(data),
        modified_time=file.modified_time,
    )


def _check_prompt(candidate: Candidate, persona: Persona, video: VideoLimits) -> None:
    length, most = len(added_prompt(persona)), video.max_added_chars
    line = f"added prompt: {length} of {most} characters"
    if length <= most:
        candidate.details.append(f"{line} ({most - length} to spare)")
        return
    candidate.details.append(f"{line}: shorten by {length - most}")
    candidate.errors.append(
        f"its look adds {length} characters to each generation prompt, but at most "
        f"{most} fit: shorten it by {length - most}"
    )


def _check_budget(candidate: Candidate, persona: Persona, cap: Decimal) -> None:
    budget = Decimal(str(persona.core.daily_budget_eur))
    if budget > cap:
        candidate.warnings.append(
            f"daily_budget_eur {budget} is above the global daily cap of {cap} EUR, "
            "which still applies"
        )


async def _fetch(
    drive: Drive,
    candidate: Candidate,
    file: DriveFile,
    into: Path,
) -> Path:
    path = into / file.name
    await drive.download(file.id, path, max_bytes=MAX_ASSET_BYTES)
    candidate.files[file.name] = _record(file, path.read_bytes())
    return path


async def _check_images(
    drive: Drive,
    candidate: Candidate,
    persona: Persona,
    files: dict[str, DriveFile],
    counts: Counter[str],
    into: Path,
    probe: Probe,
) -> set[str]:
    """The names it used: an embodied persona's reference images, or a faceless one's
    style images."""
    module = persona.module
    if isinstance(module, EmbodiedModule):
        listed = list(module.reference_images)
    elif isinstance(module, FacelessModule):
        listed = list(module.style_reference_images)
    else:
        return set()
    folder = ASSETS_ROOT / persona.core.handle
    names: list[str] = []
    for reference in listed:
        path = PurePosixPath(reference)
        if path.parent != folder or not IMAGE_NAME.fullmatch(path.name):
            candidate.errors.append(
                f"{reference!r} must be a .png file directly in {folder}/"
            )
        else:
            names.append(path.name)
    if len(set(names)) != len(names):
        candidate.errors.append("a reference image is listed twice")
    used: set[str] = set()
    sizes = 0
    for name in dict.fromkeys(names):
        if name not in files:
            candidate.errors.append(f"{name!r} is in the JSON but not in the folder")
            continue
        used.add(name)
        if counts[name] > 1:
            candidate.errors.append(f"several files are called {name!r}")
            continue
        image = await _fetch(drive, candidate, files[name], into)
        size = image.stat().st_size
        sizes += math.ceil(size / 3) * 4  # sent in base64
        info = _describe(probe, image)
        if extension_of(image) != "png" or info is None or not info.width:
            candidate.errors.append(f"{name!r} isn't a readable PNG image")
            continue
        candidate.details.append(
            f"image {name}: {info.width}x{info.height}, {size / 1_000_000:.2f} MB"
        )
    if sizes > MAX_BODY_BYTES:
        candidate.errors.append("the reference images are too large to send together")
    return used


async def _check_voice(
    drive: Drive,
    candidate: Candidate,
    persona: Persona,
    files: dict[str, DriveFile],
    counts: Counter[str],
    into: Path,
    probe: Probe,
) -> set[str]:
    voice = persona.module.voice
    present = [name for name in VOICE_FILES if name in files]
    if voice is None:
        return set()  # a faceless persona without a voice
    embodied = isinstance(persona.module, EmbodiedModule)
    if len(present) > 1 or any(counts[name] > 1 for name in present):
        candidate.errors.append("keep only one voice file")
        return set(present)
    if not present:
        silent = ": its videos will have no narration" if embodied else ""
        candidate.warnings.append(f"no {' or '.join(VOICE_FILES)}{silent}")
        return set()
    [name] = present
    # `sync` points the persona at this file, whatever module.voice.clip says.
    if not embodied:
        candidate.details.append(
            "narration: embodied personas, with the provider's voice; the others, with "
            "text to speech once a tts model is set in config/media.toml"
        )
    path = await _fetch(drive, candidate, files[name], into)
    info = _describe(probe, path)
    kind = name.rsplit(".", 1)[1]
    if (
        info is None
        or not info.has_audio
        or info.duration_s is None
        or kind not in info.format_name.split(",")
    ):
        candidate.errors.append(f"{name} isn't a readable {kind} recording")
        return {name}
    low, high = VOICE_SECONDS
    candidate.details.append(f"voice {name}: {info.duration_s:.1f} s")
    if not low <= info.duration_s <= high:
        candidate.errors.append(
            f"the voice lasts {info.duration_s:.1f} s: it must last {low:g} to "
            f"{high:g} s"
        )
    return {name}


async def _check_avatar(
    drive: Drive,
    candidate: Candidate,
    files: dict[str, DriveFile],
    counts: Counter[str],
    into: Path,
    probe: Probe,
    used: set[str],
) -> set[str]:
    if AVATAR_FILE not in files:
        return set()
    if counts[AVATAR_FILE] > 1:
        candidate.errors.append(f"several files are called {AVATAR_FILE!r}")
        return {AVATAR_FILE}
    # It may also be one of the persona's images, already fetched.
    path = (
        into / AVATAR_FILE
        if AVATAR_FILE in used
        else await _fetch(drive, candidate, files[AVATAR_FILE], into)
    )
    info = _describe(probe, path)
    if extension_of(path) != "png" or info is None or not info.width or not info.height:
        candidate.errors.append(f"{AVATAR_FILE!r} isn't a readable PNG image")
        return {AVATAR_FILE}
    candidate.details.append(f"avatar {AVATAR_FILE}: {info.width}x{info.height}")
    if info.width != info.height:
        candidate.warnings.append(f"{AVATAR_FILE} isn't square: its center is used")
    return {AVATAR_FILE}


def _describe(probe: Probe, path: Path) -> FileInfo | None:
    try:
        return probe(path)
    except StepFailed:
        return None


def _check_duplicates(candidates: list[Candidate]) -> None:
    found = [(c, c.persona.core) for c in candidates if c.persona]
    handles = Counter(core.handle for _, core in found)
    ids = Counter(core.id for _, core in found)
    for candidate, core in found:
        if handles[core.handle] > 1:
            candidate.errors.append("another folder has the same handle")
        if ids[core.id] > 1:
            candidate.errors.append("another folder has the same id")
