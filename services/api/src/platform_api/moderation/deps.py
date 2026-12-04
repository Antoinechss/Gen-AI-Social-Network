"""Request dependencies that score a text before the request takes any lock.

FastAPI resolves a route's dependencies in the order of its parameters, so a route lists
these before its `UserWriter` or `AccountOwner`: the classifier is then called with no
row locked and no connection held (ADR 0023). They never raise for a bad token: the
caller dependency that follows does.
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.context import Credentials, Services, ServicesDep
from platform_api.moderation.service import (
    Judgement,
    Prejudged,
    SuggestionVerdict,
    check_suggestion_text,
    judge_suggestion,
    judge_username,
    prejudge_comment,
)
from platform_api.moderation.verdict import Verdict
from platform_api.problems import Problem
from platform_api.queries import invites
from platform_api.queries.posts import require_post
from platform_api.queries.suggestions import reserve_attempt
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
    if services.settings.signup_mode == "invite":
        # Before the paid judgement: without a code, nobody makes us pay.
        async with services.sessions() as session:
            await invites.require_usable(session, body.invite_code)
    return JudgedSignup(body, await judge_username(services.moderator, body.username))


@dataclass(frozen=True)
class JudgedSuggestion:
    request: schemas.CreateSuggestionRequest
    verdict: SuggestionVerdict


async def judge_new_suggestion(
    services: ServicesDep,
    credentials: Credentials,
    body: schemas.CreateSuggestionRequest,
) -> JudgedSuggestion:
    user = _user_id(services, credentials)
    if user is None:  # the caller dependency that follows refuses them
        return JudgedSuggestion(body, SuggestionVerdict("in_review"))
    services.limiter.hit("suggestion", str(user))
    async with services.sessions() as session:
        if await session.scalar(select(UserRow.id).where(UserRow.id == user)) is None:
            return JudgedSuggestion(body, SuggestionVerdict("in_review"))
        await refuse_banned(session, user)
        await refuse_muted(session, user)
    fields = {"name": body.name, "niche": body.niche, "concept": body.concept}
    if body.city:
        fields["city"] = body.city
    check_suggestion_text(fields)  # free, before anything is counted or sent
    await reserve_attempt(
        services.sessions, user, services.settings.suggestions_per_day
    )
    lines = [f"Name: {body.name}", f"Niche: {body.niche}"]
    if body.city:
        lines.append(f"City: {body.city}")
    lines.append(f"Concept: {body.concept}")
    return JudgedSuggestion(
        body, await judge_suggestion(services.moderator, "\n".join(lines))
    )


JudgedSuggestionDep = Annotated[JudgedSuggestion, Depends(judge_new_suggestion)]
JudgedCommentDep = Annotated[JudgedComment, Depends(judge_comment)]
JudgedUsernameDep = Annotated[JudgedUsername, Depends(judge_new_username)]
JudgedSignupDep = Annotated[JudgedSignup, Depends(judge_signup)]
