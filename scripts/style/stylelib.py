"""Shared helpers of the house-style LoRA scripts (docs/runbooks/style-lora.md).

Standard library only: no new dependency. Pillow and fal-client are optional extras
(`uv run --no-project --with pillow --with fal-client python scripts/style/<script>.py`).

Rules these scripts keep, from CLAUDE.md:
- A key is only read from the environment, never from a .env file, and never printed.
- Nothing paid happens without `--paid`. Without it every script is a dry run that prints
  what it would send and what that costs at most.
- A paid job is saved in the run's ledger BEFORE it is sent and is never sent again if it
  may have been sent. Only a failure that was surely not billed (a 429/503/5xx answer
  to the submit) may be sent again.
- Only files from fal's CDN are downloaded, and the key is never sent to them.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

TRIGGER = "gnl-style"
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")
MIN_SHORT_SIDE = 1024
STYLE_DIR = "_style"
"""Where the scripts keep their files inside the dataset folder: never zipped."""

# --- fal models and prices ---------------------------------------------------------------
# Read on fal's own pages on 2026-12-12 (docs/plans/style-lora.md). Not yet confirmed by the
# owner: nothing here goes in config/media.toml or config/prices.toml until they do.
TRAINER = "blackforestlabs/flux-3/klein/base/trainer"
TRAIN_USD_PER_STEP = Decimal("0.0043")
TRAIN_MIN_STEPS = 100
TRAIN_MAX_STEPS = 10_000
TEXT_TO_IMAGE_LORA = "blackforestlabs/flux-3/klein/base/text-to-image/lora"
KLEIN_USD_PER_IMAGE_1K = Decimal("0.035")
KLING_IMAGE = "fal-ai/kling-image/o3/text-to-image"
KLING_USD_PER_IMAGE = Decimal("0.028")

QUEUE_HOST = "queue.fal.run"
REFS = ("status_url", "response_url", "cancel_url")
NOT_ACCEPTED = (429, 503)
"""Answers to a submit that mean the job was not queued: it can be sent again."""
OUTPUT_HOSTS = ("fal.media",)
MAX_DOWNLOAD_MB = 300
POLL_INTERVAL_S = 5
RUNS_DIR = ".style-runs"

# --- The brief's prompt template (docs/design brief v1, 2026-12-08) ----------------------
# The same words as Session 1's [style.house] in config/spawn.toml.
TEMPLATE = (
    "Stylized 3D animated film still, hand-painted texture, visible brush and print grain "
    "in the shading, subtle ink linework on edges, graphic directional lighting with crisp "
    "shadows, muted palette with [accent] accents, grounded slightly stylized proportions, "
    "normal-sized eyes, [character], [action], [setting], candid off-centre framing, "
    "[shot_size]."
)
NEGATIVE = (
    "glossy, plastic skin, airbrushed, big round eyes, chibi, cute, baby face, toothy grin, "
    "bokeh, golden hour glow, oversaturated, centred portrait, symmetrical face, "
    "photorealistic, 3D render look, text, logo, watermark"
)
FICTIONAL_PERSON = "fictional person, must not resemble any real, identifiable person"
"""ADR 0014: in every prompt that generates a character."""


def fill_template(template: str, values: dict[str, str]) -> str:
    prompt = template
    for name, value in values.items():
        prompt = prompt.replace(f"[{name}]", value)
    return prompt


class StyleError(Exception):
    """A problem the person running the script can fix. Its text is safe to print."""


class MaybeSent(StyleError):
    """A job may have reached fal. It is never sent again by itself."""


# --- Images ------------------------------------------------------------------------------


@dataclass(frozen=True)
class ImageInfo:
    kind: str  # "png" or "jpeg"
    width: int
    height: int

    @property
    def short_side(self) -> int:
        return min(self.width, self.height)


_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def read_image_info(path: Path) -> ImageInfo:
    """Format and size from the file's own bytes (not its extension)."""
    try:
        with path.open("rb") as file:
            head = file.read(32)
            if head.startswith(b"\x89PNG\r\n\x1a\n") and head[12:16] == b"IHDR":
                width, height = struct.unpack(">II", head[16:24])
                return ImageInfo("png", width, height)
            if head.startswith(b"\xff\xd8"):
                file.seek(2)
                return _jpeg_info(file)
    except OSError as exc:
        raise StyleError(f"can't read the file ({type(exc).__name__})") from None
    raise StyleError("not a PNG or JPEG file")


def _jpeg_info(file: Any) -> ImageInfo:
    while True:
        byte = file.read(1)
        if not byte:
            break
        if byte != b"\xff":
            continue
        marker = file.read(1)
        while marker == b"\xff":  # fill bytes
            marker = file.read(1)
        if not marker:
            break
        code = marker[0]
        if code in (0x00, 0x01) or 0xD0 <= code <= 0xD8:
            continue
        length_bytes = file.read(2)
        if len(length_bytes) < 2:
            break
        (length,) = struct.unpack(">H", length_bytes)
        if code in _SOF:
            data = file.read(5)
            if len(data) < 5:
                break
            _precision, height, width = struct.unpack(">BHH", data)
            return ImageInfo("jpeg", width, height)
        file.seek(length - 2, os.SEEK_CUR)
    raise StyleError("a JPEG with no readable size")


