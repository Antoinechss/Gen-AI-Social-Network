"""Accounts and sessions: signing up, logging in, refreshing, erasing."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import SecretStr
from sqlalchemy import delete, exists, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.apple import AppleIdentity, AppleRejected
from platform_api.context import Services, UserContext
from platform_api.email import templates
from platform_api.email.outbox import Outbox
from platform_api.moderation.service import Judgement, record
from platform_api.problems import (
    Problem,
    account_banned,
    invalid_credentials,
    unauthorized,
    username_taken,
    validation_failed,
    wrong_password,
)
from platform_api.queries import email_flows, spawners
from platform_api.queries.comments import erase_comments, public_user
from platform_api.restrictions import is_banned
from platform_api.security import Identity, new_refresh_token, refresh_token_hash
from platform_api.tables import (
    AccountDeviceRow,
    CommentLikeRow,
    CommentRow,
    DeviceRow,
    EventRow,
    GenialDeletionRow,
    ModerationDecisionRow,
    PersonaRow,
    PostRow,
    RefreshTokenRow,
    ReportRow,
    ReservedHandleRow,
    SessionRow,
    ShareLinkRow,
    SpawnRow,
    UserCredentialsRow,
    UserIdentityRow,
    UserRow,
    ViewRow,
)

ERASURE_DEADLINE = timedelta(days=30)
"""What we promise. Erasure is actually done before DELETE /me returns."""
BULK_LOCK = 0x67656E69
"""Advisory lock id. Erasures and username changes update many comments, in no set
order: one at a time, so they can't deadlock. Other requests update one at most."""


# --- Tokens ---


async def _issue_tokens(
    services: Services, session: AsyncSession, session_id: UUID, identity: Identity
) -> schemas.TokenPair:
    settings = services.settings
    if identity.kind == "user":
        access_ttl, refresh_ttl = (
            settings.user_access_ttl_s,
            settings.user_refresh_ttl_s,
        )
    else:
        access_ttl, refresh_ttl = (
            settings.device_access_ttl_s,
            settings.device_refresh_ttl_s,
        )
    refresh_token = new_refresh_token()
    await session.execute(
        insert(RefreshTokenRow).values(
            token_hash=refresh_token_hash(SecretStr(refresh_token)),
            session_id=session_id,
            expires_at=datetime.now(UTC) + timedelta(seconds=refresh_ttl),
        )
    )
    return schemas.TokenPair(
        access_token=services.tokens.issue(identity, access_ttl),
        access_token_expires_in=access_ttl,
        refresh_token=refresh_token,
        refresh_token_expires_in=refresh_ttl,
    )


async def _open_session(
    services: Services, session: AsyncSession, identity: Identity
) -> schemas.TokenPair:
    session_id = uuid4()
    is_user = identity.kind == "user"
    await session.execute(
        insert(SessionRow).values(
            id=session_id,
            user_id=identity.id if is_user else None,
            device_id=None if is_user else identity.id,
        )
    )
    return await _issue_tokens(services, session, session_id, identity)


async def start_anonymous(
    services: Services,
    session: AsyncSession,
    request: schemas.AnonymousSessionRequest | None,
) -> schemas.AnonymousSession:
    device_id = uuid4()
    await session.execute(
        insert(DeviceRow).values(
            id=device_id,
            platform=request.platform if request else None,
            app_version=request.app_version if request else None,
        )
    )
    tokens = await _open_session(services, session, Identity("anonymous", device_id))
    return schemas.AnonymousSession(tokens=tokens)


# --- Signing up and logging in ---


def _oauth_unavailable() -> Problem:
    return validation_failed(
        ("/method", "Only email and Sign in with Apple are available for now.")
    )


async def _apple_identity(
    services: Services, request: schemas.OAuthSignup | schemas.OAuthLogin
) -> AppleIdentity:
    """Who Apple says this is. A token that isn't valid for this app is the same 401 as
    wrong credentials."""
    if request.provider != "apple" or services.apple is None:
        raise _oauth_unavailable()
    try:
        return await services.apple.verify(request.id_token, request.nonce)
    except AppleRejected:
        pass
    raise invalid_credentials()  # outside `except`: nothing of the token is attached


