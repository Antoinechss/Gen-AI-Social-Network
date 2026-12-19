""" "Express your vision" (ADR 0065): who may send a voice note, how many, what comes back, and
that nothing of it is kept. The listener is a fake: nothing paid."""

import asyncio
import logging
import struct
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from platform_api.app import create_app
from platform_api.queries.expiry import sweep
from platform_api.schemas import SpawnSuggestions
from platform_api.settings import InvalidConfiguration, Settings
from platform_api.vision.audio import duration_s
from platform_api.vision.client import Heard, ListenerDown, NoSpeech, RemoteListener
from tests.contract import ContractClient
from tests.test_auth import access, signup_body
from tests.world import World

SAID = "She is called Mochi and she is twenty nine."


# --- Recordings, made here: no real voice ---


def box(kind: bytes, *body: bytes) -> bytes:
    content = b"".join(body)
    return struct.pack(">I4s", 8 + len(content), kind) + content


def m4a(
    seconds: float, *, header_s: float | None = None, handler: bytes = b"soun"
) -> bytes:
    """An MP4 with one track of 1024-sample frames at 44.1 kHz."""
    frames = round(seconds * 44100 / 1024)
    declared = round((header_s if header_s is not None else seconds) * 44100)
    mdhd = box(b"mdhd", struct.pack(">IIIII", 0, 0, 0, 44100, declared), bytes(4))
    hdlr = box(b"hdlr", bytes(8), handler, bytes(12))
    stts = box(b"stts", struct.pack(">IIII", 0, 1, frames, 1024))
    mdia = box(b"mdia", mdhd, hdlr, box(b"minf", box(b"stbl", stts)))
    return (
        box(b"ftyp", b"M4A ", bytes(4))
        + box(b"mdat", bytes(64))
        + box(b"moov", box(b"trak", mdia))
    )


def aac(seconds: float) -> bytes:
    """ADTS frames of 1024 samples at 44.1 kHz."""
    length = 16
    header = bytes(
        [
            0xFF,
            0xF1,
            0x50,
            0x80 | (length >> 11),
            (length >> 3) & 0xFF,
            (length & 7) << 5,
            0,
        ]
    )
    return (header + bytes(length - 7)) * round(seconds * 44100 / 1024)


@pytest.mark.parametrize(
    ("content_type", "make"), [("audio/mp4", m4a), ("audio/aac", aac)]
)
def test_the_length_is_read_from_the_file(content_type: str, make: Any) -> None:
    assert duration_s(make(12.0), content_type) == pytest.approx(12.0, abs=0.05)


def test_the_longer_of_the_header_and_the_samples_counts() -> None:
    assert duration_s(m4a(12, header_s=900), "audio/mp4") == pytest.approx(900)
    assert duration_s(m4a(900, header_s=12), "audio/mp4") == pytest.approx(
        900, abs=0.05
    )


@pytest.mark.parametrize(
    ("data", "content_type"),
    [
        (b"", "audio/mp4"),
        (b"RIFF....WAVE", "audio/mp4"),
        (m4a(12)[:-3], "audio/mp4"),
        (m4a(12, handler=b"vide"), "audio/mp4"),
        (box(b"moov"), "audio/mp4"),
        (b"RIFF....WAVE", "audio/aac"),
        (aac(12)[:-3], "audio/aac"),
    ],
)
def test_what_isnt_a_recording_is_refused(data: bytes, content_type: str) -> None:
    with pytest.raises(ValueError):
        duration_s(data, content_type)


def test_it_needs_the_moderation_server_to_be_configured() -> None:
    settings = Settings(jwt_secret=SecretStr("x" * 32), vision_backend="remote")
    with pytest.raises(InvalidConfiguration, match="API_VISION_BACKEND"):
        settings.check()


# --- The internal client ---


class Server(BaseHTTPRequestHandler):
    status = 200
    body = b""
    seen: ClassVar[list[tuple[str, str, str, bytes]]] = []

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        self.seen.append(
            (
                self.path,
                self.headers["Content-Type"],
                self.headers["Authorization"],
                self.rfile.read(length),
            )
        )
        self.send_response(self.status)
        if self.status == 302:
            self.send_header("Location", "http://elsewhere.invalid/")
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[str]:
    Server.status, Server.body, Server.seen = 200, b"", []
    running = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{running.server_port}"
    finally:
        running.shutdown()
        running.server_close()


def heard(**fields: Any) -> Heard:
    empty = dict.fromkeys(SpawnSuggestions.model_fields)
    return Heard(transcript=SAID, suggestions=SpawnSuggestions(**(empty | fields)))


