"""The Users pages' queries, over real rows."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from genai_social.admin.users import PAGE, PostgresUserStore
from genai_social.db.engine import Sessions
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


def add_user(
    db: str,
    name: str,
    *,
    email: str | None,
    confirmed: bool = False,
    required: bool = True,
    at: datetime = NOW,
) -> object:
    user = uuid4()
    sql(
        db,
        "INSERT INTO platform.users (id, username, created_at) VALUES (%s, %s, %s)",
        user,
        name,
        at,
    )
    if email:
        sql(
            db,
            "INSERT INTO platform.user_credentials (user_id, email, password_hash, "
            "email_confirmed_at, confirmation_required) VALUES (%s, %s, 'x', %s, %s)",
            user,
            email,
            NOW if confirmed else None,
            required,
        )
    return user


def users(db: str, query: str = ""):  # type: ignore[no-untyped-def]
    async def scenario(sessions: Sessions):  # type: ignore[no-untyped-def]
        return await PostgresUserStore(sessions).users(query)

    return run_db(db, scenario)


def test_it_lists_the_newest_first_with_how_each_one_signs_in_and_confirmation(
    db: str,
) -> None:
    add_user(
        db,
        "old_one",
        email="old@example.com",
        required=False,
        at=NOW - timedelta(days=9),
    )
    add_user(
        db, "sam", email="sam@example.com", confirmed=True, at=NOW - timedelta(days=1)
    )
    apple = add_user(db, "apple_fan", email=None, at=NOW - timedelta(days=2))
    sql(
        db,
        "INSERT INTO platform.user_identities (provider, subject, user_id, email) "
        "VALUES ('apple', 's1', %s, 'fan@example.com')",
        apple,
    )
    add_user(db, "seeded", email=None, at=NOW - timedelta(days=3))
    found = {u.username: u for u in users(db)}
    assert [u.username for u in users(db)] == ["sam", "apple_fan", "seeded", "old_one"]
    assert found["sam"].confirmed is True and found["sam"].via == "email"
    assert found["old_one"].confirmed is False and found["old_one"].existing is True
    assert found["apple_fan"].via == "apple" and found["apple_fan"].confirmed is True
    assert found["apple_fan"].email == "fan@example.com"
    assert found["seeded"].via == "seeded" and found["seeded"].confirmed is None


def test_it_searches_username_and_email_and_treats_wildcards_as_text(db: str) -> None:
    add_user(db, "jade_vnc", email="jade@example.com")
    add_user(db, "sam", email="sam.smith@example.com")
    assert [u.username for u in users(db, "JADE")] == ["jade_vnc"]
    assert [u.username for u in users(db, "smith@")] == ["sam"]
    assert users(db, "%") == []  # not "everything"
    assert [u.username for u in users(db, "_vnc")] == ["jade_vnc"]


def test_the_list_is_cut_to_a_page(db: str) -> None:
    for n in range(PAGE + 3):
        add_user(db, f"user_{n:03d}", email=None, at=NOW - timedelta(minutes=n))
    assert len(users(db)) == PAGE


def test_it_counts_what_a_user_did_and_knows_when_they_were_last_seen(db: str) -> None:
    jade = add_user(db, "jade", email="jade@example.com")
    sam = add_user(db, "sam", email="sam@example.com")
    for session, minutes in ((uuid4(), 30), (uuid4(), 5)):
        sql(
            db,
            "INSERT INTO platform.events (event_id, kind, user_id, session_id, occurred_at) "
            "VALUES (%s, 'app_open', %s, %s, %s)",
            uuid4(),
            jade,
            session,
            NOW - timedelta(minutes=minutes),
        )
    sql(
        db,
        "INSERT INTO platform.sparks_ledger (id, user_id, delta, reason) VALUES (%s, %s, 10, 'grant'), (%s, %s, -3, 'nudge')",
        uuid4(),
        jade,
        uuid4(),
        jade,
    )
    sql(
        db,
        "INSERT INTO platform.reports (id, user_id, target_type, target_id, reason) VALUES (%s, %s, 'post', %s, 'spam')",
        uuid4(),
        jade,
        uuid4(),
    )
    found = {u.username: u for u in users(db)}
    assert found["jade"].last_seen == NOW - timedelta(minutes=5)
    assert found["jade"].sparks == 7 and found["jade"].reports == 1
    assert found["sam"].last_seen is None and found["sam"].sparks == 0
    assert found["sam"].comments == found["sam"].likes == found["sam"].nudges == 0
    assert sam is not None


def test_the_page_of_one_user_has_what_they_own_and_did(db: str) -> None:
    jade = add_user(db, "jade", email="jade@example.com")

    async def scenario(sessions: Sessions):  # type: ignore[no-untyped-def]
        store = PostgresUserStore(sessions)
        return await store.user("jade"), await store.user("nobody")

    detail, missing = run_db(db, scenario)
    assert missing is None and detail is not None
    assert detail.line.username == "jade" and detail.opens == 0
    assert not detail.genials and not detail.comments and not detail.nudges
    assert jade is not None
