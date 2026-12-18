"""The email layer (ADR 0060): templates, the fake sender, and Resend against a stub."""

import asyncio
import json
import logging
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from pydantic import SecretStr

from platform_api.email import templates
from platform_api.email.fake import FakeSender
from platform_api.email.resend import ResendSender
from platform_api.email.sender import Email, EmailFailed
from platform_api.settings import InvalidConfiguration, Settings

SECRET = "re_test_key_not_real"
ADDRESS = "sam.private@example.org"


def all_emails() -> list[Email]:
    return [
        templates.confirm_code(ADDRESS, "482913"),
        templates.reset_code(ADDRESS, "482913"),
        templates.change_code(ADDRESS, "482913"),
        templates.change_warning(ADDRESS, "new.person@example.org"),
        templates.email_changed(ADDRESS),
        templates.password_changed(ADDRESS),
        templates.signup_attempt(ADDRESS),
    ]


@pytest.mark.parametrize("email", all_emails(), ids=lambda e: e.kind)
def test_emails_are_short_plain_and_linkless(email: Email) -> None:
    assert len(email.text.splitlines()) <= 12
    assert "http" not in email.text.lower()
    assert "<" not in email.text
    assert ADDRESS not in email.subject
    assert email.subject.isascii() and len(email.subject) <= 50
    assert email.text.rstrip().endswith("Genials")


def test_a_code_email_has_the_code_once_and_says_how_long() -> None:
    for email in all_emails()[:3]:
        assert email.text.count("482913") == 1
        assert "482913" not in email.subject
        assert "15 minutes" in email.text


def test_the_warning_masks_the_new_address() -> None:
    warning = templates.change_warning("old@example.org", "new.person@example.org")
    assert "n***@example.org" in warning.text
    assert "new.person" not in warning.text
    assert warning.to == "old@example.org"


def test_the_fake_keeps_emails_and_delivers_a_key_once() -> None:
    fake = FakeSender()
    email = templates.confirm_code(ADDRESS, "111111")

    async def go() -> None:
        await fake.send(email, "k1")
        await fake.send(email, "k1")
        await fake.send(email, "k2")

    asyncio.run(go())
    assert [e.kind for e in fake.outbox] == ["confirm_code", "confirm_code"]


def test_the_fake_logs_a_message_only_when_asked(
    caplog: pytest.LogCaptureFixture,
) -> None:
    email = templates.confirm_code(ADDRESS, "111111")
    with caplog.at_level(logging.INFO):
        asyncio.run(FakeSender().send(email, "a"))
    assert "111111" not in caplog.text
    with caplog.at_level(logging.INFO):
        asyncio.run(FakeSender(log=True).send(email, "b"))
    assert "111111" in caplog.text


def test_the_fake_can_fail() -> None:
    fake = FakeSender()
    fake.failing = True
    with pytest.raises(EmailFailed):
        asyncio.run(fake.send(templates.confirm_code(ADDRESS, "1"), "k"))
    assert fake.outbox == []


class Stub:
    """A Resend look-alike: records the requests, answers as told."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.status = 200
        self.location: str | None = None
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                stub.requests.append(
                    {
                        "path": self.path,
                        "headers": dict(self.headers),
                        "body": json.loads(self.rfile.read(length)),
                    }
                )
                self.send_response(stub.status)
                if stub.location:
                    self.send_header("Location", stub.location)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub() -> Iterator[Stub]:
    server = Stub()
    yield server
    server.close()


def sender(stub: Stub, timeout_s: float = 2.0) -> ResendSender:
    return ResendSender(
        SecretStr(SECRET),
        "Genials <no-reply@genialsocial.app>",
        timeout_s,
        base_url=stub.url,
    )


def test_resend_gets_one_post_with_the_key_the_sender_and_an_idempotency_key(
    stub: Stub,
) -> None:
    email = templates.confirm_code(ADDRESS, "482913")
    asyncio.run(sender(stub).send(email, "confirm-1"))
    ((request,),) = [stub.requests]
    assert request["path"] == "/emails"
    assert request["headers"]["Authorization"] == f"Bearer {SECRET}"
    assert request["headers"]["Idempotency-Key"] == "confirm-1"
    assert request["headers"]["User-Agent"] == "genial-platform-api"
    assert request["body"] == {
        "from": "Genials <no-reply@genialsocial.app>",
        "to": [ADDRESS],
        "subject": email.subject,
        "text": email.text,
    }


@pytest.mark.parametrize("status", [400, 401, 403, 429, 500])
def test_a_refusal_fails_without_the_address_or_the_key(
    stub: Stub, status: int
) -> None:
    stub.status = status
    with pytest.raises(EmailFailed) as failed:
        asyncio.run(sender(stub).send(templates.reset_code(ADDRESS, "123456"), "k"))
    assert ADDRESS not in repr(failed.value) and SECRET not in repr(failed.value)
    assert failed.value.__cause__ is None and failed.value.__context__ is None


def test_a_redirect_is_not_followed(stub: Stub) -> None:
    other = Stub()
    try:
        stub.status = 307
        stub.location = other.url + "/emails"
        with pytest.raises(EmailFailed):
            asyncio.run(sender(stub).send(templates.reset_code(ADDRESS, "1"), "k"))
        assert other.requests == []
    finally:
        other.close()


def test_a_server_that_is_down_fails() -> None:
    down = Stub()
    down.close()
    with pytest.raises(EmailFailed):
        asyncio.run(sender(down, 0.5).send(templates.reset_code(ADDRESS, "1"), "k"))


def test_the_resend_address_must_be_http() -> None:
    with pytest.raises(ValueError):
        ResendSender(SecretStr(SECRET), "a@b.c", base_url="file:///etc/passwd")


def test_resend_needs_a_key_and_the_default_is_the_fake() -> None:
    base: dict[str, Any] = {"jwt_secret": SecretStr("x" * 32)}
    Settings(**base).check()
    assert Settings(**base).email_backend == "fake"
    with pytest.raises(InvalidConfiguration):
        Settings(**base, email_backend="resend").check()
    Settings(**base, email_backend="resend", resend_api_key=SecretStr("k")).check()
    with pytest.raises(InvalidConfiguration):
        Settings(**base, email_from="nobody").check()
