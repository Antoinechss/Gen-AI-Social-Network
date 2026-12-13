"""A spawn's candidate files, read from the private bucket with a read-only key (ADR 0041).
A tiny storage server stands in for it; no database is needed."""

import re
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from platform_api.app import create_app
from platform_api.private_files import PrivateFiles, authorization
from platform_api.settings import InvalidConfiguration, Settings
from tests.conftest import TEST_SECRET

ACCESS = "AKIAIOSFODNN7EXAMPLE"
SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"


def test_the_signature_matches_the_providers_documented_example() -> None:
    """Amazon's own example of a GET with a range (Signature Version 4, "Transferring
    Payload in a Single Chunk"): the signature it gives for these exact inputs."""
    header = authorization(
        method="GET",
        host="examplebucket.s3.amazonaws.com",
        path="/test.txt",
        headers={
            "range": "bytes=0-9",
            "x-amz-content-sha256": (
                "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
            ),
            "x-amz-date": "20130524T000000Z",
        },
        access_key_id=ACCESS,
        secret_access_key=SECRET,
        region="us-east-1",
        amz_date="20130524T000000Z",
    )
    assert header == (
        f"AWS4-HMAC-SHA256 Credential={ACCESS}/20130524/us-east-1/s3/aws4_request, "
        "SignedHeaders=host;range;x-amz-content-sha256;x-amz-date, "
        "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
    )


