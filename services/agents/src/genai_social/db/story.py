"""PostgresStoryStore: the StoryStore port on the `agent` schema, with pgvector."""

import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any, Literal, cast
from uuid import UUID, uuid4

from sqlalchemy import delete, func, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.agents.reasoning.ports import (
    EMBEDDING_DIMENSIONS,
    BudgetExceeded,
    Embedder,
    Vector,
)
from genai_social.agents.schemas.memory import (
    AudienceSignal,
    CanonFact,
    ChapterSummary,
    DaySummary,
    DecisionRecord,
    MemoryChange,
    MemoryEvent,
    NewCanonFact,
    NewEvent,
    NewRelationship,
    NewSignal,
    RecallItem,
    Relationship,
    StoryState,
    StoryVersion,
    comment_refs,
)
from genai_social.db.agent_tables import (
    AudienceSignalRow,
    CanonFactRow,
    ChapterSummaryRow,
    DaySummaryRow,
    DecisionTraceRow,
    MemoryEventRow,
    MemoryHistoryRow,
    PersonaRow,
    RelationshipRow,
    StoryStateRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import AgentPlaceRow

logger = logging.getLogger(__name__)

EntityType = Literal["canon", "event", "relationship", "signal"]


class PostgresStoryStore:
    def __init__(self, sessions: Sessions, embedder: Embedder) -> None:
        self._sessions = sessions
        self._embedder = embedder

    # --- Embeddings ---

    async def _embed(self, persona_id: UUID, text: str) -> Vector:
        [vector] = await self._embedder.embed([text], persona_id=persona_id)
        if len(vector) != EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"embedder returned {len(vector)} dimensions, expected {EMBEDDING_DIMENSIONS}"
            )
        return vector

    async def _embed_if_affordable(self, persona_id: UUID, text: str) -> Vector | None:
        """Memories are stored whatever the budget: without a vector, they just can't
        be found by similarity."""
        try:
            return await self._embed(persona_id, text)
        except BudgetExceeded as exc:
            logger.warning("memory of %s stored unembedded: %s", persona_id, exc)
            return None

    # --- History ---

    @staticmethod
    def _log(
        session: AsyncSession,
        persona_id: UUID,
        entity_type: EntityType,
        entity_id: UUID,
        version: int,
        change: str,
        data: dict[str, Any] | None,
        by: str,
        reason: str,
    ) -> None:
        session.add(
            MemoryHistoryRow(
                persona_id=persona_id,
                entity_type=entity_type,
                entity_id=entity_id,
                version=version,
                change=change,
                data=data,
                by=by,
                reason=reason,
            )
        )

    async def history(
        self, persona_id: UUID, entity_type: str, entity_id: UUID
    ) -> tuple[MemoryChange, ...]:
        query = (
            select(MemoryHistoryRow)
            .where(
                MemoryHistoryRow.persona_id == persona_id,
                MemoryHistoryRow.entity_type == entity_type,
                MemoryHistoryRow.entity_id == entity_id,
            )
            .order_by(MemoryHistoryRow.version, MemoryHistoryRow.id)
        )
        async with self._sessions() as session:
            rows = (await session.scalars(query)).all()
        return tuple(
            MemoryChange(
                entity_type=cast(EntityType, row.entity_type),
                entity_id=row.entity_id,
                version=row.version,
                change=cast(Literal["create", "update", "delete"], row.change),
                data=row.data,
                by=row.by,
                reason=row.reason,
                at=row.at,
            )
            for row in rows
        )

    # --- Canon ---

    async def add_canon(
        self, persona_id: UUID, fact: NewCanonFact, by: str
    ) -> CanonFact:
        vector = await self._embed_if_affordable(persona_id, fact.text)
        row = CanonFactRow(
            id=uuid4(),
            persona_id=persona_id,
            kind=fact.kind,
            text=fact.text,
            identity=fact.identity,
            entities=list(fact.entities),
            source_post_id=fact.source_post_id,
            embedding=vector,
            version=1,
        )
        async with self._sessions.begin() as session:
            session.add(row)
            await session.flush()
            await session.refresh(row)
            self._log(
                session, persona_id, "canon", row.id, 1, "create",
                fact.model_dump(mode="json"), by, "added",
            )  # fmt: skip
            return _fact(row)

    async def edit_canon(
        self, persona_id: UUID, fact_id: UUID, text: str, by: str, reason: str
    ) -> CanonFact:
        vector = await self._embed_if_affordable(persona_id, text)
        async with self._sessions.begin() as session:
            row = await session.scalar(
                select(CanonFactRow)
                .where(
                    CanonFactRow.id == fact_id, CanonFactRow.persona_id == persona_id
                )
                .with_for_update()
            )
            if row is None:
                raise KeyError(fact_id)
            row.text, row.embedding = text, vector
            row.version += 1
            row.updated_at = datetime.now(UTC)
            data = _fact(row).model_dump(mode="json")
            self._log(
                session, persona_id, "canon", row.id, row.version, "update", data, by, reason
            )  # fmt: skip
            return _fact(row)

    async def canon_from_post(
        self, persona_id: UUID, post_id: UUID
    ) -> tuple[CanonFact, ...]:
        query = (
            select(CanonFactRow)
            .where(
                CanonFactRow.persona_id == persona_id,
                CanonFactRow.source_post_id == post_id,
            )
            .order_by(CanonFactRow.created_at, CanonFactRow.id)
        )
        return await self._facts(query)

    async def identity_canon(self, persona_id: UUID) -> tuple[CanonFact, ...]:
        query = (
            select(CanonFactRow)
            .where(CanonFactRow.persona_id == persona_id, CanonFactRow.identity)
            .order_by(CanonFactRow.created_at, CanonFactRow.id)
        )
        return await self._facts(query)

    async def canon_about(
        self, persona_id: UUID, entities: Sequence[str]
    ) -> tuple[CanonFact, ...]:
        names = [name.casefold() for name in entities if name.strip()]
        if not names:
            return ()
        entity = func.unnest(CanonFactRow.entities).alias("entity")
        named = (
            select(literal_column("1"))
            .select_from(entity)
            .where(func.lower(literal_column("entity")).in_(names))
            .correlate(CanonFactRow)
            .exists()
        )
        query = (
            select(CanonFactRow)
            .where(
                CanonFactRow.persona_id == persona_id,
                CanonFactRow.identity.is_(False),
                named,
            )
            .order_by(CanonFactRow.created_at, CanonFactRow.id)
        )
        return await self._facts(query)

    async def similar_canon(
        self, persona_id: UUID, text: str, limit: int, exclude: Sequence[UUID] = ()
    ) -> tuple[CanonFact, ...]:
        vector = await self._embed(persona_id, text)
        query = (
            select(CanonFactRow)
            .where(
                CanonFactRow.persona_id == persona_id,
                CanonFactRow.embedding.is_not(None),
                CanonFactRow.id.not_in(exclude),
            )
            .order_by(CanonFactRow.embedding.cosine_distance(vector))
            .limit(limit)
        )
        return await self._facts(query)

    async def _facts(self, query: Any) -> tuple[CanonFact, ...]:
        async with self._sessions() as session:
            return tuple(_fact(row) for row in await session.scalars(query))

    # --- Events and summaries ---

    async def add_event(self, persona_id: UUID, event: NewEvent) -> MemoryEvent | None:
        if event.key is not None:
            # Before embedding, which is paid: a retried activity must not pay again.
            async with self._sessions() as session:
                if await session.scalar(
                    select(MemoryEventRow.id).where(
                        MemoryEventRow.persona_id == persona_id,
                        MemoryEventRow.key == event.key,
                    )
                ):
                    return None
        vector = await self._embed_if_affordable(persona_id, event.text)
        values = {
            "id": uuid4(),
            "persona_id": persona_id,
            "kind": event.kind,
            "text": event.text,
            "at": event.at,
            "refs": list(event.refs),
            "key": event.key,
            "embedding": vector,
        }
        async with self._sessions.begin() as session:
            row = await session.scalar(
                insert(MemoryEventRow)
                .values(**values)
                .on_conflict_do_nothing()
                .returning(MemoryEventRow)
            )
            if row is None:
                return None
            self._log(
                session, persona_id, "event", row.id, 1, "create",
                event.model_dump(mode="json"), "pipeline", "recorded",
            )  # fmt: skip
            return _event(row)

    async def events_since(
        self, persona_id: UUID, since: datetime, *, include_archived: bool = False
    ) -> tuple[MemoryEvent, ...]:
        query = select(MemoryEventRow).where(
            MemoryEventRow.persona_id == persona_id, MemoryEventRow.at >= since
        )
        if not include_archived:
            query = query.where(MemoryEventRow.archived.is_(False))
        query = query.where(MemoryEventRow.deleted.is_(False)).order_by(
            MemoryEventRow.at, MemoryEventRow.id
        )
        async with self._sessions() as session:
            return tuple(_event(row) for row in await session.scalars(query))

    async def similar_history(
        self, persona_id: UUID, text: str, limit: int, before: datetime
    ) -> tuple[RecallItem, ...]:
        vector = await self._embed(persona_id, text)
        events = (
            select(MemoryEventRow)
            .where(
                MemoryEventRow.persona_id == persona_id,
                MemoryEventRow.at < before,
                MemoryEventRow.deleted.is_(False),
                MemoryEventRow.embedding.is_not(None),
            )
            .order_by(MemoryEventRow.embedding.cosine_distance(vector))
            .limit(limit)
        )
        chapters = (
            select(ChapterSummaryRow)
            .where(
                ChapterSummaryRow.persona_id == persona_id,
                ChapterSummaryRow.week_start < before.date(),
                ChapterSummaryRow.embedding.is_not(None),
                ChapterSummaryRow.stale.is_(False),
            )
            .order_by(ChapterSummaryRow.embedding.cosine_distance(vector))
            .limit(limit)
        )
        async with self._sessions() as session:
            found = [
                RecallItem(
                    kind="event",
                    item_id=row.id,
                    text=row.text,
                    at=row.at,
                    similarity=_similarity(row.embedding, vector),
                )
                for row in await session.scalars(events)
            ] + [
                RecallItem(
                    kind="chapter",
                    item_id=None,
                    text=row.text,
                    at=datetime.combine(row.week_start, datetime.min.time(), UTC),
                    similarity=_similarity(row.embedding, vector),
                )
                for row in await session.scalars(chapters)
            ]
        found.sort(key=lambda item: -item.similarity)
        return tuple(found[:limit])

    async def archive_events_before(self, persona_id: UUID, cutoff: datetime) -> int:
        statement = (
            update(MemoryEventRow)
            .where(
                MemoryEventRow.persona_id == persona_id,
                MemoryEventRow.at < cutoff,
                MemoryEventRow.archived.is_(False),
            )
            .values(archived=True)
            .returning(MemoryEventRow.id)
        )
        async with self._sessions.begin() as session:
            return len((await session.scalars(statement)).all())

    async def save_day_summary(self, persona_id: UUID, summary: DaySummary) -> None:
        values = {
            "persona_id": persona_id,
            "day": summary.day,
            "text": summary.text,
            "sources": list(summary.sources),
            "comment_ids": list(summary.comment_ids),
            "stale": summary.stale,
        }
        statement = insert(DaySummaryRow).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[DaySummaryRow.persona_id, DaySummaryRow.day],
            set_={k: v for k, v in values.items() if k not in ("persona_id", "day")},
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def day_summaries(
        self, persona_id: UUID, limit: int
    ) -> tuple[DaySummary, ...]:
        query = (
            select(DaySummaryRow)
            .where(DaySummaryRow.persona_id == persona_id)
            .order_by(DaySummaryRow.day.desc())
            .limit(limit)
        )
        async with self._sessions() as session:
            rows = (await session.scalars(query)).all()
        return tuple(
            DaySummary(
                day=row.day,
                text=row.text,
                sources=tuple(row.sources),
                comment_ids=tuple(row.comment_ids),
                stale=row.stale,
            )
            for row in reversed(rows)
        )

    async def save_chapter_summary(
        self, persona_id: UUID, summary: ChapterSummary
    ) -> None:
        values = {
            "persona_id": persona_id,
            "week_start": summary.week_start,
            "text": summary.text,
            "sources": list(summary.sources),
            "comment_ids": list(summary.comment_ids),
            "stale": summary.stale,
            "embedding": await self._embed_if_affordable(persona_id, summary.text),
        }
        statement = insert(ChapterSummaryRow).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[ChapterSummaryRow.persona_id, ChapterSummaryRow.week_start],
            set_={
                k: v for k, v in values.items() if k not in ("persona_id", "week_start")
            },
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def chapter_summaries(
        self, persona_id: UUID, limit: int
    ) -> tuple[ChapterSummary, ...]:
        query = (
            select(ChapterSummaryRow)
            .where(ChapterSummaryRow.persona_id == persona_id)
            .order_by(ChapterSummaryRow.week_start.desc())
            .limit(limit)
        )
        async with self._sessions() as session:
            rows = (await session.scalars(query)).all()
        return tuple(
            ChapterSummary(
                week_start=row.week_start,
                text=row.text,
                sources=tuple(row.sources),
                comment_ids=tuple(row.comment_ids),
                stale=row.stale,
            )
            for row in reversed(rows)
        )

    async def latest_chapter(self, persona_id: UUID) -> ChapterSummary | None:
        query = (
            select(ChapterSummaryRow)
            .where(ChapterSummaryRow.persona_id == persona_id)
            .order_by(ChapterSummaryRow.week_start.desc())
            .limit(1)
        )
        async with self._sessions() as session:
            row = await session.scalar(query)
        if row is None:
            return None
        return ChapterSummary(
            week_start=row.week_start,
            text=row.text,
            sources=tuple(row.sources),
            comment_ids=tuple(row.comment_ids),
            stale=row.stale,
        )

    async def add_signal(self, persona_id: UUID, signal: NewSignal) -> AudienceSignal:
        row = AudienceSignalRow(
            id=uuid4(),
            persona_id=persona_id,
            day=signal.day,
            theme=signal.theme,
            text=signal.text,
            comment_ids=list(signal.comment_ids),
            sources=list(signal.sources),
        )
        async with self._sessions.begin() as session:
            session.add(row)
            await session.flush()
            await session.refresh(row)
            return _signal(row)

    async def signals_since(
        self, persona_id: UUID, since: date
    ) -> tuple[AudienceSignal, ...]:
        query = (
            select(AudienceSignalRow)
            .where(
                AudienceSignalRow.persona_id == persona_id,
                AudienceSignalRow.day >= since,
            )
            .order_by(AudienceSignalRow.day, AudienceSignalRow.created_at)
        )
        async with self._sessions() as session:
            return tuple(_signal(row) for row in await session.scalars(query))

    # --- Story state ---

    async def story_state(self, persona_id: UUID) -> StoryVersion | None:
        query = (
            select(StoryStateRow)
            .where(StoryStateRow.persona_id == persona_id)
            .order_by(StoryStateRow.version.desc())
            .limit(1)
        )
        async with self._sessions() as session:
            row = await session.scalar(query)
        return _story(row) if row else None

    async def save_story_state(
        self,
        persona_id: UUID,
        state: StoryState,
        by: str,
        reason: str,
        sources: Sequence[UUID] = (),
    ) -> StoryVersion:
        async with self._sessions.begin() as session:
            # Locks the persona's row: two writers can't get the same version number.
            await session.scalar(
                select(PersonaRow.id)
                .where(PersonaRow.id == persona_id)
                .with_for_update()
            )
            latest = await session.scalar(
                select(func.max(StoryStateRow.version)).where(
                    StoryStateRow.persona_id == persona_id
                )
            )
            row = StoryStateRow(
                persona_id=persona_id,
                version=(latest or 0) + 1,
                state=state.model_dump(mode="json"),
                by=by,
                reason=reason,
                sources=list(sources),
            )
            session.add(row)
            await session.flush()
            await session.refresh(row)
            return _story(row)

    async def story_history(self, persona_id: UUID) -> tuple[StoryVersion, ...]:
        query = (
            select(StoryStateRow)
            .where(StoryStateRow.persona_id == persona_id)
            .order_by(StoryStateRow.version)
        )
        async with self._sessions() as session:
            return tuple(_story(row) for row in await session.scalars(query))

    # --- Relationships ---

    async def save_relationship(
        self, persona_id: UUID, relationship: NewRelationship, by: str
    ) -> Relationship:
        data = relationship.model_dump(mode="json", exclude={"kind", "key"})
        async with self._sessions.begin() as session:
            row = await session.scalar(
                select(RelationshipRow)
                .where(
                    RelationshipRow.persona_id == persona_id,
                    RelationshipRow.kind == relationship.kind,
                    RelationshipRow.key_lower == relationship.key.casefold(),
                )
                .with_for_update()
            )
            if row is None:
                row = RelationshipRow(
                    id=uuid4(),
                    persona_id=persona_id,
                    kind=relationship.kind,
                    key=relationship.key,
                    key_lower=relationship.key.casefold(),
                    data=data,
                )
                session.add(row)
                version, change = 1, "create"
            else:
                row.data, row.updated_at = data, datetime.now(UTC)
                version = 1 + (
                    await session.scalar(
                        select(func.max(MemoryHistoryRow.version)).where(
                            MemoryHistoryRow.entity_id == row.id
                        )
                    )
                    or 0
                )
                change = "update"
            await session.flush()
            await session.refresh(row)
            self._log(
                session, persona_id, "relationship", row.id, version, change,
                relationship.model_dump(mode="json"), by, change,
            )  # fmt: skip
            return _relationship(row)

    async def relationships_among(
        self, persona_id: UUID, names: Sequence[str]
    ) -> tuple[Relationship, ...]:
        lowered = [name.casefold() for name in names if name.strip()]
        if not lowered:
            return ()
        query = (
            select(RelationshipRow)
            .where(
                RelationshipRow.persona_id == persona_id,
                RelationshipRow.key_lower.in_(lowered),
            )
            .order_by(RelationshipRow.created_at, RelationshipRow.id)
        )
        async with self._sessions() as session:
            return tuple(_relationship(r) for r in await session.scalars(query))

    async def side_characters(self, persona_id: UUID) -> tuple[Relationship, ...]:
        query = (
            select(RelationshipRow)
            .where(
                RelationshipRow.persona_id == persona_id,
                RelationshipRow.kind == "side_character",
            )
            .order_by(RelationshipRow.created_at, RelationshipRow.id)
        )
        async with self._sessions() as session:
            return tuple(_relationship(r) for r in await session.scalars(query))

    # --- Deletion by the admin ---

    async def forget_post(
        self, persona_id: UUID, post_id: UUID, by: str, reason: str
    ) -> None:
        """A post the admin took down was never published, as far as memory goes: the
        facts taken from it and the event saying it was published are deleted. Safe to
        repeat."""
        key = f"published:{post_id}"
        async with self._sessions.begin() as session:
            facts = await session.scalars(
                select(CanonFactRow.id).where(
                    CanonFactRow.persona_id == persona_id,
                    CanonFactRow.source_post_id == post_id,
                )
            )
            for fact_id in facts.all():
                await self._delete(session, persona_id, "canon", fact_id, by, reason)
            # Not recorded yet (the approval's hook is still running): a tombstone
            # takes the key, so the late write is skipped.
            await session.execute(
                insert(MemoryEventRow)
                .values(
                    id=uuid4(),
                    persona_id=persona_id,
                    kind="post_published",
                    text="",
                    at=datetime.now(UTC),
                    refs=[],
                    key=key,
                    deleted=True,
                )
                .on_conflict_do_nothing()
            )
            event_id = await session.scalar(
                select(MemoryEventRow.id).where(
                    MemoryEventRow.persona_id == persona_id, MemoryEventRow.key == key
                )
            )
            if event_id is not None:
                await self._delete(session, persona_id, "event", event_id, by, reason)

    async def delete_memory(
        self,
        persona_id: UUID,
        entity_type: EntityType,
        entity_id: UUID,
        by: str,
        reason: str,
    ) -> bool:
        async with self._sessions.begin() as session:
            return await self._delete(
                session, persona_id, entity_type, entity_id, by, reason
            )

    async def commented_ids(self, persona_id: UUID) -> tuple[UUID, ...]:
        async with self._sessions() as session:
            events = await session.execute(
                select(MemoryEventRow.kind, MemoryEventRow.refs).where(
                    MemoryEventRow.persona_id == persona_id,
                    MemoryEventRow.deleted.is_(False),
                )
            )
            signal_ids = await session.scalars(
                select(AudienceSignalRow.comment_ids).where(
                    AudienceSignalRow.persona_id == persona_id
                )
            )
            summary_ids = [
                ids
                for table in (DaySummaryRow, ChapterSummaryRow)
                for ids in await session.scalars(
                    select(table.comment_ids).where(table.persona_id == persona_id)
                )
            ]
            profiles = [
                [UUID(i) for i in row.data.get("comment_ids", ())]
                for row in await session.scalars(
                    select(RelationshipRow).where(
                        RelationshipRow.persona_id == persona_id,
                        RelationshipRow.kind == "human",
                    )
                )
            ]
            return tuple(
                dict.fromkeys(
                    [
                        *(i for k, refs in events for i in comment_refs(k, refs)),
                        *(
                            i
                            for ids in (*signal_ids, *summary_ids, *profiles)
                            for i in ids
                        ),
                    ]
                )
            )

    async def erase_comments(
        self, persona_id: UUID, comment_ids: Sequence[UUID], by: str, reason: str
    ) -> int:
        if not comment_ids:
            return 0
        ids = list(comment_ids)
        async with self._sessions.begin() as session:
            events = await session.scalars(
                select(MemoryEventRow.id).where(
                    MemoryEventRow.persona_id == persona_id,
                    MemoryEventRow.deleted.is_(False),
                    MemoryEventRow.refs.overlap(ids),
                )
            )
            signals = await session.scalars(
                select(AudienceSignalRow.id).where(
                    AudienceSignalRow.persona_id == persona_id,
                    AudienceSignalRow.comment_ids.overlap(ids),
                )
            )
            relationships = [
                row.id
                for row in await session.scalars(
                    select(RelationshipRow).where(
                        RelationshipRow.persona_id == persona_id,
                        RelationshipRow.kind == "human",
                    )
                )
                if {str(i) for i in ids} & set(row.data.get("comment_ids", ()))
            ]
            # Summaries made from them are made again later.
            for stale_table in (DaySummaryRow, ChapterSummaryRow):
                await session.execute(
                    update(stale_table)
                    .where(
                        stale_table.persona_id == persona_id,
                        stale_table.comment_ids.overlap(ids),
                    )
                    .values(stale=True)
                )
            erased = 0
            for entity_type, entity_ids in (
                ("event", events.all()),
                ("signal", signals.all()),
                ("relationship", relationships),
            ):
                for entity_id in entity_ids:
                    erased += await self._delete(
                        session,
                        persona_id,
                        entity_type,  # type: ignore[arg-type]
                        entity_id,
                        by,
                        reason,
                        "erasure",
                    )
            return erased

    async def _delete(
        self,
        session: AsyncSession,
        persona_id: UUID,
        entity_type: EntityType,
        entity_id: UUID,
        by: str,
        reason: str,
        kind: Literal["admin_action", "erasure"] = "admin_action",
    ) -> bool:
        table: Any = {
            "canon": CanonFactRow,
            "event": MemoryEventRow,
            "relationship": RelationshipRow,
            "signal": AudienceSignalRow,
        }[entity_type]
        if entity_type == "event":
            # A tombstone: the key stays, so a late retry of the write is skipped.
            found = await session.scalar(
                update(MemoryEventRow)
                .where(
                    MemoryEventRow.id == entity_id,
                    MemoryEventRow.persona_id == persona_id,
                    MemoryEventRow.deleted.is_(False),
                )
                .values(deleted=True, text="", refs=[], embedding=None)
                .returning(MemoryEventRow.id)
            )
        else:
            found = await session.scalar(
                delete(table)
                .where(table.id == entity_id, table.persona_id == persona_id)
                .returning(table.id)
            )
        if found is None:
            return False
        # What it was made from, and made of, goes with it.
        await session.execute(
            delete(AudienceSignalRow).where(
                AudienceSignalRow.persona_id == persona_id,
                AudienceSignalRow.sources.contains([entity_id]),
            )
        )
        for stale_table in (DaySummaryRow, ChapterSummaryRow, StoryStateRow):
            await session.execute(
                update(stale_table)
                .where(
                    stale_table.persona_id == persona_id,
                    stale_table.sources.contains([entity_id]),
                )
                .values(stale=True)
            )
        await _clear_stale_statuses(session, persona_id)
        last = await session.scalar(
            select(func.max(MemoryHistoryRow.version)).where(
                MemoryHistoryRow.persona_id == persona_id,
                MemoryHistoryRow.entity_id == entity_id,
            )
        )
        # Its words are erased from every version.
        await session.execute(
            update(MemoryHistoryRow)
            .where(
                MemoryHistoryRow.persona_id == persona_id,
                MemoryHistoryRow.entity_id == entity_id,
            )
            .values(data=None)
        )
        self._log(
            session, persona_id, entity_type, entity_id, (last or 0) + 1, "delete",
            None, by, reason,
        )  # fmt: skip
        session.add(
            DecisionTraceRow(
                persona_id=persona_id,
                step=f"delete_{entity_type}",
                kind=kind,
                at=datetime.now(UTC),
                inputs={"entity": entity_type, "id": str(entity_id)},
                output={},
                reasoning=reason,
                actor=by,
            )
        )
        return True

    # --- Decision trace ---

    async def record_decision(self, record: DecisionRecord) -> None:
        async with self._sessions.begin() as session:
            session.add(
                DecisionTraceRow(
                    persona_id=record.persona_id,
                    run_id=record.run_id,
                    step=record.step,
                    kind=record.kind,
                    at=record.at,
                    inputs=record.inputs,
                    output=record.output,
                    reasoning=record.reasoning,
                    model=record.model,
                    cost_usd=record.cost_usd,
                    actor=record.actor,
                )
            )

    async def decisions(
        self,
        persona_id: UUID,
        *,
        step: str | None = None,
        since: datetime | None = None,
        limit: int = 200,
    ) -> tuple[DecisionRecord, ...]:
        query = select(DecisionTraceRow).where(
            DecisionTraceRow.persona_id == persona_id
        )
        if step is not None:
            query = query.where(DecisionTraceRow.step == step)
        if since is not None:
            query = query.where(DecisionTraceRow.at >= since)
        query = query.order_by(DecisionTraceRow.at.desc(), DecisionTraceRow.id.desc())
        async with self._sessions() as session:
            rows = (await session.scalars(query.limit(limit))).all()
        return tuple(
            DecisionRecord(
                persona_id=row.persona_id,
                step=row.step,
                kind=cast(Literal["step", "admin_action"], row.kind),
                at=row.at,
                run_id=row.run_id,
                inputs=row.inputs,
                output=row.output,
                reasoning=row.reasoning,
                model=row.model,
                cost_usd=row.cost_usd,
                actor=row.actor,
            )
            for row in reversed(rows)
        )


