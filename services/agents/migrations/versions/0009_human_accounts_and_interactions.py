"""Human accounts, sessions and interactions, for services/api.

Comments get a thread root, a human author and tombstones. Every human comment now
needs an author, so each existing author gets a user without credentials (nobody can
sign in as them). Downgrading keeps the comments and drops the rest; tombstones become
"[deleted]" comments.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-29 19:53:18.731517

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


BACKFILL_ROOTS = """
WITH RECURSIVE threads AS (
    SELECT id, id AS root_id FROM platform.comments WHERE parent_id IS NULL
    UNION ALL
    SELECT c.id, t.root_id
    FROM platform.comments c JOIN threads t ON c.parent_id = t.id
)
UPDATE platform.comments c SET root_id = t.root_id
FROM threads t WHERE c.id = t.id AND c.parent_id IS NOT NULL
"""

# Handles that aren't valid usernames get a generated one (same input, same username).
USERNAME = """
CASE WHEN author_handle ~ '^[a-z0-9_]{3,30}$' THEN author_handle
     ELSE 'user_' || substr(md5(author_handle), 1, 16) END
"""

BACKFILL_USERS = f"""
INSERT INTO platform.users (id, username, created_at)
SELECT gen_random_uuid(), {USERNAME}, min(created_at)
FROM platform.comments WHERE NOT author_is_agent
GROUP BY 2
"""

BACKFILL_AUTHORS = f"""
UPDATE platform.comments c SET user_id = u.id, author_handle = u.username
FROM platform.users u
WHERE NOT c.author_is_agent AND u.username = {USERNAME}
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "devices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=True),
        sa.Column("app_version", sa.String(length=32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "platform IN ('ios', 'android', 'web')", name=op.f("ck_devices_platform")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
        schema="platform",
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(length=30), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "username ~ '^[a-z0-9_]{3,30}$'", name=op.f("ck_users_username")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("username", name=op.f("uq_users_username")),
        schema="platform",
    )
    op.create_table(
        "blocks",
        sa.Column("blocker_id", sa.Uuid(), nullable=False),
        sa.Column("blocked_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("blocker_id <> blocked_id", name=op.f("ck_blocks_not_self")),
        sa.ForeignKeyConstraint(
            ["blocked_id"],
            ["platform.users.id"],
            name=op.f("fk_blocks_blocked_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["blocker_id"],
            ["platform.users.id"],
            name=op.f("fk_blocks_blocker_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("blocker_id", "blocked_id", name=op.f("pk_blocks")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_blocks_blocked_id"),
        "blocks",
        ["blocked_id"],
        unique=False,
        schema="platform",
    )
    op.create_table(
        "follows",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_follows_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_follows_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "persona_id", name=op.f("pk_follows")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_follows_persona_id"),
        "follows",
        ["persona_id"],
        unique=False,
        schema="platform",
    )
    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(length=8), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reason IN ('spam', 'harassment', 'hate', 'violence', 'sexual_content', 'self_harm', 'misinformation', 'impersonation', 'intellectual_property', 'other')",
            name=op.f("ck_reports_reason"),
        ),
        sa.CheckConstraint(
            "target_type IN ('post', 'comment')", name=op.f("ck_reports_target_type")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_reports_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reports")),
        sa.UniqueConstraint(
            "user_id",
            "target_type",
            "target_id",
            name=op.f("uq_reports_user_id_target_type_target_id"),
        ),
        schema="platform",
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "num_nonnulls(user_id, device_id) = 1", name=op.f("ck_sessions_owner")
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["platform.devices.id"],
            name=op.f("fk_sessions_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_sessions_device_id"),
        "sessions",
        ["device_id"],
        unique=False,
        schema="platform",
    )
    op.create_index(
        op.f("ix_sessions_user_id"),
        "sessions",
        ["user_id"],
        unique=False,
        schema="platform",
    )
    op.create_table(
        "user_credentials",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "email = lower(email)", name=op.f("ck_user_credentials_email")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_user_credentials_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_credentials")),
        sa.UniqueConstraint("email", name=op.f("uq_user_credentials_email")),
        schema="platform",
    )
    op.create_table(
        "reactions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(length=8), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "type IN ('like', 'dislike')", name=op.f("ck_reactions_type")
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["platform.posts.id"],
            name=op.f("fk_reactions_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_reactions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "post_id", name=op.f("pk_reactions")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_reactions_post_id_type"),
        "reactions",
        ["post_id", "type"],
        unique=False,
        schema="platform",
    )
    op.create_table(
        "refresh_tokens",
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["platform.sessions.id"],
            name=op.f("fk_refresh_tokens_session_id_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_refresh_tokens")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_refresh_tokens_session_id"),
        "refresh_tokens",
        ["session_id"],
        unique=False,
        schema="platform",
    )
    op.create_table(
        "saves",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["platform.posts.id"],
            name=op.f("fk_saves_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_saves_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "post_id", name=op.f("pk_saves")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_saves_post_id"), "saves", ["post_id"], unique=False, schema="platform"
    )
    op.create_table(
        "share_links",
        sa.Column("slug", sa.String(length=32), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=True),
        sa.Column("persona_id", sa.Uuid(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("channel", sa.String(length=16), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "channel IN ('copy_link', 'whatsapp', 'instagram', 'messages', 'x', 'other')",
            name=op.f("ck_share_links_channel"),
        ),
        sa.CheckConstraint(
            "num_nonnulls(post_id, persona_id) = 1", name=op.f("ck_share_links_target")
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["platform.devices.id"],
            name=op.f("fk_share_links_device_id_devices"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_share_links_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["platform.posts.id"],
            name=op.f("fk_share_links_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_share_links_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("slug", name=op.f("pk_share_links")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_share_links_device_id"),
        "share_links",
        ["device_id"],
        unique=False,
        schema="platform",
    )
    op.create_index(
        op.f("ix_share_links_post_id"),
        "share_links",
        ["post_id"],
        unique=False,
        schema="platform",
    )
    op.create_index(
        op.f("ix_share_links_user_id"),
        "share_links",
        ["user_id"],
        unique=False,
        schema="platform",
    )
    op.create_table(
        "views",
        sa.Column("view_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("watch_time_ms", sa.Integer(), nullable=False),
        sa.Column("completion", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source IN ('for_you', 'following', 'agent_profile', 'share_link', 'saved', 'liked', 'other')",
            name=op.f("ck_views_source"),
        ),
        sa.CheckConstraint(
            "completion BETWEEN 0 AND 10", name=op.f("ck_views_completion")
        ),
        sa.CheckConstraint(
            "num_nonnulls(user_id, device_id) >= 1", name=op.f("ck_views_viewer")
        ),
        sa.CheckConstraint(
            "watch_time_ms BETWEEN 0 AND 86400000", name=op.f("ck_views_watch_time_ms")
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["platform.devices.id"],
            name=op.f("fk_views_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["platform.posts.id"],
            name=op.f("fk_views_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_views_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("view_id", name=op.f("pk_views")),
        schema="platform",
    )
    op.create_index(
        op.f("ix_views_device_id"),
        "views",
        ["device_id"],
        unique=False,
        schema="platform",
    )
    op.create_index(
        op.f("ix_views_post_id_created_at"),
        "views",
        ["post_id", "created_at"],
        unique=False,
        schema="platform",
    )
    op.create_index(
        op.f("ix_views_user_id"), "views", ["user_id"], unique=False, schema="platform"
    )
    op.create_table(
        "comment_likes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("comment_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["comment_id"],
            ["platform.comments.id"],
            name=op.f("fk_comment_likes_comment_id_comments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["platform.users.id"],
            name=op.f("fk_comment_likes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_comment_likes")),
        sa.UniqueConstraint(
            "comment_id", "user_id", name=op.f("uq_comment_likes_comment_id_user_id")
        ),
        schema="platform",
    )
    op.create_index(
        op.f("ix_comment_likes_user_id"),
        "comment_likes",
        ["user_id"],
        unique=False,
        schema="platform",
    )
    op.add_column(
        "comments", sa.Column("root_id", sa.Uuid(), nullable=True), schema="platform"
    )
    op.add_column(
        "comments", sa.Column("user_id", sa.Uuid(), nullable=True), schema="platform"
    )
    op.add_column(
        "comments",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        schema="platform",
    )
    op.create_index(
        op.f("ix_comments_parent_id"),
        "comments",
        ["parent_id"],
        unique=False,
        schema="platform",
    )
    op.create_index(
        op.f("ix_comments_root_id_created_at"),
        "comments",
        ["root_id", "created_at"],
        unique=False,
        schema="platform",
    )
    op.create_index(
        op.f("ix_comments_user_id"),
        "comments",
        ["user_id"],
        unique=False,
        schema="platform",
    )
    op.create_foreign_key(
        op.f("fk_comments_root_id_comments"),
        "comments",
        "comments",
        ["root_id"],
        ["id"],
        source_schema="platform",
        referent_schema="platform",
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        op.f("fk_comments_user_id_users"),
        "comments",
        "users",
        ["user_id"],
        ["id"],
        source_schema="platform",
        referent_schema="platform",
    )
    op.execute(BACKFILL_ROOTS)
    op.execute(BACKFILL_USERS)
    op.execute(BACKFILL_AUTHORS)
    # Validating the constraints below needs the foreign key checks above done.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.create_check_constraint(
        op.f("ck_comments_thread"),
        "comments",
        "(parent_id IS NULL) = (root_id IS NULL)",
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_comments_author"),
        "comments",
        "CASE WHEN deleted_at IS NULL THEN author_is_agent = (user_id IS NULL) "
        "ELSE user_id IS NULL AND author_handle = '' AND text = '' END",
        schema="platform",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f("ck_comments_author"), "comments", schema="platform", type_="check"
    )
    op.drop_constraint(
        op.f("ck_comments_thread"), "comments", schema="platform", type_="check"
    )
    op.execute(
        "UPDATE platform.comments SET author_handle = 'deleted', text = '[deleted]' "
        "WHERE deleted_at IS NOT NULL"
    )
    op.drop_constraint(
        op.f("fk_comments_user_id_users"),
        "comments",
        schema="platform",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_comments_root_id_comments"),
        "comments",
        schema="platform",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_comments_user_id"), table_name="comments", schema="platform")
    op.drop_index(
        op.f("ix_comments_root_id_created_at"), table_name="comments", schema="platform"
    )
    op.drop_index(
        op.f("ix_comments_parent_id"), table_name="comments", schema="platform"
    )
    op.drop_column("comments", "deleted_at", schema="platform")
    op.drop_column("comments", "user_id", schema="platform")
    op.drop_column("comments", "root_id", schema="platform")
    op.drop_index(
        op.f("ix_comment_likes_user_id"), table_name="comment_likes", schema="platform"
    )
    op.drop_table("comment_likes", schema="platform")
    op.drop_index(op.f("ix_views_user_id"), table_name="views", schema="platform")
    op.drop_index(
        op.f("ix_views_post_id_created_at"), table_name="views", schema="platform"
    )
    op.drop_index(op.f("ix_views_device_id"), table_name="views", schema="platform")
    op.drop_table("views", schema="platform")
    op.drop_index(
        op.f("ix_share_links_user_id"), table_name="share_links", schema="platform"
    )
    op.drop_index(
        op.f("ix_share_links_post_id"), table_name="share_links", schema="platform"
    )
    op.drop_index(
        op.f("ix_share_links_device_id"), table_name="share_links", schema="platform"
    )
    op.drop_table("share_links", schema="platform")
    op.drop_index(op.f("ix_saves_post_id"), table_name="saves", schema="platform")
    op.drop_table("saves", schema="platform")
    op.drop_index(
        op.f("ix_refresh_tokens_session_id"),
        table_name="refresh_tokens",
        schema="platform",
    )
    op.drop_table("refresh_tokens", schema="platform")
    op.drop_index(
        op.f("ix_reactions_post_id_type"), table_name="reactions", schema="platform"
    )
    op.drop_table("reactions", schema="platform")
    op.drop_table("user_credentials", schema="platform")
    op.drop_index(op.f("ix_sessions_user_id"), table_name="sessions", schema="platform")
    op.drop_index(
        op.f("ix_sessions_device_id"), table_name="sessions", schema="platform"
    )
    op.drop_table("sessions", schema="platform")
    op.drop_table("reports", schema="platform")
    op.drop_index(
        op.f("ix_follows_persona_id"), table_name="follows", schema="platform"
    )
    op.drop_table("follows", schema="platform")
    op.drop_index(op.f("ix_blocks_blocked_id"), table_name="blocks", schema="platform")
    op.drop_table("blocks", schema="platform")
    op.drop_table("users", schema="platform")
    op.drop_table("devices", schema="platform")
