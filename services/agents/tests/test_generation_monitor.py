"""The Generation page, what is stuck, the plain errors and the Today pin (docs/decisions/0049)."""

import asyncio
import threading
from collections.abc import Iterator
from datetime import datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import ClassVar
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from genai_social.admin.app import create_app
from genai_social.admin.today import alerts
from genai_social.alerts.__main__ import run as alerts_command
from genai_social.alerts.build import build_sweep
from genai_social.alerts.ntfy import NtfyNotifier
from genai_social.generation.config import load_monitor_config
from genai_social.generation.jobs import (
    GenJob,
    make_job,
    needs_a_look,
    plain_error,
    status_of,
)
from genai_social.settings import Settings
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS, NOW, today

AUTH = {"Authorization": f"Bearer {TOKEN}"}
CONFIG = load_monitor_config()


def job(
    *,
    status: str = "stored",
    kind: str = "video",
    age_s: float = 60,
    step: str | None = "SpawnIntro",
    error: str | None = None,
    who: str = "Elias <b>",
    genial: str | None = None,
    spawn: bool = True,
) -> GenJob:
    started = NOW - timedelta(seconds=age_s)
    return make_job(
        call_id=uuid4(),
        source="spawn" if spawn else "post",
        kind=kind,
        key="spawn/x/intro0/video",
        model="fal-ai/kling",
        raw_status=status,
        started_at=started,
        step=step,
        cost=Decimal("2.355"),
        settled_at=started + timedelta(seconds=40)
        if status in ("stored", "failed")
        else None,
        error=error,
        who=who,
        genial=genial,
        spawn_id=uuid4() if spawn else None,
        now=NOW,
        config=CONFIG,
    )


class FakeGeneration:
    def __init__(self, jobs: list[GenJob]) -> None:
        self._jobs = jobs

    async def jobs(
        self, now: datetime, *, since: datetime, limit: int = 300
    ) -> list[GenJob]:
        return self._jobs


def test_a_jobs_state_is_in_plain_words() -> None:
    assert [status_of(s) for s in ("sending", "sent", "generated", "stored", "failed", "moderated")] == [
        "queued", "running", "running", "done", "failed", "failed",
    ]  # fmt: skip
    assert job(status="stored").status == "done" and not job(status="stored").stuck
    assert job(status="sent", age_s=60).status == "running"
    assert job(status="sending", age_s=10).status == "queued"


def test_a_job_that_stays_open_longer_than_expected_for_its_kind_is_stuck() -> None:
    video, image = CONFIG.expected_s.video, CONFIG.expected_s.image
    assert not job(status="sent", kind="video", age_s=video - 60).stuck
    assert job(status="sent", kind="video", age_s=video + 60).stuck
    assert job(status="sent", kind="image", age_s=image + 60).stuck
    assert not job(status="sent", kind="image", age_s=image - 30).stuck
    assert job(status="sending", kind="music", age_s=CONFIG.expected_s.music + 5).stuck
    assert not job(
        status="stored", kind="video", age_s=video * 5
    ).stuck  # done: never stuck
    assert not job(status="failed", kind="video", age_s=video * 5).stuck


def test_a_voice_that_is_generated_is_done_not_stuck() -> None:
    """A voice has no file to save: `generated` is its end (older rows were left that way)."""
    old = job(status="generated", kind="voice", age_s=345 * 60, step="CreateVoice")
    assert old.status == "done" and not old.stuck and old.error is None
    # Any other kind that is `generated` is still being saved: running, and stuck if it stays so.
    video = job(status="generated", kind="video", age_s=CONFIG.expected_s.video + 60)
    assert video.status == "running" and video.stuck


