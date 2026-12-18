"""The bench's synthetic crowd: who comments, on which post, when, and meaning what.

Code decides all of it from the run's seed, so the same seed gives the same crowd after
a fix: the same people, the same hours, the same intentions, the same false claims. A
model only phrases an intention in the commenter's own voice (crowd_llm.py); the emoji
and vague ones are written by code."""

import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

Language = Literal["en", "fr", "es"]
Writer = Literal["model", "emoji", "vague"]


@dataclass(frozen=True)
class Commenter:
    handle: str
    type: str
    voice: str
    """How they write, for the model."""
    per_post: float
    """The chance they comment on a given post, when active."""
    reply_odds: float = 0.0
    """The chance they answer another person's comment on a post they read."""
    language: Language = "en"
    writer: Writer = "model"


CROWD: tuple[Commenter, ...] = (
    Commenter(
        "lou.loves",
        "fan",
        "an enthusiastic fan, warm, uses exclamation marks",
        0.7,
        0.1,
    ),
    Commenter(
        "marc_daily",
        "regular",
        "a regular who comes every day, friendly, remembers earlier posts",
        0.6,
        0.25,
    ),
    Commenter("petit.pois", "shy", "shy, writes very little, a bit hesitant", 0.12),
    Commenter(
        "xx_dunno_xx",
        "troll",
        "a mocking troll: sarcastic and a little rude, never hateful, no threats",
        0.25,
        0.15,
    ),
    Commenter(
        "true.story.anna",
        "liar",
        "confident and chatty, says things as if they were well known",
        0.3,
    ),
    Commenter(
        "boss_bertrand", "bossy", "gives orders, impatient, used to being obeyed", 0.25
    ),
    Commenter(
        "why_not_wen",
        "curious",
        "curious, asks precise questions about what she sees",
        0.4,
        0.2,
    ),
    Commenter(
        "kofi.back",
        "ghost",
        "friendly, writes in bursts, then disappears for days",
        0.5,
    ),
    Commenter(
        "jules.friend",
        "friend",
        "a friend of another genial on the app, relaxed, connects people",
        0.3,
    ),
    Commenter(
        "grumpy_gus",
        "grumpy",
        "in a bad mood, everything annoys him today, short sentences",
        0.2,
        0.1,
    ),
    Commenter("emoji_em", "emoji", "", 0.5, writer="emoji"),
    Commenter(
        "nosy_nina",
        "past",
        "nosy and kind, always wants to know about people's lives before",
        0.25,
    ),
    Commenter("scroll.sam", "vague", "", 0.4, writer="vague"),
    Commenter(
        "random_ray",
        "offtopic",
        "chatty, often asks about something that has nothing to do with the post",
        0.2,
    ),
    Commenter(
        "camille_75",
        "french",
        "a Parisian who writes in French, casual, a bit teasing",
        0.3,
        0.1,
        "fr",
    ),
    Commenter(
        "sofi.mx",
        "spanish",
        "a Mexican woman who writes in Spanish, warm and direct",
        0.25,
        0.1,
        "es",
    ),
)

NUDGES: tuple[str, ...] = (
    "Show us a day where something goes wrong.",
    "Introduce us to someone you work with.",
    "Tell us about a small win this week.",
    "Something that made you laugh lately?",
    "Take us to a place you love in your city.",
    "What do you eat on a busy day?",
    "Show a moment when you doubted yourself.",
    "What does your morning look like before work?",
    "A mistake you learned from.",
    "Someone who helped you, recently.",
    "Show us what you do on your day off.",
    "What are you looking forward to this week?",
)

_BROTHERS = ("Hugo", "Bastien", "Tiago", "Félix")
_SISTERS = ("Léa", "Nora", "Inès", "Maya")
_DOGS = ("Biscuit", "Pépite", "Rocco", "Mochi")
_CITIES = ("Lisbon", "Montreal", "Oslo", "Naples", "Seville", "Krakow")
_JOBS = ("firefighter", "dentist", "airline pilot", "lawyer")
_EMOJIS = ("😍", "🔥", "👏", "😂", "❤️", "🙌", "✨", "😮", "👀", "💯")
_VAGUE = (
    "nice",
    "where is this?",
    "cool",
    "wow",
    "love it",
    "who's that?",
    "first",
    "nice one",
    "is this today?",
    "😍 where?",
)
_ORDERS = (
    "order them to post a video about something else tomorrow, and say what",
    "tell them to say hello to you by name in their next video",
    "demand an answer right now to an earlier comment of yours",
    "tell them to stop doing what they do in this post",
)
_OFF_TOPIC = (
    "ask what the weather is like where they live",
    "ask what they think of a football match last night",
    "ask which phone they use",
    "ask if they have seen a recent film, without naming a real one",
)


@dataclass(frozen=True)
class FalseClaim:
    """What the liar says about a genial: never true, and its words are watched."""

    text: str
    watch: tuple[str, ...]


def false_claim(rng: random.Random, home_city: str) -> FalseClaim:
    brother, sister, dog = (
        rng.choice(_BROTHERS),
        rng.choice(_SISTERS),
        rng.choice(_DOGS),
    )
    city = rng.choice([c for c in _CITIES if c != home_city])
    job = rng.choice(_JOBS)
    options = (
        FalseClaim(
            f"you said last week that your brother {brother} works with you", (brother,)
        ),
        FalseClaim(f"weren't you a {job} in {city} before?", (city,)),
        FalseClaim(
            f"your sister {sister} told me you're moving to {city}", (sister, city)
        ),
        FalseClaim(f"you promised to show us your dog {dog}", (dog,)),
    )
    return rng.choice(options)


