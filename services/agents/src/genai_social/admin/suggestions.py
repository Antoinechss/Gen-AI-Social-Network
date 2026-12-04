"""Spawning a genial (docs/plans/spawn-a-genial.md): what people suggested, for the owner
to check, approve, reject or link to the genial made from it. Nothing here spends or
creates anything: the team makes a genial as always, then links it.

Suggestions are what strangers typed: they are shown, never interpreted."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID, uuid4

from sqlalchemy import func, select, update

from genai_social.admin.moderation import (
    MAX_REASON_CHARS,
    ModerationError,
    NotAllowed,
    ReasonRequired,
)
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.api_tables import (
    ModerationDecisionRow,
    ReportRow,
    SuggestionRow,
    SuggestionVoteRow,
    UserRow,
)
from genai_social.db.engine import Sessions

SuggestionAction = Literal["list", "approve", "reject", "spawn"]
FROM: dict[str, tuple[str, ...]] = {
    "list": ("in_review",),
    "approve": ("listed", "in_review"),
    "reject": ("listed", "in_review", "approved"),
    "spawn": ("approved",),
}
"""The statuses each action starts from."""
CHECKLIST = (
    "Not a real person, nor based on one",
    "No real brand or trademark",
    "Clearly an adult",
)
"""Ticked before an approval."""
ORDER = ("in_review", "listed", "approved", "spawned", "rejected")


@dataclass(frozen=True)
class Idea:
    id: UUID
    name: str
    concept: str
    niche: str
    city: str | None
    author: str
    status: str
    votes: int
    categories: tuple[str, ...]
    reports: tuple[str, ...]
    """Open reports: each reason, with what the person added."""
    created_at: datetime
    genial: str | None
    rejection_reason: str | None

    @property
    def actions(self) -> tuple[str, ...]:
        return tuple(a for a, states in FROM.items() if self.status in states)


class SuggestionStore(Protocol):
    async def ideas(self) -> list[Idea]: ...

    async def genials(self) -> list[str]:
        """Handles a spawned suggestion can be linked to."""
        ...

    async def decide(
        self,
        suggestion_id: UUID,
        action: SuggestionAction,
        reason: str,
        handle: str,
        checked: int,
        by: str,
        now: datetime,
    ) -> None: ...


class PostgresSuggestionStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def ideas(self) -> list[Idea]:
        votes = (
            select(func.count())
            .select_from(SuggestionVoteRow)
            .where(SuggestionVoteRow.suggestion_id == SuggestionRow.id)
            .correlate(SuggestionRow)
            .scalar_subquery()
        )
        query = (
            select(SuggestionRow, UserRow.username, votes, PersonaRow.handle)
            .join(UserRow, UserRow.id == SuggestionRow.user_id)
            .outerjoin(PersonaRow, PersonaRow.id == SuggestionRow.persona_id)
            .order_by(votes.desc(), SuggestionRow.created_at)
        )
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
            reports: dict[UUID, list[str]] = {}
            for report in await session.scalars(
                select(ReportRow)
                .where(
                    ReportRow.target_type == "suggestion",
                    ReportRow.status == "received",
                )
                .order_by(ReportRow.created_at)
            ):
                said = f": “{report.details}”" if report.details else ""
                reports.setdefault(report.target_id, []).append(report.reason + said)
        found = [
            Idea(
                id=row.id,
                name=row.name,
                concept=row.concept,
                niche=row.niche,
                city=row.city,
                author=author,
                status=row.status,
                votes=count,
                categories=tuple(row.categories),
                reports=tuple(reports.get(row.id, ())),
                created_at=row.created_at,
                genial=handle,
                rejection_reason=row.rejection_reason,
            )
            for row, author, count, handle in rows
        ]
        # Reported ones first, then by status; within each, most votes first.
        return sorted(found, key=lambda i: (not i.reports, ORDER.index(i.status)))

    async def genials(self) -> list[str]:
        linked = select(SuggestionRow.persona_id).where(
            SuggestionRow.persona_id.is_not(None)
        )
        query = (
            select(PersonaRow.handle)
            .where(PersonaRow.id.not_in(linked))
            .order_by(PersonaRow.handle)
        )
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def decide(
        self,
        suggestion_id: UUID,
        action: SuggestionAction,
        reason: str,
        handle: str,
        checked: int,
        by: str,
        now: datetime,
    ) -> None:
        reason = reason.strip()
        if action == "reject" and not reason:
            raise ReasonRequired("A rejection needs a reason: its author reads it.")
        if len(reason) > MAX_REASON_CHARS:
            raise ReasonRequired(
                f"Keep the reason under {MAX_REASON_CHARS} characters."
            )
        if action == "approve" and checked < len(CHECKLIST):
            raise NotAllowed("Tick the whole checklist to approve.")
        async with self._sessions.begin() as session:
            row = await session.get(SuggestionRow, suggestion_id, with_for_update=True)
            if row is None or row.status not in FROM[action]:
                raise ModerationError("This suggestion changed or is gone.")
            if action == "spawn":
                persona = await session.scalar(
                    select(PersonaRow.id).where(PersonaRow.handle == handle)
                )
                taken = await session.scalar(
                    select(SuggestionRow.id).where(SuggestionRow.persona_id == persona)
                )
                if persona is None or taken is not None:
                    raise NotAllowed("Pick a genial that no suggestion is linked to.")
                row.persona_id = persona
            row.status = {
                "list": "listed",
                "approve": "approved",
                "reject": "rejected",
                "spawn": "spawned",
            }[action]
            row.rejection_reason = reason if action == "reject" else None
            row.decided_at = now
            if action != "spawn":
                outcome = "action_taken" if action == "reject" else "no_action"
                await session.execute(
                    update(ReportRow)
                    .where(
                        ReportRow.target_type == "suggestion",
                        ReportRow.target_id == suggestion_id,
                        ReportRow.status == "received",
                    )
                    .values(status=outcome, decided_at=now)
                )
            session.add(
                ModerationDecisionRow(
                    id=uuid4(),
                    decided_by=by,
                    action=action,
                    target_type="suggestion",
                    target_id=suggestion_id,
                    user_id=row.user_id,
                    reason=reason
                    or (f"spawned as @{handle}" if action == "spawn" else "checked"),
                )
            )
