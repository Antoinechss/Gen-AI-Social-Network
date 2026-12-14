"""Read side of the admin tool: the review queue and recent decisions."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal, Protocol
from uuid import UUID

from sqlalchemy import Select, case, select

from genai_social.agents.reasoning.ports import WorkflowRef
from genai_social.agents.schemas.drafting import PostCritique, SourcedNotes
from genai_social.agents.schemas.loop import (
    CritiqueResult,
    GenerationSpec,
    MediaType,
)
from genai_social.agents.workflows.post_workflow import REVIEW_TIMEOUT
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import PostRow
from genai_social.db.spawn_tables import SpawnRow
from genai_social.media.storage import media_name

HISTORY_LIMIT = 50
PREVIEWABLE_SCHEMES = ("http://", "https://")


@dataclass(frozen=True)
class QueueItem:
    post_id: UUID
    handle: str
    format: MediaType
    media_uri: str
    caption: str
    hashtags: tuple[str, ...]
    rationale: str | None
    critique: CritiqueResult | PostCritique | None
    """CritiqueResult for posts that were critiqued after their media."""
    submitted_at: datetime
    workflow: WorkflowRef | None
    """None for posts submitted before workflow runs were recorded."""
    spec: GenerationSpec | None = None
    """None for posts submitted before specs and sources were recorded."""
    sources: SourcedNotes | None = None
    """None if the post wasn't written from fetched pages, or like `spec`."""

    intro: str | None = None
    """"first" or "remade" for a spawned genial's intro video: approving it makes the genial
    public, so the card says so. None for any other post."""

    more_media_uris: tuple[str, ...] = ()
    image_alts: tuple[str, ...] = ()
    """A photo post's alt texts, cover first: published, so reviewed."""

    @property
    def voice_missing(self) -> bool:
        """A video that went out with only ambient sound: the character's voice isn't
        approved (or it has none), so it can't speak the plan's lines."""
        return (
            self.format == "video"
            and self.spec is not None
            and self.spec.audio == "ambient"
        )

    @property
    def notes(self) -> tuple[tuple[str, str], ...]:
        """What the critiques found, as (severity, text): blocking when a safety check
        failed, else minor. Nothing is regenerated: these are what the admin decides
        on."""
        found: list[tuple[str, str]] = []
        if self.voice_missing:
            found.append(
                (
                    "blocking",
                    (
                        "voice not approved or unusable: this character's video has no "
                        "narration, only ambient sound (check its voice clip and approval: "
                        "personas approve-voice)"
                    ),
                )
            )
        critique = self.critique
        if critique is None:
            return tuple(found)
        if isinstance(critique, PostCritique):
            media = critique.media
            if media is not None:
                severity = "minor" if media.action == "accept" else "blocking"
                found += [(severity, f"media: {issue}") for issue in media.issues]
            text_issues = critique.text.issues
        else:
            text_issues = critique.issues
        found += [("minor", f"text: {issue}") for issue in text_issues]
        return tuple(found)

    @property
    def expires_at(self) -> datetime:
        """When PostWorkflow stops waiting and rejects the post as "expired"."""
        return self.submitted_at + REVIEW_TIMEOUT

    def time_left(self, now: datetime) -> timedelta:
        return max(self.expires_at - now, timedelta(0))

    @property
    def preview_url(self) -> str | None:
        """Where a browser can load the media, if it can (fake:// can't). Our own media
        is served by the admin tool, only once logged in."""
        return _preview(self.media_uri)

    @property
    def more_preview_urls(self) -> list[str]:
        """A photo post's other images."""
        return [url for uri in self.more_media_uris if (url := _preview(uri))]


def _preview(uri: str) -> str | None:
    if name := media_name(uri):
        return f"/media/{name}"
    return uri if uri.startswith(PREVIEWABLE_SCHEMES) else None


@dataclass(frozen=True)
class Decision:
    post_id: UUID
    handle: str
    caption: str
    decision: Literal["approved", "rejected"]
    reason: str | None
    reviewed_at: datetime


class ReviewStore(Protocol):
    async def queue(self) -> Sequence[QueueItem]:
        """Posts waiting for review, oldest first."""
        ...

    async def pending(self, post_id: UUID) -> QueueItem | None:
        """The post if it is still waiting for review."""
        ...

    async def history(self, limit: int = HISTORY_LIMIT) -> Sequence[Decision]:
        """The latest applied decisions, newest first."""
        ...


class PostgresReviewStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def queue(self) -> Sequence[QueueItem]:
        query = _pending().order_by(PostRow.created_at, PostRow.id)
        async with self._sessions() as session:
            return [_item(*row) for row in (await session.execute(query)).all()]

    async def pending(self, post_id: UUID) -> QueueItem | None:
        query = _pending().where(PostRow.id == post_id)
        async with self._sessions() as session:
            row = (await session.execute(query)).one_or_none()
        return _item(*row) if row else None

    async def history(self, limit: int = HISTORY_LIMIT) -> Sequence[Decision]:
        query = (
            select(PostRow, PersonaRow.handle)
            .join(PersonaRow, PersonaRow.id == PostRow.persona_id)
            .where(PostRow.reviewed_at.is_not(None))
            .order_by(PostRow.reviewed_at.desc(), PostRow.id)
            .limit(limit)
        )
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
        return [
            Decision(
                post_id=post.id,
                handle=handle,
                caption=post.caption,
                decision="approved" if post.status == "published" else "rejected",
                reason=post.rejection_reason,
                reviewed_at=post.reviewed_at,
            )
            for post, handle in rows
            if post.reviewed_at is not None  # always true: filtered in the query
        ]


def _critique(data: dict[str, Any]) -> CritiqueResult | PostCritique:
    kind = PostCritique if "text" in data else CritiqueResult
    return kind.model_validate(data)


def _pending() -> Select[PostRow, str]:
    # A spawned genial's post while it is still hidden is its intro: the owner's approval
    # of it is what publishes the genial. A first rejection leaves one remake.
    intro = case(
        (
            (SpawnRow.id.is_not(None)) & PersonaRow.published_at.is_(None),
            case((SpawnRow.intro_remakes_left == 0, "remade"), else_="first"),
        ),
        else_=None,
    )
    return (
        select(PostRow, PersonaRow.handle, intro)
        .join(PersonaRow, PersonaRow.id == PostRow.persona_id)
        .outerjoin(SpawnRow, SpawnRow.persona_id == PersonaRow.id)
        .where(PostRow.status == "pending_review")
    )


def _item(post: PostRow, handle: str, intro: str | None = None) -> QueueItem:
    workflow = (
        WorkflowRef(post.workflow_id, post.workflow_run_id)
        if post.workflow_id and post.workflow_run_id
        else None
    )
    return QueueItem(
        post_id=post.id,
        handle=handle,
        format="video" if post.format == "video" else "image",
        media_uri=post.media_uri,
        more_media_uris=tuple(post.more_media_uris),
        image_alts=tuple(post.image_alts),
        caption=post.caption,
        hashtags=tuple(post.hashtags),
        rationale=post.rationale,
        critique=_critique(post.critique) if post.critique else None,
        submitted_at=post.created_at,
        intro=intro,
        workflow=workflow,
        spec=GenerationSpec.model_validate(post.spec) if post.spec else None,
        sources=SourcedNotes.model_validate(post.sources) if post.sources else None,
    )
