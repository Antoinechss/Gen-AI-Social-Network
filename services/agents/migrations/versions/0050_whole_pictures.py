"""A genial's whole pictures: for its owner (angles, signed links) and one public whole picture
for the large view of its profile; and the voice jobs that were never marked done.

- `platform.genial_pictures`: the chosen look first, then the angles, as `media://` files.
  Filled for the genials already made from the spawn's saved state.
- `platform.agent_avatars.picture_name`: the public whole picture (made by
  `python -m genai_social.spawn.pictures`, or at the approval for a new genial).
- A `create-voice` job ends `generated` (its output is the voice id: there is no file to save), and
  was read as unfinished by the Generation page. It is `stored` now: the rows that were left
  as `generated` are fixed.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-16 12:00:00.000000

"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0050"
down_revision: str | Sequence[str] | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LABELS = {
    "front_full": "Full length",
    "three_quarter": "Three-quarter",
    "side": "Side",
    "back": "Back",
}
NAME = r"'^[0-9a-f-]{36}\.jpg$'"


def upgrade() -> None:
    op.add_column(
        "agent_avatars",
        sa.Column("picture_name", sa.Text(), nullable=True),
        schema="platform",
    )
    op.create_check_constraint(
        op.f("ck_agent_avatars_picture_name"),
        "agent_avatars",
        f"picture_name IS NULL OR picture_name ~ {NAME}",
        schema="platform",
    )
    op.create_unique_constraint(
        op.f("uq_agent_avatars_picture_name"),
        "agent_avatars",
        ["picture_name"],
        schema="platform",
    )
    op.create_table(
        "genial_pictures",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("label", sa.String(length=40), nullable=False),
        sa.Column("media_uri", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_genial_pictures_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "persona_id", "position", name=op.f("pk_genial_pictures")
        ),
        schema="platform",
    )
    _backfill(op.get_bind())
    for table in ("agent.media_jobs", "platform.spawn_jobs"):
        op.execute(
            f"UPDATE {table} SET status = 'stored' WHERE kind = 'voice' AND status = 'generated'"
        )


def _backfill(bind: sa.Connection) -> None:
    """The pictures of the genials already made, from the state their spawn saved."""
    rows = bind.execute(
        sa.text(
            "SELECT s.persona_id, s.state FROM platform.spawns s "
            "JOIN agent.personas p ON p.id = s.persona_id WHERE s.state IS NOT NULL"
        )
    ).all()
    for persona_id, state in rows:
        data = state if isinstance(state, dict) else json.loads(state)
        pictures: list[tuple[str, str]] = []
        picked = data.get("picked")
        front = next(
            (
                look.get("media_uri")
                for look in data.get("looks", [])
                if look.get("index") == picked
            ),
            None,
        )
        if front:
            pictures.append(("Front", front))
        for angle in data.get("angles", []):
            if angle.get("media_uri"):
                name = str(angle.get("name", ""))
                pictures.append(
                    (
                        LABELS.get(name, name.replace("_", " ").capitalize())[:40],
                        angle["media_uri"],
                    )
                )
        for position, (label, uri) in enumerate(pictures):
            bind.execute(
                sa.text(
                    "INSERT INTO platform.genial_pictures (persona_id, position, label, media_uri) "
                    "VALUES (:p, :n, :l, :u) ON CONFLICT DO NOTHING"
                ),
                {"p": persona_id, "n": position, "l": label, "u": uri},
            )


def downgrade() -> None:
    op.drop_table("genial_pictures", schema="platform")
    op.drop_constraint(
        op.f("uq_agent_avatars_picture_name"),
        "agent_avatars",
        schema="platform",
        type_="unique",
    )
    op.drop_constraint(
        op.f("ck_agent_avatars_picture_name"),
        "agent_avatars",
        schema="platform",
        type_="check",
    )
    op.drop_column("agent_avatars", "picture_name", schema="platform")
