"""Moderation records go a year after the decision; a ban in force stays (ADR 0074)."""

import asyncio
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.queries.expiry import sweep
from tests.world import World

pytestmark = pytest.mark.integration

YEAR_AGO = "now() - interval '366 days'"
RECENT = "now() - interval '300 days'"


def report(world: World, user: UUID, decided: str | None) -> UUID:
    report_id = uuid4()
    world.sql(
        "INSERT INTO platform.reports (id, user_id, target_type, target_id, reason, "
        f"status, decided_at) VALUES (%s, %s, 'post', %s, 'spam', %s, {decided or 'NULL'})",
        report_id,
        user,
        uuid4(),
        "no_action" if decided else "received",
    )
    return report_id


def decision(world: World, made: str) -> UUID:
    decision_id = uuid4()
    world.sql(
        "INSERT INTO platform.moderation_decisions (id, created_at, decided_by, action, "
        f"target_type, target_id) VALUES (%s, {made}, 'antoine', 'keep', 'post', %s)",
        decision_id,
        uuid4(),
    )
    return decision_id


def restriction(
    world: World,
    user: UUID,
    kind: str,
    made: str,
    *,
    ends: str = "NULL",
    lifted: str = "NULL",
    appeal: str | None = None,
) -> UUID:
    restriction_id = uuid4()
    world.sql(
        "INSERT INTO platform.restrictions (id, user_id, kind, reason, created_at, "
        "ends_at, lifted_at, appeal_status, appeal_text, appealed_at) VALUES "
        f"(%s, %s, %s, 'A reason.', {made}, {ends}, {lifted}, %s, %s, "
        f"{'now()' if appeal else 'NULL'})",
        restriction_id,
        user,
        kind,
        appeal,
        "Please." if appeal else None,
    )
    return restriction_id


def test_a_year_after_the_decision_moderation_records_go(
    http: TestClient, world: World
) -> None:
    user = world.user("someone").id
    old_report, new_report, open_report = (
        report(world, user, YEAR_AGO),
        report(world, user, RECENT),
        report(world, user, None),
    )
    old_decision, new_decision = decision(world, YEAR_AGO), decision(world, RECENT)
    gone = [
        restriction(world, user, "muted", YEAR_AGO, ends=YEAR_AGO),
        restriction(world, user, "banned", YEAR_AGO, lifted=YEAR_AGO),
        restriction(world, user, "comment_hidden", YEAR_AGO),
    ]
    kept = [
        restriction(world, user, "banned", YEAR_AGO),  # in force
        restriction(world, user, "muted", RECENT, ends=RECENT),
        restriction(world, user, "comment_hidden", YEAR_AGO, appeal="open"),
        restriction(world, user, "banned", YEAR_AGO, lifted=RECENT),
    ]

    asyncio.run(sweep(http.app.state.services))  # type: ignore[attr-defined]

    ids = [str(i) for i in (old_report, new_report, open_report)]
    left = {str(row[0]) for row in world.sql("SELECT id FROM platform.reports")}
    assert left == set(ids[1:])
    decisions = {
        str(r[0]) for r in world.sql("SELECT id FROM platform.moderation_decisions")
    }
    assert decisions == {str(new_decision)} and str(old_decision) not in decisions
    restrictions = {r[0] for r in world.sql("SELECT id FROM platform.restrictions")}
    assert restrictions == set(kept) and not restrictions & set(gone)
