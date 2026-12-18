"""Emails a request wants to send, sent after its answer, when its changes are committed.

So a request takes as long whether or not an email goes out (nothing says whether an
address has an account), and nothing is sent for a request that was rolled back.
"""

import logging
from dataclasses import dataclass, field
from uuid import uuid4

from platform_api.email.sender import Email, EmailFailed, EmailSender

logger = logging.getLogger("platform_api.email")


@dataclass
class Outbox:
    items: list[tuple[Email, str]] = field(default_factory=list)

    def add(self, email: Email) -> None:
        self.items.append((email, uuid4().hex))


async def flush(outbox: Outbox, sender: EmailSender) -> None:
    """A failure is logged (the kind only: never the address or the code); the person
    asks for a new code."""
    for email, key in outbox.items:
        try:
            await sender.send(email, key)
        except EmailFailed:
            logger.warning("an email was not sent (%s)", email.kind)
