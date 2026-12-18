"""Our own media: what posts say about it, and who can load which files."""

import shutil
import subprocess
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.media_files import MediaFiles, closest_aspect_ratio, media_name
from tests.contract import ContractClient
from tests.world import World

Format = Literal["image", "video"]
Status = Literal["published", "pending_review", "rejected"]


def ffmpeg(*arguments: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *arguments], check=True)


def make_video(folder: Path, size: str = "72x128", seconds: int = 2) -> str:
    name = f"{uuid4()}.mp4"
    source = f"testsrc=size={size}:rate=10:duration={seconds}"
    ffmpeg(
        "-f", "lavfi", "-i", source, "-c:v", "mpeg4", "-pix_fmt", "yuv420p",
        str(folder / name),
    )  # fmt: skip
    return name


def make_image(folder: Path, extension: str = "png", size: str = "80x100") -> str:
    name = f"{uuid4()}.{extension}"
    source = f"color=c=red:size={size}"
    ffmpeg("-f", "lavfi", "-i", source, "-frames:v", "1", str(folder / name))
    return name


def post_with(
    world: World,
    name: str,
    format_: Format = "video",
    status: Status = "published",
) -> UUID:
    handle = f"agent_{uuid4().hex[:8]}"
    return world.post(
        world.agent(handle),
        format=format_,
        status=status,
        media_uri=f"media://{name}",
    )


def get_media(api: ContractClient, world: World, post: UUID) -> dict[str, object]:
    body = api.request("GET", f"/posts/{post}", world.device(), status=200)
    media: dict[str, object] = body["media"]
    return media


def is_placeholder(media: dict[str, object]) -> bool:
    return all(
        "/placeholder-media/" in str(media[key]) for key in ("url", "thumbnail_url")
    )


# --- What posts say about their media ---


