"""`personas approve-voice`: the owner approves creating one persona's voice on fal."""

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from genai_social.agents.schemas.archetypes import EmbodiedModule
from genai_social.agents.schemas.persona import Persona
from genai_social.db.engine import Sessions
from genai_social.db.media import PostgresMediaJobs
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.voice_approvals import PostgresVoiceApprovals
from genai_social.llm.prices import Units, load_price_book
from genai_social.media.config import ProviderName, load_media_config

logger = logging.getLogger(__name__)

PROVIDER: ProviderName = "fal"
"""The only one that makes voices."""


class CannotApprove(RuntimeError):
    pass


@dataclass(frozen=True)
class Voice:
    persona: Persona
    clip: str
    sha256: str
    price_usd: Decimal


def voice_price(at: datetime) -> Decimal:
    model = load_media_config(PROVIDER).provider.voice
    if model is None:
        raise CannotApprove(f"{PROVIDER} has no voice model in config/media.toml")
    price = load_price_book().cost(f"{PROVIDER}/{model}", Units(requests=1), at)
    return price.usd


async def find_voice(sessions: Sessions, handle: str, assets_dir: Path) -> Voice:
    personas = await PostgresPersonaRepository(sessions).all()
    persona = next((p for p in personas if p.core.handle == handle), None)
    if persona is None:
        raise CannotApprove(
            f"there is no persona {handle!r} in the database: run `personas sync`"
        )
    voice = persona.module.voice
    if not isinstance(persona.module, EmbodiedModule) or not voice or not voice.clip:
        raise CannotApprove(
            f"{handle!r} can't be narrated: only an embodied persona with a voice "
            "clip can"
        )
    path = assets_dir / voice.clip
    if not path.is_file():
        raise CannotApprove(f"there is no file at {path}: run `personas sync`")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return Voice(persona, voice.clip, digest, voice_price(datetime.now(UTC)))


async def approve_voice(
    sessions: Sessions,
    handle: str,
    by: str,
    assets_dir: Path,
    ask: Callable[[str], str],
    say: Callable[[str], None],
) -> bool:
    """False if nothing was approved because the owner didn't confirm. `ask` reads the
    owner's answer."""
    found = await find_voice(sessions, handle, assets_dir)
    jobs = PostgresMediaJobs(sessions)
    persona_id = found.persona.core.id
    if await jobs.voice(PROVIDER, found.sha256):
        say(f"{handle}'s voice already exists: no approval is needed")
        return True
    if await jobs.voice_approved(persona_id, PROVIDER, found.sha256):
        say(f"{handle}'s voice is already approved, and not created yet")
        return True
    say(
        f"Creating @{handle}'s voice on {PROVIDER} is a paid call: about USD "
        f"{found.price_usd}.\nClip: {found.clip} (sha256 {found.sha256[:16]}...)\n"
        "It will be created with the next narrated video. This approval is for this "
        "clip and one paid job."
    )
    if ask(f"Type {handle} to approve, as {by}: ").strip() != handle:
        say("not approved: nothing was changed")
        return False
    at = await PostgresVoiceApprovals(sessions).approve(
        persona_id, PROVIDER, found.sha256, by
    )
    logger.info("voice approved: @%s by %s at %s", handle, by, at.isoformat())
    say(f"approved by {by} on {at:%Y-%m-%d %H:%M %Z}")
    return True


async def list_approvals(sessions: Sessions, say: Callable[[str], None]) -> None:
    approvals = await PostgresVoiceApprovals(sessions).all()
    if not approvals:
        say("no voice has been approved")
    for a in approvals:
        used = f"used by job {a.call_id}" if a.call_id else "not used yet"
        say(
            f"{a.handle}  {a.provider}  clip {a.clip_sha256[:16]}  by {a.approved_by} "
            f"on {a.approved_at:%Y-%m-%d %H:%M %Z}  {used}"
        )
