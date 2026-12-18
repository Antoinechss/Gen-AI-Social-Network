"""The emails: English, plain, a few lines, no links (ADR 0060).

Each function returns the whole message. The code is the only thing in it that matters,
and none of them says whether anyone has an account.
"""

from platform_api.email.sender import Email

CODE_MINUTES = 15
"""How long a code works (the same as the codes themselves: email_codes)."""


def mask(address: str) -> str:
    """`sam@example.com` -> `s***@example.com`: enough to recognise, not to copy."""
    name, _, domain = address.rpartition("@")
    return f"{name[:1]}***@{domain}" if name else address


def _code_email(to: str, kind: str, subject: str, line: str, code: str) -> Email:
    text = (
        f"{line}\n\n{code}\n\n"
        f"It works for {CODE_MINUTES} minutes. If you didn't ask for it, ignore this "
        "email: nothing changes.\n\n"
        "Genials"
    )
    return Email(to=to, subject=subject, text=text, kind=kind)


def confirm_code(to: str, code: str) -> Email:
    return _code_email(
        to,
        "confirm_code",
        "Confirm your email",
        "Your Genials code to confirm your email:",
        code,
    )


def reset_code(to: str, code: str) -> Email:
    return _code_email(
        to,
        "reset_code",
        "Reset your password",
        "Your Genials code to reset your password:",
        code,
    )


def change_code(to_new: str, code: str) -> Email:
    return _code_email(
        to_new,
        "change_code",
        "Confirm your new email",
        "Your Genials code to use this address from now on:",
        code,
    )


def change_warning(to_old: str, new_address: str) -> Email:
    return Email(
        to=to_old,
        subject="Your email address may change",
        text=(
            f"Someone asked to change the email of your Genials account to "
            f"{mask(new_address)}.\n\n"
            "If it was you, nothing to do. If it wasn't, change your password now: the "
            "change is cancelled.\n\n"
            "Genials"
        ),
        kind="change_warning",
    )


def email_changed(to_old: str) -> Email:
    return Email(
        to=to_old,
        subject="Your email address changed",
        text=(
            "The email of your Genials account was changed. This address no longer "
            "signs in.\n\n"
            "If it wasn't you, reset your password from the new address, or write to us.\n\n"
            "Genials"
        ),
        kind="email_changed",
    )


def password_changed(to: str) -> Email:
    return Email(
        to=to,
        subject="Your password changed",
        text=(
            "The password of your Genials account was changed, and you were signed out "
            "of every device.\n\n"
            "If it wasn't you, reset your password now with Forgot password.\n\n"
            "Genials"
        ),
        kind="password_changed",
    )


def address_used(to: str) -> Email:
    """To an address that already has an account, when someone signs up with it or asks
    to move another account to it. It has no code and no link."""
    return Email(
        to=to,
        subject="Someone used your email address",
        text=(
            "Someone tried to use this address on Genials, where it already has an "
            "account.\n\n"
            "If it was you, sign in, or use Forgot password. If not, ignore this email: "
            "nothing changes.\n\n"
            "Genials"
        ),
        kind="address_used",
    )
