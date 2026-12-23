"""The storyline engine (ADR 0063). No I/O.

A genial lives in seasons: a goal, what stands in the way, a few people who want something
else, and three to five turns. A turn has happened once a published post played it, never
because days went by. The last one closes the season, and the next season is written from
what it left behind. Between turns, each post is an episode: something changes, something
stays open. The model writes all of it; code counts, and keeps what was published.
Pending and rejected posts never move the story (a post is canon once published).
"""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Any

from genai_social.agents.reasoning.novelty import overlap, repeats, words
from genai_social.agents.reasoning.overuse import WINDOW
from genai_social.agents.reasoning.own_life import make_note
from genai_social.agents.reasoning.repetition import POSTS_COUNTED
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import (
    AMBITION_AREAS,
    LOOKED_BACK,
    MAX_CAST,
    MAX_QUESTIONS,
    MAX_SIDE_THREADS,
    MAX_SITUATION,
    MAX_TURNS,
    OUTLINE_LENGTH,
    Arc,
    ArcStage,
    CastMember,
    CastUpdate,
    ClosedArc,
    LifeReview,
    OpenQuestion,
    OutlineItem,
    SeasonDraft,
    StoryState,
    StoryUpdate,
    Thread,
    Turn,
    TurnDraft,
)
from genai_social.agents.schemas.persona import Persona

MAIN_ARC = "main arc"
SIMPLE_STORY = (
    "One clear event with people in it: a stranger scrolling past understands in 3 seconds "
    "who is there and what happens. What it leads to can stay open. Nothing that needs "
    "explaining, and no object or technical problem without people reacting to it."
)
"""What every post must be (ADR 0050, 0063). No examples: models copy them into every post."""
TURN_EVERY = 3
"""A turn of the season comes at the latest every this many published posts."""
SPARSE_DAYS = 2.0
"""Days between posts from which every post is a turn: 3 posts a week or fewer."""
QUESTION_WAIT = 4
"""Published posts after which an open question gets its answer."""
MISSING_POSTS = 8
"""Published posts after which someone in the story comes back, or leaves it."""
VAGUE = (
    "whether it works",
    "whether or not it works",
    "what happens next",
    "will it work",
    "see what happens",
    "how it goes",
    "it comes to a close",
)
"""Stakes that say nothing: they must name what is lost."""
TURNS_ON_TOPIC = 2
"""Turns of a season that may be about its own subject: one post in 3 is a turn, so more
would make it a third of the feed (ADR 0067, 0069)."""
MIN_STAKES_WORDS = 6
COPIED = 0.7
"""Word overlap from which a season's goal is a goal of the character file said again."""
SAME_ASKED = 0.75
"""Word overlap from which two open questions are one."""
REPEAT_BEAT = 0.5
"""Word overlap from which an outline idea is a beat that was already published."""


def seed_state(persona: Persona) -> StoryState:
    """Before the first season: only the first ideas. The season is written from them
    before the first post."""
    ideas = tuple(str(i) for i in persona.core.starter_post_ideas)
    return StoryState(
        outline=tuple(OutlineItem(idea=idea) for idea in ideas[:OUTLINE_LENGTH])
    )


# --- The season ---


def needs_season(state: StoryState) -> bool:
    """No season, one from before seasons (it has no turns), or one that a change of
    situation overtook: the genial writes the next before it posts."""
    arc = state.main_arc
    return arc is None or not arc.turns or state.bent


def next_turn(state: StoryState) -> Turn | None:
    turns = state.main_arc.turns if state.main_arc else ()
    return next((t for t in turns if t.played_on is None), None)


def turn_due(state: StoryState, sparse: bool = False) -> bool:
    """Whether the next post plays the next turn."""
    if next_turn(state) is None:
        return False
    return sparse or state.since_turn >= TURN_EVERY - 1


def is_sparse(published_at: Sequence[datetime]) -> bool:
    """Whether the latest posts are so far apart that each one must be a turn."""
    latest = sorted(published_at)[-4:]
    if len(latest) < 2:
        return False
    gap = (latest[-1] - latest[0]) / (len(latest) - 1)
    return gap >= timedelta(days=SPARSE_DAYS)


