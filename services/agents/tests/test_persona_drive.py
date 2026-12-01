"""Drive access: our own requests, google-auth only for the credentials."""

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import SecretStr

from genai_social.media import http as media_http
from genai_social.media.http import Answer, Auth, DownloadFailed, HttpsClient, NoAnswer
from genai_social.personas import drive as drive_module
from genai_social.personas.drive import (
    TOKEN_URL,
    DriveError,
    GoogleDrive,
    ServiceAccountToken,
)

TOKEN = "test-token-that-must-never-leak-1234567890"


class Token:
    async def get(self) -> SecretStr:
        return SecretStr(TOKEN)


class Http:
    def __init__(self, *answers: Answer | Exception) -> None:
        self.answers = list(answers)
        self.urls: list[str] = []
        self.downloads: list[dict[str, Any]] = []
        self.fail: Exception | None = None

    async def request(
        self,
        method: str,
        url: str,
        auth: Auth,
        *,
        body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Answer:
        assert method == "GET" and auth.scheme == "Bearer"
        self.urls.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def download(
        self,
        url: str,
        to: Path,
        *,
        hosts: tuple[str, ...],
        max_bytes: int,
        auth: Auth | None = None,
    ) -> None:
        self.downloads.append({"url": url, "hosts": hosts, "signed": auth is not None})
        if self.fail:
            raise self.fail
        to.write_bytes(b"content")


def listing(*names: str, page: str | None = None) -> Answer:
    files = [{"id": n, "name": n, "mimeType": "image/png"} for n in names]
    data: dict[str, Any] = {"files": files}
    if page:
        data["nextPageToken"] = page
    return Answer(200, json.dumps(data).encode())


def test_lists_a_folder_page_by_page() -> None:
    http = Http(listing("a", page="p2"), listing("b"))
    files = asyncio.run(GoogleDrive(http, Token()).children("folder_1"))
    assert [f.name for f in files] == ["a", "b"]
    first, second = (parse_qs(urlsplit(url).query) for url in http.urls)
    assert first["q"] == ["'folder_1' in parents and trashed = false"]
    assert first["supportsAllDrives"] == ["true"]
    assert second["pageToken"] == ["p2"]
    assert all(u.startswith("https://www.googleapis.com/drive/v3/") for u in http.urls)


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (Answer(403, b'{"error": {"message": "API disabled"}}'), "403: 'API disabled'"),
        (Answer(404, b"nope"), "HTTP 404"),
        (NoAnswer("timeout"), "can't be reached"),
        (Answer(200, b'{"files": [{}]}'), "can't be read"),
    ],
)
def test_problems_are_clear_and_keep_the_token_out(
    answer: Answer | Exception, problem: str
) -> None:
    with pytest.raises(DriveError, match=problem) as failed:
        asyncio.run(GoogleDrive(Http(answer), Token()).children("folder"))
    leaked = TOKEN in str(failed.value)
    assert not leaked


def test_downloads_are_signed_and_limited_to_google(tmp_path: Path) -> None:
    http = Http()
    drive = GoogleDrive(http, Token())
    asyncio.run(drive.download("file-1", tmp_path / "x", max_bytes=10))
    [sent] = http.downloads
    assert sent["url"].startswith("https://www.googleapis.com/drive/v3/files/file-1?")
    assert sent["hosts"] == ("googleapis.com", "googleusercontent.com")
    assert sent["signed"]
    http.fail = DownloadFailed("HTTP 404", transient=False)
    with pytest.raises(DriveError, match="file-1 failed: HTTP 404"):
        asyncio.run(drive.download("file-1", tmp_path / "x", max_bytes=10))


@pytest.mark.parametrize("bad", ["a' or '1'='1", "../x", "a?b", ""])
def test_only_real_ids_go_into_requests(bad: str, tmp_path: Path) -> None:
    http = Http()
    with pytest.raises(DriveError, match="not a Drive id"):
        asyncio.run(GoogleDrive(http, Token()).children(bad))
    with pytest.raises(DriveError, match="not a Drive id"):
        asyncio.run(GoogleDrive(http, Token()).download(bad, tmp_path, max_bytes=1))
    assert http.urls == [] and http.downloads == []


