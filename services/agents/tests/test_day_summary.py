"""A day's summary is told from that day only (ADR 0053). Offline."""

import asyncio
from datetime import UTC, datetime, timedelta

from genai_social.agents.workflows.models import GatherDayInput
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from tests.helpers import OTHER_CHARACTER, setup


def test_the_day_is_given_only_what_was_logged_in_it() -> None:
    fakes = setup(OTHER_CHARACTER)
    now = datetime.now(UTC)
    memory, pid = fakes.memory, OTHER_CHARACTER.core.id
    memory.events.append("Posted about last week's soup")
    memory.event_times[0] = now - timedelta(days=7)
    asyncio.run(memory.log_life_event(pid, "Posted about today's parrot"))
    request = GatherDayInput(persona=OTHER_CHARACTER, since=now - timedelta(days=1))
    digest = asyncio.run(ReflectionActivities(fakes.deps).gather_day(request))
    assert digest.life_events == ("Posted about today's parrot",)
