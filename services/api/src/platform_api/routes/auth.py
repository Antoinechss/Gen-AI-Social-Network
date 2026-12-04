from fastapi import APIRouter, Depends

from platform_api import schemas
from platform_api.context import (
    OptionalDevice,
    Reader,
    ServicesDep,
    SessionDep,
    limit_by_ip,
)
from platform_api.moderation.deps import JudgedSignupDep
from platform_api.queries import accounts

router = APIRouter(prefix="/auth")


@router.post(
    "/anonymous", status_code=201, dependencies=[Depends(limit_by_ip("anonymous"))]
)
async def create_anonymous_session(
    services: ServicesDep,
    session: SessionDep,
    body: schemas.AnonymousSessionRequest | None = None,
) -> schemas.AnonymousSession:
    return await accounts.start_anonymous(services, session, body)


@router.get("/signup-options", dependencies=[Depends(limit_by_ip("signup_options"))])
async def get_signup_options(services: ServicesDep) -> schemas.SignupOptions:
    return schemas.SignupOptions(
        invite_required=services.settings.signup_mode == "invite"
    )


@router.post("/signup", status_code=201, dependencies=[Depends(limit_by_ip("signup"))])
async def sign_up(
    judged: JudgedSignupDep,
    services: ServicesDep,
    session: SessionDep,
    device_id: OptionalDevice,
) -> schemas.UserSession:
    """`judged` comes first: the username is judged before any connection is held."""
    return await accounts.sign_up(
        services, session, judged.request, device_id, judged.judgement
    )


@router.post("/login", dependencies=[Depends(limit_by_ip("login"))])
async def log_in(
    services: ServicesDep,
    session: SessionDep,
    device_id: OptionalDevice,
    body: schemas.LoginRequest,
) -> schemas.UserSession:
    return await accounts.log_in(services, session, body, device_id)


@router.post("/refresh")
async def refresh_session(
    services: ServicesDep, session: SessionDep, body: schemas.RefreshRequest
) -> schemas.AnonymousSession | schemas.UserSession:
    return await accounts.refresh(services, session, body.refresh_token)


@router.post("/logout", status_code=204)
async def log_out(ctx: Reader, body: schemas.RefreshRequest) -> None:
    await accounts.log_out(ctx.session, ctx.identity, body.refresh_token)