def stage_of(turns: Sequence[Turn]) -> ArcStage:
    """Where a season is, from the turns that were published."""
    played = sum(t.played_on is not None for t in turns)
    left = len(turns) - played
    if played == 0:
        return "setup"
    return "resolution" if left == 0 else "turn" if left == 1 else "build"


def season_problems(
    draft: SeasonDraft, persona: Persona, taken: Sequence[str] = ()
) -> list[str]:
    """Why a season should be written again, once. `taken` is other genials' names."""
    problems: list[str] = []
    if both := [
        c.name for c in draft.cast if any(same_person(c.name, t) for t in taken)
    ]:
        problems.append(f"{', '.join(both)} is another genial's name: choose another")
    if any(overlap(draft.goal, goal) >= COPIED for goal in persona.core.goals):
        problems.append(
            "the goal only says again a goal of your character file: that is your "
            "background. Want something new, that you could fail at within weeks"
        )
    stakes = draft.stakes.casefold()
    if len(stakes.split()) < MIN_STAKES_WORDS or any(v in stakes for v in VAGUE):
        problems.append("the stakes are vague: name exactly what you lose")
    events = [t.event for t in draft.turns]
    if "quiet" in events:
        problems.append("a turn is quiet: in every turn something changes")
    if any(a == b for a, b in pairwise(events)):
        problems.append("two turns in a row are the same sort of event: mix them")
    if len(set(events)) < min(3, len(events)):
        problems.append("the turns are nearly all the same sort of event: mix them")
    subject = words(draft.topic)
    same = [t for t in draft.turns if subject and subject & words(t.what)]
    if len(same) > TURNS_ON_TOPIC:
        problems.append(
            f"{len(same)} turns are about {draft.topic!r}: each turn is about another "
            f"person, place or thing, and {TURNS_ON_TOPIC} at most is about that"
        )
    if none := [
        a for a in AMBITION_AREAS if a not in {x.area for x in draft.ambitions}
    ]:
        problems.append(
            f"no ambition for {' and '.join(none)}: your file doesn't have to say it, you do"
        )
    if not draft.second.strip():
        problems.append("nothing goes on in your private life: second is empty")
    return problems


def _turns(drafts: Sequence[TurnDraft]) -> tuple[Turn, ...]:
    return tuple(Turn(what=t.what, event=t.event) for t in drafts)


def close_season(state: StoryState, today: date, ending: str = "") -> StoryState:
    """The season joins the history, told by what its published turns changed."""
    arc = state.main_arc
    if arc is None:
        return state
    told = [t.told or t.what for t in arc.turns if t.played_on is not None]
    closed = ClosedArc(
        title=arc.title,
        summary=" ".join(told) or arc.premise,
        ending=ending or (told[-1] if told else "It stopped before anything changed."),
        closed_on=today,
    )
    return state.model_copy(
        update={
            "main_arc": None,
            "arc_history": (*state.arc_history, closed),
            "outline": (),
        }
    )


def open_season(state: StoryState, draft: SeasonDraft, today: date) -> StoryState:
    """The season the genial wrote. One it replaces (a change of situation, or one from
    before seasons) joins the history first, if anything happened in it."""
    if state.main_arc is not None:
        last = state.situation[-1] if state.bent and state.situation else ""
        state = close_season(state, today, last)
    people = [
        CastUpdate(name=c.name, link=c.link, want=c.want, flaw=c.flaw)
        for c in draft.cast
    ]
    return state.model_copy(
        update={
            "main_arc": Arc(
                title=draft.title,
                premise=draft.goal,
                obstacle=draft.obstacle,
                stakes=draft.stakes,
                topic=draft.topic,
                format_line=draft.format_line,
                turns=_turns(draft.turns),
                stage="setup",
                started_on=today,
            ),
            "outline": tuple(OutlineItem(idea=e) for e in draft.episodes),
            "cast": merge_cast(state.cast, people),
            # Private life goes on beside the season, in no turn of it (ADR 0069), and so
            # does what the genial wants from its city (ADR 0071).
            "side_threads": (
                *state.side_threads,
                *(Thread(title=a.want) for a in draft.ambitions if a.area == "city"),
                *([Thread(title=draft.second.strip())] if draft.second.strip() else []),
            )[-MAX_SIDE_THREADS:],
            "since_turn": 0,
            "bent": False,
        }
    )


