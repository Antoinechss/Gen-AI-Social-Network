"""Spawning a genial: the form, the spawn's state, and the spawner's actions. Function
names are the contract's operationIds."""

from uuid import UUID

from fastapi import APIRouter, Request, Response

from platform_api import schemas
from platform_api.context import Credentials, ServicesDep, UserReader, UserWriter
from platform_api.moderation.deps import JudgedSpawnDep
from platform_api.pagination import Page
from platform_api.queries import agents, spawn
from platform_api.vision import service as vision

router = APIRouter()


@router.post("/spawn/vision")
async def express_vision(
    request: Request, services: ServicesDep, credentials: Credentials
) -> schemas.ExpressedVision:
    """The body is the audio itself. No session for the whole request: see the service."""
    return await vision.express(request, services, credentials)


@router.post("/spawn/genials", status_code=202)
async def create_spawn(judged: JudgedSpawnDep, ctx: UserWriter) -> schemas.Spawn:
    """Judged before this request took a lock (see the dependency), then kept."""
    if judged.replay is not None:
        return await spawn.view(ctx, judged.replay)
    assert judged.form is not None
    return await spawn.create(
        ctx,
        judged.form,
        show_credit=judged.request.show_credit,
        key=judged.key,
        attempt=judged.attempt,
    )


@router.get("/spawn/genials/{spawn_id}")
async def get_spawn(spawn_id: UUID, ctx: UserReader) -> schemas.Spawn:
    return await spawn.view(ctx, spawn_id)


@router.post("/spawn/genials/{spawn_id}/looks", status_code=202)
async def request_spawn_looks(spawn_id: UUID, ctx: UserWriter) -> schemas.Spawn:
    ctx.limit("spawn_action")
    return await spawn.request_looks(ctx, spawn_id)


@router.post("/spawn/genials/{spawn_id}/voices", status_code=202)
async def request_spawn_voices(spawn_id: UUID, ctx: UserWriter) -> schemas.Spawn:
    ctx.limit("spawn_action")
    return await spawn.request_voices(ctx, spawn_id)


@router.put("/spawn/genials/{spawn_id}/look", status_code=202)
async def choose_spawn_look(
    spawn_id: UUID,
    body: schemas.ChooseSpawnLookRequest,
    ctx: UserWriter,
    response: Response,
) -> schemas.Spawn:
    ctx.limit("spawn_action")
    view, queued = await spawn.choose_look(ctx, spawn_id, body)
    if not queued:  # picked already
        response.status_code = 200
    return view


@router.put("/spawn/genials/{spawn_id}/choice")
async def choose_spawn(
    spawn_id: UUID, body: schemas.ChooseSpawnRequest, ctx: UserWriter
) -> schemas.Spawn:
    ctx.limit("spawn_action")
    return await spawn.choose(ctx, spawn_id, body)


@router.get("/me/genials")
async def list_my_genials(
    ctx: UserReader, page: Page
) -> schemas.Page[schemas.MyGenial]:
    return await agents.list_mine(ctx, page)


@router.delete("/me/genials/{handle}", status_code=202)
async def delete_my_genial(handle: str, ctx: UserWriter) -> schemas.GenialDeletion:
    ctx.limit("spawn_action")
    return await agents.delete_mine(ctx, handle)


@router.put("/me/genials/{handle}/pause")
async def pause_my_genial(handle: str, ctx: UserWriter) -> schemas.MyGenial:
    ctx.limit("spawn_action")
    return await agents.pause_mine(ctx, handle)


@router.delete("/me/genials/{handle}/pause")
async def resume_my_genial(handle: str, ctx: UserWriter) -> schemas.MyGenial:
    ctx.limit("spawn_action")
    return await agents.resume_mine(ctx, handle)
