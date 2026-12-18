"""Confirming an address, recovering a password, changing the address (ADR 0060).

Nothing here says whether an address has an account: the answers are the same, every
request is counted against its address whether or not one exists, and the emails go out
after the answer (email/outbox.py).
"""

import hmac
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import SecretStr
from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.context import Services, UserContext
from platform_api.email import templates
from platform_api.email.codes import CODE_TTL, MAX_TRIES, new_code
from platform_api.email.outbox import Outbox
from platform_api.email.sender import Email
from platform_api.problems import (
    Problem,
    email_already_confirmed,
    invalid_code,
    rate_limited,
    too_many_attempts,
    validation_failed,
    wrong_password,
)
from platform_api.queries import spawners
from platform_api.tables import (
    EmailCodeRow,
    EmailEventRow,
    SessionRow,
    UserCredentialsRow,
    UserRow,
)

WRONG_PASSWORDS_PER_HOUR = 5
PENDING_CHANGE_TTL = timedelta(days=1)
"""How long a change of address can still be asked to be sent again."""
RESERVED = or_(
    UserCredentialsRow.email_confirmed_at.is_not(None),
    UserCredentialsRow.confirmation_required.is_(False),
)
"""An address is reserved by confirmation, or by an account that existed before it."""


def _now() -> datetime:
    return datetime.now(UTC)


# --- Limits ---


async def allow(
    session: AsyncSession, services: Services, kind: str, address: str
) -> bool:
    """Count this request against its address, and say whether an email may go out: not
    over the address's limits (1 a minute, 5 an hour, 10 a day) nor the daily cap on all
    emails. Counted the same whether or not the address has an account."""
    subject = services.email_keys.subject_hash(address)
    window = EmailEventRow.created_at
    minute, hour, day = (
        await session.execute(
            select(
                func.count().filter(window > func.now() - timedelta(minutes=1)),
                func.count().filter(window > func.now() - timedelta(hours=1)),
                func.count(),
            ).where(
                EmailEventRow.subject_hash == subject,
                window > func.now() - timedelta(days=1),
                EmailEventRow.kind != "password_try",
            )
        )
    ).one()
    sent_today = await session.scalar(
        select(func.count()).where(
            EmailEventRow.emailed.is_(True),
            EmailEventRow.created_at > func.now() - timedelta(days=1),
        )
    )
    ok = (
        minute < 1
        and hour < 5
        and day < 10
        and (sent_today or 0) < services.settings.email_daily_cap
    )
    await session.execute(
        insert(EmailEventRow).values(kind=kind, subject_hash=subject, emailed=ok)
    )
    return ok


async def _issue_code(
    session: AsyncSession,
    services: Services,
    outbox: Outbox,
    user_id: UUID,
    purpose: str,
    to: str,
    make: Callable[[str, str], Email],
) -> None:
    """A new code replaces the earlier ones of its purpose; its email goes out later."""
    code = new_code()
    await session.execute(
        update(EmailCodeRow)
        .where(
            EmailCodeRow.user_id == user_id,
            EmailCodeRow.purpose == purpose,
            EmailCodeRow.consumed_at.is_(None),
        )
        .values(consumed_at=func.now())
        .execution_options(synchronize_session=False)
    )
    session.add(
        EmailCodeRow(
            id=uuid4(),
            user_id=user_id,
            purpose=purpose,
            email=to,
            code_hash=services.email_keys.code_hash(user_id, purpose, code),
            expires_at=_now() + CODE_TTL,
        )
    )
    outbox.add(make(to, code))


async def consume_codes(session: AsyncSession, user_id: UUID, *purposes: str) -> None:
    await session.execute(
        update(EmailCodeRow)
        .where(
            EmailCodeRow.user_id == user_id,
            EmailCodeRow.purpose.in_(purposes),
            EmailCodeRow.consumed_at.is_(None),
        )
        .values(consumed_at=func.now())
        .execution_options(synchronize_session=False)
    )


# --- Whose address it is ---


async def reserved_owner(session: AsyncSession, address: str) -> UUID | None:
    return await session.scalar(
        select(UserCredentialsRow.user_id).where(
            UserCredentialsRow.email == address, RESERVED
        )
    )


async def reset_target(session: AsyncSession, address: str) -> UUID | None:
    """The account a reset of this address is for: the one that has it reserved; else the
    only one that has it; with several and none reserved, nobody owns it yet."""
    rows = (
        await session.execute(
            select(UserCredentialsRow.user_id, RESERVED.label("reserved"))
            .where(UserCredentialsRow.email == address)
            .limit(3)
        )
    ).all()
    for row in rows:
        if row.reserved:
            reserved: UUID = row.user_id
            return reserved
    only: UUID | None = rows[0].user_id if len(rows) == 1 else None
    return only