def same_person(a: str, b: str) -> bool:
    """By first name: "Dana" and "Dana Cole"."""
    first, second = a.split(), b.split()
    return bool(first and second) and first[0].casefold() == second[0].casefold()


def merge_cast(
    cast: Sequence[CastMember], updates: Sequence[CastUpdate]
) -> tuple[CastMember, ...]:
    """Who is in the story now. What an update leaves empty stays as it was, and nobody
    disappears by being left out: they have to leave. The least seen go past the limit."""
    people = list(cast)
    for update in updates:
        index = next(
            (i for i, p in enumerate(people) if same_person(p.name, update.name)), None
        )
        if update.left:
            if index is not None:
                people.pop(index)
            continue
        said = {
            k: v
            for k, v in update.model_dump(exclude={"name", "left"}).items()
            if v.strip()
        }
        if index is None:
            people.append(CastMember(name=update.name, **said))
        else:
            people[index] = people[index].model_copy(update=said)
    while len(people) > MAX_CAST:
        people.remove(max(people, key=lambda p: p.posts_since))
    return tuple(people)


def missing_people(state: StoryState) -> list[str]:
    return [p.name for p in state.cast if p.posts_since >= MISSING_POSTS]


# --- The daily update ---


def drop_published(
    outline: Sequence[OutlineItem], published: Sequence[str]
) -> tuple[OutlineItem, ...]:
    """The outline without the beats that were already published. Never empties it: if
    every item is a repeat the model's own outline stays, and the post planner checks
    each post again."""
    fresh = tuple(i for i in outline if repeats(i.idea, published, REPEAT_BEAT) is None)
    return fresh or tuple(outline)


def not_yet_happened(
    threads: tuple[Thread, ...],
    outline: tuple[OutlineItem, ...],
    topics: Sequence[str],
) -> tuple[Thread, ...]:
    """The side threads, without a note that tells an outline item as if it had
    happened (ADR 0053): what is only planned was never published."""
    told = frozenset().union(*(words(t) for t in topics))
    planned = [words(item.idea) - told for item in outline]
    return tuple(
        t.model_copy(update={"note": ""})
        if any(len(words(t.note) & idea) >= 2 for idea in planned)
        else t
        for t in threads
    )


def _rewritten(arc: Arc, drafts: Sequence[TurnDraft]) -> Arc:
    """The season with the turns still to come written again. What was published stays,
    and a season never grows past its length."""
    played = tuple(t for t in arc.turns if t.played_on is not None)
    new = _turns([d for d in drafts if d.event != "quiet"])[: MAX_TURNS - len(played)]
    if not new:
        return arc
    turns = (*played, *new)
    return arc.model_copy(update={"turns": turns, "stage": stage_of(turns)})


def apply_update(state: StoryState, update: StoryUpdate, today: date) -> StoryState:
    """Today's state, from yesterday's and the model's update. The model says what comes
    next and how people stand; only published posts move the season."""
    arc = state.main_arc
    if arc is not None and update.next_turns:
        arc = _rewritten(arc, update.next_turns)
    return state.model_copy(
        update={
            "last_update": today,
            "main_arc": arc,
            "cast": merge_cast(state.cast, update.cast),
            "side_threads": update.side_threads,
            "outline": update.outline,
            # No new place: still where it was.
            "place": update.place or state.place,
            "place_country": (
                update.place_country if update.place else state.place_country
            ),
            "public_status": update.public_status,
        }
    )


# --- The next post ---


def next_idea(state: StoryState, rest: Sequence[str] = ()) -> str | None:
    """The first planned idea that isn't about what has had its share (`rest`)."""
    return next(
        (
            item.idea
            for item in state.outline
            if not any(words(name) and words(name) <= words(item.idea) for name in rest)
        ),
        None,
    )


