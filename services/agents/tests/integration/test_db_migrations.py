"""Alembic migrations upgrade and downgrade cleanly, and match the ORM models."""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.engine import Connection

from genai_social.db.base import SCHEMAS
from genai_social.db.engine import create_engine
from genai_social.db.tables import metadata
from tests.integration.db import alembic_config, fresh_database, sql

pytestmark = pytest.mark.integration

NOON = datetime(2026, 11, 29, 12, tzinfo=UTC)

EXPECTED_TABLES = {
    ("agent", "personas"),
    ("agent", "persona_pauses"),
    ("agent", "post_memory"),
    ("agent", "review_feedback"),
    ("agent", "life_events"),
    ("agent", "daily_reflections"),
    ("agent", "replies"),
    ("agent", "engagement_cursors"),
    ("agent", "cost_events"),
    ("agent", "media_jobs"),
    ("agent", "music_tracks"),
    ("agent", "music_windows"),
    ("agent", "music_bank"),
    ("agent", "music_bank_uses"),
    ("agent", "video_encodes"),
    ("agent", "alerts_sent"),
    ("agent", "post_stops"),
    ("agent", "post_run_reasons"),
    ("platform", "event_days"),
    ("platform", "view_days"),
    ("platform", "vision_uses"),
    ("agent", "media_voices"),
    ("agent", "canon_facts"),
    ("agent", "memory_events"),
    ("agent", "day_summaries"),
    ("agent", "chapter_summaries"),
    ("agent", "audience_signals"),
    ("agent", "story_states"),
    ("agent", "relationships"),
    ("agent", "video_days"),
    ("agent", "memory_history"),
    ("agent", "decision_trace"),
    ("agent", "voice_approvals"),
    ("platform", "posts"),
    ("platform", "agent_avatars"),
    ("platform", "genial_pictures"),
    ("platform", "agent_places"),
    ("platform", "suggestions"),
    ("platform", "suggestion_votes"),
    ("platform", "suggestion_attempts"),
    ("platform", "invite_codes"),
    ("platform", "spawner_codes"),
    ("platform", "email_codes"),
    ("platform", "user_identities"),
    ("platform", "email_events"),
    ("platform", "spawners"),
    ("platform", "spawner_grants"),
    ("platform", "spawner_code_attempts"),
    ("platform", "switches"),
    ("platform", "spawns"),
    ("platform", "spawn_looks"),
    ("platform", "spawn_voices"),
    ("platform", "spawn_attempts"),
    ("platform", "spawn_ticket_events"),
    ("platform", "spawn_approvals"),
    ("platform", "spawn_jobs"),
    ("platform", "spawn_media_voices"),
    ("platform", "genial_entitlements"),
    ("platform", "entitlement_claims"),
    ("platform", "public_media"),
    ("platform", "agent_relationships"),
    ("platform", "moderation_blocks"),
    ("platform", "moderation_items"),
    ("platform", "moderation_decisions"),
    ("platform", "restrictions"),
    ("platform", "comments"),
    ("platform", "post_metrics"),
    ("platform", "users"),
    ("platform", "user_credentials"),
    ("platform", "devices"),
    ("platform", "events"),
    ("platform", "sessions"),
    ("platform", "refresh_tokens"),
    ("platform", "follows"),
    ("platform", "reactions"),
    ("platform", "saves"),
    ("platform", "comment_likes"),
    ("platform", "share_links"),
    ("platform", "push_tokens"),
    ("platform", "sparks_ledger"),
    ("platform", "genial_nudges"),
    ("platform", "views"),
    ("platform", "reports"),
    ("platform", "blocks"),
    ("platform", "reserved_handles"),
    ("platform", "ai_consent_events"),
    ("platform", "genial_scores"),
    ("platform", "account_devices"),
    ("platform", "genial_deletions"),
    ("platform", "genial_pauses"),
    ("platform", "agent_homes"),
    ("platform", "popularity_events"),
}


def tables(url: str) -> set[tuple[object, ...]]:
    return set(
        sql(
            url,
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE table_schema IN ('agent', 'platform')",
        )
    )


def schemas(url: str) -> set[object]:
    rows = sql(
        url,
        "SELECT schema_name FROM information_schema.schemata "
        "WHERE schema_name IN ('agent', 'platform')",
    )
    return {name for (name,) in rows}


def has_vector_extension(url: str) -> bool:
    return bool(sql(url, "SELECT 1 FROM pg_extension WHERE extname = 'vector'"))


