"""An in-memory StoryStore, for tests and the simulation. It follows the Postgres store
(db/story.py); tests/story_contract.py checks that both behave the same."""

import math
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from genai_social.agents.reasoning.ports import Embedder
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
from genai_social.fakes.embedder import FakeEmbedder

Clock = Callable[[], datetime]
EntityType = Literal["canon", "event", "relationship", "signal"]


def _now() -> datetime:
    return datetime.now(UTC)


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True)) / (
        (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))) or 1.0
    )


class InMemoryStoryStore:
    def __init__(self, clock: Clock = _now, embedder: Embedder | None = None) -> None:
        self._clock = clock
        self._embedder = embedder or FakeEmbedder()
        self.facts: dict[UUID, tuple[UUID, CanonFact, list[float]]] = {}
        self.events: dict[UUID, tuple[UUID, MemoryEvent, list[float]]] = {}
        self.day_rows: dict[tuple[UUID, date], DaySummary] = {}
        self.chapters: dict[tuple[UUID, date], tuple[ChapterSummary, list[float]]] = {}
        self.signals: dict[UUID, tuple[UUID, AudienceSignal]] = {}
        self.stories: dict[UUID, list[StoryVersion]] = {}
        self.relations: dict[UUID, tuple[UUID, Relationship]] = {}
        self.changes: list[tuple[UUID, MemoryChange]] = []
        self.trace: list[DecisionRecord] = []

    async def _vector(self, persona_id: UUID, text: str) -> list[float]:
        [vector] = await self._embedder.embed([text], persona_id=persona_id)
        return list(vector)

    def _log(
        self,
        persona_id: UUID,
        entity_type: EntityType,
        entity_id: UUID,
        version: int,
        change: Literal["create", "update", "delete"],
        data: dict[str, Any] | None,
        by: str,
        reason: str,
    ) -> None:
        self.changes.append(
            (
                persona_id,
                MemoryChange(
                    entity_type=entity_type,
                    entity_id=entity_id,
                    version=version,
                    change=change,
                    data=data,
                    by=by,
                    reason=reason,
                    at=self._clock(),
                ),
            )
        )

    async def history(
        self, persona_id: UUID, entity_type: str, entity_id: UUID
    ) -> tuple[MemoryChange, ...]:
        return tuple(
            c
            for owner, c in self.changes
            if owner == persona_id
            and c.entity_type == entity_type
            and c.entity_id == entity_id
        )

    # --- Canon ---

    async def add_canon(
        self, persona_id: UUID, fact: NewCanonFact, by: str
    ) -> CanonFact:
        made = CanonFact(
            **fact.model_dump(), fact_id=uuid4(), version=1, created_at=self._clock()
        )
        vector = await self._vector(persona_id, fact.text)
        self.facts[made.fact_id] = (persona_id, made, vector)
        self._log(
            persona_id, "canon", made.fact_id, 1, "create",
            fact.model_dump(mode="json"), by, "added",
        )  # fmt: skip
        return made

    async def edit_canon(
        self, persona_id: UUID, fact_id: UUID, text: str, by: str, reason: str
    ) -> CanonFact:
        owner, fact, _ = self.facts.get(fact_id, (None, None, None))
        if owner != persona_id or fact is None:
            raise KeyError(fact_id)
        edited = fact.model_copy(update={"text": text, "version": fact.version + 1})
        self.facts[fact_id] = (persona_id, edited, await self._vector(persona_id, text))
        self._log(
            persona_id, "canon", fact_id, edited.version, "update",
            edited.model_dump(mode="json"), by, reason,
        )  # fmt: skip
        return edited

    def _mine(self, persona_id: UUID) -> list[tuple[CanonFact, list[float]]]:
        found = [(f, v) for owner, f, v in self.facts.values() if owner == persona_id]
        return sorted(found, key=lambda pair: pair[0].created_at)

    async def identity_canon(self, persona_id: UUID) -> tuple[CanonFact, ...]:
        return tuple(f for f, _ in self._mine(persona_id) if f.identity)

    async def canon_about(
        self, persona_id: UUID, entities: Sequence[str]
    ) -> tuple[CanonFact, ...]:
        names = {name.casefold() for name in entities if name.strip()}
        return tuple(
            f
            for f, _ in self._mine(persona_id)
            if not f.identity and names & {e.casefold() for e in f.entities}
        )

    async def similar_canon(
        self, persona_id: UUID, text: str, limit: int, exclude: Sequence[UUID] = ()
    ) -> tuple[CanonFact, ...]:
        query = await self._vector(persona_id, text)
        ranked = sorted(
            (p for p in self._mine(persona_id) if p[0].fact_id not in exclude),
            key=lambda pair: -_cosine(pair[1], query),
        )
        return tuple(f for f, _ in ranked[:limit])

    # --- Events and summaries ---

    async def add_event(self, persona_id: UUID, event: NewEvent) -> MemoryEvent | None:
        if event.key is not None and any(
            owner == persona_id and e.key == event.key
            for owner, e, _ in self.events.values()
        ):
            return None
        made = MemoryEvent(**event.model_dump(), event_id=uuid4())
        self.events[made.event_id] = (
            persona_id,
            made,
            await self._vector(persona_id, event.text),
        )
        self._log(
            persona_id, "event", made.event_id, 1, "create",
            event.model_dump(mode="json"), "pipeline", "recorded",
        )  # fmt: skip
        return made

    async def events_since(
        self, persona_id: UUID, since: datetime, *, include_archived: bool = False
    ) -> tuple[MemoryEvent, ...]:
        found = [
            e
            for owner, e, _ in self.events.values()
            if owner == persona_id
            and e.at >= since
            and not e.deleted
            and (include_archived or not e.archived)
        ]
        return tuple(sorted(found, key=lambda e: e.at))

    async def similar_history(
        self, persona_id: UUID, text: str, limit: int, before: datetime
    ) -> tuple[RecallItem, ...]:
        query = await self._vector(persona_id, text)
        found = [
            RecallItem(
                kind="event",
                item_id=e.event_id,
                text=e.text,
                at=e.at,
                similarity=_cosine(v, query),
            )
            for owner, e, v in self.events.values()
            if owner == persona_id and e.at < before and not e.deleted
        ]
        for (owner, week), (chapter, vector) in self.chapters.items():
            if owner == persona_id and week < before.date() and not chapter.stale:
                found.append(
                    RecallItem(
                        kind="chapter",
                        item_id=None,
                        text=chapter.text,
                        at=datetime.combine(week, datetime.min.time(), UTC),
                        similarity=_cosine(vector, query),
                    )
                )
        return tuple(sorted(found, key=lambda item: -item.similarity)[:limit])

    async def archive_events_before(self, persona_id: UUID, cutoff: datetime) -> int:
        count = 0
        for key, (owner, event, vector) in list(self.events.items()):
            if owner == persona_id and event.at < cutoff and not event.archived:
                self.events[key] = (
                    owner,
                    event.model_copy(update={"archived": True}),
                    vector,
                )
                count += 1
        return count

    async def save_day_summary(self, persona_id: UUID, summary: DaySummary) -> None:
        self.day_rows[persona_id, summary.day] = summary

    async def day_summaries(
        self, persona_id: UUID, limit: int
    ) -> tuple[DaySummary, ...]:
        mine = sorted(
            (s for (owner, _), s in self.day_rows.items() if owner == persona_id),
            key=lambda s: s.day,
        )
        return tuple(mine[-limit:] if limit else ())

    async def save_chapter_summary(
        self, persona_id: UUID, summary: ChapterSummary
    ) -> None:
        self.chapters[persona_id, summary.week_start] = (
            summary,
            await self._vector(persona_id, summary.text),
        )

    async def chapter_summaries(
        self, persona_id: UUID, limit: int
    ) -> tuple[ChapterSummary, ...]:
        mine = sorted(
            (c for (owner, _), (c, _) in self.chapters.items() if owner == persona_id),
            key=lambda c: c.week_start,
        )
        return tuple(mine[-limit:])

    async def latest_chapter(self, persona_id: UUID) -> ChapterSummary | None:
        mine = [
            c for (owner, _), (c, _) in self.chapters.items() if owner == persona_id
        ]
        return max(mine, key=lambda c: c.week_start, default=None)

    async def add_signal(self, persona_id: UUID, signal: NewSignal) -> AudienceSignal:
        made = AudienceSignal(
            **signal.model_dump(), signal_id=uuid4(), created_at=self._clock()
        )
        self.signals[made.signal_id] = (persona_id, made)
        return made

    async def signals_since(
        self, persona_id: UUID, since: date
    ) -> tuple[AudienceSignal, ...]:
        found = [
            s
            for owner, s in self.signals.values()
            if owner == persona_id and s.day >= since
        ]
        return tuple(sorted(found, key=lambda s: (s.day, s.created_at)))

    # --- Story state ---

    async def story_state(self, persona_id: UUID) -> StoryVersion | None:
        versions = self.stories.get(persona_id)
        return versions[-1] if versions else None

    async def save_story_state(
        self,
        persona_id: UUID,
        state: StoryState,
        by: str,
        reason: str,
        sources: Sequence[UUID] = (),
    ) -> StoryVersion:
        versions = self.stories.setdefault(persona_id, [])
        made = StoryVersion(
            version=len(versions) + 1,
            state=state,
            by=by,
            reason=reason,
            created_at=self._clock(),
            sources=tuple(sources),
        )
        versions.append(made)
        return made

    async def story_history(self, persona_id: UUID) -> tuple[StoryVersion, ...]:
        return tuple(self.stories.get(persona_id, ()))

    # --- Relationships ---

    async def save_relationship(
        self, persona_id: UUID, relationship: NewRelationship, by: str
    ) -> Relationship:
        for rid, (owner, existing) in self.relations.items():
            if (
                owner == persona_id
                and existing.kind == relationship.kind
                and existing.key.casefold() == relationship.key.casefold()
            ):
                made = Relationship(
                    **{**relationship.model_dump(), "key": existing.key},
                    relationship_id=rid,
                    updated_at=self._clock(),
                )
                self.relations[rid] = (persona_id, made)
                version = 1 + sum(
                    1 for o, c in self.changes if c.entity_id == rid and o == persona_id
                )
                self._log(
                    persona_id, "relationship", rid, version, "update",
                    relationship.model_dump(mode="json"), by, "update",
                )  # fmt: skip
                return made
        made = Relationship(
            **relationship.model_dump(),
            relationship_id=uuid4(),
            updated_at=self._clock(),
        )
        self.relations[made.relationship_id] = (persona_id, made)
        self._log(
            persona_id, "relationship", made.relationship_id, 1, "create",
            relationship.model_dump(mode="json"), by, "create",
        )  # fmt: skip
        return made

    def _relations(self, persona_id: UUID) -> list[Relationship]:
        found = [r for owner, r in self.relations.values() if owner == persona_id]
        return sorted(found, key=lambda r: r.updated_at)

    async def relationships_among(
        self, persona_id: UUID, names: Sequence[str]
    ) -> tuple[Relationship, ...]:
        wanted = {name.casefold() for name in names if name.strip()}
        return tuple(
            r for r in self._relations(persona_id) if r.key.casefold() in wanted
        )

    async def side_characters(self, persona_id: UUID) -> tuple[Relationship, ...]:
        return tuple(
            r for r in self._relations(persona_id) if r.kind == "side_character"
        )

    # --- Deletion by the admin ---

    async def delete_memory(
        self,
        persona_id: UUID,
        entity_type: EntityType,
        entity_id: UUID,
        by: str,
        reason: str,
        kind: Literal["admin_action", "erasure"] = "admin_action",
    ) -> bool:
        tables: dict[str, dict[UUID, Any]] = {
            "canon": self.facts,
            "event": self.events,
            "relationship": self.relations,
            "signal": self.signals,
        }
        table = tables[entity_type]
        entry = table.get(entity_id)
        if entry is None or entry[0] != persona_id:
            return False
        if entity_type == "event":
            _, event, _ = entry
            if event.deleted:
                return False
            # A tombstone: the key stays, so a late retry of the write is skipped.
            self.events[entity_id] = (
                persona_id,
                event.model_copy(update={"deleted": True, "text": "", "refs": ()}),
                [],
            )
        else:
            del table[entity_id]
        for sid, (owner, signal) in list(self.signals.items()):
            if owner == persona_id and entity_id in signal.sources:
                del self.signals[sid]
        for key, summary in list(self.day_rows.items()):
            if key[0] == persona_id and entity_id in summary.sources:
                self.day_rows[key] = summary.model_copy(update={"stale": True})
        for key, (chapter, vector) in list(self.chapters.items()):
            if key[0] == persona_id and entity_id in chapter.sources:
                self.chapters[key] = (
                    chapter.model_copy(update={"stale": True}),
                    vector,
                )
        versions = self.stories.get(persona_id, [])
        self.stories[persona_id] = [
            v.model_copy(update={"stale": True}) if entity_id in v.sources else v
            for v in versions
        ]
        last = max(
            (
                c.version
                for o, c in self.changes
                if o == persona_id and c.entity_id == entity_id
            ),
            default=0,
        )
        self.changes = [
            (o, c.model_copy(update={"data": None}))
            if o == persona_id and c.entity_id == entity_id
            else (o, c)
            for o, c in self.changes
        ]
        self._log(
            persona_id, entity_type, entity_id, last + 1, "delete", None, by, reason
        )
        self.trace.append(
            DecisionRecord(
                persona_id=persona_id,
                step=f"delete_{entity_type}",
                kind=kind,
                at=self._clock(),
                inputs={"entity": entity_type, "id": str(entity_id)},
                reasoning=reason,
                actor=by,
            )
        )
        return True

    async def commented_ids(self, persona_id: UUID) -> tuple[UUID, ...]:
        found: list[UUID] = []
        for owner, event, _ in self.events.values():
            if owner == persona_id and not event.deleted:
                found.extend(comment_refs(event.kind, event.refs))
        for owner, signal in self.signals.values():
            if owner == persona_id:
                found.extend(signal.comment_ids)
        for version in self.stories.get(persona_id, []):
            for item in version.state.topic_queue:
                found.extend(item.comment_ids)
        for key, day in self.day_rows.items():
            if key[0] == persona_id:
                found.extend(day.comment_ids)
        for key, (chapter, _) in self.chapters.items():
            if key[0] == persona_id:
                found.extend(chapter.comment_ids)
        for owner, relation in self.relations.values():
            if owner == persona_id and relation.kind == "human":
                found.extend(relation.comment_ids)
        return tuple(dict.fromkeys(found))

    async def erase_comments(
        self, persona_id: UUID, comment_ids: Sequence[UUID], by: str, reason: str
    ) -> int:
        gone = set(comment_ids)
        targets: list[tuple[EntityType, UUID]] = (
            [
                ("event", event_id)
                for event_id, (owner, event, _) in self.events.items()
                if owner == persona_id and not event.deleted and gone & set(event.refs)
            ]
            + [
                ("signal", signal_id)
                for signal_id, (owner, signal) in self.signals.items()
                if owner == persona_id and gone & set(signal.comment_ids)
            ]
            + [
                ("relationship", rid)
                for rid, (owner, relation) in self.relations.items()
                if owner == persona_id
                and relation.kind == "human"
                and gone & set(relation.comment_ids)
            ]
        )
        for key, day in list(self.day_rows.items()):
            if key[0] == persona_id and gone & set(day.comment_ids):
                self.day_rows[key] = day.model_copy(update={"stale": True})
        for key, (chapter, vector) in list(self.chapters.items()):
            if key[0] == persona_id and gone & set(chapter.comment_ids):
                self.chapters[key] = (
                    chapter.model_copy(update={"stale": True}),
                    vector,
                )
        # Topic ideas made from the comments leave every version of the story.
        self.stories[persona_id] = [
            v.model_copy(
                update={
                    "state": v.state.model_copy(
                        update={
                            "topic_queue": tuple(
                                i
                                for i in v.state.topic_queue
                                if not gone & set(i.comment_ids)
                            )
                        }
                    )
                }
            )
            for v in self.stories.get(persona_id, [])
        ]
        erased = 0
        for entity_type, entity_id in targets:
            erased += await self.delete_memory(
                persona_id, entity_type, entity_id, by, reason, "erasure"
            )
        return erased

    # --- Decision trace ---

    async def record_decision(self, record: DecisionRecord) -> None:
        self.trace.append(record)

    async def decisions(
        self,
        persona_id: UUID,
        *,
        step: str | None = None,
        since: datetime | None = None,
        limit: int = 200,
    ) -> tuple[DecisionRecord, ...]:
        found = [
            r
            for r in self.trace
            if r.persona_id == persona_id
            and (step is None or r.step == step)
            and (since is None or r.at >= since)
        ]
        return tuple(sorted(found, key=lambda r: r.at)[-limit:])
