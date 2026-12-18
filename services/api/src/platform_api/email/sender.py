"""What the API sends, and what sends it."""

from dataclasses import dataclass
from typing import Protocol


class EmailFailed(Exception):
    """The email wasn't sent. Never carries the address, the text or the provider's
    answer: they hold a person's address and a code."""


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    text: str
    """Plain text: no links, no images, no tracking."""
    kind: str
    """What it is (`confirm_code`, `reset_code`...), for logs and counts. Never the text."""


class EmailSender(Protocol):
    async def send(self, email: Email, idempotency_key: str) -> None:
        """Send it, or raise EmailFailed. The same key sent twice is delivered once."""
        ...