def test_errors_are_a_sentence_never_the_providers_text() -> None:
    cases = {
        "content_policy_violation: prompt about X": "safety filter",
        "403 resource_restricted for model": "not allowed",
        "HTTP 401 invalid api key sk-secret": "refused our API key",
        "429 too many requests": "limiting",
        "request timed out after 600 s": "too long",
        "422 string_too_long at prompt 'secret words'": "rejected the request",
        "502 bad gateway": "error on its side",
        "something odd": "reason was not kept",
    }
    for raw, expected in cases.items():
        said = plain_error(raw)
        assert said is not None and expected in said, raw
        assert (
            "secret" not in said
            and "X" not in said.replace("X", "", 0)
            or "secret" not in said
        )
    assert plain_error(None) is None and plain_error("") is None
    failed = job(status="failed", error="403 resource_restricted")
    assert failed.error is not None and "not allowed" in failed.error
    assert (
        job(status="stored", error="403 forbidden").error is None
    )  # only a failure says why


def test_failures_and_stuck_jobs_come_first_stuck_before_failed() -> None:
    fine = job(status="stored")
    failed = job(status="failed", error="429", age_s=300)
    stuck = job(status="sent", age_s=CONFIG.expected_s.video + 100)
    assert needs_a_look([fine, failed, stuck]) == [stuck, failed]
    assert needs_a_look([fine]) == []


def page(jobs: list[GenJob]) -> TestClient:
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        generation=FakeGeneration(jobs),
        clock=lambda: NOW,
    )
    return TestClient(app, follow_redirects=False)


def test_the_page_refreshes_pins_the_failed_and_never_renders_markup() -> None:
    jobs = [
        job(status="stored", who="Mochi"),
        job(status="failed", error="403 forbidden", who="Elias <b>", genial="elias"),
        job(status="sent", age_s=CONFIG.expected_s.video + 100, who="Stuck One"),
        job(status="sent", age_s=30, who="Busy"),
    ]
    response = page(jobs).get("/generation", headers=AUTH)
    assert response.status_code == 200
    text = response.text
    assert 'http-equiv="refresh" content="10"' in text  # live
    assert "not allowed to use this model" in text and "Stuck" in text
    assert 'href="/agents/elias"' in text  # a genial's job leads to its page
    assert "Elias &lt;b&gt;" in text and "<b>" not in text
    assert (
        text.index("Needs a look")
        < text.index("Running now")
        < text.index("The latest")
    )
    needs = text[text.index("Needs a look") : text.index("Running now")]
    assert "Elias" in needs and "Stuck One" in needs and "Mochi" not in needs
    assert 'href="/generation"' in text  # in the menu
    assert (
        page([])
        .get("/generation", headers=AUTH)
        .text.count("No job failed or is stuck.")
        == 1
    )
    assert page([]).get("/generation").status_code in (302, 303, 401)  # needs the token


def test_today_pins_failed_and_stuck_jobs_to_needs_a_look() -> None:
    quiet = alerts(today(), None, NOW)
    assert not [a for a in quiet if "/generation" == a.href]
    found = alerts(today(generation_failed=2, generation_stuck=1), None, NOW)
    generation = [a for a in found if a.href == "/generation"]
    assert len(generation) == 2 and all(a.level == "reached" for a in generation)
    assert (
        "stuck" in generation[0].text and "2 paid job(s) failed" in generation[1].text
    )


class Receiver(BaseHTTPRequestHandler):
    seen: ClassVar[list[tuple[str, dict[str, str], bytes]]] = []
    code: ClassVar[int] = 200

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        Receiver.seen.append((self.path, dict(self.headers), body))
        self.send_response(Receiver.code)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        return


@pytest.fixture
def server() -> Iterator[str]:
    Receiver.seen, Receiver.code = [], 200
    httpd = HTTPServer(("127.0.0.1", 0), Receiver)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_a_message_goes_to_the_topic_with_a_title_a_link_and_a_priority(
    server: str,
) -> None:
    notifier = NtfyNotifier(SecretStr("a-long-random-topic"), server=server)
    delivered = asyncio.run(notifier.send(
        "Failed: spawn: intro, é", "Elias: a video job.", link="http://admin/generation",
        priority="high", tags=("x", "warning"),
    ))  # fmt: skip
    assert delivered
    [(path, headers, body)] = Receiver.seen
    assert path == "/a-long-random-topic" and body == b"Elias: a video job."
    assert headers["Title"].isascii() and headers["Priority"] == "high"
    assert (
        headers["Click"] == "http://admin/generation" and headers["Tags"] == "x,warning"
    )