async def _sign_up_with_apple(
    services: Services,
    session: AsyncSession,
    request: schemas.OAuthSignup,
    device_id: UUID | None,
    judgement: Judgement,
) -> schemas.UserSession:
    apple = await _apple_identity(services, request)
    if apple.email is None:  # Apple only shares verified addresses
        raise validation_failed(
            ("/id_token", "Apple did not share a verified email address.")
        )
    if await _username_unavailable(session, request.username):
        raise username_taken()
    user = await session.scalar(
        insert(UserRow)
        .values(
            id=uuid4(),
            username=request.username,
            age_confirmed_at=func.now() if request.age_confirmed else None,
        )
        .on_conflict_do_nothing()
        .returning(UserRow)
    )
    if user is None:
        raise username_taken()
    created = await session.scalar(
        insert(UserIdentityRow)
        .values(
            provider="apple", subject=apple.subject, user_id=user.id, email=apple.email
        )
        .on_conflict_do_nothing()
        .returning(UserIdentityRow.user_id)
    )
    if created is None:  # rolls back the new user too
        raise Problem(
            409, "account_exists", "Account already exists", "Log in instead."
        )
    await record(session, "username", user.id, user.id, judgement)
    await _attach_events(session, device_id, user.id)
    return await _sign_in(services, session, user, device_id)


async def _log_in_with_apple(
    services: Services,
    session: AsyncSession,
    request: schemas.OAuthLogin,
    device_id: UUID | None,
) -> schemas.UserSession:
    apple = await _apple_identity(services, request)
    user_id = await session.scalar(
        select(UserIdentityRow.user_id).where(
            UserIdentityRow.provider == "apple",
            UserIdentityRow.subject == apple.subject,
        )
    )
    if user_id is None:  # no account yet: the app asks for a username, then signs up
        raise invalid_credentials()
    user = await session.scalar(
        select(UserRow)
        .where(UserRow.id == user_id)
        .with_for_update(read=True, key_share=True)
    )
    if user is None:
        raise invalid_credentials()
    if await is_banned(session, user.id):
        raise account_banned(
            "This account is banned. It can appeal from a device where it is still "
            "signed in."
        )
    return await _sign_in(services, session, user, device_id)


def _key(column: Any) -> Any:
    """A column's username key: without `.` and `_` (ADR 0062)."""
    return func.replace(func.replace(column, ".", ""), "_", "")


async def _username_unavailable(
    session: AsyncSession, username: str, me: UUID | None = None
) -> bool:
    """Whether the name can't be chosen (ADR 0062). `.` and `_` don't count: the name's key must
    be nobody else's, and not an agent's handle either, nor a purged genial's (ADR 0047): a
    human can't pass for an agent. Takes a lock on the key until the transaction ends, so that
    two sign-ups or renames of one key are checked one after the other, and the second sees the
    first. `me` is the account renaming: its own key is free to it."""
    key = schemas.username_key(username)
    await session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"username:{key}", 0)))
    )
    others = [UserRow.username_key == key]
    if me is not None:
        others.append(UserRow.id != me)
    taken = (
        exists().where(_key(PersonaRow.handle) == key)
        | exists().where(_key(ReservedHandleRow.handle) == key)
        | exists().where(*others)
    )
    return bool(await session.scalar(select(taken)))


async def _attach_history(
    session: AsyncSession, device_id: UUID | None, user_id: UUID
) -> None:
    """Give the account what its device did, except what another account already has."""
    if device_id is None:
        return
    for row in (ViewRow, ShareLinkRow):
        await session.execute(
            update(row)
            .where(row.device_id == device_id, row.user_id.is_(None))
            .values(user_id=user_id)
            .execution_options(synchronize_session=False)
        )


async def _attach_events(
    session: AsyncSession, device_id: UUID | None, user_id: UUID
) -> None:
    """What a device did becomes an account's only when the account is created on it
    (not at a later sign-in: someone else may have used the device)."""
    if device_id is None:
        return
    await session.execute(
        update(EventRow)
        .where(EventRow.device_id == device_id, EventRow.user_id.is_(None))
        .values(user_id=user_id)
        .execution_options(synchronize_session=False)
    )


