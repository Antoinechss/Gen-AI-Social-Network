"""What a request works with: a database session, its caller, and shared services.

Each request is one transaction, committed before its response is sent and rolled back
if it raises.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import BackgroundTasks, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from platform_api.apple import AppleVerifier
from platform_api.email.codes import EmailKeys
from platform_api.email.outbox import Outbox, flush
from platform_api.email.sender import EmailSender
from platform_api.media import MediaUrls
from platform_api.media_files import MediaFiles
from platform_api.moderation.service import Moderator
from platform_api.private_files import PrivateFiles
from platform_api.problems import invalid_token, sign_in_required, unauthorized
from platform_api.rate_limit import RateLimiter
from platform_api.restrictions import refuse_banned
from platform_api.security import AccessTokens, Identity, Passwords
from platform_api.settings import Settings
from platform_api.spawn_links import SpawnLinks
from platform_api.tables import DeviceRow, UserRow
from platform_api.vision.client import Listener

Lock = Literal["none", "keep", "change"]
"""How to lock the caller's account row: not at all, so it can't be erased during the
request ("keep"), or for this request to change or erase it ("change")."""


@dataclass(frozen=True)
class Services:
    """Shared by every request; created when the app starts."""

    settings: Settings
    sessions: async_sessionmaker[AsyncSession]
    tokens: AccessTokens
    passwords: Passwords
    limiter: RateLimiter
    moderator: Moderator
    mailer: EmailSender
    email_keys: EmailKeys
    spawn_links: SpawnLinks
    files: MediaFiles | None
    """Local media storage, which this service serves. None with object storage."""
    private_files: PrivateFiles | None = None
    """With object storage: a read-only view of the private bucket, for a spawn's
    candidate files. None if its credential isn't set (ADR 0041)."""
    apple: AppleVerifier | None = None
    """Checks Apple's ID tokens; None when API_APPLE_CLIENT_IDS is empty."""
    listener: Listener | None = None
    """Turns a voice note into form suggestions; None while API_VISION_BACKEND is off."""


def _services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(_services)]


async def _session(services: ServicesDep) -> AsyncIterator[AsyncSession]:
    async with services.sessions() as session:
        yield session
        await session.commit()


# scope="function": commit before the response is sent, not after.
SessionDep = Annotated[AsyncSession, Depends(_session, scope="function")]

_bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


async def _outbox(services: ServicesDep, tasks: BackgroundTasks) -> Outbox:
    box = Outbox()
    tasks.add_task(flush, box, services.mailer)
    return box


OutboxDep = Annotated[Outbox, Depends(_outbox)]
"""The emails this request sends once it has answered (ADR 0060)."""


@dataclass(frozen=True)
class Context:
    session: AsyncSession
    identity: Identity
    media: MediaUrls
    services: Services

    @property
    def user_id(self) -> UUID | None:
        """The signed-in user, or None for an anonymous device."""
        return self.identity.id if self.identity.kind == "user" else None

    @property
    def device_id(self) -> UUID | None:
        return self.identity.id if self.identity.kind == "anonymous" else None

    def limit(self, operation: str) -> None:
        self.services.limiter.hit(operation, str(self.identity.id))


@dataclass(frozen=True)
class UserContext(Context):
    """The caller is a signed-in user."""

    @property
    def me(self) -> UUID:
        return self.identity.id


async def check_exists(
    session: AsyncSession, identity: Identity, lock: Lock = "none"
) -> None:
    """Tokens stop working as soon as their account is erased, or its password was
    changed after they were issued (ADR 0060)."""
    query: Any = (
        select(UserRow.tokens_valid_after).where(UserRow.id == identity.id)
        if identity.kind == "user"
        else select(DeviceRow.id).where(DeviceRow.id == identity.id)
    )
    if lock == "keep":
        query = query.with_for_update(read=True, key_share=True)
    elif lock == "change":
        query = query.with_for_update()
    found = (await session.execute(query)).one_or_none()
    if found is None:
        raise invalid_token()
    if identity.kind != "user":
        return
    valid_after = found[0]
    if valid_after is not None and identity.issued_at < valid_after.timestamp():
        raise invalid_token()


def _media_urls(request: Request, services: Services) -> MediaUrls:
    origin = services.settings.public_url or str(request.base_url)
    settings = services.settings
    public = None
    if settings.media_storage == "s3":
        public = settings.media_public_url.rstrip("/")
    return MediaUrls(origin.rstrip("/"), public)


def _any_caller(lock: Lock) -> Callable[..., Awaitable[Context]]:
    async def dependency(
        request: Request,
        services: ServicesDep,
        session: SessionDep,
        credentials: Credentials,
    ) -> Context:
        if credentials is None:
            raise unauthorized(
                "missing_token", "Missing token", "Send a bearer access token."
            )
        identity = services.tokens.read(credentials.credentials)
        await check_exists(session, identity, lock)
        return Context(session, identity, _media_urls(request, services), services)

    return dependency


def _signed_in(
    lock: Lock, *, banned_too: bool = False
) -> Callable[..., Awaitable[UserContext]]:
    async def dependency(
        ctx: Annotated[Context, Depends(_any_caller(lock))],
    ) -> UserContext:
        if ctx.user_id is None:
            raise sign_in_required()
        if not banned_too:
            await refuse_banned(ctx.session, ctx.user_id)
        return UserContext(ctx.session, ctx.identity, ctx.media, ctx.services)

    return dependency


Reader = Annotated[Context, Depends(_any_caller("none"))]
"""Any caller, for reads."""
Writer = Annotated[Context, Depends(_any_caller("keep"))]
"""Any caller, for writes."""
UserReader = Annotated[UserContext, Depends(_signed_in("none"))]
UserWriter = Annotated[UserContext, Depends(_signed_in("keep"))]
AccountOwner = Annotated[UserContext, Depends(_signed_in("change"))]
"""A signed-in user, for changing their account."""
SelfReader = Annotated[UserContext, Depends(_signed_in("none", banned_too=True))]
SelfWriter = Annotated[UserContext, Depends(_signed_in("keep", banned_too=True))]
AccountEraser = Annotated[UserContext, Depends(_signed_in("change", banned_too=True))]
"""A banned account is disabled, but can still read itself and its restrictions,
appeal, withdraw its AI consent and be erased: these are the only dependencies that let
it in."""


async def _optional_device(
    services: ServicesDep, session: SessionDep, credentials: Credentials
) -> UUID | None:
    if credentials is None:
        return None
    identity = services.tokens.read(credentials.credentials)
    if identity.kind != "anonymous":
        raise invalid_token()
    await check_exists(session, identity)
    return identity.id


OptionalDevice = Annotated[UUID | None, Depends(_optional_device)]
"""The device signing up or logging in, if it sent its anonymous token."""


def limit_by_ip(operation: str) -> Callable[..., Awaitable[None]]:
    async def dependency(request: Request, services: ServicesDep) -> None:
        host = request.client.host if request.client else "unknown"
        services.limiter.hit(operation, host)

    return dependency