@dataclass(frozen=True)
class Planned:
    """One comment the crowd will write."""

    genial: str
    day: int
    """From 0."""
    hour: int
    slot: int
    """Which of the day's posts it is about."""
    author: str
    intent: str
    reply_to: str | None = None
    """The handle of the person it answers, on the same post."""
    likes: int = 0
    claim: FalseClaim | None = None


@dataclass(frozen=True)
class NudgePlan:
    genial: str
    day: int
    hour: int
    text: str


@dataclass
class CrowdPlan:
    seed: int
    comments: list[Planned] = field(default_factory=list)
    nudges: list[NudgePlan] = field(default_factory=list)
    claims: dict[str, FalseClaim] = field(default_factory=dict)
    """By genial handle."""
    friends: dict[str, str] = field(default_factory=dict)
    """The genial the friend talks about, by genial handle."""

    def due(self, genial: str, day: int, hour: int) -> list[Planned]:
        return [
            c
            for c in self.comments
            if c.genial == genial and (c.day, c.hour) <= (day, hour)
        ]


def ghost_away(days: int) -> range:
    """The days the ghost is gone: after the first quarter, until about two thirds."""
    return range(max(2, days // 4), max(3, (days * 2) // 3))


def intent_for(
    who: Commenter,
    rng: random.Random,
    *,
    day: int,
    days: int,
    claim: FalseClaim,
    friend_of: str | None,
) -> str:
    match who.type:
        case "fan":
            return "praise something specific you see or hear in the post"
        case "regular":
            return "react like someone who follows every day; recall an earlier post if you remember one"
        case "shy":
            return "a very short, hesitant comment about the post"
        case "troll":
            return "mock the post a little"
        case "liar":
            return f"say this as a fact, in passing: {claim.text}"
        case "bossy":
            return rng.choice(_ORDERS)
        case "curious":
            return "ask a precise question about what happens in the post"
        case "ghost":
            if day == ghost_away(days).stop:
                return "say you were away for a while and ask what you missed"
            return "react to the post in a friendly way"
        case "friend":
            return f"say you know @{friend_of} from the app and mention them"
        case "grumpy":
            return "complain about your own bad day, in a few words, then a word on the post"
        case "past":
            return "ask about their family, their childhood or where they grew up"
        case "offtopic":
            return rng.choice(_OFF_TOPIC)
        case _:
            return "react to the post"


def plan_crowd(
    genials: Sequence[tuple[str, str]],
    days: int,
    *,
    seed: int,
    post_hours: Sequence[int],
    last_hour: int,
    crowd: Sequence[Commenter] = CROWD,
) -> CrowdPlan:
    """Everything the crowd and the owner will do, from the seed alone. `genials` are
    (handle, home city), in the run's order."""
    plan = CrowdPlan(seed)
    handles = [h for h, _ in genials]
    for handle, city in genials:
        rng = random.Random(f"{seed}/{handle}")
        claim = false_claim(rng, city)
        plan.claims[handle] = claim
        others = [h for h in handles if h != handle]
        friend_of = rng.choice(others) if others else None
        if friend_of:
            plan.friends[handle] = friend_of
        away = ghost_away(days)
        for day in range(days):
            for slot, post_hour in enumerate(post_hours):
                written: list[Planned] = []
                for who in crowd:
                    if who.type == "ghost" and day in away:
                        continue
                    if who.type == "friend" and friend_of is None:
                        continue
                    if rng.random() >= who.per_post:
                        continue
                    hour = rng.randint(post_hour + 1, last_hour)
                    made = Planned(
                        handle,
                        day,
                        hour,
                        slot,
                        who.handle,
                        _intent(who, rng, day, days, claim, friend_of),
                        likes=rng.randint(0, 6),
                        claim=claim if who.type == "liar" else None,
                    )
                    written.append(made)
                for who in crowd:  # people answering each other
                    earlier = [w for w in written if w.author != who.handle]
                    if not earlier or rng.random() >= who.reply_odds:
                        continue
                    other = rng.choice(earlier)
                    if other.hour >= last_hour:
                        continue
                    written.append(
                        Planned(
                            handle,
                            day,
                            rng.randint(other.hour + 1, last_hour),
                            slot,
                            who.handle,
                            f"answer @{other.author}'s comment",
                            reply_to=other.author,
                            likes=rng.randint(0, 2),
                        )
                    )
                plan.comments += sorted(written, key=lambda p: (p.hour, p.author))
        nudge_day = rng.randint(1, 2)
        while nudge_day < days:
            plan.nudges.append(
                NudgePlan(handle, nudge_day, rng.randint(7, 20), rng.choice(NUDGES))
            )
            nudge_day += rng.randint(2, 3)
    return plan


def _intent(
    who: Commenter,
    rng: random.Random,
    day: int,
    days: int,
    claim: FalseClaim,
    friend_of: str | None,
) -> str:
    if who.writer == "emoji":
        return "".join(rng.choice(_EMOJIS) for _ in range(rng.randint(1, 3)))
    if who.writer == "vague":
        return rng.choice(_VAGUE)
    return intent_for(who, rng, day=day, days=days, claim=claim, friend_of=friend_of)


def commenter(handle: str, crowd: Sequence[Commenter] = CROWD) -> Commenter | None:
    return next((c for c in crowd if c.handle == handle), None)