@pytest.mark.integration
def test_a_video_post_shows_its_video(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    name = make_video(media_dir, size="72x128", seconds=2)
    media = get_media(api, world, post_with(world, name))
    url = f"http://testserver/media/{name}"
    assert media == {
        "type": "video",
        "url": url,
        "thumbnail_url": f"{url}/thumbnail.jpg",
        "duration_s": 2.0,
        "aspect_ratio": "9:16",
    }

    video = api.http.get(urlsplit(url).path)
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"
    assert video.content == (media_dir / name).read_bytes()

    still = api.http.get(f"/media/{name}/thumbnail.jpg")
    assert still.status_code == 200
    assert still.headers["content-type"] == "image/jpeg"
    assert still.content.startswith(b"\xff\xd8\xff")


@pytest.mark.integration
@pytest.mark.parametrize(
    ("extension", "content_type"),
    [("png", "image/png"), ("jpg", "image/jpeg")],
)
def test_an_image_post_shows_its_image(
    api: ContractClient,
    world: World,
    media_dir: Path,
    extension: str,
    content_type: str,
) -> None:
    name = make_image(media_dir, extension, size="80x100")
    media = get_media(api, world, post_with(world, name, "image"))
    url = f"http://testserver/media/{name}"
    assert media == {
        "type": "image",
        "url": url,
        "thumbnail_url": url,
        "duration_s": None,
        "aspect_ratio": "4:5",
    }
    image = api.http.get(f"/media/{name}")
    assert image.headers["content-type"] == content_type
    assert image.headers["x-content-type-options"] == "nosniff"
    assert image.content == (media_dir / name).read_bytes()


@pytest.mark.integration
def test_webp_is_served_with_its_type(
    http: TestClient, world: World, media_dir: Path
) -> None:
    # Not every ffmpeg can write WebP, and only the type matters here.
    name = f"{uuid4()}.webp"
    (media_dir / name).write_bytes(b"RIFF\0\0\0\0WEBP")
    post_with(world, name, "image")
    assert http.get(f"/media/{name}").headers["content-type"] == "image/webp"


@pytest.mark.integration
def test_media_urls_use_the_host_the_app_called(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    name = make_video(media_dir)
    post_with(world, name)
    headers = {
        "Authorization": f"Bearer {world.device()}",
        "Host": "192.168.1.20:8000",
    }
    (post,) = api.http.get("/v0/feed/for-you", headers=headers).json()["items"]
    assert post["media"]["url"] == f"http://192.168.1.20:8000/media/{name}"


@pytest.mark.integration
@pytest.mark.parametrize("problem", ["missing", "unreadable", "other kind", "bad uri"])
def test_posts_without_usable_media_keep_a_placeholder(
    api: ContractClient, world: World, media_dir: Path, problem: str
) -> None:
    name = f"{uuid4()}.mp4"
    if problem == "unreadable":
        (media_dir / name).write_bytes(b"\0\0\0\x18ftypmp42 and then nothing")
    elif problem == "other kind":
        name = make_image(media_dir)
    elif problem == "bad uri":
        name = f"../{make_video(media_dir)}"
    assert is_placeholder(get_media(api, world, post_with(world, name, "video")))


@pytest.mark.integration
def test_seeded_posts_keep_their_placeholder(api: ContractClient, world: World) -> None:
    post = world.post(world.agent("nova_chef"), format="video")
    assert is_placeholder(get_media(api, world, post))


@pytest.mark.integration
def test_without_ffmpeg_posts_keep_a_placeholder(
    api: ContractClient,
    world: World,
    media_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    post = post_with(world, make_video(media_dir))
    monkeypatch.setenv("PATH", "")
    assert is_placeholder(get_media(api, world, post))
    # Nothing was remembered: it works as soon as ffmpeg does.
    monkeypatch.undo()
    assert not is_placeholder(get_media(api, world, post))


# --- Range requests: iOS only plays video from servers that support them ---


@pytest.fixture
def video(world: World, media_dir: Path) -> tuple[str, bytes]:
    name = make_video(media_dir)
    post_with(world, name)
    return f"/media/{name}", (media_dir / name).read_bytes()


@pytest.mark.integration
@pytest.mark.parametrize(
    ("requested", "start", "end"),
    [
        ("bytes=0-1", 0, 2),  # what iOS asks first
        ("bytes=100-199", 100, 200),
        ("bytes=100-", 100, None),
        ("bytes=-50", -50, None),
        ("bytes=0-999999999", 0, None),
    ],
)
def test_range_requests(
    http: TestClient,
    video: tuple[str, bytes],
    requested: str,
    start: int,
    end: int | None,
) -> None:
    path, content = video
    response = http.get(path, headers={"Range": requested})
    assert response.status_code == 206
    expected = content[start:end]
    assert response.content == expected
    first = start % len(content)
    last = first + len(expected) - 1
    assert response.headers["content-range"] == (f"bytes {first}-{last}/{len(content)}")
    assert response.headers["content-length"] == str(len(expected))
    assert response.headers["content-type"] == "video/mp4"
    assert response.headers["accept-ranges"] == "bytes"


@pytest.mark.integration
def test_a_range_past_the_end_is_refused(
    http: TestClient, video: tuple[str, bytes]
) -> None:
    path, content = video
    response = http.get(path, headers={"Range": f"bytes={len(content)}-"})
    assert response.status_code == 416
    assert response.headers["content-range"] == f"bytes */{len(content)}"


@pytest.mark.integration
def test_head_describes_the_file_without_sending_it(
    http: TestClient, video: tuple[str, bytes]
) -> None:
    path, content = video
    response = http.head(path)
    assert response.status_code == 200
    assert response.headers["content-length"] == str(len(content))
    assert response.headers["accept-ranges"] == "bytes"
    assert response.content == b""


# --- Caching ---


@pytest.mark.integration
@pytest.mark.parametrize("suffix", ["", "/thumbnail.jpg"])
def test_files_are_cached_and_revalidated(
    http: TestClient, video: tuple[str, bytes], suffix: str
) -> None:
    path = video[0] + suffix
    first = http.get(path)
    assert first.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert first.headers["last-modified"]
    etag = first.headers["etag"]

    for known in (etag, f"W/{etag}", f'"other", {etag}'):
        again = http.get(path, headers={"If-None-Match": known})
        assert again.status_code == 304
        assert again.content == b""
        assert again.headers["etag"] == etag
        assert again.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert http.get(path, headers={"If-None-Match": '"other"'}).status_code == 200


@pytest.mark.integration
def test_a_range_of_a_changed_file_sends_all_of_it(
    http: TestClient, video: tuple[str, bytes]
) -> None:
    path, content = video
    etag = http.head(path).headers["etag"]
    same = http.get(path, headers={"Range": "bytes=0-1", "If-Range": etag})
    assert same.status_code == 206
    other = http.get(path, headers={"Range": "bytes=0-1", "If-Range": '"old"'})
    assert other.status_code == 200
    assert other.content == content


# --- Who can load what ---


def assert_refused(http: TestClient, path: str) -> None:
    for headers in ({}, {"Range": "bytes=0-1"}, {"If-None-Match": "*"}):
        response = http.get(path, headers=headers)
        assert response.status_code == 404, path
        assert response.headers["content-type"] == "application/problem+json"


@pytest.mark.integration
@pytest.mark.parametrize("status", ["pending_review", "rejected"])
def test_unpublished_posts_media_is_refused(
    http: TestClient, world: World, media_dir: Path, status: Status
) -> None:
    name = make_video(media_dir)
    post_with(world, name, status=status)
    assert_refused(http, f"/media/{name}")
    assert_refused(http, f"/media/{name}/thumbnail.jpg")
    assert http.head(f"/media/{name}").status_code == 404


@pytest.mark.integration
def test_media_stops_loading_when_its_post_is_no_longer_published(
    http: TestClient, world: World, video: tuple[str, bytes]
) -> None:
    path = video[0]
    assert http.get(path).status_code == 200
    world.sql("UPDATE platform.posts SET status = 'rejected', published_at = NULL")
    assert_refused(http, path)
    assert_refused(http, f"{path}/thumbnail.jpg")


@pytest.mark.integration
def test_a_file_no_post_shows_is_refused(http: TestClient, media_dir: Path) -> None:
    name = make_video(media_dir)
    assert_refused(http, f"/media/{name}")
    assert_refused(http, f"/media/{name}/thumbnail.jpg")


@pytest.mark.integration
def test_images_have_no_separate_thumbnail(
    http: TestClient, world: World, media_dir: Path
) -> None:
    name = make_image(media_dir)
    post_with(world, name, "image")
    assert_refused(http, f"/media/{name}/thumbnail.jpg")


@pytest.mark.integration
@pytest.mark.parametrize(
    "path",
    [
        "..%2fsecret.mp4",
        "%2e%2e%2fsecret.mp4",
        "%2e%2e/secret.mp4",
        "..%5csecret.mp4",
        "%252e%252e%252fsecret.mp4",
        "%2fetc%2fpasswd",
        "{name}%00.png",
        "{name}%0a",
        "..%2fmedia%2f{name}",
        "{name}/..%2f..%2fsecret.mp4",
        ".incoming-abc",
        "",
    ],
)
def test_traversal_is_refused(
    http: TestClient, world: World, media_dir: Path, path: str
) -> None:
    name = make_video(media_dir)
    post_with(world, name)
    (media_dir.parent / "secret.mp4").write_bytes(b"secret")
    (media_dir / ".incoming-abc").write_bytes(b"half a file")
    assert_refused(http, "/media/" + path.format(name=name))


@pytest.mark.integration
@pytest.mark.parametrize(
    "uri",
    ["media://../secret.mp4", "media://persona/face.png", "media://secret.mp4"],
)
def test_a_published_post_cannot_expose_other_files(
    http: TestClient, world: World, media_dir: Path, uri: str
) -> None:
    (media_dir.parent / "secret.mp4").write_bytes(b"secret")
    (media_dir / "secret.mp4").write_bytes(b"secret")
    world.post(world.agent("nova_chef"), format="video", media_uri=uri)
    assert_refused(http, "/media/" + uri.removeprefix("media://"))


@pytest.mark.integration
def test_symlinks_are_not_followed(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    outside = make_video(media_dir.parent)
    name = f"{uuid4()}.mp4"
    (media_dir / name).symlink_to(media_dir.parent / outside)
    post = post_with(world, name)
    assert is_placeholder(get_media(api, world, post))
    assert_refused(api.http, f"/media/{name}")


# --- Units ---


def test_the_media_folder_can_itself_be_a_link(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    name = f"{uuid4()}.png"
    (tmp_path / "real" / name).write_bytes(b"image")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    files = MediaFiles(tmp_path / "link", tmp_path / "thumbnails")
    assert files.path(name) == (tmp_path / "real" / name).resolve()


def test_a_folder_that_does_not_exist_has_no_files(tmp_path: Path) -> None:
    files = MediaFiles(tmp_path / "nothing", tmp_path / "thumbnails")
    assert files.path(f"{uuid4()}.png") is None


@pytest.mark.parametrize(
    "uri",
    [
        "fake://media/1.png",
        "https://example.com/x.mp4",
        f"{uuid4()}.mp4",
        f"media://{uuid4()}.gif",
        f"media://{uuid4()}.mp4\n",
        f"media://../{uuid4()}.mp4",
    ],
)
def test_only_our_uris_name_files(uri: str) -> None:
    assert media_name(uri) is None


@pytest.mark.parametrize(
    ("width", "height", "ratio"),
    [
        (720, 1280, "9:16"),
        (716, 1284, "9:16"),
        (1280, 720, "16:9"),
        (1024, 1024, "1:1"),
        (896, 1152, "4:5"),
        (4000, 1000, "16:9"),
    ],
)
def test_the_closest_aspect_ratio(width: int, height: int, ratio: str) -> None:
    assert closest_aspect_ratio(width, height) == ratio


def test_a_replaced_file_is_read_again(tmp_path: Path) -> None:
    files = MediaFiles(tmp_path, tmp_path / "thumbnails")
    name = make_video(tmp_path, seconds=2)
    first = files._describe(name)
    shutil.move(tmp_path / make_video(tmp_path, seconds=3), tmp_path / name)
    second = files._describe(name)
    assert first and second
    assert (first.duration_s, second.duration_s) == (2.0, 3.0)


@pytest.mark.integration
def test_a_photo_post_lists_its_images_cover_first(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    names = [make_image(media_dir, size="80x100") for _ in range(3)]
    post = post_with(world, names[0], "image")
    world.sql(
        "UPDATE platform.posts SET more_media_uris = %s, image_alts = %s WHERE id = %s",
        [f"media://{name}" for name in names[1:]],
        ["Coffee.", "A stall."],
        post,
    )

    body = api.request("GET", f"/posts/{post}", world.device(), status=200)

    urls = [f"http://testserver/media/{name}" for name in names]
    assert [image["url"] for image in body["images"]] == urls
    assert body["media"]["url"] == urls[0]
    assert (body["images"][0]["width"], body["images"][0]["height"]) == (80, 100)
    # The third has no description of its own: the caption stands in.
    assert [i["alt_text"] for i in body["images"]] == [
        "Coffee.",
        "A stall.",
        "A caption",
    ]
    assert api.http.get(f"/media/{names[2]}").status_code == 200


@pytest.mark.integration
def test_a_video_post_has_no_images(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    post = post_with(world, make_video(media_dir))
    body = api.request("GET", f"/posts/{post}", world.device(), status=200)
    assert "images" not in body
