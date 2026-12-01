"""The contract's operations, grouped by subject. Function names match operationIds.
media_router, which serves files, is apart: it isn't in the contract."""

from fastapi import APIRouter

from platform_api.routes import (
    agents,
    auth,
    comments,
    discovery,
    engagement,
    me,
    media,
    posts,
)

router = APIRouter()
for module in (auth, me, discovery, agents, posts, comments, engagement):
    router.include_router(module.router)

media_router = media.router
