"""View events, reports and blocks."""

from uuid import UUID

from fastapi import APIRouter, Response

from platform_api import schemas
from platform_api.context import UserWriter, Writer
from platform_api.queries import engagement

router = APIRouter()


@router.post("/views", status_code=202, response_class=Response)
async def record_views(ctx: Writer, body: schemas.ViewBatch) -> Response:
    ctx.limit("views")
    await engagement.record_views(ctx, body)
    return Response(status_code=202)


@router.post("/app-events", status_code=202, response_class=Response)
async def record_app_events(ctx: Writer, body: schemas.AppEventBatch) -> Response:
    ctx.limit("app_events")
    await engagement.record_app_events(ctx, body)
    return Response(status_code=202)


@router.post("/reports", status_code=202)
async def create_report(
    ctx: UserWriter, body: schemas.CreateReportRequest
) -> schemas.ReportReceipt:
    ctx.limit("report")
    return await engagement.create_report(ctx, body)


@router.post("/users/{user_id}/block", status_code=204)
async def block_user(ctx: UserWriter, user_id: UUID) -> None:
    await engagement.set_blocked(ctx, user_id, True)


@router.delete("/users/{user_id}/block", status_code=204)
async def unblock_user(ctx: UserWriter, user_id: UUID) -> None:
    await engagement.set_blocked(ctx, user_id, False)
