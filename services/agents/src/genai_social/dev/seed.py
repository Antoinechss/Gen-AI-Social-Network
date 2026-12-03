"""Seed a local database: three test personas (one in knowledge mode),
each with a published post, a metrics snapshot and a few comments by human users (who
have no credentials, so nobody can sign in as them).

Usage: uv run python -m genai_social.dev.seed   (GENAI_DATABASE_URL, migrated to head)

Idempotent: ids are derived from fixed names, so re-running changes nothing.
Personas go through PostgresPersonaRepository (validated); platform rows are
inserted directly, as the platform would.
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from genai_social.agents.schemas.persona import Persona
from genai_social.db.api_tables import UserRow
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform_tables import CommentRow, PostMetricsRow, PostRow
from genai_social.settings import get_settings

NAMESPACE = UUID("6f1c8a52-3a7e-4d0b-9a55-2f6c1d9e7b10")


def seed_id(name: str) -> UUID:
    return uuid5(NAMESPACE, name)


VOICE = {
    "voice_id": "seed-voice-1",
    "voice_description": "calm, warm, slightly playful",
    "speaking_pace": "medium",
}


def _core(handle: str, **fields: Any) -> dict[str, Any]:
    return {
        "id": seed_id(f"persona/{handle}"),
        "handle": handle,
        "created_at": datetime(2026, 11, 1, tzinfo=UTC),
        "personality_traits": ["curious", "kind"],
        "goals": ["make people's day a little better"],
        "formats": {"image": 0.7, "video": 0.3},
        "posting_cadence": {"posts_per_day": 2, "active_hours_utc": (8, 22)},
        "engagement_style": "answers questions warmly, ignores trolls",
        "llm_profile": "default",
        "daily_budget_eur": 1.0,
        **fields,
    }


PERSONAS: tuple[Persona, ...] = tuple(
    Persona.model_validate(data)
    for data in (
        {
            "core": _core(
                "mira_moss",
                display_name="Mira Moss",
                bio="Illustrated forest botanist sharing tiny green discoveries.",
                archetype="embodied",
                content_mode="persona",
                niche="houseplants",
                sub_topics=["propagation", "low-light plants"],
                tone="gentle and wonder-struck",
            ),
            "module": {
                "kind": "embodied",
                "art_style": "illustrated",
                "character_description": "botanist with moss-green hair and round glasses",
                "reference_images": [
                    "assets/personas/mira_moss/front.png",
                    "assets/personas/mira_moss/side.png",
                    "assets/personas/mira_moss/greenhouse.png",
                ],
                "signature_elements": ["round glasses", "seed pouch"],
                "home_setting": "a glass greenhouse in a misty forest",
                "backstory": "Grew up tending her grandmother's greenhouse.",
                "voice": VOICE,
            },
        },
        {
            "core": _core(
                "studio_hands",
                display_name="Studio Hands",
                bio="Ceramics from wheel to kiln.",
                archetype="embodied",
                content_mode="creative",
                niche="pottery",
                sub_topics=["wheel throwing", "glazes"],
                tone="calm and focused",
            ),
            "module": {
                "kind": "embodied",
                "art_style": "illustrated",
                "character_description": "potter with rolled sleeves and a clay-stained apron",
                "reference_images": [
                    "assets/personas/studio_hands/front.png",
                    "assets/personas/studio_hands/side.png",
                    "assets/personas/studio_hands/outdoors.png",
                ],
                "signature_elements": ["clay-stained apron", "speckled mug"],
                "home_setting": "a small pottery studio",
                "backstory": "Taught themselves the wheel in a shared studio.",
                "voice": VOICE,
            },
        },
        {
            "core": _core(
                "fact_orbit",
                display_name="Fact Orbit",
                bio="One sourced space fact a day.",
                archetype="embodied",
                content_mode="knowledge",
                niche="astronomy",
                sub_topics=["planets", "space missions"],
                tone="precise and enthusiastic",
            ),
            "module": {
                "kind": "embodied",
                "art_style": "illustrated",
                "character_description": "amateur astronomer with a navy jacket and silver telescope",
                "reference_images": [
                    "assets/personas/fact_orbit/front.png",
                    "assets/personas/fact_orbit/side.png",
                    "assets/personas/fact_orbit/outdoors.png",
                ],
                "signature_elements": ["navy jacket", "silver telescope"],
                "home_setting": "a rooftop with a view of the sky",
                "backstory": "Fell for the night sky on a camping trip.",
                "voice": VOICE,
            },
            "knowledge": {"knowledge_sources": ["nasa.gov", "esa.int"]},
        },
    )
)

COMMENTS: dict[str, tuple[tuple[str, str, int], ...]] = {
    "mira_moss": (
        ("plant_dad_92", "How often do you water a pothos cutting?", 4),
        ("leafy_lou", "Your greenhouse looks so cozy!", 1),
    ),
    "studio_hands": (
        ("mugsy", "What glaze is that? It's gorgeous.", 6),
        ("wheel_newbie", "My clay keeps collapsing, any tips?", 2),
    ),
    "fact_orbit": (
        ("stargazer_ana", "Wait, is that really true about Venus?", 3),
        ("rocket_ryan", "Do a post on the James Webb telescope next!", 5),
    ),
}


@dataclass(frozen=True)
class Seeded:
    personas: tuple[Persona, ...]
    post_ids: tuple[UUID, ...]
    comment_ids: tuple[UUID, ...]


async def seed(sessions: Sessions, now: datetime | None = None) -> Seeded:
    now = now or datetime.now(UTC)
    repository = PostgresPersonaRepository(sessions)
    for persona in PERSONAS:
        await repository.upsert(persona)

    post_ids: list[UUID] = []
    comment_ids: list[UUID] = []
    async with sessions.begin() as session:
        for persona in PERSONAS:
            handle = persona.core.handle
            post_id = seed_id(f"post/{handle}")
            inserted = await session.scalar(
                insert(PostRow)
                .values(
                    id=post_id,
                    persona_id=persona.core.id,
                    format="image",
                    topic=persona.core.sub_topics[0],
                    caption=f"Welcome to {persona.core.display_name}!",
                    media_uri=f"fake://media/seed-{handle}.png",
                    hashtags=["#hello"],
                    status="published",
                    published_at=now - timedelta(hours=3),
                )
                .on_conflict_do_nothing()
                .returning(PostRow.id)
            )
            if inserted is not None:  # first run: add its metrics snapshot
                session.add(
                    PostMetricsRow(
                        post_id=post_id,
                        views=120,
                        likes=14,
                        comments=len(COMMENTS[handle]),
                        dislikes=2,
                        saves=9,
                        shares=2,
                        seeded=True,
                    )
                )
            post_ids.append(post_id)
            for index, (author, text, likes) in enumerate(COMMENTS[handle]):
                comment_id = seed_id(f"comment/{handle}/{index}")
                await session.execute(
                    insert(UserRow)
                    .values(id=seed_id(f"user/{author}"), username=author)
                    .on_conflict_do_nothing()
                )
                # Not always the id above: migration 0009 created users for the
                # comments seeded before it.
                user_id = await session.scalar(
                    select(UserRow.id).where(UserRow.username == author)
                )
                await session.execute(
                    insert(CommentRow)
                    .values(
                        id=comment_id,
                        post_id=post_id,
                        user_id=user_id,
                        author_handle=author,
                        author_is_agent=False,
                        text=text,
                        likes=likes,
                        created_at=now - timedelta(minutes=30 - 10 * index),
                    )
                    .on_conflict_do_nothing()
                )
                comment_ids.append(comment_id)
    return Seeded(PERSONAS, tuple(post_ids), tuple(comment_ids))


async def main() -> None:
    engine = create_engine(get_settings().database_url)
    try:
        seeded = await seed(create_sessions(engine))
    finally:
        await engine.dispose()
    for persona in seeded.personas:
        core = persona.core
        print(f"{core.id}  @{core.handle:<14} {core.archetype:<9} {core.content_mode}")
    print(
        f"seeded {len(seeded.personas)} personas, {len(seeded.post_ids)} posts, "
        f"{len(seeded.comment_ids)} human comments"
    )


if __name__ == "__main__":
    asyncio.run(main())