def is_ignored(name: str) -> bool:
    return name.startswith((".", "_"))


def list_images(folder: Path) -> list[Path]:
    """The dataset's images (top level only), sorted by name."""
    if not folder.is_dir():
        raise StyleError(f"{folder} is not a folder")
    return sorted(
        p
        for p in folder.iterdir()
        if p.is_file() and not is_ignored(p.name) and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def caption_path(image: Path) -> Path:
    return image.with_suffix(".txt")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def captions_digest(folder: Path) -> str:
    """What the owner approved: every image (by content) with its caption (by text)."""
    digest = hashlib.sha256()
    for image in list_images(folder):
        caption = caption_path(image)
        text = caption.read_text(encoding="utf-8").strip() if caption.exists() else ""
        digest.update(f"{image.name}\0{sha256_file(image)}\0{text}\n".encode())
    return digest.hexdigest()


def approval_path(folder: Path) -> Path:
    return folder / STYLE_DIR / "approved.json"


# --- Keys and money ----------------------------------------------------------------------


def require_key(name: str) -> str:
    """A key from the environment only. The error never says more than its name."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise StyleError(
            f"{name} isn't set in your environment (these scripts never read .env files): "
            f"export it in this terminal, then run again"
        )
    return value


def usd(amount: Decimal) -> str:
    places = "0.01" if amount >= Decimal("0.01") or amount == 0 else "0.0001"
    return f"USD {amount.quantize(Decimal(places))}"


def need_paid(paid: bool, what: str, worst_case: Decimal) -> bool:
    """Dry run unless --paid. Prints the worst case either way."""
    print(f"{what}: at most {usd(worst_case)}")
    if not paid:
        print("Dry run: nothing was sent. Add --paid after the owner approved this cost.")
    return paid


# --- fal's queue, with a ledger ----------------------------------------------------------


class Ledger:
    """One JSON file per run. A job is written before it is sent."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._jobs: dict[str, dict[str, Any]] = {}
        if path.exists():
            self._jobs = json.loads(path.read_text(encoding="utf-8"))

    def get(self, job_id: str) -> dict[str, Any]:
        return dict(self._jobs.get(job_id, {}))

    def put(self, job_id: str, **fields: Any) -> dict[str, Any]:
        self._jobs.setdefault(job_id, {}).update(fields)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self._jobs, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(temporary, self.path)
        return dict(self._jobs[job_id])

    def all(self) -> dict[str, dict[str, Any]]:
        return {key: dict(value) for key, value in self._jobs.items()}


@dataclass(frozen=True)
class Answer:
    status: int
    data: dict[str, Any]
    headers: dict[str, str]


def http(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    body: Any = None,
    timeout: float = 120,
) -> Answer:
    """One HTTP call. Raises MaybeSent-style `NoAnswer` only through its caller: here a
    problem reaching the server is a `ConnectionError` with no details (they can quote the
    request)."""
    payload = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=payload, method=method)
    for name, value in headers.items():
        request.add_header(name, value)
    if payload is not None:
        request.add_header("Content-Type", "application/json")
    failed = False
    status, raw, received = 0, b"", {}
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            status, raw, received = response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        status, raw, received = exc.code, exc.read(), dict(exc.headers)
    except (urllib.error.URLError, TimeoutError, OSError):
        failed = True
    if failed:  # raised outside the except block: the original isn't attached
        raise ConnectionError("no answer")
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    return Answer(status, data if isinstance(data, dict) else {}, received)


def error_types(data: dict[str, Any]) -> str:
    """An error's types, never its messages: they can quote the request."""
    found: list[str] = []
    detail = data.get("detail")
    if isinstance(detail, list):
        found += [str(e.get("type")) for e in detail if isinstance(e, dict) and e.get("type")]
    if isinstance(error := data.get("error"), dict) and error.get("type"):
        found.append(str(error["type"]))
    if data.get("error_type"):
        found.append(str(data["error_type"]))
    return ", ".join(dict.fromkeys(t[:60] for t in found))


def is_fal_url(url: str, hosts: tuple[str, ...]) -> bool:
    parts = urlparse(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in hosts)


