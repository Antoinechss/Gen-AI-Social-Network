"""Media HTTP, our storage, and what ffmpeg gives to the critique."""

import asyncio
import http.client
import shutil
import ssl
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import pytest
from pydantic import SecretStr

from genai_social.agents.reasoning.context import StepFailed
from genai_social.media import frames
from genai_social.media.frames import FfmpegFrames, MissingTool, file_info
from genai_social.media.http import (
    Auth,
    DownloadFailed,
    HttpsClient,
    NoAnswer,
    NotSent,
    is_allowed,
)
from genai_social.media.storage import LocalMediaStorage, NotOurMedia, extension_of
from tests.media_fakes import KEY, MP4, PNG

NAME = "0b0e5c1e-3f57-4c62-9b5c-1f3f6d3f8a11.mp4"
AUTH = Auth("Key", SecretStr(KEY))


# --- HTTP ---


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://fal.media/a.mp4", True),
        ("https://v3.fal.media/a.mp4?x=1", True),
        ("https://V3.FAL.media:443/a.mp4", True),
        ("http://v3.fal.media/a.mp4", False),
        ("https://notfal.media/a.mp4", False),
        ("https://fal.media.evil.example/a.mp4", False),
        ("https://fal.media@evil.example/a.mp4", False),
        ("https://user@fal.media/a.mp4", False),
        ("https://fal.media:8443/a.mp4", False),
        ("https://fal.media:x/a.mp4", False),
        ("https://127.0.0.1/a.mp4", False),
        ("file:///etc/passwd", False),
        ("", False),
    ],
)
def test_only_https_on_the_expected_hosts(url: str, allowed: bool) -> None:
    assert is_allowed(url, ("fal.media",)) is allowed


class FakeResponse:
    def __init__(self, status: int = 200, body: bytes = b"{}", **headers: str) -> None:
        self.status = status
        self.body = body
        self.headers = {name.replace("_", "-"): v for name, v in headers.items()}

    def getheader(self, name: str) -> str | None:
        return self.headers.get(name)

    def getheaders(self) -> list[tuple[str, str]]:
        return list(self.headers.items())

    def read(self, size: int = -1) -> bytes:
        chunk, self.body = self.body[:size], self.body[size:]
        return chunk


class FakeConnection:
    responses: ClassVar[list[FakeResponse | Exception]] = []
    connect_error: Exception | None = None
    sent: ClassVar[list[tuple[str, str]]] = []

    def __init__(self, host: str, *_: Any, **__: Any) -> None:
        self.host = host

    def connect(self) -> None:
        if self.connect_error:
            raise self.connect_error

    def putrequest(self, method: str, target: str) -> None:
        self.sent.append((method, f"{self.host}{target}"))

    def putheader(self, name: str, value: str) -> None:
        self.sent.append((name, value))

    def endheaders(self, body: bytes | None) -> None: ...

    def request(self, method: str, target: str, headers: dict[str, str]) -> None:
        self.sent.append((method, f"{self.host}{target}"))
        self.sent.extend(headers.items())

    def getresponse(self) -> FakeResponse:
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def close(self) -> None: ...


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch) -> type[FakeConnection]:
    class Connection(FakeConnection):
        responses: ClassVar[list[FakeResponse | Exception]] = []
        sent: ClassVar[list[tuple[str, str]]] = []

    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
    return Connection


def post() -> Any:
    request = HttpsClient().request("POST", "https://queue.fal.run/x", AUTH, body={})
    return asyncio.run(request)


def test_requests_send_the_key_and_return_the_answer(
    network: type[FakeConnection],
) -> None:
    network.responses.append(FakeResponse(422, b'{"a": 1}', X_Fal_Billable_Units="5"))
    answer = post()
    assert (answer.status, answer.json()) == (422, {"a": 1})
    assert answer.headers["x-fal-billable-units"] == "5"
    sent = ("Authorization", f"Key {KEY}") in network.sent
    assert sent


