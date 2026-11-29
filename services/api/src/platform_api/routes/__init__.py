"""The contract's operations, grouped by subject. Function names match operationIds."""

from fastapi import APIRouter

from platform_api.routes import (
    agents,
    auth,
    comments,
    discovery,
    engagement,
    me,
    posts,
)

router = APIRouter()
for module in (auth, me, discovery, agents, posts, comments, engagement):
    router.include_router(module.router)