def test_upgrade_and_downgrade_cleanly() -> None:
    with fresh_database("genai_migrations") as url:
        config = alembic_config(url)

        command.upgrade(config, "0001")
        assert has_vector_extension(url)
        assert schemas(url) == {"agent", "platform"}
        assert tables(url) == set()

        command.upgrade(config, "head")
        assert tables(url) == EXPECTED_TABLES
        hnsw = sql(
            url,
            "SELECT indexname FROM pg_indexes WHERE indexdef LIKE '%USING hnsw%' "
            "AND indexdef LIKE '%vector_cosine_ops%' ORDER BY indexname",
        )
        assert hnsw == [
            ("ix_canon_facts_embedding_hnsw",),
            ("ix_chapter_summaries_embedding_hnsw",),
            ("ix_life_events_embedding_hnsw",),
            ("ix_memory_events_embedding_hnsw",),
            ("ix_post_memory_topic_embedding_hnsw",),
        ]

        command.downgrade(config, "0001")
        assert tables(url) == set()
        assert schemas(url) == {"agent", "platform"}

        command.downgrade(config, "base")
        assert schemas(url) == set()
        assert not has_vector_extension(url)

        command.upgrade(config, "head")  # and back up again
        assert tables(url) == EXPECTED_TABLES


def test_models_match_migrations(migrated_db: str) -> None:
    def diff(connection: Connection) -> list[object]:
        context = MigrationContext.configure(
            connection,
            opts={
                "include_schemas": True,
                "include_name": lambda name, type_, _: (
                    type_ != "schema" or name in SCHEMAS
                ),
                "compare_type": True,
            },
        )
        return list(compare_metadata(context, metadata))

    async def main() -> list[object]:
        engine = create_engine(migrated_db)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(diff)
        finally:
            await engine.dispose()

    assert asyncio.run(main()) == []


def test_0006_replaces_reposts_with_dislikes_and_saves_keeping_data() -> None:
    """Existing snapshots survive in both directions; new counters read as 0."""
    with fresh_database("genai_migrations") as url:
        config = alembic_config(url)
        command.upgrade(config, "0005")
        persona, post = uuid4(), uuid4()
        sql(
            url,
            "INSERT INTO agent.personas (id, handle, status, archetype, data, "
            "schema_version) VALUES (%s, 'p', 'active', 'faceless', '{}', 1)",
            persona,
        )
        sql(
            url,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
            "media_uri, status, published_at) VALUES "
            "(%s, %s, 'image', 't', 'c', 'm', 'published', now())",
            post,
            persona,
        )
        sql(
            url,
            "INSERT INTO platform.post_metrics (post_id, views, likes, comments, "
            "reposts, shares) VALUES (%s, 10, 4, 1, 3, 2)",
            post,
        )

        command.upgrade(config, "0006")
        assert sql(
            url,
            "SELECT views, likes, dislikes, saves, shares FROM platform.post_metrics",
        ) == [(10, 4, 0, 0, 2)]
        assert check_constraints(url) >= {
            "ck_post_metrics_dislikes_non_negative",
            "ck_post_metrics_saves_non_negative",
        }
        assert "ck_post_metrics_reposts_non_negative" not in check_constraints(url)

        command.downgrade(config, "0005")
        assert sql(url, "SELECT likes, reposts FROM platform.post_metrics") == [(4, 0)]
        assert "ck_post_metrics_reposts_non_negative" in check_constraints(url)
        assert sql(
            url,
            "SELECT column_default FROM information_schema.columns "
            "WHERE table_name = 'post_metrics' AND column_name = 'reposts'",
        ) == [(None,)]  # as 0002 created it


def test_0009_gives_existing_comments_authors_and_thread_roots() -> None:
    with fresh_database("genai_migrations") as url:
        config = alembic_config(url)
        command.upgrade(config, "0008")
        persona, post = uuid4(), uuid4()
        top, reply, nested, odd = uuid4(), uuid4(), uuid4(), uuid4()
        sql(
            url,
            "INSERT INTO agent.personas (id, handle, status, archetype, data, "
            "schema_version) VALUES (%s, 'mira', 'active', 'faceless', '{}', 1)",
            persona,
        )
        sql(
            url,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
            "media_uri, status, published_at) VALUES "
            "(%s, %s, 'image', 't', 'c', 'm', 'published', now())",
            post,
            persona,
        )
        for comment, parent, author, agent in (
            (top, None, "fan", False),
            (reply, top, "mira", True),
            (nested, reply, "fan", False),
            (odd, None, "Jo!", False),
        ):
            sql(
                url,
                "INSERT INTO platform.comments (id, post_id, parent_id, "
                "author_handle, author_is_agent, text, likes) "
                "VALUES (%s, %s, %s, %s, %s, 'hi', 0)",
                comment,
                post,
                parent,
                author,
                agent,
            )

        command.upgrade(config, "0009")
        rows = sql(
            url,
            "SELECT c.id, c.root_id, u.username = c.author_handle "
            "FROM platform.comments c LEFT JOIN platform.users u ON u.id = c.user_id",
        )
        assert {row[0]: row[1:] for row in rows} == {
            top: (None, True),
            reply: (top, None),  # an agent: no user
            nested: (top, True),
            odd: (None, True),
        }
        usernames = sql(url, "SELECT username FROM platform.users ORDER BY username")
        assert len(usernames) == 2  # "fan" commented twice
        assert usernames[0] == ("fan",)
        assert str(usernames[1][0]).startswith("user_")
        assert sql(url, "SELECT count(*) FROM platform.user_credentials") == [(0,)]

        sql(
            url,
            "UPDATE platform.comments SET deleted_at = now(), user_id = NULL, "
            "author_handle = '', text = '' WHERE id = %s",
            top,
        )
        command.downgrade(config, "0008")
        assert sql(
            url, "SELECT author_handle, text FROM platform.comments WHERE id = %s", top
        ) == [("deleted", "[deleted]")]
        assert sql(url, "SELECT count(*) FROM platform.comments") == [(4,)]


