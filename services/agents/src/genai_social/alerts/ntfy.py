"""Sending a short message to the owner's phone through ntfy.sh.

ntfy.sh is a public service: whoever knows a topic's name can read what is sent to it. So the topic
is a long random secret set by hand (`GENAI_NTFY_TOPIC`), it is never logged or put in an error, and
a message only has what the owner needs to act: what happened, to whom (a handle or a name already
public or the owner's own), a short reason in plain words, and where to look. Never a prompt, a
person's text, an email or a key. Standard library only, and no retry here: the sweep tries again."""

import asyncio
import logging
import urllib.error
import urllib.request
from typing import Literal, Protocol
from urllib.parse import urlsplit

from pydantic import SecretStr

logger = logging.getLogger(__name__)

Priority = Literal["min", "low", "default", "high", "urgent"]
TIMEOUT_S = 10.0
MAX_MESSAGE = 900


class Notifier(Protocol):
    async def send(
        self,
        title: str,
        message: str,
        *,
        link: str | None = None,
        priority: Priority = "default",
        tags: tuple[str, ...] = (),
    ) -> bool:
        """True if it was delivered to the service; False if not (the caller tries again)."""
        ...


def _ascii(text: str) -> str:
    """Headers are latin-1 at best: the title is plain ASCII."""
    return text.encode("ascii", "replace").decode().replace("\n", " ")[:120]


class NtfyNotifier:
    def __init__(
        self,
        topic: SecretStr,
        *,
        server: str = "https://ntfy.sh",
        timeout_s: float = TIMEOUT_S,
    ) -> None:
        parts = urlsplit(server)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("the ntfy server must be an http(s) address")
        if not topic.get_secret_value().strip():
            raise ValueError("the ntfy topic is empty")
        self._topic = topic
        self._server = server.rstrip("/")
        self._timeout_s = timeout_s

    def _post(
        self, title: str, message: str, link: str | None, priority: str, tags: str
    ) -> bool:
        headers = {"Title": _ascii(title), "Priority": priority, "Tags": tags}
        if link:
            headers["Click"] = link
        request = urllib.request.Request(
            f"{self._server}/{self._topic.get_secret_value()}",
            data=message[:MAX_MESSAGE].encode(),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_s) as answer:
                return bool(200 <= answer.status < 300)
        except urllib.error.HTTPError as error:
            logger.warning(
                "ntfy answered %s", error.code
            )  # never the URL: it has the topic
        except (urllib.error.URLError, OSError, ValueError) as error:
            logger.warning("ntfy could not be reached (%s)", type(error).__name__)
        return False

    async def send(
        self,
        title: str,
        message: str,
        *,
        link: str | None = None,
        priority: Priority = "default",
        tags: tuple[str, ...] = (),
    ) -> bool:
        return await asyncio.to_thread(
            self._post, title, message, link, priority, ",".join(tags)
        )
