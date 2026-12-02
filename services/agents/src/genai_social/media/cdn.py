"""Purging removed files from the CDN in front of the public bucket."""

import json
import urllib.error
import urllib.request
from collections.abc import Sequence
from typing import Protocol

from pydantic import SecretStr

from genai_social.media.s3 import StorageUnavailable

API = "https://api.cloudflare.com/client/v4"
MAX_URLS = 30
"""Cloudflare's limit per request."""
TIMEOUT_S = 20


class CdnPurger(Protocol):
    def purge(self, urls: Sequence[str]) -> None:
        """Drop the CDN's copies. Raises StorageUnavailable."""
        ...


class NoCdn:
    """Nothing caches the files (local storage)."""

    def purge(self, urls: Sequence[str]) -> None:
        return


class CloudflarePurger:
    def __init__(self, zone_id: str, api_token: SecretStr) -> None:
        """The token only needs the "Cache Purge" permission on the zone."""
        self._url = f"{API}/zones/{zone_id}/purge_cache"
        self._token = api_token

    def purge(self, urls: Sequence[str]) -> None:
        for start in range(0, len(urls), MAX_URLS):
            self._send(list(urls[start : start + MAX_URLS]))

    def _send(self, urls: list[str]) -> None:
        request = urllib.request.Request(
            self._url,
            data=json.dumps({"files": urls}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        # Not sent along if Cloudflare ever redirects.
        request.add_unredirected_header(
            "Authorization", f"Bearer {self._token.get_secret_value()}"
        )
        problem = None
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
                if json.load(response).get("success") is not True:
                    problem = "it didn't succeed"
        except urllib.error.HTTPError as exc:
            problem = f"HTTP {exc.code}"
        except (OSError, ValueError) as exc:
            problem = type(exc).__name__
        if problem:
            raise StorageUnavailable(f"the CDN cache wasn't purged: {problem}")
