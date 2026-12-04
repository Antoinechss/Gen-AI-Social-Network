"""One Alembic head. Two branches that each add a migration give two, and nothing else
notices until someone runs `alembic upgrade head`. CI tests a pull request merged into
main, so this fails exactly when two of them conflict: merge main, then renumber your
migration after the newest one (new file, `revision`, `down_revision`)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[1]


def test_the_migrations_have_exactly_one_head() -> None:
    script = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))
    heads = sorted(script.get_heads())
    assert len(heads) == 1, (
        f"{len(heads)} Alembic heads: {', '.join(heads) or 'none'}. Merge main, then "
        "renumber your migration after the newest one."
    )


def test_every_migration_is_in_the_chain() -> None:
    """A file whose revision isn't reachable from the head would never run."""
    script = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))
    (head,) = script.get_heads()
    chain = {revision.revision for revision in script.walk_revisions(head=head)}
    files = {revision.revision for revision in script.walk_revisions(head="heads")}
    assert files == chain
