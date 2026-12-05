"""The Today page's "Coming up" block: the rules, the page over fakes, and the schedule
reader on a local Temporal dev server."""

import asyncio
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from temporalio.client import Client

from genai_social.admin.app import create_app
from genai_social.admin.upcoming import (
    PARIS,
    Planning,
    PostSchedule,
    SchedulesUnavailable,
    TemporalPostSchedules,
    VideoDay,
    coming_up,
)
from genai_social.agents.reasoning.storyline import seed_state
from genai_social.agents.schemas.memory import OutlineItem
from genai_social.agents.workflows.schedules import (
    ADMIN_PAUSE_NOTE,
    posting_times,
    schedule_ids,
    sync_persona_schedules,
)
from tests.helpers import OTHER_CHARACTER, on_dev_server, persona_with
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS, NOW, FakeToday, today

TUESDAY = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
"""A day on which a genial without a story doesn't ask for a video."""
WEDNESDAY = TUESDAY + timedelta(days=1)
"""From here on, a genial with no video yet this week asks for one."""


def genial(handle: str = "livia", **values: Any) -> Planning:
    base: dict[str, Any] = {
        "persona_id": uuid4(),
        "handle": handle,
        "display_name": handle.title(),
        "persona_status": "active",
        "admin_paused": False,
        "story": None,
        "story_stale": False,
        "starter_ideas": ("first idea", "second idea"),
        "submitted_posts": 0,
        "waiting_for_review": False,
    }
    return Planning(**(base | values))


def run(
    at: datetime | None = TUESDAY,
    paused: bool = False,
    note: str = "",
    running: bool = False,
) -> PostSchedule:
    return PostSchedule(at, paused, note, running)


def one(
    who: Planning,
    schedule: PostSchedule | None,
    days: Sequence[VideoDay] = (),
) -> Any:
    return coming_up([who], {who.handle: schedule}, days)[0]


def test_the_time_is_the_next_run_in_paris() -> None:
    line = one(genial(), run())
    assert line.next_at == TUESDAY and line.next_at.tzinfo is PARIS
    assert line.next_at.strftime("%H:%M") == "10:30"  # winter: UTC+1
    summer = one(genial(), run(datetime(2027, 7, 6, 9, 30, tzinfo=UTC)))
    assert summer.next_at.strftime("%H:%M") == "11:30"
    assert (line.level, line.status, line.detail) == ("ok", "Scheduled", "")


def test_the_format_follows_the_video_calendar_rules() -> None:
    who = genial()
    assert one(who, run(TUESDAY)).format == "photo"
    assert one(who, run(WEDNESDAY)).format == "video"
    claimed = [VideoDay(who.persona_id, TUESDAY.date())]
    assert one(who, run(TUESDAY), claimed).format == "video"  # already its video day
    # Two videos this week: the third run is a photo, even on a Friday.
    claimed.append(VideoDay(who.persona_id, WEDNESDAY.date()))
    assert one(who, run(TUESDAY + timedelta(days=3)), claimed).format == "photo"
    # Last week's don't count.
    assert one(who, run(WEDNESDAY + timedelta(days=7)), claimed).format == "video"
    # The day is full: two others have it.
    others = [VideoDay(uuid4(), WEDNESDAY.date()) for _ in range(2)]
    assert one(who, run(WEDNESDAY), others).format == "photo"


def test_the_first_runs_of_a_day_get_its_two_videos() -> None:
    genials = [genial(h) for h in ("c_last", "a_first", "b_second")]
    schedules = {
        "a_first": run(WEDNESDAY),
        "b_second": run(WEDNESDAY + timedelta(hours=1)),
        "c_last": run(WEDNESDAY + timedelta(hours=2)),
    }
    lines = coming_up(genials, schedules, ())
    assert [(line.handle, line.format) for line in lines] == [
        ("a_first", "video"),
        ("b_second", "video"),
        ("c_last", "photo"),
    ]


def test_the_idea_is_the_one_plan_would_take() -> None:
    seed = seed_state(OTHER_CHARACTER, date(2026, 12, 1))
    state = seed.model_copy(update={"outline": (OutlineItem(idea="the night tram"),)})
    line = one(genial(story=state), run())
    assert (line.idea, line.idea_source) == ("the night tram", "story outline")
    line = one(genial(submitted_posts=1), run())
    assert (line.idea, line.idea_source) == ("second idea", "starter idea 2")
    line = one(genial(submitted_posts=2), run())
    assert (line.idea, line.idea_source) == (None, "no idea set: the plan picks one")
    line = one(genial(story_stale=True), run())
    assert line.idea_source == "the story is being remade; starter idea 1"