def test_the_client_sends_the_audio_with_the_token(server: str) -> None:
    Server.body = heard(name="Mochi").model_dump_json().encode()
    listener = RemoteListener(server, SecretStr("t" * 40), 10)
    answer = asyncio.run(listener.listen(b"sound", "audio/mp4"))
    assert answer == heard(name="Mochi")
    assert Server.seen == [("/v1/vision", "audio/mp4", f"Bearer {'t' * 40}", b"sound")]


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (422, b"", NoSpeech),
        (503, b"", ListenerDown),
        (302, b"", ListenerDown),
        (200, b"{}", ListenerDown),
    ],
)
def test_the_client_tells_silence_from_a_failure(
    server: str,
    status: int,
    body: bytes,
    error: type[Exception],
    caplog: pytest.LogCaptureFixture,
) -> None:
    Server.status, Server.body = status, body
    listener = RemoteListener(server, SecretStr("t" * 40), 10)
    with pytest.raises(error):
        asyncio.run(listener.listen(b"sound", "audio/mp4"))
    # A failure is never silent; hearing nothing is not one.
    assert ("voice notes unavailable" in caplog.text) == (error is ListenerDown)
    assert "t" * 40 not in caplog.text


# --- The endpoint ---


@pytest.fixture(autouse=True)
def switched_on(request: pytest.FixtureRequest) -> None:
    """The owner's spawn switch is on (the tests empty every table, so the row is made)."""
    if request.node.get_closest_marker("integration"):
        request.getfixturevalue("world").sql(
            "INSERT INTO platform.switches (name, enabled, reason) "
            "VALUES ('spawns', true, 'tests')"
        )


class FakeListener:
    def __init__(self) -> None:
        self.calls: list[tuple[bytes, str]] = []
        self.error: Exception | None = None

    async def listen(self, audio: bytes, content_type: str) -> Heard:
        self.calls.append((audio, content_type))
        if self.error is not None:
            raise self.error
        return heard(name="Mochi", age=29, gender="woman")


@pytest.fixture
def listener() -> FakeListener:
    return FakeListener()


@pytest.fixture
def app(settings: Settings, listener: FakeListener) -> Iterator[TestClient]:
    with TestClient(create_app(settings, listener=listener)) as client:
        yield client


@pytest.fixture
def voice(app: TestClient) -> ContractClient:
    return ContractClient(app)


def send(
    api: ContractClient,
    token: str | None,
    audio: bytes | None = None,
    *,
    status: int = 200,
    kind: str = "audio/mp4",
) -> Any:
    return api.post(
        "/spawn/vision",
        token,
        content=audio if audio is not None else m4a(15),
        headers={"Content-Type": kind},
        status=status,
    )


def uses(world: World) -> int:
    return world.count("vision_uses")


@pytest.mark.integration
def test_a_note_comes_back_as_suggestions(
    voice: ContractClient, world: World, listener: FakeListener
) -> None:
    sam = world.spawner("sam_eats")
    audio = m4a(15)
    answer = send(voice, sam.token, audio, kind="audio/x-m4a")
    assert answer["transcript"] == SAID
    assert answer["suggestions"]["name"] == "Mochi"
    assert answer["missing"] == ["look", "personality", "voice", "story", "home_city"]
    assert answer["uses_left_today"] == 4
    assert listener.calls == [(audio, "audio/mp4")]
    # Nothing of the note is kept: who sent one, and when.
    assert world.sql("SELECT user_id FROM platform.vision_uses") == [(sam.id,)]
    assert {
        name
        for (name,) in world.sql(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'platform' AND table_name = 'vision_uses'"
        )
    } == {"id", "user_id", "created_at"}


@pytest.mark.integration
def test_aac_is_taken_too(
    voice: ContractClient, world: World, listener: FakeListener
) -> None:
    send(voice, world.spawner("sam_eats").token, aac(20), kind="audio/aac")
    assert listener.calls[0][1] == "audio/aac"


@pytest.mark.integration
def test_five_a_day(
    voice: ContractClient, world: World, listener: FakeListener
) -> None:
    sam = world.spawner("sam_eats")
    assert [send(voice, sam.token)["uses_left_today"] for _ in range(5)] == [
        4,
        3,
        2,
        1,
        0,
    ]
    refused = send(voice, sam.token, status=429)
    assert refused["code"] == "rate_limited"
    assert len(listener.calls) == 5
    # The oldest one turns a day old: one more.
    world.sql(
        "UPDATE platform.vision_uses SET created_at = now() - interval '25 hours' "
        "WHERE id = (SELECT id FROM platform.vision_uses LIMIT 1)"
    )
    send(voice, sam.token)