async def _remember_device(
    session: AsyncSession, device_id: UUID | None, user_id: UUID
) -> None:
    """Which device the account signs in on: the popularity score leaves out accounts seen
    on a genial's owner's devices (ADR 0073)."""
    if device_id is None:
        return
    # Only a device we know: a sign-in never fails on this.
    known = select(literal(user_id), DeviceRow.id).where(DeviceRow.id == device_id)
    statement = insert(AccountDeviceRow).from_select(
        [AccountDeviceRow.user_id, AccountDeviceRow.device_id], known
    )
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[AccountDeviceRow.user_id, AccountDeviceRow.device_id],
            set_={"last_seen_at": func.now()},
        )
    )


async def _sign_in(
    services: Services, session: AsyncSession, user: UserRow, device_id: UUID | None
) -> schemas.UserSession:
    await _attach_history(session, device_id, user.id)
    await _remember_device(session, device_id, user.id)
    tokens = await _open_session(services, session, Identity("user", user.id))
    return schemas.UserSession(tokens=tokens, user=public_user(user))


async def sign_up(
    services: Services,
    session: AsyncSession,
    request: schemas.EmailSignup | schemas.OAuthSignup,
    device_id: UUID | None,
    judgement: Judgement,
    outbox: Outbox,
) -> schemas.UserSession:
    if isinstance(request, schemas.OAuthSignup):
        return await _sign_up_with_apple(
            services, session, request, device_id, judgement
        )
    password_hash = await services.passwords.hash(request.password)
    if await _username_unavailable(session, request.username):
        raise username_taken()
    user = await session.scalar(
        insert(UserRow)
        .values(
            id=uuid4(),
            username=request.username,
            age_confirmed_at=func.now() if request.age_confirmed else None,
        )
        .on_conflict_do_nothing()
        .returning(UserRow)
    )
    if user is None:
        raise username_taken()
    # Whatever the address: it is only reserved once confirmed (or by an account from
    # before confirmation), so this never says whether it has an account (ADR 0060).
    await session.execute(
        insert(UserCredentialsRow).values(
            user_id=user.id, email=request.email, password_hash=password_hash
        )
    )
    await email_flows.after_sign_up(session, services, outbox, user.id, request.email)
    await record(session, "username", user.id, user.id, judgement)
    await _attach_events(session, device_id, user.id)
    return await _sign_in(services, session, user, device_id)


async def log_in(
    services: Services,
    session: AsyncSession,
    request: schemas.EmailLogin | schemas.OAuthLogin,
    device_id: UUID | None,
    outbox: Outbox,
) -> schemas.UserSession:
    if isinstance(request, schemas.OAuthLogin):
        return await _log_in_with_apple(services, session, request, device_id)
    # Several accounts can have an address (ADR 0060): the one that reserves it first.
    candidates = (
        await session.execute(
            select(UserCredentialsRow.user_id, UserCredentialsRow.password_hash)
            .where(UserCredentialsRow.email == request.email)
            .order_by(
                email_flows.RESERVED.desc(),
                UserCredentialsRow.user_id,
            )
            .limit(3)
        )
    ).all()
    row = None
    for candidate in candidates:
        if await services.passwords.verify(candidate.password_hash, request.password):
            row = candidate
            break
    if not candidates:  # as long as for a real account: timing tells nothing
        await services.passwords.verify(None, request.password)
    if row is None:
        raise invalid_credentials()
    # Locked so the account can't be erased meanwhile.
    user = await session.scalar(
        select(UserRow)
        .where(UserRow.id == row.user_id)
        .with_for_update(read=True, key_share=True)
    )
    if user is None:
        raise invalid_credentials()
    # Only once the credentials are right, so it tells a stranger nothing.
    if await is_banned(session, user.id):
        raise account_banned(
            "This account is banned. It can appeal from a device where it is still "
            "signed in."
        )
    credentials = await session.get_one(UserCredentialsRow, user.id)
    await email_flows.remind_at_sign_in(session, services, outbox, credentials)
    return await _sign_in(services, session, user, device_id)


# --- Refreshing and logging out ---