def test_a_paused_genial_has_no_time_or_format_but_keeps_its_idea() -> None:
    for who, schedule, detail in (
        (
            genial(admin_paused=True),
            run(paused=True, note=ADMIN_PAUSE_NOTE),
            ADMIN_PAUSE_NOTE,
        ),
        (
            genial(),
            run(paused=True, note="agent schedules disabled"),
            "agent schedules disabled",
        ),
        (genial(persona_status="paused"), run(), "persona status: paused"),
    ):
        line = one(who, schedule)
        assert (line.status, line.detail) == ("Paused", detail)
        assert line.next_at is None and line.format is None
        assert line.idea == "first idea"


def test_other_states_are_named() -> None:
    assert one(genial(), None).status == "No schedule"
    assert one(genial(admin_paused=True), run()).status == "Check"
    line = one(genial(waiting_for_review=True), run(running=True))
    assert (line.status, line.format) == ("May skip", "photo")
    assert line.detail.startswith("a post waits for review")
    assert one(genial(), run(running=True)).detail.startswith(
        "a post run is in progress"
    )


def test_without_temporal_times_are_not_measured() -> None:
    line = coming_up([genial()], None, ())[0]
    assert (line.status, line.next_at, line.format) == ("Not measured", None, None)
    assert line.idea == "first idea"
    assert coming_up([genial(admin_paused=True)], None, ())[0].status == "Paused"


class FakeUpcoming:
    def __init__(self, *genials: Planning) -> None:
        self.genials = genials

    async def planning(
        self, now: datetime
    ) -> tuple[Sequence[Planning], Sequence[VideoDay]]:
        return self.genials, ()


class FakeSchedules:
    def __init__(self, found: Mapping[str, PostSchedule] | None) -> None:
        self.found = found

    async def read(self, handles: Sequence[str]) -> Mapping[str, PostSchedule | None]:
        if self.found is None:
            raise SchedulesUnavailable
        return {handle: self.found.get(handle) for handle in handles}


def page(schedules: FakeSchedules, *genials: Planning) -> str:
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        today=FakeToday(today()),
        upcoming=FakeUpcoming(*genials),
        post_schedules=schedules,
        clock=lambda: NOW,
    )
    response = TestClient(app).get(
        "/today", headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert response.status_code == 200
    return response.text


def test_the_page_lists_what_comes_next() -> None:
    who = genial(starter_ideas=("<b>a tram</b>",))
    html = page(FakeSchedules({"livia": run(WEDNESDAY)}), who)
    block = html.split('aria-label="Coming up"')[1].split("</section>")[0]
    for text in ("@livia", "Wed 2 Dec, 10:30", "video", "starter idea 1", "Scheduled"):
        assert text in block
    assert "&lt;b&gt;a tram" in block and "<b>a tram" not in block
    assert "<form" not in block  # it only reads


def test_the_page_still_loads_when_temporal_is_down() -> None:
    html = page(FakeSchedules(None), genial())
    assert "Not measured" in html and "first idea" in html


def test_the_schedules_are_read_from_temporal() -> None:
    persona = persona_with("livia", window=(8, 20), posts=1)
    post_id = schedule_ids("livia")[0]

    async def scenario(client: Client) -> None:
        async def connect() -> Client:
            return client

        reader = TemporalPostSchedules(connect, timeout_s=30)
        await sync_persona_schedules(client, persona)
        found = await reader.read(["livia", "nobody"])
        assert found["nobody"] is None
        schedule = found["livia"]
        assert schedule is not None and schedule.next_at is not None
        assert not schedule.paused and not schedule.running
        # The time has the jitter applied: inside the middle half of the day's slot.
        ((hour, minute),) = posting_times(persona.core.posting_cadence)[0]
        jitter = posting_times(persona.core.posting_cadence)[1]
        base = schedule.next_at.replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        assert base <= schedule.next_at <= base + jitter
        description = await client.get_schedule_handle(post_id).describe()
        assert schedule.next_at == description.info.next_action_times[0]

        await client.get_schedule_handle(post_id).pause(note=ADMIN_PAUSE_NOTE)
        paused = (await reader.read(["livia"]))["livia"]
        assert paused is not None and paused.paused and paused.note == ADMIN_PAUSE_NOTE

    on_dev_server(scenario)


def test_a_temporal_that_doesnt_answer_is_reported() -> None:
    async def refused() -> Client:
        raise RuntimeError("connection refused")

    async def silent() -> Client:
        await asyncio.Event().wait()
        raise AssertionError

    for connect in (refused, silent):
        reader = TemporalPostSchedules(connect, timeout_s=0.05)
        with pytest.raises(SchedulesUnavailable):
            asyncio.run(reader.read(["livia"]))
