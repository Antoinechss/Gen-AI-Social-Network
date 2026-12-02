"""Reports for moderation: the four human-content reasons, usernames as a target, an
outcome the reporter can read, and comments hidden after three reports (issue #100).

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-03 00:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0024"
down_revision: str | Sequence[str] | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_REASONS = (
    "spam, harassment, hate, violence, sexual_content, self_harm, misinformation, "
    "impersonation, intellectual_property, other"
)
NEW_REASONS = (
    OLD_REASONS
    + ", sexual_minors, threat_or_violence, hate_or_harassment, private_data"
)


def _in(values: str) -> str:
    return ", ".join(f"'{value.strip()}'" for value in values.split(","))


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_reports_reason"), "reports", schema="platform", type_="check"
    )
    op.drop_constraint(
        op.f("ck_reports_target_type"), "reports", schema="platform", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_reports_reason"),
        "reports",
        f"reason IN ({_in(NEW_REASONS)})",
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_reports_target_type"),
        "reports",
        "target_type IN ('post', 'comment', 'username')",
        schema="platform",
    )
    op.add_column(
        "reports",
        sa.Column(
            "status", sa.String(length=16), server_default="received", nullable=False
        ),
        schema="platform",
    )
    op.add_column(
        "reports",
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        schema="platform",
    )
    op.add_column(
        "reports",
        sa.Column("reported_username", sa.Text(), nullable=True),
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_reports_status"),
        "reports",
        "status IN ('received', 'action_taken', 'no_action')",
        schema="platform",
    )
    op.create_index(
        op.f("ix_reports_target_type_target_id_status"),
        "reports",
        ["target_type", "target_id", "status"],
        schema="platform",
    )
    op.create_index(
        op.f("ix_reports_user_id_created_at"),
        "reports",
        ["user_id", "created_at"],
        schema="platform",
    )
    op.add_column(
        "comments",
        sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=True),
        schema="platform",
    )


def downgrade() -> None:
    op.drop_column("comments", "hidden_at", schema="platform")
    op.drop_index(op.f("ix_reports_user_id_created_at"), "reports", schema="platform")
    op.drop_index(
        op.f("ix_reports_target_type_target_id_status"), "reports", schema="platform"
    )
    # The old checks can't hold these reports: they are removed.
    op.execute(
        "DELETE FROM platform.reports WHERE target_type = 'username' OR reason IN "
        "('sexual_minors', 'threat_or_violence', 'hate_or_harassment', 'private_data')"
    )
    op.drop_constraint(
        op.f("ck_reports_status"), "reports", schema="platform", type_="check"
    )
    op.drop_column("reports", "reported_username", schema="platform")
    op.drop_column("reports", "decided_at", schema="platform")
    op.drop_column("reports", "status", schema="platform")
    op.drop_constraint(
        op.f("ck_reports_target_type"), "reports", schema="platform", type_="check"
    )
    op.drop_constraint(
        op.f("ck_reports_reason"), "reports", schema="platform", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_reports_target_type"),
        "reports",
        "target_type IN ('post', 'comment')",
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_reports_reason"),
        "reports",
        f"reason IN ({_in(OLD_REASONS)})",
        schema="platform",
    )
