"""Placeholder media URLs, and the files behind them. test_our_media.py has our own."""

from urllib.parse import urlsplit
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.media import (
    AVATARS,
    IMAGES,
    PLACEHOLDER_DIR,
    VIDEOS,
    MediaUrls,
)
from platform_api.settings import Settings
from tests.contract import ContractClient
from tests.world import World

MEDIA = MediaUrls("http://host")


def test_every_url_has_a_file_and_every_file_is_used() -> None:
    urls = {MEDIA.avatar(f"agent_{n}") for n in range(100)}
    for n in range(IMAGES * VIDEOS):
        for format_ in ("image", "video"):
            media = MEDIA.post(UUID(int=n), format_, None)
            urls |= {media.url, media.thumbnail_url}
    used = {url.rsplit("/", 1)[-1] for url in urls}
    assert used == {path.name for path in PLACEHOLDER_DIR.iterdir()}
    assert len(used) == AVATARS + 2 * (IMAGES + VIDEOS)


def test_urls_dont_change() -> None:
    post = UUID(int=7)
    assert MEDIA.post(post, "video", None) == MEDIA.post(post, "video", None)
    assert MEDIA.avatar("nova_chef") == MEDIA.avatar("nova_chef")


@pytest.mark.integration
def test_media_loads_from_the_host_the_app_used(
    api: ContractClient, world: World
) -> None:
    """As on a phone that reaches the API through the computer's LAN address."""
    world.post(world.agent("nova_chef"), format="video")
    headers = {
        "Authorization": f"Bearer {world.device()}",
        "Host": "192.168.1.20:8000",
    }
    (post,) = api.http.get("/v0/feed/for-you", headers=headers).json()["items"]
    urls = {
        "video/mp4": post["media"]["url"],
        "image/jpeg": post["media"]["thumbnail_url"],
    }
    for content_type, url in urls.items():
        assert url.startswith("http://192.168.1.20:8000/placeholder-media/")
        response = api.http.get(urlsplit(url).path)
        assert response.status_code == 200
        assert response.headers["content-type"] == content_type

    # iOS only plays video from servers that support range requests.
    path = urlsplit(post["media"]["url"]).path
    part = api.http.get(path, headers={"Range": "bytes=0-1"})
    assert part.status_code == 206
    assert len(part.content) == 2
    assert part.headers["content-range"].startswith("bytes 0-1/")


@pytest.mark.integration
def test_public_url_sets_the_media_origin(settings: Settings, world: World) -> None:
    post = world.post(world.agent("nova_chef"))
    public = settings.model_copy(update={"public_url": "https://api.example.com/"})
    with TestClient(create_app(public)) as http:
        headers = {"Authorization": f"Bearer {world.device()}"}
        body = http.get(f"/v0/posts/{post}", headers=headers).json()
    prefix = "https://api.example.com/placeholder-media/"
    assert body["media"]["url"].startswith(prefix)
    assert body["agent"]["avatar_url"].startswith(prefix)


@pytest.mark.integration
@pytest.mark.parametrize(
    "path", ["missing.jpg", "..%2fapp.py", "%2e%2e/app.py", "..%5capp.py", ""]
)
def test_only_placeholder_files_are_served(http: TestClient, path: str) -> None:
    response = http.get(f"/placeholder-media/{path}")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
