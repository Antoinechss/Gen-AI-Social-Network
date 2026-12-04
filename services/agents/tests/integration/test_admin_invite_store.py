"""Invite codes, over real rows."""

from datetime import UTC, datetime, timedelta

import pytest

from genai_social.admin.invites import PostgresInviteStore, code_hash
from genai_social.admin.moderation import ModerationError, ReasonRequired
from genai_social.db.engine import Sessions
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 4, 12, tzinfo=UTC)


def test_codes_are_made_listed_and_revoked_and_only_hashed(db: str) -> None:
    async def scenario(sessions: Sessions) -> str:
        store = PostgresInviteStore(sessions)
        with pytest.raises(ReasonRequired):
            await store.create(["ana@example.org"], "admin", NOW)
        first, second = await store.create(["Ana", " ", "Bo"], "admin", NOW)
        listed = await store.invites(NOW)
        assert [(i.label, i.state) for i in listed] == [
            ("Ana", "unused"),
            ("Bo", "unused"),
        ]
        assert listed[0].expires_at == NOW + timedelta(days=30)
        await store.revoke(listed[0].id, "admin", NOW)
        with pytest.raises(ModerationError):
            await store.revoke(listed[0].id, "admin", NOW)
        later = await store.invites(NOW + timedelta(days=31))
        assert [i.state for i in later] == ["revoked", "expired"]
        assert first.code != second.code
        return first.code

    code = run_db(db, scenario)
    [(stored, last4)] = sql(
        db, "SELECT code_hash, last4 FROM platform.invite_codes WHERE label = 'Ana'"
    )
    assert (stored, last4) == (code_hash(code), code[-4:])
