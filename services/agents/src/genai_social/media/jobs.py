"""The paid jobs sent to media providers, saved so that a retry never pays twice."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID

JobKind = Literal["image", "video", "voice", "speech", "music"]
"""'speech' is only on jobs from before text to speech was removed (ADR 0028)."""
JobStatus = Literal["sending", "sent", "generated", "stored", "failed", "moderated"]


@dataclass(frozen=True)
class MediaJob:
    call_id: UUID
    """Also its id in the cost ledger, which has its cost."""
    key: str
    """What the job is for. A retry of the same work has the same key."""
    persona_id: UUID
    provider: str
    model: str
    kind: JobKind
    started_at: datetime
    status: JobStatus = "sending"
    """sending: saved, but we don't know yet if the provider got it. sent: it did.
    generated: `output` is known. stored: our copy is saved. failed and moderated are
    final: see `error` and `can_retry`."""
    ref: Mapping[str, str] = field(default_factory=dict)
    """How to find the job at the provider."""
    output: str | None = None
    """The provider's temporary URL, or the voice id. Never stored with a post."""
    reported_usd: Decimal | None = None
    media_uri: str | None = None
    """Our own URI."""
    error: str | None = None
    can_retry: bool = False
    """For failed jobs: whether a new job may replace it."""


class MediaJobs(Protocol):
    async def latest(self, key: str) -> MediaJob | None:
        """The most recent job with this key."""
        ...

    async def save(self, job: MediaJob) -> None:
        """Insert or replace the job with this call_id."""
        ...

    async def voice(self, provider: str, clip_sha256: str) -> str | None:
        """The provider's id for a voice made from this exact clip, if it's known."""
        ...

    async def save_voice(
        self, provider: str, clip_sha256: str, voice_id: str
    ) -> None: ...

    async def voice_approved(
        self, persona_id: UUID, provider: str, clip_sha256: str
    ) -> bool:
        """Whether the owner approved creating this persona's voice from this exact
        clip, and no paid job has used the approval. There is no way to approve here:
        only an admin command does (db/voice_approvals.py)."""
        ...

    async def claim_voice_approval(
        self, persona_id: UUID, provider: str, clip_sha256: str, call_id: UUID
    ) -> bool:
        """Use the approval for the job about to be sent; False if there is none.
        Atomic. It can be used again only if that job fails without being billed and
        can be retried."""
        ...