def due_question(state: StoryState) -> str | None:
    """The open question followers have waited for long enough."""
    waiting = [q for q in state.open_questions if q.posts_since >= QUESTION_WAIT]
    return waiting[0].question if waiting else None


def same_question(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold() or overlap(a, b) >= SAME_ASKED


def _questions(state: StoryState, plan: PostPlan) -> tuple[OpenQuestion, ...]:
    """The open questions after a post: what it answers goes, what it opens comes. Past
    the limit the oldest stay, as they are the next to be answered, and the newest."""
    kept = [
        q.model_copy(update={"posts_since": q.posts_since + 1})
        for q in state.open_questions
        if not (plan.answers.strip() and same_question(q.question, plan.answers))
    ]
    asked = plan.open_question.strip()
    if asked and not any(same_question(q.question, asked) for q in kept):
        kept = [*kept[: MAX_QUESTIONS - 1], OpenQuestion(question=asked)]
    return tuple(kept)


def _seen(state: StoryState, plan: PostPlan) -> tuple[CastMember, ...]:
    there = (*plan.people, plan.driver)
    return tuple(
        p.model_copy(
            update={
                "posts_since": 0
                if any(same_person(p.name, name) for name in there)
                else p.posts_since + 1
            }
        )
        for p in state.cast
    )


def _play(state: StoryState, plan: PostPlan, today: date) -> StoryState:
    """The next turn happened. The last one closes the season."""
    arc, turn = state.main_arc, next_turn(state)
    if arc is None or turn is None:
        return state
    told = plan.change.strip() or plan.topic
    turns = tuple(
        t.model_copy(update={"told": told, "played_on": today}) if t is turn else t
        for t in arc.turns
    )
    arc = arc.model_copy(update={"turns": turns, "stage": stage_of(turns)})
    # What was planned led up to this turn.
    state = state.model_copy(update={"main_arc": arc, "outline": (), "since_turn": 0})
    return close_season(state, today) if next_turn(state) is None else state


def published(
    state: StoryState,
    plan: PostPlan,
    today: date,
    *,
    shown: tuple[str, ...] = (),
    said: str = "",
) -> StoryState:
    """The story once a post is out: what it answered, opened and changed."""
    topic = state.main_arc.topic if state.main_arc else ""
    state = state.model_copy(
        update={
            "recent_features": (*state.recent_features, shown)[-WINDOW:],
            "recent_lines": (*state.recent_lines, said)[-POSTS_COUNTED:],
            "recent_posts": (*state.recent_posts, make_note(plan, topic))[
                -LOOKED_BACK:
            ],
            "open_questions": _questions(state, plan),
            "cast": _seen(state, plan),
            "since_turn": state.since_turn + 1,
            "told": state.told + 1,
            "outline": tuple(i for i in state.outline if i.idea != plan.outline_idea),
        }
    )
    if plan.plays_turn:
        state = _play(state, plan, today)
    if fact := plan.situation.strip():
        state = state.model_copy(
            update={"situation": (*state.situation, fact)[-MAX_SITUATION:]}
        )
        if plan.source in ("nudge", "idea", "world"):
            # It came from outside: what was planned no longer fits.
            state = state.model_copy(update={"bent": True, "outline": ()})
    return state


def link_options(state: StoryState) -> list[str]:
    """What a post may serve."""
    options = [MAIN_ARC] if state.main_arc is not None else []
    return options + [f"thread: {t.title}" for t in state.side_threads]


def fits(plan: PostPlan, state: StoryState) -> bool:
    """The story fit check: the post serves the season or a side thread. With
    nothing to serve yet, any post fits."""
    options = link_options(state)
    if not options:
        return True
    return (plan.story_link or "").strip().casefold() in {o.casefold() for o in options}


# --- What the genial reads of its story ---


def told_so_far(state: StoryState) -> dict[str, Any]:
    """What followers already know of the story: for the replies, which never give away what
    comes next, nor who hasn't appeared yet, nor what is thought of someone."""
    arc = state.main_arc
    happened = [t.told for t in arc.turns if t.told] if arc else []
    posts = " ".join([*state.recent_lines, *happened, *state.situation]).casefold()
    met = [p for p in state.cast if p.name.split()[0].casefold() in posts]
    told: dict[str, Any] = {
        "happened": happened,
        "your_goal": arc.premise if arc and happened else "",
        "your_life_now": list(state.situation),
        "people": [
            {k: v for k, v in (("name", p.name), ("link", p.link)) if v} for p in met
        ],
        "still_open": [q.question for q in state.open_questions],
    }
    return {k: v for k, v in told.items() if v}


def story_view(state: StoryState) -> dict[str, Any]:
    """The story as the genial reads it: what happened, what comes next, and nothing that
    only code counts. Turns after the next one stay out: they haven't happened."""
    arc = state.main_arc
    view: dict[str, Any] = {}
    if state.situation:
        view["what_changed_in_your_life"] = list(state.situation)
    if arc is not None:
        turn = next_turn(state)
        season = {
            "title": arc.title,
            "goal": arc.premise,
            "in_the_way": arc.obstacle,
            "what_you_lose": arc.stakes,
            "format": arc.format_line,
            "happened": [t.told for t in arc.turns if t.told],
            "next_turn_not_happened_yet": turn.what if turn else "",
        }
        view["season"] = {k: v for k, v in season.items() if v}
    if state.cast:
        view["people"] = [
            {k: v for k, v in p.model_dump(exclude={"posts_since"}).items() if v}
            for p in state.cast
        ]
    if state.open_questions:
        view["open_questions"] = [q.question for q in state.open_questions]
    if state.side_threads:
        view["beside_it"] = [
            f"{t.title}: {t.note}" if t.note else t.title for t in state.side_threads
        ]
    if state.arc_history:
        view["earlier"] = [f"{a.title}: {a.ending}" for a in state.arc_history[-3:]]
    if state.place:
        view["place"] = state.place
    return view


# --- Video days (ADR 0028) ---

VIDEOS_PER_WEEK = 2
VIDEOS_PER_DAY = 2
"""Across every persona."""
FIRST_VIDEO_DUE = 2
SECOND_VIDEO_DUE = 4
"""Weekdays (Monday is 0) from which a persona asks for a video whatever its story: so
that the week's videos still fit, two a day across five personas."""


def key_beat(state: StoryState | None) -> bool:
    """A moment worth a video: the next post plays a turn of the season."""
    return state is not None and turn_due(state)


def wants_video(
    state: StoryState | None, today: date, videos_this_week: Sequence[date]
) -> bool:
    """Whether the storyline engine asks for a video today. At most two days a week:
    key beats first (never on two days running), and from Wednesday and Friday on, the
    first and second one in any case."""
    done = len(videos_this_week)
    if done >= VIDEOS_PER_WEEK:
        return False
    day = today.weekday()
    if day >= SECOND_VIDEO_DUE or (done == 0 and day >= FIRST_VIDEO_DUE):
        return True
    yesterday = today - timedelta(days=1)
    return yesterday not in videos_this_week and key_beat(state)


# --- A look at its life as a whole (ADR 0055) ---

LIFE_REVIEW_DAYS = 7
"""How often the genial looks at its life: what is missing, who it hasn't seen, what it
wants to try."""


def life_review_due(state: StoryState, today: date) -> bool:
    """A week since the last look. A story that has never had one starts counting today."""
    last = state.life_review_on
    return last is not None and (today - last).days >= LIFE_REVIEW_DAYS


def apply_life_review(state: StoryState, review: LifeReview, today: date) -> StoryState:
    """Its answers become its own threads, and it may close old ones. Never more threads than
    a story holds: the newest stay."""
    closed = {title.casefold().strip() for title in review.close}
    kept = [t for t in state.side_threads if t.title.casefold().strip() not in closed]
    have = {t.title.casefold().strip() for t in kept}
    new = [t for t in review.new_threads if t.title.casefold().strip() not in have]
    threads = (*kept, *new)[-MAX_SIDE_THREADS:]
    return state.model_copy(update={"side_threads": threads, "life_review_on": today})
