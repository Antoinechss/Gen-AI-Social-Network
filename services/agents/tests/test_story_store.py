"""The in-memory StoryStore follows the contract the Postgres one does."""

import asyncio
from uuid import uuid4

import pytest

from genai_social.fakes.story import InMemoryStoryStore
from tests.story_contract import CHECKS


@pytest.mark.parametrize("name", CHECKS)
def test_the_in_memory_store_follows_the_contract(name: str) -> None:
    async def main() -> None:
        await CHECKS[name](InMemoryStoryStore(), uuid4())

    asyncio.run(main())
