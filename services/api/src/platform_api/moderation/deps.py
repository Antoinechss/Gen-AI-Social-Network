"""Request dependencies that score a text before the request takes any lock.

FastAPI resolves a route's dependencies in the order of its parameters, so a route lists
these before its `UserWriter` or `AccountOwner`: the classifier is then called with no
row locked and no connection held (ADR 0023). They never raise for a bad token: the
caller dependency that follows does.
"""

from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.confirmation import refuse_unconfirmed
from platform_api.context import Credentials, Services, ServicesDep
from platform_api.moderation.service import (
    Judgement,
    Prejudged,
    judge_spawn_form,
    judge_username,
    prejudge_comment,
    refuse_private_data,
    spawn_refusal,
)
from platform_api.moderation.verdict import Verdict
from platform_api.problems import Problem
from platform_api.queries import plans, spawn
from platform_api.queries.posts import require_post
from platform_api.restrictions import refuse_banned, refuse_muted
from platform_api.tables import UserRow


def _user_id(services: Services, credentials: Credentials) -> UUID | None:
    if credentials is None:
        return None
    try:
        identity = services.tokens.read(credentials.credentials)
    except Problem:
        return None
    return identity.id if identity.kind == "user" else None


async def _post_exists(session: AsyncSession, post_id: UUID) -> bool:
    try:
        await require_post(session, post_id)
    except Problem:
        return False
    return True


@dataclass(frozen=True)
class JudgedComment:
    request: schemas.CreateCommentRequest
    prejudged: Prejudged


async def judge_comment(
    services: ServicesDep,
    credentials: Credentials,
    post_id: UUID,
    body: schemas.CreateCommentRequest,
) -> JudgedComment:
    user = _user_id(services, credentials)
    if user is None:
        return JudgedComment(body, Prejudged())
    services.limiter.hit("comment", str(user))
    # Before the paid call: nothing is judged for someone who can't comment anyway.
    async with services.sessions() as session:
        await refuse_banned(session, user)
        await refuse_muted(session, user)
        await refuse_unconfirmed(session, user, services.settings)
    return JudgedComment(
        body,
        await prejudge_comment(
            services.sessions,
            services.moderator,
            user,
            post_id,
            body.text,
            _post_exists,
        ),
    )


@dataclass(frozen=True)
class JudgedUsername:
    request: schemas.UpdateMeRequest
    judgement: Judgement


SPAWN_BLOCKED = "This form can't be used."
_NOT_JUDGED = Judgement(Verdict("publish"), scored=True)


async def judge_new_username(
    services: ServicesDep, credentials: Credentials, body: schemas.UpdateMeRequest
) -> JudgedUsername:
    user = _user_id(services, credentials)
    if user is None or not services.moderator.enabled:
        return JudgedUsername(body, _NOT_JUDGED)
    # Each judgement is a paid call: counted, and not made for the name they already have.
    services.limiter.hit("username", str(user))
    async with services.sessions() as session:
        await refuse_banned(session, user)
        current = await session.scalar(
            select(UserRow.username).where(UserRow.id == user)
        )
    if current == body.username:
        return JudgedUsername(body, _NOT_JUDGED)
    return JudgedUsername(body, await judge_username(services.moderator, body.username))


@dataclass(frozen=True)
class JudgedSignup:
    request: schemas.SignupRequest
    judgement: Judgement


async def judge_signup(
    services: ServicesDep, body: schemas.SignupRequest
) -> JudgedSignup:
    """Listed before the session in the route, which would otherwise hold a connection
    (a device token is checked in the database) during the call. The sign-up limit per
    address is counted before this, by the route's own dependency."""
    if isinstance(body, schemas.OAuthSignup):
        return JudgedSignup(body, _NOT_JUDGED)
    return JudgedSignup(body, await judge_username(services.moderator, body.username))


@dataclass(frozen=True)
class JudgedSpawn:
    request: schemas.CreateSpawnRequest
    form: dict[str, Any] | None
    """The form to keep; None when the spawn already exists (`replay`) or the caller
    isn't a user (the route says why)."""
    key: UUID | None
    replay: UUID | None = None
    """The spawn an earlier request with the same `Idempotency-Key` made."""
    attempt: UUID | None = None


async def judge_new_spawn(
    services: ServicesDep,
    credentials: Credentials,
    body: schemas.CreateSpawnRequest,
    idempotency_key: Annotated[UUID | None, Header()] = None,
) -> JudgedSpawn:
    """Everything before the form is kept, in the order that spends least: the free
    checks, the kill switch, the one active spawn, the 2 a day, then the paid judgement,
    which fails closed (ADR 0038). No lock is held and no connection is used during the
    call. A refused form is not kept, but its attempt is: it was a paid call."""
    user = _user_id(services, credentials)
    if user is None:  # not signed in: the route's own dependency answers
        return JudgedSpawn(body, None, idempotency_key)
    form = spawn.clean_form(body)
    config = services.settings
    async with services.sessions() as session:
        await refuse_banned(session, user)
        await refuse_muted(session, user)
        await refuse_unconfirmed(session, user, services.settings)
        replay = await spawn.precheck(
            session,
            user,
            idempotency_key,
            paused=config.spawns_paused,
            per_day=config.spawns_per_day,
        )
    if replay is not None:
        return JudgedSpawn(body, None, idempotency_key, replay=replay)
    text = spawn.judged_text(form)
    refuse_private_data(text)
    verdict = await judge_spawn_form(services.moderator, text)
    refusal = spawn_refusal(verdict)
    async with services.sessions() as session:
        attempt = await spawn.record_attempt(
            session,
            user,
            key=idempotency_key,
            refusal=(refusal.detail or SPAWN_BLOCKED) if refusal is not None else None,
        )
        await session.commit()  # a refusal rolls the request back: this must outlive it
    if refusal is not None:
        raise refusal
    return JudgedSpawn(body, form, idempotency_key, attempt=attempt)


@dataclass(frozen=True)
class JudgedNudge:
    request: schemas.NudgeRequest
    key: UUID | None


async def judge_new_nudge(
    services: ServicesDep,
    credentials: Credentials,
    handle: str,
    body: schemas.NudgeRequest,
    idempotency_key: Annotated[UUID | None, Header()] = None,
) -> JudgedNudge:
    """A nudge is judged like a spawn form (fail closed), before the request takes a lock.
    Before the paid call: the free checks (a genial of yours that is public, enough
    Sparks), and nothing is judged for a retry of a nudge that was kept."""
    user = _user_id(services, credentials)
    if user is None:  # not signed in: the route's own dependency answers
        return JudgedNudge(body, idempotency_key)
    services.limiter.hit("nudge", str(user))
    async with services.sessions() as session:
        await refuse_banned(session, user)
        await refuse_muted(session, user)
        await refuse_unconfirmed(session, user, services.settings)
        fresh = await plans.can_spend(session, user, handle, "nudge", idempotency_key)
    if fresh:
        refuse_private_data(body.text)
        refusal = spawn_refusal(await judge_spawn_form(services.moderator, body.text))
        if refusal is not None:
            raise refusal
    return JudgedNudge(body, idempotency_key)


JudgedCommentDep = Annotated[JudgedComment, Depends(judge_comment)]
JudgedUsernameDep = Annotated[JudgedUsername, Depends(judge_new_username)]
JudgedSignupDep = Annotated[JudgedSignup, Depends(judge_signup)]
JudgedSpawnDep = Annotated[JudgedSpawn, Depends(judge_new_spawn)]
JudgedNudgeDep = Annotated[JudgedNudge, Depends(judge_new_nudge)]