class FalQueue:
    """fal's queue API for the jobs of one run, saved in a ledger."""

    def __init__(self, ledger: Ledger, key: str) -> None:
        self._ledger = ledger
        self._key = key

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        return {"Authorization": f"Key {self._key}", **(extra or {})}

    def submit(
        self,
        job_id: str,
        model: str,
        body: dict[str, Any],
        *,
        extra_headers: dict[str, str] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        record = self._ledger.get(job_id)
        state = record.get("state")
        if state in ("sent", "done"):
            return record  # never sent twice
        if state == "sending":
            raise MaybeSent(
                f"job {job_id} may have been sent (it was saved as 'sending'). Look for it "
                f"on fal's dashboard before doing anything; it is never sent again by itself"
            )
        if state == "rejected":
            raise StyleError(f"job {job_id} was rejected earlier ({record.get('error', '?')})")
        self._ledger.put(job_id, state="sending", model=model, **(meta or {}))
        try:
            answer = http(
                "POST",
                f"https://{QUEUE_HOST}/{model}",
                headers=self._headers(extra_headers),
                body=body,
            )
        except ConnectionError:
            raise MaybeSent(f"no answer to job {job_id}: it may have been sent") from None
        if answer.status in NOT_ACCEPTED or answer.status >= 500:
            self._ledger.put(job_id, state="not_sent", error=f"HTTP {answer.status}")
            raise StyleError(f"fal didn't queue job {job_id} (HTTP {answer.status}); run again")
        if 400 <= answer.status < 500:
            types = error_types(answer.data)
            self._ledger.put(job_id, state="rejected", error=f"HTTP {answer.status} {types}")
            raise StyleError(f"fal rejected job {job_id}: HTTP {answer.status} {types}".strip())
        refs = {name: answer.data.get(name) for name in ("request_id", *REFS)}
        if answer.status != 200 or not all(isinstance(v, str) for v in refs.values()):
            raise MaybeSent(f"unexpected answer to job {job_id} (HTTP {answer.status})")
        if not all(is_fal_url(str(refs[name]), (QUEUE_HOST,)) for name in REFS):
            raise MaybeSent(f"job {job_id}: its URLs aren't on fal's queue")  # they'd get our key
        return self._ledger.put(job_id, state="sent", **refs)

    def wait(self, job_ids: list[str], *, timeout_s: float = 2400) -> dict[str, dict[str, Any]]:
        """Polls every sent job until done. Returns each job's result."""
        deadline = time.monotonic() + timeout_s
        results: dict[str, dict[str, Any]] = {}
        pending = [j for j in job_ids if self._ledger.get(j).get("state") != "done"]
        for job_id in job_ids:
            if job_id not in pending:
                results[job_id] = self._ledger.get(job_id)["result"]
        while pending:
            if time.monotonic() > deadline:
                raise StyleError(
                    f"{len(pending)} job(s) still running after {int(timeout_s)} s. They may "
                    f"be billed: look at fal's dashboard; run again with --resume to keep waiting"
                )
            for job_id in list(pending):
                result = self._poll(job_id)
                if result is not None:
                    results[job_id] = result
                    pending.remove(job_id)
            if pending:
                time.sleep(POLL_INTERVAL_S)
        return results

    def _poll(self, job_id: str) -> dict[str, Any] | None:
        record = self._ledger.get(job_id)
        try:
            status = http("GET", record["status_url"], headers=self._headers())
        except ConnectionError:
            return None  # a problem reaching fal is not a failed job
        state = status.data.get("status")
        if status.status == 404:
            raise StyleError(f"fal doesn't have job {job_id} any more: it may have been billed")
        if status.status not in (200, 202) or state != "COMPLETED":
            return None
        try:
            result = http("GET", record["response_url"], headers=self._headers())
        except ConnectionError:
            return None
        if result.status == 400:
            return None  # "still in progress"
        units = result.headers.get("x-fal-billable-units")
        if result.status == 200:
            self._ledger.put(job_id, state="done", result=result.data, billable_units=units)
            return result.data
        if result.status >= 500 and not result.data.get("error"):
            return None  # a problem reaching the result, not a failed job
        types = error_types(result.data)
        self._ledger.put(job_id, state="failed", error=f"HTTP {result.status} {types}")
        raise StyleError(f"job {job_id} failed: HTTP {result.status} {types}".strip())


def download(url: str, destination: Path, key_hint: str = "") -> None:
    """Only from fal's CDN, over https, and never with our key."""
    if not is_fal_url(url, OUTPUT_HOSTS):
        raise StyleError("fal returned a file that isn't on its CDN: not downloaded")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    limit = MAX_DOWNLOAD_MB * 1_000_000
    failed = False
    size = 0
    try:
        with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310
            with temporary.open("wb") as out:
                for chunk in iter(lambda: response.read(1 << 20), b""):
                    size += len(chunk)
                    if size > limit:
                        break
                    out.write(chunk)
    except (urllib.error.URLError, TimeoutError, OSError):
        failed = True
    if failed or size > limit:
        temporary.unlink(missing_ok=True)
        raise StyleError("couldn't download a file from fal's CDN")
    os.replace(temporary, destination)


def new_run_dir(root: Path, label: str) -> Path:
    return root / RUNS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{label}"


def out(message: str = "") -> None:
    print(message)
    sys.stdout.flush()