class Store:
    """An object store that reads: it checks the signature header's shape, and answers
    ranges. It keeps what it was asked."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.status: int | None = None
        self.seen: list[tuple[str, str, dict[str, str]]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self, head: bool) -> None:
                headers = {k.lower(): v for k, v in self.headers.items()}
                outer.seen.append((self.command, self.path, headers))
                if outer.status is not None:
                    self.send_response(outer.status)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                match = re.fullmatch(
                    r"AWS4-HMAC-SHA256 Credential=([^/]+)/\d{8}/auto/s3/aws4_request, "
                    r"SignedHeaders=[a-z0-9;-]+, Signature=[0-9a-f]{64}",
                    headers.get("authorization", ""),
                )
                body = outer.objects.get(self.path.lstrip("/"))
                if match is None or match[1] != "read-only-key" or body is None:
                    self.send_response(404 if match else 403)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status, extra = 200, {}
                asked = re.fullmatch(r"bytes=(\d+)-(\d*)", headers.get("range", ""))
                if asked:
                    start = int(asked[1])
                    end = int(asked[2]) if asked[2] else len(body) - 1
                    if start >= len(body):
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{len(body)}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    end = min(end, len(body) - 1)
                    status = 206
                    extra = {"Content-Range": f"bytes {start}-{end}/{len(body)}"}
                    body = body[start : end + 1]
                self.send_response(status)
                for key, value in extra.items():
                    self.send_header(key, value)
                self.send_header("ETag", '"abc"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if not head:
                    self.wfile.write(body)

            def do_GET(self) -> None:
                self._answer(False)

            def do_HEAD(self) -> None:
                self._answer(True)

            def log_message(self, *args: object) -> None:
                return

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.http.server_port}"


@pytest.fixture
def store() -> Iterator[Store]:
    found = Store()
    yield found
    found.http.shutdown()
    found.http.server_close()


def settings(store_url: str | None, **more: Any) -> Settings:
    keys: dict[str, Any] = {}
    if store_url:
        keys = {
            "s3_endpoint": store_url,
            "s3_private_bucket": "private",
            "s3_access_key_id": SecretStr("read-only-key"),
            "s3_secret_access_key": SecretStr("read-only-secret-" + "x" * 20),
        }
    return Settings(
        jwt_secret=TEST_SECRET, rate_limits=False, media_storage="s3", **keys, **more
    )


def link(client: TestClient, name: str) -> str:
    services = client.app.state.services  # type: ignore[attr-defined]
    url = services.spawn_links.url("", f"media://{name}")
    assert isinstance(url, str)
    return url


@pytest.fixture
def name(store: Store) -> str:
    file = f"{uuid4()}.mp3"
    store.objects[f"private/{file}"] = b"0123456789abcdef"
    return file


def test_a_file_is_read_from_the_private_bucket_with_the_read_only_key(
    store: Store, name: str
) -> None:
    with TestClient(create_app(settings(store.url))) as client:
        answer = client.get(link(client, name))
        assert (answer.status_code, answer.content) == (200, b"0123456789abcdef")
        assert answer.headers["content-type"] == "audio/mpeg"
        assert answer.headers["cache-control"] == "private, no-store"
        assert answer.headers["x-content-type-options"] == "nosniff"
        [(method, path, sent)] = store.seen
        assert (method, path) == ("GET", f"/private/{name}")
        assert sent["x-amz-content-sha256"] and sent["x-amz-date"]
        # The key is only ever in the signature's scope, never the secret.
        assert "read-only-secret" not in str(sent)


def test_a_range_is_passed_on_so_a_voice_sample_plays(store: Store, name: str) -> None:
    with TestClient(create_app(settings(store.url))) as client:
        part = client.get(link(client, name), headers={"Range": "bytes=2-5"})
        assert (part.status_code, part.content) == (206, b"2345")
        assert part.headers["content-range"] == "bytes 2-5/16"
        open_ended = client.get(link(client, name), headers={"Range": "bytes=10-"})
        assert open_ended.content == b"abcdef"
        past = client.get(link(client, name), headers={"Range": "bytes=99-"})
        assert past.status_code == 416
        # Anything but one plain range is ignored: the whole file.
        odd = client.get(link(client, name), headers={"Range": "bytes=0-1,4-5"})
        assert (odd.status_code, len(odd.content)) == (200, 16)
        head = client.head(link(client, name))
        assert head.status_code == 200 and head.content == b""
        assert store.seen[-1][0] == "HEAD"


def test_the_prefix_is_part_of_the_key(store: Store) -> None:
    file = f"{uuid4()}.jpg"
    store.objects[f"private/spawn/{file}"] = b"look"
    with TestClient(
        create_app(settings(store.url, s3_spawn_prefix="spawn/"))
    ) as client:
        assert client.get(link(client, file)).content == b"look"
    assert store.seen[0][1] == f"/private/spawn/{file}"


def test_a_link_that_is_wrong_or_late_never_reaches_the_store(
    store: Store, name: str
) -> None:
    with TestClient(create_app(settings(store.url))) as client:
        good = link(client, name)
        expires, signature, _ = good.rsplit("/", 3)[-3:]
        for bad in (
            f"/media/spawn/{expires}/{signature}/{uuid4()}.mp3",
            f"/media/spawn/{expires}/{'A' * len(signature)}/{name}",
            f"/media/spawn/{int(time.time()) - 5}/{signature}/{name}",
            "/media/spawn/1/x/../../etc/passwd",
        ):
            assert client.get(bad).status_code == 404, bad
        assert store.seen == []


def test_a_missing_file_is_a_404_and_a_refusal_or_outage_is_a_503(
    store: Store, name: str
) -> None:
    gone = f"{uuid4()}.png"
    with TestClient(create_app(settings(store.url))) as client:
        assert client.get(link(client, gone)).status_code == 404
        for status in (403, 500, 503):
            store.status = status
            answer = client.get(link(client, name))
            assert answer.status_code == 503, status
            assert answer.json()["code"] == "files_unavailable"
            assert "private" not in answer.text  # nothing of the store
        store.status = 302  # the signature is never sent anywhere else
        assert client.get(link(client, name)).status_code == 503


def test_a_store_that_is_not_there_is_a_503() -> None:
    with TestClient(create_app(settings("http://127.0.0.1:1"))) as client:
        answer = client.get(link(client, f"{uuid4()}.png"))
        assert (
            answer.status_code == 503 and answer.json()["code"] == "files_unavailable"
        )


def test_without_the_key_there_is_no_route() -> None:
    with TestClient(create_app(settings(None))) as client:
        assert client.get(link(client, f"{uuid4()}.png")).status_code == 404


def test_the_key_needs_its_endpoint_and_bucket_and_both_halves() -> None:
    complete = settings("http://127.0.0.1:1")
    complete.check()
    for missing in (
        "s3_endpoint",
        "s3_private_bucket",
        "s3_access_key_id",
        "s3_secret_access_key",
    ):
        broken = complete.model_copy(update={missing: None})
        with pytest.raises(InvalidConfiguration, match="API_S3_ACCESS_KEY_ID"):
            broken.check()
    # The endpoint and bucket alone (the shared settings) are fine: no key, no reading.
    bare = complete.model_copy(
        update={"s3_access_key_id": None, "s3_secret_access_key": None}
    )
    bare.check()
    with pytest.raises(InvalidConfiguration, match="/"):
        complete.model_copy(update={"s3_spawn_prefix": "spawn"}).check()
    with pytest.raises(InvalidConfiguration, match="http"):
        complete.model_copy(update={"s3_endpoint": "file:///x"}).check()


def test_the_secret_is_never_in_what_the_settings_print() -> None:
    files = PrivateFiles(
        "http://127.0.0.1:1",
        "auto",
        "private",
        "",
        SecretStr("id"),
        SecretStr("s3cr3t"),
    )
    assert "s3cr3t" not in repr(files)
    with pytest.raises(ValueError, match="http"):
        PrivateFiles("ftp://x", "auto", "b", "", SecretStr("a"), SecretStr("b"))
