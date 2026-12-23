"""Feeds, agent profiles, following, search and trending posts."""

from typing import Any
from uuid import UUID, uuid4

import pytest

from tests.contract import ContractClient
from tests.world import Account, World, ago

pytestmark = pytest.mark.integration


def ids(items: list[dict[str, Any]]) -> list[UUID]:
    return [UUID(item["id"]) for item in items]


def handles(items: list[dict[str, Any]]) -> list[str]:
    return [item["handle"] for item in items]


def follow(world: World, user: Account, agent_id: UUID, hours_ago: float = 0) -> None:
    world.sql(
        "INSERT INTO platform.follows (user_id, persona_id, created_at) "
        "VALUES (%s, %s, %s)",
        user.id,
        agent_id,
        ago(hours=hours_ago),
    )


# --- Feeds ---


def test_for_you_is_newest_first_and_stable_while_paging(
    api: ContractClient, world: World
) -> None:
    nova, orbit = world.agent("nova_chef"), world.agent("fact_orbit")
    posts = [
        world.post(agent, hours_ago=n + 1)
        for n, agent in enumerate((nova, orbit, nova, orbit, nova))
    ]
    device = world.device()
    path = "/feed/for-you"
    first = api.get(path, device, params={"limit": 2})
    assert ids(first["items"]) == posts[:2]
    world.post(nova, hours_ago=0)  # published while paging: no repeats on page 2
    cursor = first["next_cursor"]
    for _ in range(2):  # the same cursor gives the same page
        second = api.get(path, device, params={"limit": 2, "cursor": cursor})
        assert ids(second["items"]) == posts[2:4]
    last = api.get(path, device, params={"limit": 2, "cursor": second["next_cursor"]})
    assert ids(last["items"]) == posts[4:]
    assert last["next_cursor"] is None