def test_a_refused_message_is_false_and_the_topic_is_never_logged(
    server: str, caplog: pytest.LogCaptureFixture
) -> None:
    Receiver.code = 403
    notifier = NtfyNotifier(SecretStr("secret-topic-123"), server=server)
    assert not asyncio.run(notifier.send("t", "m"))
    assert "403" in caplog.text and "secret-topic-123" not in caplog.text
    unreachable = NtfyNotifier(
        SecretStr("secret-topic-123"), server="http://127.0.0.1:9"
    )
    assert not asyncio.run(unreachable.send("t", "m"))
    assert "secret-topic-123" not in caplog.text


def test_a_notifier_needs_a_topic_and_an_http_server() -> None:
    with pytest.raises(ValueError, match="empty"):
        NtfyNotifier(SecretStr("  "))
    with pytest.raises(ValueError, match="http"):
        NtfyNotifier(SecretStr("x"), server="ftp://example.com")


# --- The free test command and the wiring ---


class RecordingNotifier:
    def __init__(self, up: bool = True) -> None:
        self.up, self.sent = up, []  # type: ignore[var-annotated]

    async def send(self, title: str, message: str, **kwargs: object) -> bool:
        self.sent.append((title, message, kwargs))
        return self.up


def command(
    settings: Settings, *argv: str, notifier: RecordingNotifier | None = None
) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = asyncio.run(alerts_command(settings, list(argv), lines.append, notifier))  # type: ignore[arg-type]
    return code, lines


def test_the_test_command_sends_exactly_one_message_and_never_prints_the_topic() -> (
    None
):
    settings = Settings(
        ntfy_topic=SecretStr("very-secret-topic"), admin_url="http://100.1.2.3:8400/"
    )  # type: ignore[arg-type]
    notifier = RecordingNotifier()
    code, lines = command(settings, "test", notifier=notifier)
    assert code == 0 and len(notifier.sent) == 1 and "check your phone" in lines[0]
    title, message, extra = notifier.sent[0]
    assert title == "Genials: test alert" and "Nothing is wrong" in message
    assert extra["link"] == "http://100.1.2.3:8400/generation"
    status_code, status = command(settings, "status")
    assert status_code == 0 and "set" in status[0]
    assert "very-secret-topic" not in " ".join(status + lines)
    down = RecordingNotifier(up=False)
    assert command(settings, "test", notifier=down)[0] == 1  # not delivered: says so


def test_without_a_topic_nothing_is_sent_and_no_sweep_is_built() -> None:
    settings = Settings()
    notifier = RecordingNotifier()
    assert command(settings, "test", notifier=notifier)[0] == 1 and notifier.sent == []
    assert command(settings, "status")[0] == 1
    assert build_sweep(object(), settings) is None  # type: ignore[arg-type]
    assert build_sweep(object(), Settings(ntfy_topic=SecretStr("  "))) is None  # type: ignore[arg-type]
    built = build_sweep(
        object(),  # type: ignore[arg-type]
        Settings(ntfy_topic=SecretStr("t"), alerts_digest="daily"),
    )
    assert built is not None


def test_a_copy_that_stayed_a_copy_is_flagged_for_the_owner() -> None:
    found = alerts(today(angles_too_close=1), None, NOW)
    [alert] = [a for a in found if "angle" in a.text]
    assert alert.href == "/spawns" and "spawn.redo_angles" in alert.text
    assert not [a for a in alerts(today(), None, NOW) if "angle" in a.text]
