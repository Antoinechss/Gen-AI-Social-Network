"""Review alerts (lab, 2026-12-26): a post or an intro that enters the review queue is told once,
at the default priority, with no caption, prompt or person's text."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from genai_social.alerts.ntfy import Priority
from genai_social.alerts.sweep import Alert, AlertSweep, Waiting, review_alerts
from genai_social.settings import Settings

NOW = datetime(2026, 12, 26, 9, tzinfo=UTC)
SINCE = NOW - timedelta(hours=2)
PID = uuid4()


def waiting(fmt: str = "image", *, intro: bool = False, ago_min: float = 5) -> Waiting:
    return Waiting(
        persona_id=PID, media_uri=f"media://{uuid4()}.png", handle="salome_sf",
        format=fmt, is_intro=intro, created_at=NOW - timedelta(minutes=ago_min),
    )  # fmt: skip


def test_each_new_item_is_told_with_its_kind_and_the_whole_queue() -> None:
    queue = [
        waiting(ago_min=300),
        waiting("video"),
        waiting("video", intro=True),
        waiting(),
    ]
    found = review_alerts(queue, SINCE, None)
    assert [a.message for a in found] == [
        "video · 4 waiting in total",
        "intro · 4 waiting in total",
        "photo · 4 waiting in total",
    ]  # the one older than the lookback is in the count, never told
    assert {a.title for a in found} == {"To review: @salome_sf"}
    assert {a.kind for a in found} == {"review"}
    assert {a.priority for a in found} == {"default"}  # never wakes the owner
    assert all(a.key.startswith("review:") for a in found)


def test_the_key_is_the_media_so_a_retried_submission_is_told_once() -> None:
    item = waiting()
    again = Waiting(**{**item.__dict__, "created_at": NOW})
    [first] = review_alerts([item], SINCE, None)
    [second] = review_alerts([again], SINCE, None)
    assert first.key == second.key
    [other] = review_alerts([waiting()], SINCE, None)
    assert other.key != first.key


class Phone:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str | None, Priority]] = []

    async def send(
        self,
        title: str,
        message: str,
        *,
        link: str | None = None,
        priority: Priority = "default",
        tags: tuple[str, ...] = (),
    ) -> bool:
        self.sent.append((title, message, link, priority))
        return True


def deliver(alert: Alert, **sweep: object) -> tuple[str, str, str | None, Priority]:
    phone = Phone()
    made = AlertSweep(sessions=None, notifier=phone, generation=None, **sweep)  # type: ignore[arg-type]
    assert asyncio.run(made._deliver(alert)) == 1
    return phone.sent[0]


def test_the_link_is_the_review_pages_own_setting_or_none() -> None:
    [alert] = review_alerts([waiting()], SINCE, "http://100.1.2.3:8400/review")
    assert deliver(alert, admin_url="http://100.1.2.3:8400")[2] == (
        "http://100.1.2.3:8400/review"
    )
    [bare] = review_alerts([waiting()], SINCE, None)
    assert deliver(bare, admin_url="http://100.1.2.3:8400")[2] is None  # never made up
    failed = Alert(
        key="k", kind="job", title="Failed: x", message="m", path="/generation"
    )
    assert deliver(failed, admin_url="http://a:1/")[2] == "http://a:1/generation"


def test_it_is_on_by_default_and_a_setting_turns_it_off(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("GENAI_ALERTS_REVIEW", raising=False)
    monkeypatch.delenv("GENAI_ALERTS_REVIEW_URL", raising=False)
    defaults = Settings(_env_file=None)  # type: ignore[call-arg]
    assert defaults.alerts_review is True and defaults.alerts_review_url is None
    monkeypatch.setenv("GENAI_ALERTS_REVIEW", "false")
    assert Settings(_env_file=None).alerts_review is False  # type: ignore[call-arg]
