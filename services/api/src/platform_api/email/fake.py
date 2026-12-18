"""The sender for tests and local work: it keeps what it was asked to send."""

import logging

from platform_api.email.sender import Email, EmailFailed

logger = logging.getLogger("platform_api.email.fake")


class FakeSender:
    """Tests read `outbox`. With `log`, the whole message is also logged, so a developer
    can read a code in the terminal: never turn it on on a server."""

    def __init__(self, log: bool = False) -> None:
        self.outbox: list[Email] = []
        self._log = log
        self._seen: set[str] = set()
        self.failing = False
        """Tests set it to see what the callers do when the provider is down."""

    async def send(self, email: Email, idempotency_key: str) -> None:
        if self.failing:
            raise EmailFailed(email.kind)
        if idempotency_key in self._seen:
            return
        self._seen.add(idempotency_key)
        self.outbox.append(email)
        if self._log:
            logger.info(
                "fake email (%s) to %s\n%s\n\n%s",
                email.kind,
                email.to,
                email.subject,
                email.text,
            )