@pytest.mark.integration
def test_notes_sent_together_cant_pass_the_limit(
    app: TestClient, world: World, listener: FakeListener
) -> None:
    token = world.spawner("sam_eats").token

    def status(_: int) -> int:
        response = app.post(
            "/v0/spawn/vision",
            content=m4a(15),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "audio/mp4"},
        )
        return int(response.status_code)

    with ThreadPoolExecutor(8) as threads:
        statuses = sorted(threads.map(status, range(8)))
    assert statuses == [200] * 5 + [429] * 3
    assert len(listener.calls) == 5 and uses(world) == 5


@pytest.mark.integration
def test_only_who_may_send_the_form_may_send_a_note(
    voice: ContractClient, world: World, listener: FakeListener
) -> None:
    assert send(voice, None, status=401)["code"] == "missing_token"
    assert send(voice, world.device(), status=403)["code"] == "sign_in_required"
    plain = world.user("plain")
    assert send(voice, plain.token, status=403)["code"] == "spawner_code_required"
    fresh = voice.post("/auth/signup", json=signup_body(username="fresh"), status=201)
    world.sql(
        "INSERT INTO platform.spawners (user_id, source, bonus) VALUES (%s, 'admin', 0)",
        fresh["user"]["id"],
    )
    assert send(voice, access(fresh), status=403)["code"] == "email_not_confirmed"
    banned = world.spawner("banned")
    world.restriction(banned.id)
    assert send(voice, banned.token, status=403)["code"] == "account_banned"
    assert listener.calls == [] and uses(world) == 0


@pytest.mark.integration
def test_no_note_while_spawning_is_off(
    settings: Settings, world: World, listener: FakeListener
) -> None:
    paused = settings.model_copy(update={"spawns_paused": True})
    with TestClient(create_app(paused, listener=listener)) as http:
        api = ContractClient(http)
        answer = send(api, world.spawner("sam_eats").token, status=503)
    assert answer["code"] == "spawns_paused" and uses(world) == 0


@pytest.mark.integration
def test_a_file_that_cant_be_used_costs_nothing(
    voice: ContractClient, world: World, listener: FakeListener
) -> None:
    token = world.spawner("sam_eats").token
    assert send(voice, token, kind="audio/wav", status=415)
    too_large = b"x" * (2 * 1024 * 1024 + 1)
    assert send(voice, token, too_large, status=413)["code"] == "audio_too_large"
    for audio in (m4a(8), m4a(32), b"not audio", b""):
        assert send(voice, token, audio, status=422)["code"] == "audio_invalid"
    assert listener.calls == [] and uses(world) == 0
    # A recorder stopped at 30 s writes a little more.
    send(voice, token, m4a(30.2))


@pytest.mark.integration
def test_it_is_off_until_turned_on(api: ContractClient, world: World) -> None:
    answer = send(api, world.spawner("sam_eats").token, status=503)
    assert answer["code"] == "vision_unavailable" and uses(world) == 0


@pytest.mark.integration
@pytest.mark.parametrize(
    ("error", "status", "code"),
    [(NoSpeech(), 422, "audio_no_speech"), (ListenerDown(), 503, "vision_unavailable")],
)
def test_a_note_that_was_sent_counts_whatever_came_back(
    voice: ContractClient,
    world: World,
    listener: FakeListener,
    error: Exception,
    status: int,
    code: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    listener.error = error
    with caplog.at_level(logging.DEBUG):
        answer = send(voice, world.spawner("sam_eats").token, status=status)
    assert answer["code"] == code and uses(world) == 1
    assert SAID not in caplog.text


@pytest.mark.integration
def test_the_count_goes_after_a_day_and_with_the_account(
    voice: ContractClient, app: TestClient, world: World
) -> None:
    sam, kim = world.spawner("sam_eats"), world.spawner("kim")
    send(voice, sam.token)
    send(voice, sam.token)
    send(voice, kim.token)
    world.sql(
        "UPDATE platform.vision_uses SET created_at = now() - interval '25 hours' "
        "WHERE id = (SELECT id FROM platform.vision_uses WHERE user_id = %s LIMIT 1)",
        sam.id,
    )
    asyncio.run(sweep(app.app.state.services))  # type: ignore[attr-defined]
    assert uses(world) == 2
    voice.delete("/me", sam.token, status=202)
    assert world.sql("SELECT user_id FROM platform.vision_uses") == [(kim.id,)]
