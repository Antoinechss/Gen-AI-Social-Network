"""A person's own deletion reaches the layered memory (#75)."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from genai_social.agents.reasoning.erasure import erase_deleted_comments
from genai_social.agents.schemas.memory import NewEvent
from genai_social.fakes.story import InMemoryStoryStore
from tests.fakes import FakePlatform
from tests.helpers import OBSERVATION

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


def test_the_sweep_erases_only_what_a_person_deleted() -> None:
    async def main() -> None:
        story, platform, pid = InMemoryStoryStore(), FakePlatform(OBSERVATION), uuid4()
        post, gone, kept = uuid4(), uuid4(), uuid4()
        for comment in (gone, kept):
            await story.add_event(
                pid,
                NewEvent(
                    kind="reply_sent",
                    text=f"Replied to @x: {comment}",
                    at=NOW,
                    refs=(post, comment),
                    key=f"reply:{comment}",
                ),
            )
        assert await erase_deleted_comments(story, platform, pid) == 0  # nothing yet

        platform.erased.add(gone)
        assert await erase_deleted_comments(story, platform, pid) == 1
        found = await story.events_since(pid, NOW - timedelta(days=1))
        assert [e.key for e in found] == [f"reply:{kept}"]
        assert await erase_deleted_comments(story, platform, pid) == 0  # idempotent

    asyncio.run(main())