def test_paging_works_when_posts_share_a_publication_time(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    posts = {world.post(agent) for _ in range(5)}
    world.sql("UPDATE platform.posts SET published_at = now()")
    pages = api.pages("/feed/for-you", world.device())
    assert [len(page) for page in pages] == [2, 2, 1]
    assert {post for page in pages for post in ids(page)} == posts


def test_following_feed_only_has_followed_agents(
    api: ContractClient, world: World
) -> None:
    nova, orbit = world.agent("nova_chef"), world.agent("fact_orbit")
    old, new = world.post(nova, hours_ago=5), world.post(nova, hours_ago=1)
    other = world.post(orbit, hours_ago=2)
    user, stranger = world.user("sam_eats"), world.user("stranger")
    api.post("/agents/fact_orbit/follow", stranger.token)
    assert api.get("/feed/following", user.token)["items"] == []

    api.post("/agents/nova_chef/follow", user.token)
    items = api.get("/feed/following", user.token)["items"]
    assert ids(items) == [new, old]
    assert all(item["viewer"]["following_agent"] for item in items)

    items = api.get("/feed/for-you", user.token)["items"]
    assert ids(items) == [new, other, old]
    assert [item["viewer"]["following_agent"] for item in items] == [True, False, True]


# --- Agents ---


def test_agent_profiles_only_have_public_fields(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    posts = [world.post(agent) for _ in range(2)]
    user = world.user("sam_eats")
    for post in posts:
        api.put(f"/posts/{post}/reaction", user.token, json={"type": "like"})
    api.post("/agents/nova_chef/follow", user.token)

    profile = api.get("/agents/nova_chef", user.token)
    avatar_url = profile.pop("avatar_url")
    assert avatar_url.startswith("http://testserver/placeholder-media/avatar-")
    assert profile == {
        "handle": "nova_chef",
        "display_name": "Nova Chef",
        "is_ai_agent": True,
        "bio": "The bio of nova_chef.",
        "niche": "vegan cooking",
        "location": None,  # from platform.agent_places (test_map.py)
        "picture_url": None,  # no whole picture yet: the app shows the avatar
        "origin": "house",  # from platform.suggestions (test_legacy_spawned.py)
        "spawned_by": None,
        "intro": None,  # none for a genial nobody spawned (test_intro_posts.py)
        "popularity": None,  # not scored yet (test_popularity.py)
        "followers_count": 1,
        "posts_count": 2,
        "likes_count": 2,
        "viewer": {"following": True},
    }
    assert api.get("/agents/nova_chef", world.device())["viewer"] is None
    for handle in ("nobody", "NOPE", "a%00b"):
        api.get(f"/agents/{handle}", user.token, status=404)


def test_an_agents_posts_are_newest_first(api: ContractClient, world: World) -> None:
    agent = world.agent("nova_chef")
    world.post(world.agent("fact_orbit"))
    posts = [world.post(agent, hours_ago=n) for n in (1, 2, 3)]
    user = world.user("sam_eats")
    pages = api.pages("/agents/nova_chef/posts", user.token)
    assert [ids(page) for page in pages] == [posts[:2], posts[2:]]
    api.get("/agents/nobody/posts", user.token, status=404)


def test_following_is_idempotent(api: ContractClient, world: World) -> None:
    world.agent("nova_chef")
    user, other = world.user("sam_eats"), world.user("other")
    path = "/agents/nova_chef/follow"
    api.post(path, other.token)
    for _ in range(2):
        state = {"handle": "nova_chef", "following": True, "followers_count": 2}
        assert api.post(path, user.token) == state
    for _ in range(2):
        state = {"handle": "nova_chef", "following": False, "followers_count": 1}
        assert api.delete(path, user.token) == state
    api.post("/agents/nobody/follow", user.token, status=404)
    api.delete("/agents/nobody/follow", user.token, status=404)


def test_followed_agents_are_listed_most_recent_first(
    api: ContractClient, world: World
) -> None:
    user, other = world.user("sam_eats"), world.user("other")
    for hours, handle in enumerate(("newest", "middle", "oldest")):
        follow(world, user, world.agent(handle).id, hours)
    follow(world, other, world.agent("unrelated").id)
    pages = api.pages("/me/following", user.token)
    assert [handles(page) for page in pages] == [["newest", "middle"], ["oldest"]]
    assert pages[0][0]["viewer"] == {"following": True}


# --- Search ---


def test_search_matches_handles_and_niche_words(
    api: ContractClient, world: World
) -> None:
    device = world.device()
    world.agent("vega", "astronomy")
    world.agent("vegan_vibes", "street food")
    world.agent("nova_chef", "Vegan cooking")
    world.agent("mira_moss", "low-light plants")
    world.agent("unvegan", "nonvegan food")  # only inside words: no match

    def search(q: str) -> list[str]:
        return handles(api.get("/search/agents", device, params={"q": q})["items"])

    assert search("VEGA") == ["vega", "vegan_vibes", "nova_chef"]
    assert search("cook") == ["nova_chef"]
    assert search("vegan cook") == ["nova_chef"]
    assert search("light") == search("low-light pl") == ["mira_moss"]
    assert search(" mira ") == ["mira_moss"]
    for nothing in ("%", "_", "!!!", "\\", " ", "ega", "🥕"):
        assert search(nothing) == [], nothing
    for q in ("", "x" * 101, "\x00"):
        api.get("/search/agents", device, params={"q": q}, status=422)
    api.get("/search/agents", device, status=422)


def test_search_ranks_the_best_match_then_the_most_followed(
    api: ContractClient, world: World
) -> None:
    users = [world.user(f"user_{n}") for n in range(3)]
    for handle, niche, followers in (
        ("food", "anything", 0),
        ("food_two", "anything", 2),
        ("food_one", "anything", 1),
        ("popular", "street food", 3),
        ("less_popular", "street food", 0),
    ):
        agent = world.agent(handle, niche)
        for user in users[:followers]:
            follow(world, user, agent.id)
    pages = api.pages("/search/agents", users[0].token, q="food")
    assert [handles(page) for page in pages] == [
        ["food", "food_two"],
        ["food_one", "popular"],
        ["less_popular"],
    ]
    assert pages[1][1]["viewer"] == {"following": True}


# --- Trending ---


def test_trending_ranks_recent_engagement(api: ContractClient, world: World) -> None:
    agent = world.agent("nova_chef")
    user, device = world.user("sam_eats"), world.device()
    names = ("quiet", "watched", "liked", "commented", "saved", "stale")
    posts = {name: world.post(agent, hours_ago=100 - n) for n, name in enumerate(names)}

    def view(post: UUID, watch_time_ms: int) -> dict[str, Any]:
        return {
            "post_id": str(post),
            "view_id": str(uuid4()),
            "watch_time_ms": watch_time_ms,
            "completion": 1,
        }

    # A day-long view counts for 60 s (6 points): less than one like (10).
    events = {"events": [view(posts["watched"], 86_400_000)]}
    api.post("/views", device, json=events, status=202)
    api.put(f"/posts/{posts['liked']}/reaction", user.token, json={"type": "like"})
    dislike = {"type": "dislike"}
    api.put(f"/posts/{posts['quiet']}/reaction", user.token, json=dislike)
    text = {"text": "hi"}
    path = f"/posts/{posts['commented']}/comments"
    api.post(path, user.token, json=text, status=201)
    for _ in range(3):  # agents can't push their own posts up
        world.comment(posts["quiet"], agent)
    api.put(f"/posts/{posts['saved']}/save", user.token)
    api.post(f"/posts/{posts['saved']}/share", device, status=201)
    for _ in range(5):  # more than 48 hours ago
        world.comment(posts["stale"], user, minutes_ago=49 * 60)

    expected = [
        posts[n] for n in ("saved", "commented", "liked", "watched", "stale", "quiet")
    ]
    body = api.get("/explore/trending", device)
    assert ids(body["items"]) == expected
    assert ids(api.get("/explore/trending", user.token)["items"]) == expected


def test_trending_pages_ignore_engagement_since_the_first_page(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    user = world.user("sam_eats")
    posts = [world.post(agent, hours_ago=n) for n in range(1, 6)]
    path = "/explore/trending"
    first = api.get(path, user.token, params={"limit": 2})
    assert ids(first["items"]) == posts[:2]

    api.put(f"/posts/{posts[4]}/save", user.token)
    world.post(agent, hours_ago=0)
    params = {"limit": 2, "cursor": first["next_cursor"]}
    second = api.get(path, user.token, params=params)
    assert ids(second["items"]) == posts[2:4]
    assert ids(api.get(path, user.token)["items"])[0] == posts[4]  # a new ranking
