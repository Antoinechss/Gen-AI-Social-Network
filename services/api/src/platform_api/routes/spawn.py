"""Spawning a genial: suggestions and votes, and the genials you own."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter

from platform_api import schemas
from platform_api.context import Reader, UserReader, UserWriter
from platform_api.moderation.deps import JudgedSuggestionDep
from platform_api.pagination import Page
from platform_api.queries import agents, suggestions

router = APIRouter()


@router.get("/spawn/suggestions")
async def list_suggestions(
    ctx: Reader, page: Page, sort: Literal["top", "new"] = "top"
) -> schemas.Page[schemas.Suggestion]:
    return await suggestions.list_public(ctx, sort, page)


@router.post("/spawn/suggestions", status_code=201)
async def create_suggestion(
    # Judged before the caller is locked: keep this parameter first.
    judged: JudgedSuggestionDep,
    ctx: UserWriter,
) -> schemas.MySuggestion:
    return await suggestions.create(ctx, judged.request, judged.verdict)


@router.delete("/spawn/suggestions/{suggestion_id}", status_code=204)
async def delete_suggestion(ctx: UserWriter, suggestion_id: UUID) -> None:
    await suggestions.remove(ctx, suggestion_id)


@router.put("/spawn/suggestions/{suggestion_id}/vote")
async def vote_suggestion(
    ctx: UserWriter, suggestion_id: UUID
) -> schemas.SuggestionVoteState:
    ctx.limit("vote")
    age = ctx.services.settings.vote_min_account_age_hours
    return await suggestions.set_vote(ctx, suggestion_id, True, age)


@router.delete("/spawn/suggestions/{suggestion_id}/vote")
async def unvote_suggestion(
    ctx: UserWriter, suggestion_id: UUID
) -> schemas.SuggestionVoteState:
    ctx.limit("vote")
    return await suggestions.set_vote(ctx, suggestion_id, False, 0)


@router.get("/me/genials")
async def list_my_genials(
    ctx: UserReader, page: Page
) -> schemas.Page[schemas.MyGenial]:
    return await agents.list_mine(ctx, page)


@router.get("/me/suggestions")
async def list_my_suggestions(
    ctx: UserReader, page: Page
) -> schemas.Page[schemas.MySuggestion]:
    return await suggestions.list_mine(ctx, page)


@router.patch("/me/suggestions/{suggestion_id}")
async def update_my_suggestion(
    ctx: UserWriter, suggestion_id: UUID, body: schemas.UpdateSuggestionRequest
) -> schemas.MySuggestion:
    return await suggestions.set_credit(ctx, suggestion_id, body.show_credit)
