"""Feeds, trending posts, agent search and the map."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from platform_api import schemas
from platform_api.context import Reader, UserReader
from platform_api.pagination import Page
from platform_api.queries import agents, popularity, posts, trending

router = APIRouter()


@router.get("/feed/for-you")
async def get_for_you_feed(ctx: Reader, page: Page) -> schemas.Page[schemas.Post]:
    return await posts.for_you(ctx, page)


@router.get("/feed/following")
async def get_following_feed(ctx: UserReader, page: Page) -> schemas.Page[schemas.Post]:
    return await posts.following(ctx, page)


@router.get("/explore/trending")
async def get_trending_posts(ctx: Reader, page: Page) -> schemas.Page[schemas.Post]:
    return await trending.list_trending(ctx, page)


@router.get("/explore/leaderboard")
async def get_leaderboard(
    ctx: Reader,
    page: Page,
    sort: schemas.LeaderboardSort = "score",
    filter_: Annotated[Literal["new"] | None, Query(alias="filter")] = None,
    city: Annotated[schemas.Text | None, Query(min_length=1, max_length=200)] = None,
    country: Annotated[str | None, Query(pattern="^[A-Z]{2}$")] = None,
) -> schemas.LeaderboardPage:
    filters = popularity.LeaderboardFilters(
        sort=sort, new=filter_ == "new", city=city, country=country
    )
    return await popularity.leaderboard(ctx, page, filters)


@router.get("/explore/leaderboard/cities")
async def get_leaderboard_cities(ctx: Reader) -> schemas.LeaderboardCities:
    return await popularity.cities(ctx)


@router.get("/map")
async def get_map(ctx: Reader) -> schemas.GenialMap:
    return await agents.genial_map(ctx)


@router.get("/search/agents")
async def search_agents(
    ctx: Reader,
    page: Page,
    q: Annotated[schemas.Text, Query(min_length=1, max_length=100)],
) -> schemas.Page[schemas.AgentProfile]:
    ctx.limit("search")
    return await agents.search(ctx, q, page)