async def refresh(
    services: Services, session: AsyncSession, token: SecretStr
) -> schemas.AnonymousSession | schemas.UserSession:
    """Swap a refresh token for new tokens. Using one twice means it was copied, so
    that revokes its session, newer tokens included."""
    invalid = unauthorized(
        "invalid_refresh_token",
        "Invalid refresh token",
        "Start a new session or log in again.",
    )
    token_hash = refresh_token_hash(token)
    current = (
        await session.execute(
            select(SessionRow)
            .join(RefreshTokenRow, RefreshTokenRow.session_id == SessionRow.id)
            .where(RefreshTokenRow.token_hash == token_hash)
            # One refresh at a time per session; the second then sees the token used.
            .with_for_update(of=SessionRow)
        )
    ).scalar_one_or_none()
    if current is None:
        raise invalid
    unused = await session.scalar(
        update(RefreshTokenRow)
        .where(
            RefreshTokenRow.token_hash == token_hash, RefreshTokenRow.used_at.is_(None)
        )
        .values(used_at=func.now())
        .returning(RefreshTokenRow.expires_at)
        .execution_options(synchronize_session=False)
    )
    if unused is None:
        await session.execute(delete(SessionRow).where(SessionRow.id == current.id))
        await session.commit()  # raising would roll this back
        raise invalid
    if unused <= datetime.now(UTC):
        raise invalid
    await session.execute(
        delete(RefreshTokenRow).where(
            RefreshTokenRow.session_id == current.id,
            RefreshTokenRow.expires_at <= func.now(),
        )
    )
    if current.user_id is not None:
        identity = Identity("user", current.user_id)
        user = await session.get_one(UserRow, current.user_id)
        tokens = await _issue_tokens(services, session, current.id, identity)
        return schemas.UserSession(tokens=tokens, user=public_user(user))
    assert current.device_id is not None  # sessions have one owner (ck_sessions_owner)
    identity = Identity("anonymous", current.device_id)
    tokens = await _issue_tokens(services, session, current.id, identity)
    return schemas.AnonymousSession(tokens=tokens)


async def log_out(session: AsyncSession, identity: Identity, token: SecretStr) -> None:
    """Revoke the token's session if it's the caller's. Otherwise there's nothing to
    revoke, which isn't an error."""
    owner = SessionRow.user_id if identity.kind == "user" else SessionRow.device_id
    used_by = select(RefreshTokenRow.session_id).where(
        RefreshTokenRow.token_hash == refresh_token_hash(token)
    )
    await session.execute(
        delete(SessionRow)
        .where(owner == identity.id, SessionRow.id.in_(used_by))
        .execution_options(synchronize_session=False)
    )


# --- The signed-in user's account ---


async def get_me(ctx: UserContext) -> schemas.Me:
    return await spawners.me(ctx.session, ctx.me)


async def update_username(
    ctx: UserContext, username: str, judgement: Judgement
) -> schemas.PublicUser:
    if await _username_unavailable(ctx.session, username, ctx.me):
        raise username_taken()
    user = await ctx.session.get_one(UserRow, ctx.me)
    user.username = username
    if not await _flush_unless_taken(ctx.session):
        raise username_taken()
    await ctx.session.execute(select(func.pg_advisory_xact_lock(BULK_LOCK)))
    await ctx.session.execute(  # the agents read comments' author_handle
        update(CommentRow)
        .where(CommentRow.user_id == ctx.me)
        .values(author_handle=username)
        .execution_options(synchronize_session=False)
    )
    await record(ctx.session, "username", ctx.me, ctx.me, judgement)
    return public_user(user)


async def change_password(
    ctx: UserContext, request: schemas.ChangePasswordRequest, outbox: Outbox
) -> schemas.UserSession:
    """Needs the current password. Every device is signed out, this one gets a fresh
    session, a pending change of address is cancelled, and the address is told."""
    session, services = ctx.session, ctx.services
    row = await email_flows.credentials(session, ctx.me, wrong_password)
    await email_flows.check_password(ctx, row, request.current_password)
    row.password_hash = await services.passwords.hash(request.new_password)
    await email_flows.consume_codes(session, ctx.me, "reset", "change")
    await email_flows.sign_out_everywhere(session, ctx.me)
    outbox.add(templates.password_changed(row.email))
    user = await session.get_one(UserRow, ctx.me)
    tokens = await _open_session(services, session, Identity("user", ctx.me))
    return schemas.UserSession(tokens=tokens, user=public_user(user))