async def credentials(
    session: AsyncSession, user_id: UUID, missing: Callable[[], Problem]
) -> UserCredentialsRow:
    """The account's private identity, locked. An account without one has no email and
    no password (it signs in with Apple): `missing` says what each operation answers."""
    row = await session.scalar(
        select(UserCredentialsRow)
        .where(UserCredentialsRow.user_id == user_id)
        .with_for_update()
    )
    if row is None:
        raise missing()
    return row


# --- Sign-up and sign-in ---


async def after_sign_up(
    session: AsyncSession,
    services: Services,
    outbox: Outbox,
    user_id: UUID,
    address: str,
) -> None:
    """The first code, or (the address is reserved by someone else) a notice to its
    owner and no code: the new account can never be confirmed."""
    if not await allow(session, services, "signup", address):
        return
    if await reserved_owner(session, address) is not None:
        outbox.add(templates.address_used(address))
    else:
        await _issue_code(
            session,
            services,
            outbox,
            user_id,
            "confirm",
            address,
            templates.confirm_code,
        )


async def remind_at_sign_in(
    session: AsyncSession,
    services: Services,
    outbox: Outbox,
    row: UserCredentialsRow,
) -> None:
    """An account that existed before confirmation did is reminded, never refused: at
    sign-in it is emailed a code, at most once a day, unless one is still valid."""
    if row.email_confirmed_at is not None or row.confirmation_required:
        return
    if row.reminded_at is not None and row.reminded_at > _now() - timedelta(days=1):
        return
    pending = await session.scalar(
        select(func.count()).where(
            EmailCodeRow.user_id == row.user_id,
            EmailCodeRow.purpose == "confirm",
            EmailCodeRow.consumed_at.is_(None),
            EmailCodeRow.expires_at > func.now(),
        )
    )
    if pending or not await allow(session, services, "reminder", row.email):
        return
    row.reminded_at = _now()
    await _issue_code(
        session,
        services,
        outbox,
        row.user_id,
        "confirm",
        row.email,
        templates.confirm_code,
    )


# --- Confirming ---


async def send_code(ctx: UserContext, outbox: Outbox) -> None:
    """A new code for what is pending: a change of address (to the new one), else the
    account's own address."""
    session, services = ctx.session, ctx.services
    row = await credentials(session, ctx.me, email_already_confirmed)
    pending = await session.scalar(
        select(EmailCodeRow)
        .where(
            EmailCodeRow.user_id == ctx.me,
            EmailCodeRow.purpose == "change",
            EmailCodeRow.consumed_at.is_(None),
            EmailCodeRow.created_at > func.now() - PENDING_CHANGE_TTL,
        )
        .order_by(EmailCodeRow.created_at.desc())
        .limit(1)
    )
    purpose: str
    to: str
    make: Callable[[str, str], Email]
    if pending is not None:
        purpose, to, make = "change", pending.email, templates.change_code
    elif row.email_confirmed_at is not None:
        raise email_already_confirmed()
    else:
        purpose, to, make = "confirm", row.email, templates.confirm_code
    if not await allow(session, services, "resend", to):
        raise rate_limited(60)
    await _issue_code(session, services, outbox, ctx.me, purpose, to, make)


async def _check_code(
    session: AsyncSession,
    services: Services,
    code_row: EmailCodeRow | None,
    code: str,
) -> EmailCodeRow:
    """The code row if `code` is right. Raises invalid_code (wrong, expired, used, none)
    or too_many_attempts; a wrong try is counted and kept even though the request
    raises."""
    if code_row is None or code_row.expires_at <= _now():
        raise invalid_code()
    if code_row.attempts >= MAX_TRIES:
        raise too_many_attempts()
    expected = services.email_keys.code_hash(code_row.user_id, code_row.purpose, code)
    if not hmac.compare_digest(code_row.code_hash, expected):
        code_row.attempts += 1
        await session.commit()  # raising would roll the count back
        raise invalid_code()
    return code_row