def key_file(folder: Path, token_uri: str = TOKEN_URL) -> tuple[Path, str]:
    """A service account key made for this test."""
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    path = folder / "key.json"
    path.write_text(
        json.dumps(
            {
                "type": "service_account",
                "client_email": "import@test.iam.gserviceaccount.com",
                "private_key": pem,
                "private_key_id": "k1",
                "token_uri": token_uri,
            }
        )
    )
    return path, pem.splitlines()[1]


def test_google_auth_signs_in_through_our_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[str, str, Mapping[str, str], bytes | None]] = []

    def send(
        method: str, url: str, headers: Mapping[str, str], content: bytes | None
    ) -> Answer:
        sent.append((method, url, headers, content))
        body = {"access_token": TOKEN, "expires_in": 3600, "token_type": "Bearer"}
        return Answer(200, json.dumps(body).encode(), {})

    monkeypatch.setattr(drive_module, "send", send)
    token = ServiceAccountToken(key_file(tmp_path)[0])
    first, second = asyncio.run(token.get()), asyncio.run(token.get())
    same = first.get_secret_value() == TOKEN == second.get_secret_value()
    assert same
    [(method, url, _, content)] = sent  # the token is reused
    assert (method, url) == ("POST", TOKEN_URL)
    assert content is not None and b"assertion=" in content


@pytest.mark.parametrize("case", ["elsewhere", "refused", "not a key", "no file"])
def test_sign_in_problems_never_show_the_key(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def send(method: str, url: str, *_: object) -> Answer:
        calls.append(url)
        return Answer(400, b'{"error": "invalid_grant"}', {})

    monkeypatch.setattr(drive_module, "send", send)
    uri = "https://evil.example/token" if case == "elsewhere" else TOKEN_URL
    path, secret = key_file(tmp_path, uri)
    if case == "not a key":
        path.write_text(f'{{"private_key": "{secret}"}}')
    if case == "no file":
        path.unlink()
    with pytest.raises(DriveError) as failed:
        asyncio.run(ServiceAccountToken(path).get())
    leaked = secret in str(failed.value)
    assert not leaked
    assert failed.value.__context__ is None
    assert calls == ([TOKEN_URL] if case == "refused" else [])


class Connection:
    """Answers a redirect, then the file, and records the headers it was given."""

    def __init__(self, status: int, location: str | None, log: list[Any]) -> None:
        self.status, self.location, self.log = status, location, log
        self.headers: dict[str, str] = {}
        self.sent = False

    def request(self, method: str, target: str, headers: dict[str, str]) -> None:
        self.log.append(headers)

    def putrequest(self, method: str, target: str) -> None: ...

    def putheader(self, name: str, value: str) -> None:
        self.headers[name] = value

    def endheaders(self) -> None:
        self.log.append(self.headers)

    def getresponse(self) -> "Connection":
        return self

    def getheader(self, name: str) -> str | None:
        if name == "Location":
            return self.location
        return None

    def read(self, _: int) -> bytes:
        content = b"" if self.sent else b"file"
        self.sent = True
        return content


def test_the_token_never_follows_a_redirect_to_another_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers: list[dict[str, str]] = []
    replies = [(302, "https://x.googleusercontent.com/f"), (200, None)]

    class Connected:
        def __init__(self, url: str, timeout: float) -> None: ...

        def __enter__(self) -> tuple[Connection, str]:
            status, location = replies.pop(0)
            return Connection(status, location, headers), "/"

        def __exit__(self, *_: object) -> None: ...

    monkeypatch.setattr(media_http, "_connected", Connected)
    asyncio.run(
        HttpsClient().download(
            "https://www.googleapis.com/f",
            tmp_path / "f",
            hosts=("googleapis.com", "googleusercontent.com"),
            max_bytes=10,
            auth=Auth("Bearer", SecretStr(TOKEN)),
        )
    )
    first, second = headers
    signed = ("Authorization" in first, "Authorization" in second)
    assert signed == (True, False)
    assert (tmp_path / "f").read_bytes() == b"file"
