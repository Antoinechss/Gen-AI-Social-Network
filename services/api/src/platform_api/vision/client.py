"""The voice-note assistant, as the API sees it: services/agents' moderation server, the one
service that holds the provider keys and the cost ledger (ADR 0065). Tests use a fake.

The audio and the answer are never logged; errors don't carry them.
"""

import asyncio
import logging
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, SecretStr

from platform_api.schemas import SpawnSuggestions

logger = logging.getLogger("platform_api.vision")
MAX_ANSWER_BYTES = 40_000


class NoSpeech(Exception):
    """Nothing could be heard in the note."""


class ListenerDown(Exception):
    """No usable answer: switched off there, over its budget, or something failed."""


class Heard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transcript: str
    suggestions: SpawnSuggestions


class Listener(Protocol):
    async def listen(self, audio: bytes, content_type: str) -> Heard:
        """Raises NoSpeech or ListenerDown."""
        ...


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None  # the token must only ever go to the configured server


class RemoteListener:
    def __init__(self, url: str, token: SecretStr, timeout_s: float) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("the moderation URL must be an http(s) address")
        self._url = url.rstrip("/") + "/v1/vision"
        self._token = token
        self._timeout = timeout_s
        # Its own threads, few: a call takes seconds.
        self._threads = ThreadPoolExecutor(4, thread_name_prefix="vision")

    async def listen(self, audio: bytes, content_type: str) -> Heard:
        silent = False
        try:
            return await asyncio.wait_for(
                asyncio.get_running_loop().run_in_executor(
                    self._threads, self._call, audio, content_type
                ),
                self._timeout,
            )
        except urllib.error.HTTPError as error:
            silent = error.code == 422
            if not silent:  # the service's own log says why
                logger.warning(
                    "voice notes unavailable: the moderation service answered %d",
                    error.code,
                )
        except Exception as error:  # noqa: BLE001 - whatever went wrong, unavailable
            logger.warning("voice notes unavailable: %s", type(error).__name__)
        raise NoSpeech if silent else ListenerDown

    def _call(self, audio: bytes, content_type: str) -> Heard:
        request = urllib.request.Request(
            self._url,
            data=audio,
            headers={
                "Content-Type": content_type,
                "Authorization": f"Bearer {self._token.get_secret_value()}",
            },
            method="POST",
        )
        opener = urllib.request.build_opener(_NoRedirects)
        with opener.open(request, timeout=self._timeout) as answer:
            if answer.status != 200:
                raise ValueError
            return Heard.model_validate_json(answer.read(MAX_ANSWER_BYTES))