# --- Rows to models ---


async def _clear_stale_statuses(session: AsyncSession, persona_id: UUID) -> None:
    """A status line goes with the story version it comes from, like every text derived
    from what was deleted."""
    stale = select(StoryStateRow.version).where(
        StoryStateRow.persona_id == persona_id, StoryStateRow.stale
    )
    for version, columns in (
        (
            AgentPlaceRow.status_story_version,
            ("status_text", "status_story_version", "status_written_at"),
        ),
        (
            AgentPlaceRow.approved_story_version,
            ("approved_text", "approved_story_version", "approved_at"),
        ),
    ):
        await session.execute(
            update(AgentPlaceRow)
            .where(AgentPlaceRow.persona_id == persona_id, version.in_(stale))
            .values(dict.fromkeys(columns))
        )


def _similarity(stored: Any, query: Vector) -> float:
    return float(sum(a * b for a, b in zip(stored, query, strict=True)))


def _fact(row: CanonFactRow) -> CanonFact:
    return CanonFact(
        fact_id=row.id,
        kind=cast(Any, row.kind),
        text=row.text,
        identity=row.identity,
        entities=tuple(row.entities),
        source_post_id=row.source_post_id,
        version=row.version,
        created_at=row.created_at,
    )


def _event(row: MemoryEventRow) -> MemoryEvent:
    return MemoryEvent(
        event_id=row.id,
        kind=cast(Any, row.kind),
        text=row.text,
        at=row.at,
        refs=tuple(row.refs),
        key=row.key,
        archived=row.archived,
        deleted=row.deleted,
    )


def _signal(row: AudienceSignalRow) -> AudienceSignal:
    return AudienceSignal(
        signal_id=row.id,
        day=row.day,
        theme=row.theme,
        text=row.text,
        comment_ids=tuple(row.comment_ids),
        sources=tuple(row.sources),
        created_at=row.created_at,
    )


def _story(row: StoryStateRow) -> StoryVersion:
    return StoryVersion(
        version=row.version,
        state=StoryState.model_validate(row.state),
        by=row.by,
        reason=row.reason,
        created_at=row.created_at,
        stale=row.stale,
        sources=tuple(row.sources),
    )


def _relationship(row: RelationshipRow) -> Relationship:
    return Relationship.model_validate(
        {
            **row.data,
            "kind": row.kind,
            "key": row.key,
            "relationship_id": row.id,
            "updated_at": row.updated_at,
        }
    )
