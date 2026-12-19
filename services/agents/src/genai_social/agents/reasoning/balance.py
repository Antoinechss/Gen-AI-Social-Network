"""Nothing takes over a genial's posts (ADR 0063). Code counts, over the last 8 posts, what
each one was about and where it came from, and says what has had its share. It never says
what to do instead.

Outside inputs over their cap are not shown to the plan, so that cap is hard. For people,
places, objects and the season's own subject the plan is asked again once, then kept: a post
is never lost over balance."""

from collections.abc import Sequence

from genai_social.agents.reasoning.novelty import words
from genai_social.agents.schemas.loop import EventType, PostPlan, PostSource
from genai_social.agents.schemas.memory import LOOKED_BACK, PostNote

LED_MOST = 2
"""Posts out of 8 about the same person, place, object or input, or the season's subject."""
SEEN_MOST = 4
"""Posts out of 8 with the same person in them, whoever leads: then they rest too, as long as
someone else of the season can take over (ADR 0068)."""
NUDGES_MOST = 2
IDEAS_MOST = 1
WORLD_MOST = 1
OUTSIDE_MOST = 3
"""Posts out of 8 that come from outside the genial's own story, all inputs together."""
EVENT_MOST = 3
"""Posts out of 8 with the same sort of event: no tone becomes a tic, drama included."""
ASIDE_EVERY = 5
"""At most one post in this many has nobody of the season in it: followers took each of them
for the end of the story (ADR 0067)."""
QUIET_EVERY = 6
"""At most one post in this many changes nothing."""
ALIKE = 0.6
ON_TOPIC = 0.5
OUTSIDE: frozenset[PostSource] = frozenset(["nudge", "idea", "world"])
MOST_FROM: dict[PostSource, int] = {
    "nudge": NUDGES_MOST,
    "idea": IDEAS_MOST,
    "world": WORLD_MOST,
}


def alike(a: str, b: str) -> bool:
    """Two short names for one person, place or thing."""
    first, second = words(a), words(b)
    if not first or not second:
        return False
    return len(first & second) / min(len(first), len(second)) >= ALIKE


def about_topic(plan: PostPlan, topic: str) -> bool:
    """Whether a post is about the season's own subject."""
    wanted = words(topic)
    if not wanted:
        return False
    said = words(f"{plan.topic} {plan.driver} {plan.change} {plan.caption_draft}")
    return len(wanted & said) / len(wanted) >= ON_TOPIC


def _window(notes: Sequence[PostNote]) -> Sequence[PostNote]:
    """The posts that count with the next one."""
    return notes[-(LOOKED_BACK - 1) :]


def room_for(source: PostSource, notes: Sequence[PostNote]) -> bool:
    """Whether the next post may come from this outside input."""
    window = _window(notes)
    outside = sum(n.source in OUTSIDE for n in window)
    mine = sum(n.source == source for n in window)
    return outside < OUTSIDE_MOST and mine < MOST_FROM.get(source, LOOKED_BACK)


def resting(
    notes: Sequence[PostNote], topic: str = "", keep: str = ""
) -> tuple[str, ...]:
    """What has had its share of the last posts. `keep` is what the next post must be
    about: nothing it names rests."""
    window = _window(notes)
    kept = words(keep)
    found: list[str] = []
    for name in [x for n in window for x in (n.driver, n.place) if x.strip()]:
        if any(alike(name, f) for f in found) or words(name) & kept:
            continue
        led = sum(alike(name, n.driver) or alike(name, n.place) for n in window)
        if led >= LED_MOST:
            found.append(name)
    if (
        topic.strip()
        and not words(topic) & kept
        and sum(n.on_topic for n in window) >= LED_MOST
        and not any(alike(topic, f) for f in found)
    ):
        found.append(topic)
    return tuple(found)


def always_there(
    notes: Sequence[PostNote], cast: Sequence[str], keep: str = ""
) -> tuple[str, ...]:
    """The people of the season who are in too many of the last posts, the most seen first.
    One of the cast is always free: an episode needs someone of the season."""
    window, kept = _window(notes), words(keep)
    seen = {
        name: sum(any(alike(name, p) for p in n.people) for n in window)
        for name in cast
        if not words(name) & kept
    }
    often = sorted(
        (n for n, count in seen.items() if count >= SEEN_MOST), key=lambda n: -seen[n]
    )
    return tuple(often[: max(0, len(cast) - 1)])


def leads(plan: PostPlan, rest: Sequence[str], topic: str = "") -> list[str]:
    """What should rest and leads this plan all the same."""
    return [
        name
        for name in rest
        if alike(name, plan.driver)
        or alike(name, plan.place)
        or (name == topic and about_topic(plan, topic))
    ]


def touches(people: Sequence[str], cast: Sequence[str]) -> bool:
    """Whether someone of the season is among these people."""
    return any(alike(p, c) for p in people for c in cast)


def may_leave(notes: Sequence[PostNote], cast: Sequence[str]) -> bool:
    """Whether the next post may be beside the season: none of the last ones was."""
    return all(
        touches((*n.people, n.driver), cast) for n in notes[-(ASIDE_EVERY - 1) :]
    )


def tired_events(notes: Sequence[PostNote]) -> tuple[EventType, ...]:
    """The sorts of event the next post should not be."""
    window = _window(notes)
    kinds: list[EventType] = []
    for note in window:
        event = note.event
        if not event or event == "quiet" or event in kinds:
            continue
        if sum(n.event == event for n in window) >= EVENT_MOST:
            kinds.append(event)
    if any(n.event == "quiet" for n in notes[-(QUIET_EVERY - 1) :]):
        kinds.append("quiet")
    return tuple(kinds)