async def confirm(ctx: UserContext, outbox: Outbox, code: str) -> schemas.Me:
    """Confirm the account's address, or complete a pending change to a new one."""
    session, services = ctx.session, ctx.services
    row = await credentials(session, ctx.me, invalid_code)
    newest = await session.scalar(
        select(EmailCodeRow)
        .where(
            EmailCodeRow.user_id == ctx.me,
            EmailCodeRow.purpose.in_(("confirm", "change")),
            EmailCodeRow.consumed_at.is_(None),
        )
        .order_by(EmailCodeRow.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    good = await _check_code(session, services, newest, code)
    old_address = row.email
    good.consumed_at = _now()
    row.email_confirmed_at = _now()
    if good.purpose == "change":
        row.email = good.email
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError:
        # Someone else has this address reserved: it can't be confirmed here, and the
        # answer is the same as for a wrong code.
        session.expire_all()
        await session.execute(
            update(EmailCodeRow)
            .where(EmailCodeRow.id == good.id)
            .values(consumed_at=func.now())
        )
        await session.commit()
        raise invalid_code() from None
    await consume_codes(session, ctx.me, "confirm", "change")
    if good.purpose == "change":
        outbox.add(templates.email_changed(old_address))
    return await spawners.me(session, ctx.me)


# --- Changing the address ---


async def check_password(
    ctx: UserContext, row: UserCredentialsRow, password: SecretStr
) -> None:
    """Raises wrong_password (counted: 5 wrong tries an hour) or rate_limited."""
    session, services = ctx.session, ctx.services
    subject = services.email_keys.subject_hash(f"user:{ctx.me}")
    wrong = await session.scalar(
        select(func.count()).where(
            EmailEventRow.subject_hash == subject,
            EmailEventRow.kind == "password_try",
            EmailEventRow.created_at > func.now() - timedelta(hours=1),
        )
    )
    if (wrong or 0) >= WRONG_PASSWORDS_PER_HOUR:
        raise rate_limited(600)
    if await services.passwords.verify(row.password_hash, password):
        return
    await session.execute(
        insert(EmailEventRow).values(kind="password_try", subject_hash=subject)
    )
    await session.commit()  # raising would roll the count back
    raise wrong_password()


async def change_email(
    ctx: UserContext, outbox: Outbox, request: schemas.ChangeEmailRequest
) -> None:
    """A code to the new address and a warning to the old one. The same answer whether
    or not the new address is already someone's."""
    session, services = ctx.session, ctx.services
    row = await credentials(session, ctx.me, wrong_password)
    await check_password(ctx, row, request.password)
    if request.new_email == row.email:
        raise validation_failed(("/new_email", "This is already your address."))
    if not await allow(session, services, "change", request.new_email):
        return
    if await reserved_owner(session, request.new_email) is not None:
        outbox.add(templates.address_used(request.new_email))
        await consume_codes(session, ctx.me, "change")
    else:
        await _issue_code(
            session,
            services,
            outbox,
            ctx.me,
            "change",
            request.new_email,
            templates.change_code,
        )
    outbox.add(templates.change_warning(row.email, request.new_email))


# --- Forgotten passwords ---


async def forgot(
    session: AsyncSession, services: Services, outbox: Outbox, address: str
) -> None:
    """Always the same answer. If the address has an account, it gets a code."""
    target = await reset_target(session, address)
    if not await allow(session, services, "forgot", address) or target is None:
        return
    await _issue_code(
        session, services, outbox, target, "reset", address, templates.reset_code
    )


async def sign_out_everywhere(session: AsyncSession, user_id: UUID) -> None:
    """Every refresh token goes with its session, and access tokens issued before this
    second stop working (context._check_exists)."""
    await session.execute(
        update(UserRow)
        .where(UserRow.id == user_id)
        .values(tokens_valid_after=_now())
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        delete(SessionRow)
        .where(SessionRow.user_id == user_id)
        .execution_options(synchronize_session=False)
    )


async def reset_password(
    services: Services,
    session: AsyncSession,
    outbox: Outbox,
    request: schemas.ResetPasswordRequest,
) -> None:
    """Set a new password with the emailed code, confirm the address, sign out everywhere."""
    new_hash = await services.passwords.hash(
        request.new_password
    )  # as long for everyone
    target = await reset_target(session, request.email)
    if target is None:
        raise invalid_code()
    row = await credentials(session, target, invalid_code)
    newest = await session.scalar(
        select(EmailCodeRow)
        .where(
            EmailCodeRow.user_id == target,
            EmailCodeRow.purpose == "reset",
            EmailCodeRow.consumed_at.is_(None),
        )
        .order_by(EmailCodeRow.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    await _check_code(session, services, newest, request.code)
    row.password_hash = new_hash
    if row.email_confirmed_at is None:  # the owner just proved the mailbox
        try:
            async with session.begin_nested():
                row.email_confirmed_at = _now()
                await session.flush()
        except IntegrityError:
            session.expire(row, ["email_confirmed_at"])
    await consume_codes(session, target, "confirm", "reset", "change")
    await sign_out_everywhere(session, target)
    outbox.add(templates.password_changed(row.email))
