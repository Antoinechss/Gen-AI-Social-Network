"""Read-only access to the team's Drive folder, as a Google service account.

google-auth only makes the credentials. Every request goes through our own HTTP client.
"""

import asyncio
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

from google.auth import exceptions, transport
from google.oauth2 import service_account
from pydantic import SecretStr

from genai_social.media.http import (
    Answer,
    Auth,
    DownloadFailed,
    NoAnswer,
    NotSent,
    send,
)

SCOPE = "https://www.googleapis.com/auth/drive.readonly"
TOKEN_URL = "https://oauth2.googleapis.com/token"
FILES_URL = "https://www.googleapis.com/drive/v3/files"
DOWNLOAD_HOSTS = ("googleapis.com", "googleusercontent.com")
FOLDER_TYPE = "application/vnd.google-apps.folder"
FILE_ID = re.compile(r"[A-Za-z0-9_-]+")
FIELDS = "nextPageToken,files(id,name,mimeType,modifiedTime)"
MAX_PAGES = 20


class DriveError(RuntimeError):
    """Drive can't be read. The message never contains the key or a token."""


@dataclass(frozen=True)
class DriveFile:
    id: str
    name: str
    mime_type: str
    modified_time: str

    @property
    def is_folder(self) -> bool:
        return self.mime_type == FOLDER_TYPE


class Drive(Protocol):
    async def children(self, folder_id: str) -> list[DriveFile]:
        """What's in the folder, trash left out. Raises DriveError."""
        ...

    async def download(self, file_id: str, to: Path, *, max_bytes: int) -> None:
        """Raises DriveError."""
        ...


class DriveHttp(Protocol):
    async def request(
        self,
        method: str,
        url: str,
        auth: Auth,
        *,
        body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Answer: ...

    async def download(
        self,
        url: str,
        to: Path,
        *,
        hosts: tuple[str, ...],
        max_bytes: int,
        auth: Auth | None = None,
    ) -> None: ...


class Token(Protocol):
    async def get(self) -> SecretStr: ...


class _Response(transport.Response):  # type: ignore[misc]
    def __init__(self, answer: Answer) -> None:
        self._answer = answer

    @property
    def status(self) -> int:
        return self._answer.status

    @property
    def headers(self) -> Mapping[str, str]:
        return self._answer.headers

    @property
    def data(self) -> bytes:
        return self._answer.body


class _SignIn(transport.Request):  # type: ignore[misc]
    """How google-auth sends its request for a token, and nothing else."""

    def __call__(
        self,
        url: str,
        method: str = "GET",
        body: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
        **_: Any,
    ) -> _Response:
        if url != TOKEN_URL:
            raise exceptions.TransportError("the key file points somewhere else")
        problem = ""
        try:
            return _Response(send(method, url, headers or {}, body))
        except (NotSent, NoAnswer) as exc:
            problem = type(exc).__name__
        raise exceptions.TransportError(problem)


class ServiceAccountToken:
    def __init__(self, key_file: Path) -> None:
        self._key_file = key_file
        self._credentials: Any = None

    async def get(self) -> SecretStr:
        return await asyncio.to_thread(self._get)

    def _get(self) -> SecretStr:
        if self._credentials is None:
            self._credentials = self._load()
        credentials = self._credentials
        # Errors are raised outside the except blocks: the originals can quote the
        # key file or Google's answer.
        problem = ""
        if not credentials.valid:
            try:
                credentials.refresh(_SignIn())
            except Exception as exc:  # noqa: BLE001
                problem = type(exc).__name__
            if problem:
                raise DriveError(f"Google refused the service account: {problem}")
        return SecretStr(credentials.token)

    def _load(self) -> Any:
        problem = ""
        try:
            load = service_account.Credentials.from_service_account_file
            return load(str(self._key_file), scopes=[SCOPE])
        except Exception as exc:  # noqa: BLE001
            problem = type(exc).__name__
        raise DriveError(
            f"can't use the service account key {self._key_file}: {problem}"
        )


class GoogleDrive:
    def __init__(self, http: DriveHttp, token: Token) -> None:
        self._http = http
        self._token = token

    async def children(self, folder_id: str) -> list[DriveFile]:
        _check_id(folder_id)
        query = {
            "q": f"'{folder_id}' in parents and trashed = false",
            "fields": FIELDS,
            "pageSize": "200",
            "orderBy": "name",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        files: list[DriveFile] = []
        for _ in range(MAX_PAGES):
            data = await self._json(f"{FILES_URL}?{urlencode(query)}")
            try:
                files += [
                    DriveFile(
                        f["id"], f["name"], f["mimeType"], f.get("modifiedTime", "")
                    )
                    for f in data["files"]
                ]
            except (KeyError, TypeError):
                raise DriveError("Drive's list of files can't be read") from None
            if not (page := data.get("nextPageToken")):
                return files
            query["pageToken"] = page
        raise DriveError("the folder has too many files")

    async def download(self, file_id: str, to: Path, *, max_bytes: int) -> None:
        _check_id(file_id)
        query = urlencode({"alt": "media", "supportsAllDrives": "true"})
        auth = Auth("Bearer", await self._token.get())
        problem = ""
        try:
            await self._http.download(
                f"{FILES_URL}/{file_id}?{query}",
                to,
                hosts=DOWNLOAD_HOSTS,
                max_bytes=max_bytes,
                auth=auth,
            )
        except DownloadFailed as exc:
            problem = str(exc)
        if problem:
            raise DriveError(f"download of Drive file {file_id} failed: {problem}")

    async def _json(self, url: str) -> dict[str, Any]:
        auth = Auth("Bearer", await self._token.get())
        problem = ""
        try:
            answer = await self._http.request("GET", url, auth)
        except (NotSent, NoAnswer) as exc:
            problem = f"{type(exc).__name__}: {exc}"
        if problem:
            raise DriveError(f"Drive can't be reached ({problem})")
        if answer.status != 200:
            raise DriveError(f"Drive answered HTTP {answer.status}{_reason(answer)}")
        return answer.json()


def _check_id(file_id: str) -> None:
    if not FILE_ID.fullmatch(file_id):
        raise DriveError(f"not a Drive id: {file_id!r}")


def _reason(answer: Answer) -> str:
    """Google's own explanation, such as "the Drive API is disabled"."""
    try:
        message = json.loads(answer.body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return ""
    return f": {str(message)[:300]!r}"