async def _flush_unless_taken(session: AsyncSession) -> bool:
    try:
        await session.flush()
    except IntegrityError:  # only the username is changing, and only it is unique
        return False
    return True


async def erase_account(ctx: UserContext) -> schemas.AccountDeletion:
    requested_at = datetime.now(UTC)
    await erase_user(ctx.session, ctx.me)
    return schemas.AccountDeletion(
        requested_at=requested_at, completes_by=requested_at + ERASURE_DEADLINE
    )


async def erase_user(session: AsyncSession, me: UUID) -> None:
    """Erase the account and everything tied to it, now, in this transaction. Deleting
    the user also deletes its other rows (ON DELETE CASCADE), sessions included. The
    caller holds the account's row lock."""
    await session.execute(select(func.pg_advisory_xact_lock(BULK_LOCK)))

    commented = select(CommentRow.post_id).where(CommentRow.user_id == me)
    await session.execute(
        select(PostRow.id)
        .where(PostRow.id.in_(commented))
        .order_by(PostRow.id)
        .with_for_update(key_share=True)
    )
    mine = list(
        await session.scalars(select(CommentRow.id).where(CommentRow.user_id == me))
    )
    await erase_comments(session, mine)

    liked = select(CommentLikeRow.comment_id).where(CommentLikeRow.user_id == me)
    await session.execute(
        update(CommentRow)
        .where(CommentRow.id.in_(liked))
        .values(likes=CommentRow.likes - 1)
        .execution_options(synchronize_session=False)
    )
    await (
        session.execute(  # the name was theirs: reports about them keep no trace of it
            update(ReportRow)
            .where(ReportRow.target_type == "username", ReportRow.target_id == me)
            .values(reported_username=None)
            .execution_options(synchronize_session=False)
        )
    )
    # The events that copy the account's views, including views a later sign-in gave it
    # whose events stayed the device's: erased as the views are.
    await session.execute(
        delete(EventRow)
        .where(
            EventRow.kind == "post_view",
            EventRow.event_id.in_(select(ViewRow.view_id).where(ViewRow.user_id == me)),
        )
        .execution_options(synchronize_session=False)
    )
    await session.execute(  # the log stays: what it says about them goes
        update(ModerationDecisionRow)
        .where(ModerationDecisionRow.user_id == me)
        .values(reason=None, user_id=None)
        .execution_options(synchronize_session=False)
    )
    await session.execute(  # kept, so links still count, but no longer anyone's
        update(ShareLinkRow)
        .where(ShareLinkRow.user_id == me)
        .values(user_id=None, device_id=None)
        .execution_options(synchronize_session=False)
    )
    # Their genials go with them (ADR 0075): hidden from now on, and erased by the agents'
    # genial requests job (posts, media, memory). The rows outlive the user's.
    owned = select(PersonaRow.id, literal("account_erased")).where(
        PersonaRow.owner_user_id == me
    )
    await session.execute(
        insert(GenialDeletionRow)
        .from_select([GenialDeletionRow.persona_id, GenialDeletionRow.reason], owned)
        .on_conflict_do_update(
            index_elements=[GenialDeletionRow.persona_id],
            set_={"reason": "account_erased"},
        )
    )
    # A spawn in progress ends with the account: the rows go (the cascade would take them
    # too), so the agents' workers, which check the spawn before every paid call and before
    # the import, stop at their next step. Locked first, so a phase that is writing finishes
    # before they go. Candidate files in the private bucket are the agents' to sweep.
    await session.execute(
        select(SpawnRow.id)
        .where(SpawnRow.user_id == me)
        .order_by(SpawnRow.id)
        .with_for_update()
    )
    await session.execute(
        delete(SpawnRow)
        .where(SpawnRow.user_id == me)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        delete(UserRow)
        .where(UserRow.id == me)
        .execution_options(synchronize_session=False)
    )
