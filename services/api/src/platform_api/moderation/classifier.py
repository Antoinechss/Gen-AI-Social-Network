"""The judge, as the API sees it: services/agents' moderation server (Claude Haiku with
our written policy, through the cost ledger), reached over the internal network.

Tests use a fake. A failing judge raises ClassifierDown, and the caller fails open
(ADR 0023).
"""

import asyncio
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Literal, Protocol
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import SecretStr

from platform_api.moderation.verdict import (
    CATEGORIES,
    MAX_REASON_CHARS,
    TIERS,
    Verdict,
)

MAX_ANSWER_BYTES = 10_000


class ClassifierDown(Exception):
    """It didn't answer in time, or answered something unusable. Never carries the text
    or the answer."""


class Classifier(Protocol):
    async def judge(
        self, text: str, kind: Literal["comment", "username"], persona_id: UUID | None
    ) -> Verdict:
        """Raises ClassifierDown."""
        ...


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None  # the token must only ever go to the configured server


def parse_verdict(raw: bytes) -> Verdict:
    """Raises ValueError for anything that isn't exactly a verdict."""
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) - {"tier", "categories", "reason"}:
        raise ValueError
    tier = data["tier"]
    categories = data.get("categories", [])
    reason = data.get("reason", "")
    if tier not in TIERS or not isinstance(reason, str):
        raise ValueError
    if not isinstance(categories, list) or not set(categories) <= CATEGORIES:
        raise ValueError
    if len(reason) > MAX_REASON_CHARS or (tier == "block" and not reason.strip()):
        raise ValueError
    return Verdict(tier, tuple(categories), reason)


class RemoteClassifier:
    def __init__(self, url: str, token: SecretStr, timeout_s: float = 2.0) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("the moderation URL must be an http(s) address")
        self._url = url.rstrip("/") + "/v1/judge"
        self._token = token
        self._timeout = timeout_s
        # Its own threads: a stuck call must never slow password hashing, which uses the
        # default executor.
        self._threads = ThreadPoolExecutor(4, thread_name_prefix="moderation")

    async def judge(
        self, text: str, kind: Literal["comment", "username"], persona_id: UUID | None
    ) -> Verdict:
        body: dict[str, object] = {
            "text": text,
            "kind": kind,
            "persona_id": None if persona_id is None else str(persona_id),
        }
        try:
            return await asyncio.wait_for(
                asyncio.get_running_loop().run_in_executor(
                    self._threads, self._call, body
                ),
                self._timeout,
            )
        except Exception:  # noqa: BLE001 - whatever went wrong, we fail open
            raise ClassifierDown from None

    def _call(self, body: dict[str, object]) -> Verdict:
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
        # `timeout_s`, whatever the thread does after that.
        opener = urllib.request.build_opener(_NoRedirects)
        with opener.open(request, timeout=self._timeout) as answer:
            if answer.status != 200:
                raise ValueError
            return parse_verdict(answer.read(MAX_ANSWER_BYTES))
