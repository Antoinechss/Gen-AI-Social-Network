"""The judge, as the API sees it: services/agents' moderation server (Claude Haiku with
our written policy, through the cost ledger), reached over the internal network.

Tests use a fake. A failing judge raises ClassifierDown, and the caller fails open
(ADR 0023) for a comment or a username, and closed for a spawn form (ADR 0038).
"""

import asyncio
import json
import urllib.request
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Literal, Protocol
from urllib.parse import urlsplit

from pydantic import SecretStr

from platform_api.moderation.verdict import (
    CATEGORIES,
    MAX_REASON_CHARS,
    TIERS,
    Verdict,
)

MAX_ANSWER_BYTES = 10_000
Kind = Literal["comment", "username", "spawn"]


class ClassifierDown(Exception):
    """It didn't answer in time, or answered something unusable. Never carries the text
    or the answer."""


class Classifier(Protocol):
    async def judge(self, text: str, kind: Kind) -> Verdict:
        """Raises ClassifierDown."""
        ...


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None  # the token must only ever go to the configured server


def parse_verdict(raw: bytes) -> Verdict:
    """Raises ValueError for anything that isn't a verdict. Its reason is checked and
    dropped: what a person is told comes from the categories (verdict.REASONS)."""
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) - {"tier", "categories", "reason"}:
        raise ValueError
    tier = data["tier"]
    categories = data.get("categories", [])
    reason = data.get("reason", "")
    if (
        tier not in TIERS
        or not isinstance(reason, str)
        or len(reason) > MAX_REASON_CHARS
    ):
        raise ValueError
    if not isinstance(categories, list) or not set(categories) <= CATEGORIES:
        raise ValueError
    return Verdict(tier, tuple(categories))


class RemoteClassifier:
    def __init__(
        self,
        url: str,
        token: SecretStr,
        timeout_s: float = 2.0,
        kind_timeouts: Mapping[str, float] | None = None,
    ) -> None:
        """`kind_timeouts` give a kind its own wait: a spawn form is longer than a
        comment and is judged once per genial, so it may take longer."""
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("the moderation URL must be an http(s) address")
        self._url = url.rstrip("/") + "/v1/judge"
        self._token = token
        self._timeout = timeout_s
        self._kind_timeouts = dict(kind_timeouts or {})
        # Its own threads: a stuck call must never slow password hashing, which uses the
        # default executor.
        self._threads = ThreadPoolExecutor(4, thread_name_prefix="moderation")

    async def judge(self, text: str, kind: Kind) -> Verdict:
        body: dict[str, object] = {"text": text, "kind": kind}
        timeout = self._kind_timeouts.get(kind, self._timeout)
        try:
            return await asyncio.wait_for(
                asyncio.get_running_loop().run_in_executor(
                    self._threads, self._call, body, timeout
                ),
                timeout,
            )
        except Exception:  # noqa: BLE001 - whatever went wrong, we fail open
            raise ClassifierDown from None

    def _call(self, body: dict[str, object], timeout: float) -> Verdict:
        request = urllib.request.Request(
            self._url,
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._token.get_secret_value()}",
            },
            method="POST",
        )
        # The timeout is per socket operation: the caller also stops waiting at
        # `timeout`, whatever the thread does after that.
        opener = urllib.request.build_opener(_NoRedirects)
        with opener.open(request, timeout=timeout) as answer:
            if answer.status != 200:
                raise ValueError
            return parse_verdict(answer.read(MAX_ANSWER_BYTES))
