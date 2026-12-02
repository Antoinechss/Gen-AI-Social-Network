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
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.context import Credentials, Services, ServicesDep
from platform_api.moderation.service import (
    Judgement,
    Prejudged,
    judge_username,
    prejudge_comment,
)
from platform_api.moderation.thresholds import Decision
from platform_api.problems import Problem
from platform_api.queries.posts import require_post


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


async def judge_new_username(
    services: ServicesDep, credentials: Credentials, body: schemas.UpdateMeRequest
) -> JudgedUsername:
    if _user_id(services, credentials) is None:
        return JudgedUsername(body, Judgement(Decision("publish"), {}, scored=True))
    return JudgedUsername(body, await judge_username(services.moderator, body.username))


JudgedCommentDep = Annotated[JudgedComment, Depends(judge_comment)]
JudgedUsernameDep = Annotated[JudgedUsername, Depends(judge_new_username)]
