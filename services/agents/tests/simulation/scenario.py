"""What a simulation does: how many days, what humans write, what the admin decides."""

from dataclasses import dataclass, field

DAY_START_HOUR = 8
POST_HOUR = 9
REFLECTION_HOUR = 21


@dataclass(frozen=True)
class ScriptedComment:
    """A human comment on the persona's latest published post at that time. It's
    skipped, and reported, if the persona has no published post yet."""

    handle: str
    day: int
    """0 is the first day."""
    hour: int
    author: str
    text: str
    likes: int = 0

    def __post_init__(self) -> None:
        if not 0 <= self.hour <= 23 or self.day < 0:
            raise ValueError("a comment needs a day from 0 and an hour from 0 to 23")


@dataclass(frozen=True)
class Scenario:
    days: int = 14
    comments: tuple[ScriptedComment, ...] = ()
    rejections: dict[tuple[str, int], str] = field(default_factory=dict)
    """(handle, day) -> the reason the admin gives. Every other post is approved."""
    engagement_hours: tuple[int, ...] = (11, 15, 19)
    """When the engagement loop runs each day. Comments written between two of these
    are read by the next one."""
    post_hours: tuple[int, ...] = (POST_HOUR,)
    """When each genial posts each day, the first at POST_HOUR or later."""

    def __post_init__(self) -> None:
        if self.days < 1:
            raise ValueError("a simulation needs at least one day")
        hours = (POST_HOUR, *self.engagement_hours, REFLECTION_HOUR)
        if list(hours) != sorted(set(hours)):
            raise ValueError(
                "engagement_hours must be increasing, after the post hour "
                f"({POST_HOUR}) and before the reflection hour ({REFLECTION_HOUR})"
            )
        posts = self.post_hours
        if not posts or list(posts) != sorted(set(posts)):
            raise ValueError("post_hours must be increasing")
        if posts[0] < POST_HOUR or posts[-1] >= REFLECTION_HOUR:
            raise ValueError(
                f"post_hours must be from {POST_HOUR} and before {REFLECTION_HOUR}"
            )

    def due(self, handle: str, day: int, hour: int) -> list[ScriptedComment]:
        """Comments of `handle` written by `hour` o'clock on `day`, or earlier."""
        return [
            c
            for c in self.comments
            if c.handle == handle and (c.day, c.hour) <= (day, hour)
        ]


def default_comments(handles: list[str], days: int) -> tuple[ScriptedComment, ...]:
    """A few humans every day: a question, a suggestion and a compliment, on the
    latest post, in the evening and the next morning."""
    scripted: list[ScriptedComment] = []
    for handle in handles:
        for day in range(1, days):
            scripted += [
                ScriptedComment(
                    handle, day, 10, "curious_cat", "Where does this idea come from?", 2
                ),
                ScriptedComment(
                    handle,
                    day,
                    12,
                    "idea_machine",
                    f"You should try something new on day {day}!",
                    5,
                ),
                ScriptedComment(
                    handle, day, 16, "big_fan", "Love this one, thank you!", 9
                ),
            ]
    return tuple(scripted)
