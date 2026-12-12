"""The media jobs of a run, in its folder (the `MediaJobs` port of media/jobs.py).

A spawn candidate isn't a row in `agent.personas`, so its jobs can't be in
`agent.media_jobs` (which points at one). The rules are the same: a job is saved before it
is sent, and one that may have been sent is never sent again. Voice approvals follow
ADR 0020: `approve_voice` is called only by `spawn approve-voice`, typed by the owner.
"""

import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from genai_social.media.jobs import MediaJob


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return None


def _write(path: Path, data: object) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    os.replace(temporary, path)


def _encode(job: MediaJob) -> dict[str, Any]:
    data = asdict(job)
    data["call_id"] = str(job.call_id)
    data["persona_id"] = str(job.persona_id)
    data["started_at"] = job.started_at.isoformat()
    data["reported_usd"] = None if job.reported_usd is None else str(job.reported_usd)
    return data


def _decode(data: dict[str, Any]) -> MediaJob:
    reported = data["reported_usd"]
    return MediaJob(
        **{
            **data,
            "call_id": UUID(data["call_id"]),
            "persona_id": UUID(data["persona_id"]),
            "started_at": datetime.fromisoformat(data["started_at"]),
            "reported_usd": None if reported is None else Decimal(reported),
        }
    )


class FileMediaJobs:
    def __init__(self, folder: Path) -> None:
        self._jobs = folder / "jobs.json"
        self._voices = folder / "voices.json"
        self._approvals = folder / "approvals.json"
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    async def latest(self, key: str) -> MediaJob | None:
        jobs = [_decode(d) for d in (_read(self._jobs) or {}).values()]
        found = [j for j in jobs if j.key == key]
        return max(found, key=lambda j: (j.started_at, str(j.call_id)), default=None)

    async def save(self, job: MediaJob) -> None:
        jobs = _read(self._jobs) or {}
        jobs[str(job.call_id)] = _encode(job)
        _write(self._jobs, jobs)

    async def voice(self, provider: str, clip_sha256: str) -> str | None:
        found = (_read(self._voices) or {}).get(f"{provider}/{clip_sha256}")
        return found if isinstance(found, str) else None

    async def save_voice(self, provider: str, clip_sha256: str, voice_id: str) -> None:
        voices = _read(self._voices) or {}
        voices[f"{provider}/{clip_sha256}"] = voice_id
        _write(self._voices, voices)

    async def voice_approved(
        self, persona_id: UUID, provider: str, clip_sha256: str
    ) -> bool:
        return any(
            _matches(a, persona_id, provider, clip_sha256) and a["call_id"] is None
            for a in _read(self._approvals) or []
        )

    async def claim_voice_approval(
        self, persona_id: UUID, provider: str, clip_sha256: str, call_id: UUID
    ) -> bool:
        approvals: list[dict[str, Any]] = _read(self._approvals) or []
        for approval in approvals:
            if _matches(approval, persona_id, provider, clip_sha256) and approval[
                "call_id"
            ] in (None, str(call_id)):
                approval["call_id"] = str(call_id)
                _write(self._approvals, approvals)
                return True
        return False


def _matches(
    approval: dict[str, Any], persona_id: UUID, provider: str, clip_sha256: str
) -> bool:
    return (
        approval["persona_id"] == str(persona_id)
        and approval["provider"] == provider
        and approval["clip_sha256"] == clip_sha256
    )


def approve_voice(
    folder: Path, persona_id: UUID, provider: str, clip_sha256: str, by: str
) -> None:
    """Only `spawn approve-voice` calls this, after the owner typed the handle. One
    approval pays for one voice job for this exact clip."""
    path = folder / "approvals.json"
    approvals: list[dict[str, Any]] = _read(path) or []
    approvals.append(
        {
            "persona_id": str(persona_id),
            "provider": provider,
            "clip_sha256": clip_sha256,
            "by": by,
            "at": datetime.now(UTC).isoformat(),
            "call_id": None,
        }
    )
    _write(path, approvals)