def test_0010_marks_only_the_seeded_posts_metrics_as_seeded() -> None:
    with fresh_database("genai_migrations") as url:
        config = alembic_config(url)
        command.upgrade(config, "0009")
        persona, seeded, other = uuid4(), uuid4(), uuid4()
        sql(
            url,
            "INSERT INTO agent.personas (id, handle, status, archetype, data, "
            "schema_version) VALUES (%s, 'mira', 'active', 'faceless', '{}', 1)",
            persona,
        )
        for post, media in (
            (seeded, "fake://media/seed-mira.png"),
            (other, "fake://media/0b1c.png"),
        ):
            sql(
                url,
                "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
                "media_uri, status, published_at) VALUES "
                "(%s, %s, 'image', 't', 'c', %s, 'published', now())",
                post,
                persona,
                media,
            )
            sql(
                url,
                "INSERT INTO platform.post_metrics (post_id, views, likes, comments, "
                "shares) VALUES (%s, 120, 14, 2, 2)",
                post,
            )

        for _ in range(2):  # also after a downgrade
            command.upgrade(config, "0010")
            rows = sql(
                url,
                "SELECT post_id, seeded, views, avg_watch_time_s, completion_rate "
                "FROM platform.post_metrics",
            )
            assert set(rows) == {
                (seeded, True, 120, None, None),
                (other, False, 120, None, None),
            }
            assert check_constraints(url) >= {
                "ck_post_metrics_avg_watch_time_s_non_negative",
                "ck_post_metrics_completion_rate",
            }
            command.downgrade(config, "0009")


def test_0011_moves_past_spend_both_ways() -> None:
    """So upgrading in the middle of a day doesn't reset its budgets."""
    with fresh_database("genai_migrations") as url:
        config = alembic_config(url)
        command.upgrade(config, "0010")
        llm, embedding = uuid4(), uuid4()
        for row in (
            (llm, "Plan", "anthropic/claude-sonnet-5-5", "0.25", None),
            (embedding, "Embed", "openai/text-embedding-3-small", "0.0001", NOON),
        ):
            sql(
                url,
                "INSERT INTO agent.llm_spend (id, day, step, model, amount_eur, "
                "settled_at, created_at) "
                "VALUES (%s, '2026-11-29', %s, %s, %s, %s, '2026-11-29 12:00+00')",
                *row,
            )
        before = sql(url, "SELECT * FROM agent.llm_spend ORDER BY id")

        command.upgrade(config, "0011")
        rows = sql(
            url,
            "SELECT id, ts, category, provider, model, cost_usd, settled_at, demo "
            "FROM agent.cost_events",
        )
        assert set(rows) == {
            (
                llm,
                NOON,
                "llm",
                "anthropic",
                "claude-sonnet-5-5",
                Decimal("0.25"),
                None,
                False,
            ),
            (
                embedding,
                NOON,
                "embedding",
                "openai",
                "text-embedding-3-small",
                Decimal("0.0001"),
                NOON,
                False,
            ),
        }

        sql(
            url,
            "INSERT INTO agent.cost_events (id, ts, category, provider, model, step, "
            "cost_usd, demo) VALUES (%s, now(), 'llm', 'p', 'm', 's', 1, true)",
            uuid4(),
        )
        command.downgrade(config, "0010")  # without the demo event
        assert sql(url, "SELECT * FROM agent.llm_spend ORDER BY id") == before


def check_constraints(url: str) -> set[object]:
    rows = sql(
        url,
        "SELECT conname FROM pg_constraint WHERE contype = 'c' "
        "AND conrelid = 'platform.post_metrics'::regclass",
    )
    return {name for (name,) in rows}


def test_the_spawns_switch_is_seeded_off() -> None:
    with fresh_database("genai_seed") as url:
        command.upgrade(alembic_config(url), "head")
        assert sql(url, "SELECT name, enabled FROM platform.switches") == [
            ("spawns", False)
        ]