@pytest.mark.parametrize("error", [ConnectionRefusedError(), ssl.SSLError(), OSError()])
def test_a_failed_connection_means_not_sent(
    error: Exception, network: type[FakeConnection]
) -> None:
    network.connect_error = error
    with pytest.raises(NotSent):
        post()


@pytest.mark.parametrize(
    "reply",
    [
        TimeoutError(KEY),
        ConnectionResetError(KEY),
        http.client.RemoteDisconnected(KEY),
        ValueError(KEY),
        FakeResponse(200, b"x" * 5_000_001),
    ],
)
def test_any_later_problem_means_it_may_have_been_sent(
    reply: Any, network: type[FakeConnection]
) -> None:
    network.responses.append(reply)
    with pytest.raises(NoAnswer) as failed:
        post()
    leaked = KEY in str(failed.value) or failed.value.__context__ is not None
    assert not leaked


def download(url: str, to: Path, max_bytes: int = 100) -> None:
    client = HttpsClient()
    asyncio.run(client.download(url, to, hosts=("fal.media",), max_bytes=max_bytes))


def test_downloads_never_send_a_key_and_follow_allowed_redirects(
    network: type[FakeConnection], tmp_path: Path
) -> None:
    network.responses += [
        FakeResponse(302, Location="https://v3.fal.media/b"),
        FakeResponse(200, MP4, Content_Length=str(len(MP4))),
    ]
    download("https://fal.media/a", tmp_path / "f")
    assert (tmp_path / "f").read_bytes() == MP4
    assert "Authorization" not in dict(network.sent)


@pytest.mark.parametrize(
    ("responses", "transient"),
    [
        ([FakeResponse(302, Location="https://169.254.169.254/x")], False),
        ([FakeResponse(302, Location="http://fal.media/x")], False),
        ([FakeResponse(302, Location="/again") for _ in range(4)], False),
        ([FakeResponse(404)], False),
        ([FakeResponse(503)], True),
        ([FakeResponse(200, b"x" * 101)], False),
        ([FakeResponse(200, b"abc", Content_Length="10")], True),
        ([FakeResponse(200, b"")], True),
        ([TimeoutError()], True),
    ],
)
def test_failed_downloads(
    responses: list[Any],
    transient: bool,
    network: type[FakeConnection],
    tmp_path: Path,
) -> None:
    network.responses += responses
    with pytest.raises(DownloadFailed) as failed:
        download("https://fal.media/a", tmp_path / "f")
    assert failed.value.transient is transient
    assert all(
        "169.254" not in value and not value.startswith("http://")
        for _, value in network.sent
    )


# --- Storage ---


def test_our_uris_only_lead_to_our_files(tmp_path: Path) -> None:
    storage = LocalMediaStorage(tmp_path / "media")
    with storage.incoming() as path:
        path.write_bytes(MP4)
        uri = storage.save(path, NAME)
    assert uri == f"media://{NAME}"
    assert storage.path(uri).read_bytes() == MP4
    (tmp_path / "secret.mp4").write_bytes(b"secret")
    for other in (
        NAME,
        "media://../secret.mp4",
        "media://secret.mp4",
        f"media://{NAME}/../../secret.mp4",
        f"media://{'0' * 36}.mp4",
        f"https://v3.fal.media/{NAME}",
    ):
        with pytest.raises(NotOurMedia):
            storage.path(other)
    with storage.incoming() as path, pytest.raises(ValueError, match="media name"):
        storage.save(path, "../x.mp4")


def test_the_kind_of_media_comes_from_its_content(tmp_path: Path) -> None:
    path = tmp_path / "file.mp4"
    for content, expected in {
        MP4: "mp4",
        PNG: "png",
        b"\xff\xd8\xff\xe0jpeg": "jpg",
        b"RIFF\x00\x00\x00\x00WEBPVP8": "webp",
        b"<html>": None,
        b"": None,
    }.items():
        path.write_bytes(content)
        assert extension_of(path) == expected


