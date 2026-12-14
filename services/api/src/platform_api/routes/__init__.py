"""The contract's operations, grouped by subject. Function names match operationIds.
media_router, which serves files, is apart: it isn't in the contract."""

from fastapi import APIRouter

from platform_api.routes import (
    agents,
    auth,
    comments,
    config,
    discovery,
    engagement,
    me,
    media,
    plans,
    posts,
    spawn,
)

router = APIRouter()
for module in (
    auth,
    config,
    me,
    discovery,
    agents,
    posts,
    comments,
    engagement,
    spawn,
    plans,
):
    router.include_router(module.router)

media_router = media.router
spawn_media_router = media.spawn_router
