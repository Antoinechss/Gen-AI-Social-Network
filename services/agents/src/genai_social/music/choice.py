"""Which bank track a video gets (ADR 0057): code decides, never a model.

None the genial used in its last `own_recent` videos, none any genial used in the last
`others_recent`. The plan asks for a mood and an energy: a track of both first, then the
nearest energy in the same mood, then the closest mood (`[bank.closest]`), nearest energy first.
When every mood is used up, the rules are relaxed rather than failing: first the others'
memory, then the genial's own, so a video always gets the track used longest ago.
"""

import hashlib
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from genai_social.music.bank import BankTrack, energy_of
from genai_social.music.config import Bank, nearest_energies


@dataclass(frozen=True)
class BankUsed:
    """A video that used a bank track."""

    track_id: UUID
    persona_id: UUID
    created_at: datetime


@dataclass(frozen=True)
class Choice:
    track: BankTrack
    mood: str
    """The mood of the track that was taken (not always the one asked for)."""
    energy: str = ""
    """Its energy (not always the one asked for)."""
    note: str = ""
    """What was relaxed, when anything was."""


def _tie(work_key: str, track: BankTrack) -> str:
    return hashlib.sha256(f"{work_key}/{track.id}".encode()).hexdigest()


def choose(
    tracks: Sequence[BankTrack],
    uses: Sequence[BankUsed],
    *,
    persona_id: UUID,
    mood: str,
    work_key: str,
    config: Bank,
    skip: Collection[UUID] = (),
    energy: str | None = None,
) -> Choice | None:
    """The track for this video, or None when the bank has none (or only `skip`ped ones).
    `uses` are all videos' uses, in any order; the same `work_key` gets the same answer.
    Without an `energy` (the intro, a plan from before), every energy is as good."""
    ordered = sorted(uses, key=lambda u: u.created_at, reverse=True)
    own_recent = {
        u.track_id
        for u in [u for u in ordered if u.persona_id == persona_id][: config.own_recent]
    }
    others_recent = {u.track_id for u in ordered[: config.others_recent]}
    last_used: dict[UUID, datetime] = {}
    for use in ordered:
        last_used.setdefault(use.track_id, use.created_at)
    usable = [t for t in tracks if t.id not in skip]
    energies: dict[UUID, str] = {t.id: energy_of(t, config) for t in usable}
    levels: tuple[str | None, ...] = nearest_energies(energy) if energy else (None,)
    steps = (
        (own_recent | others_recent, ""),
        (own_recent, "relaxed: the others' last videos' tracks are allowed"),
        (set[UUID](), "relaxed: the genial's own recent tracks are allowed"),
    )
    for avoid, note in steps:
        for asked, level in ((m, e) for m in config.order(mood) for e in levels):
            free = [
                t
                for t in usable
                if t.mood == asked
                and t.id not in avoid
                and level in (None, energies[t.id])
            ]
            if free:
                # The one used longest ago (never used first); the work key breaks ties.
                best = min(
                    free,
                    key=lambda t: (
                        t.id in last_used,
                        last_used[t.id].timestamp() if t.id in last_used else 0.0,
                        _tie(work_key, t),
                    ),
                )
                said = [note] if note else []
                if asked != mood:
                    said.append(f"no free {mood} track: a {asked} one")
                if level is not None and level != energy:
                    said.append(f"no free {energy} {asked} track: a {level} one")
                return Choice(
                    best, asked, note="; ".join(said), energy=energies[best.id]
                )
    return None
