"""With object storage, posts link to the public bucket, and this service serves no
generated media."""

from collections.abc import Iterator
from typing import Literal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.settings import InvalidConfiguration, Settings
from tests.contract import ContractClient
from tests.world import World

PUBLIC = "https://media.example.com"
Status = Literal["published", "pending_review", "rejected"]


@pytest.fixture
def s3_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={"media_storage": "s3", "media_public_url": f"{PUBLIC}/"}
    )


@pytest.fixture
def api(s3_settings: Settings) -> Iterator[ContractClient]:
    with TestClient(create_app(s3_settings)) as client:
        yield ContractClient(client)


def post_with(world: World, name: str, status: Status = "published") -> str:
    handle = f"agent_{uuid4().hex[:8]}"
    format_: Literal["image", "video"] = "video" if name.endswith(".mp4") else "image"
    return str(
        world.post(
            world.agent(handle),
            format=format_,
            status=status,
            media_uri=f"media://{name}",
        )
    )


def listed(world: World, name: str, ratio: str, duration: float | None) -> None:
    world.sql(
        "INSERT INTO platform.public_media (name, aspect_ratio, duration_s) "
        "VALUES (%s, %s, %s)",
        name,
        ratio,
        duration,
    )


def media_of(api: ContractClient, world: World, post: str) -> dict[str, object]:
    body = api.request("GET", f"/posts/{post}", world.device(), status=200)
    media: dict[str, object] = body["media"]
    return media


@pytest.mark.integration
def test_a_listed_video_links_to_the_public_bucket(
    api: ContractClient, world: World
) -> None:
    name = f"{uuid4()}.mp4"
    post = post_with(world, name)
    listed(world, name, "9:16", 5.5)
    expected = {
        "type": "video",
        "url": f"{PUBLIC}/{name}",
        "thumbnail_url": f"{PUBLIC}/thumbnails/{name}.jpg",
        "duration_s": 5.5,
        "aspect_ratio": "9:16",
    }
    assert media_of(api, world, post) == expected
    feed = api.request("GET", "/feed/for-you", world.device(), status=200)
    assert [item["media"] for item in feed["items"]] == [expected]


@pytest.mark.integration
def test_a_listed_image_is_its_own_still(api: ContractClient, world: World) -> None:
    name = f"{uuid4()}.png"
    post = post_with(world, name)
    listed(world, name, "4:5", None)
    media = media_of(api, world, post)
    assert media["url"] == media["thumbnail_url"] == f"{PUBLIC}/{name}"


@pytest.mark.integration
def test_media_that_is_not_public_yet_shows_a_placeholder(
    api: ContractClient, world: World
) -> None:
    post = post_with(world, f"{uuid4()}.mp4")
    other = f"{uuid4()}.mp4"
    listed(world, other, "9:16", 2.0)  # someone else's
    media = media_of(api, world, post)
    assert "/placeholder-media/" in str(media["url"])
    assert str(media["url"]).startswith("http://testserver/")


@pytest.mark.integration
@pytest.mark.parametrize("status", ["pending_review", "rejected"])
def test_an_unpublished_post_stays_hidden_even_if_listed(
    api: ContractClient, world: World, status: Status
) -> None:
    """A removed post's file can be listed until it's deleted from the bucket."""
    name = f"{uuid4()}.mp4"
    post = post_with(world, name, status)
    listed(world, name, "9:16", 2.0)
    api.request("GET", f"/posts/{post}", world.device(), status=404)
    feed = api.request("GET", "/feed/for-you", world.device(), status=200)
    assert feed["items"] == []


@pytest.mark.integration
@pytest.mark.parametrize("suffix", ["", "/thumbnail.jpg"])
def test_this_service_serves_no_generated_media(
    api: ContractClient, world: World, suffix: str
) -> None:
    name = f"{uuid4()}.mp4"
    post_with(world, name)
    listed(world, name, "9:16", 2.0)
    assert api.http.get(f"/media/{name}{suffix}").status_code == 404


@pytest.mark.parametrize(
    "url",
    [
        "media.example.com",
        "file:///etc",
        "https://user:pass@media.example.com",
        "https://media.example.com/?token=x",
    ],
)
def test_the_public_address_must_be_a_plain_web_address(url: str) -> None:
    settings = Settings(
        jwt_secret="x" * 32,  # type: ignore[arg-type]
        media_storage="s3",
        media_public_url=url,
    )
    with pytest.raises(InvalidConfiguration, match="API_MEDIA_PUBLIC_URL"):
        settings.check()
