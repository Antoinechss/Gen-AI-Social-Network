"""Resend (https://resend.com): one HTTPS call per email, in a worker thread.

The standard library only, as for the moderation server: no new dependency. The API key
goes only to the configured address, never into a log or an error.
"""

import asyncio
import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from pydantic import SecretStr

from platform_api.email.sender import Email, EmailFailed

BASE_URL = "https://api.resend.com"
USER_AGENT = "genial-platform-api"
"""Resend sits behind a firewall that refuses the library's default one."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect would send the key to another address."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


class ResendSender:
    def __init__(
        self,
        api_key: SecretStr,
        sender: str,
        timeout_s: float = 5.0,
        base_url: str = BASE_URL,
    ) -> None:
        parts = urlsplit(base_url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("the Resend URL must be an http(s) address")
        self._key = api_key
        self._from = sender
        self._timeout = timeout_s
        self._url = base_url.rstrip("/") + "/emails"
        self._threads = ThreadPoolExecutor(2, thread_name_prefix="resend")

    async def send(self, email: Email, idempotency_key: str) -> None:
        try:
            await asyncio.wait_for(
                asyncio.get_running_loop().run_in_executor(
                    self._threads, self._call, email, idempotency_key
                ),
                self._timeout + 1,
            )
        except (TimeoutError, OSError, ValueError, urllib.error.URLError):
            # Raised outside `except`, so the address in the original isn't attached.
            failed = True
        else:
            failed = False
        if failed:
            raise EmailFailed(email.kind)

    def _call(self, email: Email, idempotency_key: str) -> None:
        body = json.dumps(
            {
                "from": self._from,
                "to": [email.to],
                "subject": email.subject,
                "text": email.text,
            }
        ).encode()
        request = urllib.request.Request(
            self._url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._key.get_secret_value()}",
                "Content-Type": "application/json",
                "Idempotency-Key": idempotency_key[:256],
                "User-Agent": USER_AGENT,
            },
        )
        opener = urllib.request.build_opener(_NoRedirects)
        with opener.open(request, timeout=self._timeout) as answer:
            answer.read(10_000)
