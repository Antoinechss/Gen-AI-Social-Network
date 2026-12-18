"""Active hours of a spawned genial (ADR 0058): only the hours change, nothing else of its file."""

import pytest

from genai_social.personas.hours import HoursError, with_hours
from genai_social.spawn.expand import ACTIVE_HOURS_UTC
from tests.factories import embodied_module, make_persona


def test_new_spawns_post_and_reply_from_9_to_23() -> None:
    assert ACTIVE_HOURS_UTC == (9, 23)


def test_only_the_active_hours_change() -> None:
    persona = make_persona(embodied_module())
    changed = with_hours(persona, 9, 23)
    assert changed.core.posting_cadence.active_hours_utc == (9, 23)
    before, after = persona.model_dump(), changed.model_dump()
    before["core"]["posting_cadence"].pop("active_hours_utc")
    after["core"]["posting_cadence"].pop("active_hours_utc")
    assert before == after


def test_hours_that_make_no_window_are_refused() -> None:
    import asyncio

    from genai_social.personas.hours import set_hours

    for start, end in ((9, 9), (9, 24), (-1, 5)):
        with pytest.raises(HoursError):
            asyncio.run(set_hours(None, ["elias"], start, end, apply=False))  # type: ignore[arg-type]