# --- Frames ---

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg isn't installed",
)


def make(path: Path, *arguments: str) -> Path:
    command = ["ffmpeg", "-v", "error", "-y", *arguments, str(path)]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL)
    return path


@needs_ffmpeg
def test_frames_are_different_moments_of_a_real_video(tmp_path: Path) -> None:
    video = make(
        tmp_path / "v.mp4",
        *("-f", "lavfi", "-i", "testsrc=size=720x1280:rate=24:duration=5"),
        *("-f", "lavfi", "-i", "sine=duration=5", "-pix_fmt", "yuv420p"),
    )
    tool = FfmpegFrames()
    info = asyncio.run(tool.video_info(video))
    assert (info.width, info.height, info.has_audio) == (720, 1280, True)
    assert info.duration_s == pytest.approx(5, abs=0.1)

    images = asyncio.run(tool.of_video(video, 5))
    assert len({image.data for image in images}) == 5
    for image in images:
        assert image.media_type == "image/jpeg"
        assert image.data.startswith(b"\xff\xd8\xff")
    frame = tmp_path / "frame.jpg"
    frame.write_bytes(images[0].data)
    size = ("-show_entries", "stream=width,height", "-of", "csv=p=0")
    command = ["ffprobe", "-v", "error", *size, str(frame)]
    shown = subprocess.run(command, check=True, capture_output=True, text=True).stdout
    assert shown.strip() == f"576,{frames.MAX_SIDE}"


@needs_ffmpeg
def test_large_images_are_made_smaller(tmp_path: Path) -> None:
    source = ("-f", "lavfi", "-i", "testsrc=size=1536x2048", "-frames:v", "1")
    image = asyncio.run(FfmpegFrames().of_image(make(tmp_path / "i.png", *source)))
    assert image.media_type == "image/jpeg" and len(image.data) < 1_000_000
    # The cost estimate relies on this limit.
    small = tmp_path / "small.jpg"
    small.write_bytes(image.data)
    entries = ("-show_entries", "stream=width,height", "-of", "csv=p=0")
    size = subprocess.check_output(["ffprobe", "-v", "error", *entries, str(small)])
    assert (image.max_side, size.split()) == (1024, [b"768,1024"])


@needs_ffmpeg
@pytest.mark.parametrize("content", [MP4, b"", b"not media"])
def test_unreadable_media_fails_instead_of_being_skipped(
    content: bytes, tmp_path: Path
) -> None:
    path = tmp_path / "x.mp4"
    path.write_bytes(content)
    tool = FfmpegFrames()
    reads: list[Callable[[], Any]] = [
        lambda: tool.video_info(path),
        lambda: tool.of_video(path, 5),
        lambda: tool.of_image(path),
    ]
    for read in reads:
        with pytest.raises(StepFailed):
            asyncio.run(read())


def test_real_media_needs_ffmpeg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(MissingTool, match="ffmpeg and ffprobe"):
        FfmpegFrames()


@needs_ffmpeg
def test_ffprobe_describes_a_personas_files(tmp_path: Path) -> None:
    source = ("-f", "lavfi", "-i", "sine=duration=6")
    voice = file_info(make(tmp_path / "voice.wav", *source))
    assert voice.has_audio and "wav" in voice.format_name.split(",")
    assert voice.duration_s == pytest.approx(6, abs=0.1)
    picture = ("-f", "lavfi", "-i", "testsrc=size=320x640", "-frames:v", "1")
    image = file_info(make(tmp_path / "front.png", *picture))
    assert (image.width, image.height, image.has_audio) == (320, 640, False)
    (tmp_path / "bad.mp3").write_bytes(b"not audio")
    with pytest.raises(StepFailed):
        file_info(tmp_path / "bad.mp3")
