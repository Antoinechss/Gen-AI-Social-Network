"""The classifier: a text in, a score from 0 to 1 per category out.

OpenAI's moderation endpoint is free and has no LLM call. Tests use a fake. A failing
classifier raises ClassifierDown, and the caller fails open (ADR 0023).
"""

import asyncio
import json
import urllib.request
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from pydantic import SecretStr

ENDPOINT = "https://api.openai.com/v1/moderations"
MODEL = "omni-moderation-latest"
MAX_ANSWER_BYTES = 200_000


class ClassifierDown(Exception):
    """It didn't answer in time, or answered something unusable. Never carries the text
    or the answer."""


class Classifier(Protocol):
    async def score(self, text: str) -> Mapping[str, float]:
        """Raises ClassifierDown."""
        ...


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None  # the key must only ever go to the endpoint


class OpenAIClassifier:
    def __init__(self, api_key: SecretStr, timeout_s: float = 2.0) -> None:
        self._key = api_key
        self._timeout = timeout_s
        # Its own threads: a stuck call must never slow password hashing, which uses
        # the default executor.
        self._threads = ThreadPoolExecutor(4, thread_name_prefix="moderation")

    async def score(self, text: str) -> Mapping[str, float]:
        try:
            return await asyncio.wait_for(
                asyncio.get_running_loop().run_in_executor(
                    self._threads, self._call, text
                ),
                self._timeout,
            )
        except Exception:  # noqa: BLE001 - whatever went wrong, we fail open
            raise ClassifierDown from None

    def _call(self, text: str) -> Mapping[str, float]:
        request = urllib.request.Request(
            ENDPOINT,
            data=json.dumps({"model": MODEL, "input": text}).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._key.get_secret_value()}",
            },
            method="POST",
        )
        opener = urllib.request.build_opener(_NoRedirects)
        # The timeout is per socket operation: the caller also stops waiting at
        # `timeout_s`, whatever the thread does after that.
        with opener.open(request, timeout=self._timeout) as answer:
            data = json.loads(answer.read(MAX_ANSWER_BYTES))
        scores = data["results"][0]["category_scores"]
        if not isinstance(scores, dict):
            raise TypeError
        return {
            str(name): float(value)
            for name, value in scores.items()
            if isinstance(value, int | float)
        }
