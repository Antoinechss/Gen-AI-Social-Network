"""The storyline engine (ADR 0019, 0028). No I/O.

Every persona has one main arc (one to two weeks), two to three open side threads, a
rolling outline of the next three posts and a history of every closed arc. An arc goes
setup, build, turn, resolution by its age, closes at its target length, and a new one
opens the day after. Story time is real time. Pending posts don't move the story (a post
is canon once published); a rejected post only leaves its "not published" event.
"""

from collections.abc import Sequence
from datetime import date, timedelta

from genai_social.agents.reasoning.novelty import repeats, words
from genai_social.agents.reasoning.overuse import WINDOW
from genai_social.agents.reasoning.own_life import make_note
from genai_social.agents.reasoning.repetition import POSTS_COUNTED
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import (
    ARC_MAX_DAYS,
    ARC_MIN_DAYS,
    LOOKED_BACK,
    MAX_SIDE_THREADS,
    OUTLINE_LENGTH,
    Arc,
    ArcStage,
    ClosedArc,
    FollowUp,
    LifeReview,
    OutlineItem,
    StoryState,
    StoryUpdate,
    Thread,
)
from genai_social.agents.schemas.persona import Persona

MAIN_ARC = "main arc"
SIMPLE_STORY = (
    "Keep it simple, from daily life: one clear event with people in it, which a stranger "
    "scrolling past understands in 3 seconds: who is there and what happens. Obscure is "
    "not welcome: nothing that needs explaining, no mystery, and no object or technical "
    "problem without people reacting to it."
)
"""What every post must be (ADR 0050, 0055). No examples: models copy them into every post."""
VAGUE = (
    "whether it works out",
    "whether it works",
    "whether or not it works",
    "what happens next",
    "will it work",
    "see what happens",
    "how it goes",
    "it comes to a close",
)
"""Stakes that say nothing: an arc's stakes must name what is won or lost."""
MIN_STAKES_WORDS = 8
MIN_TITLE_WORDS = 2


def vague_problem(title: str, stakes: str) -> str | None:
    """Why an arc's title or stakes are too vague, or None. Concrete stakes name what
    is won or lost, and who or what stands in the way."""
    lowered = stakes.casefold()
    if any(v in lowered for v in VAGUE) or len(stakes.split()) < MIN_STAKES_WORDS:
        return (
            "the stakes are vague: say exactly what is won or lost (money, a person, a "
            "place, a deadline, a reputation) and what stands in the way"
        )
    if len(title.split()) < MIN_TITLE_WORDS or title.casefold().startswith(
        "working towards"
    ):
        return "the title is generic: name the specific thing this arc is about"
    return None


def arc_is_vague(arc: Arc | None) -> bool:
    return arc is not None and vague_problem(arc.title, arc.stakes) is not None


def drop_published(
    outline: Sequence[OutlineItem], published: Sequence[str]
) -> tuple[OutlineItem, ...]:
    """The outline without the beats that were already published. Never empties it: if
    every item is a repeat the model's own outline stays, and the post planner checks
    each post again."""
    fresh = tuple(i for i in outline if repeats(i.idea, published, REPEAT_BEAT) is None)
    return fresh or tuple(outline)


DEFAULT_ARC_DAYS = 10
REPEAT_BEAT = 0.5
"""Word overlap from which an outline idea is a beat that was already published."""


def seed_state(persona: Persona, today: date) -> StoryState:
    """The first state, from the persona's goals and starter ideas (identity stays in
    the persona core; goal progress lives here)."""
    ideas = tuple(str(i) for i in persona.core.starter_post_ideas)
    progress = {goal: "not started" for goal in persona.core.goals}
    goal = persona.core.goals[0]
    return StoryState(
        main_arc=Arc(
            title=goal[:80],
            premise=f"Working towards: {goal}",
            stakes=(
                f"It matters to them whether this happens, and it will take real time "
                f"and effort, with other people involved: {goal[:100]}"
            ),
            target_days=DEFAULT_ARC_DAYS,
            stage="setup",
            started_on=today,
        ),
        outline=tuple(OutlineItem(idea=idea) for idea in ideas[:OUTLINE_LENGTH]),
        goal_progress=progress,
    )


def arc_age(arc: Arc, today: date) -> int:
    return (today - arc.started_on).days


def stage_for(arc: Arc, today: date) -> ArcStage:
    done = arc_age(arc, today) / arc.target_days
    if done < 0.15:
        return "setup"
    if done < 0.6:
        return "build"
    if done < 0.85:
        return "turn"
    return "resolution"


def closes_today(state: StoryState, today: date) -> bool:
    arc = state.main_arc
    return arc is not None and arc_age(arc, today) >= arc.target_days


def last_closed_on(state: StoryState) -> date | None:
    return state.arc_history[-1].closed_on if state.arc_history else None


def apply_update(state: StoryState, update: StoryUpdate, today: date) -> StoryState:
    """Today's state, from yesterday's and the model's update. The lifecycle is code:
    the stage follows the arc's age, an arc closes at its target, a new one opens the
    day after (never the same day), and the history keeps every closed arc."""
    arc, history = state.main_arc, state.arc_history
    if arc is not None and closes_today(state, today):
        history = (
            *history,
            ClosedArc(
                title=arc.title,
                summary=update.arc_summary or f"{arc.title}: it ran its course.",
                ending=update.arc_ending or "It came to a close.",
                closed_on=today,
            ),
        )
        arc = None
    elif arc is not None:
        arc = arc.model_copy(update={"stage": stage_for(arc, today)})
        if arc_is_vague(arc) and update.arc_rewrite is not None:
            # Same dates and stage: only what the arc says about itself is rewritten.
            arc = arc.model_copy(
                update={
                    "title": update.arc_rewrite.title,
                    "premise": update.arc_rewrite.premise,
                    "stakes": update.arc_rewrite.stakes,
                }
            )
    closed = history[-1].closed_on if history else None
    if arc is None and update.new_arc is not None and closed != today:
        draft = update.new_arc
        arc = Arc(
            title=draft.title,
            premise=draft.premise,
            stakes=draft.stakes,
            target_days=min(max(draft.target_days, ARC_MIN_DAYS), ARC_MAX_DAYS),
            stage="setup",
            started_on=today,
        )
    return state.model_copy(
        update={
            "last_update": today,
            "main_arc": arc,
            "arc_history": history,
            "side_threads": update.side_threads,
            "outline": update.outline,
            "goal_progress": {**state.goal_progress, **update.goal_progress},
            # No new place: still where it was.
            "place": update.place or state.place,
            "place_country": (
                update.place_country if update.place else state.place_country
            ),
            "public_status": update.public_status,
        }
    )


def needs_new_arc(state: StoryState, today: date) -> bool:
    """No main arc, and it didn't just close today: ask the model for the next one."""
    return state.main_arc is None and last_closed_on(state) != today


def next_idea(state: StoryState) -> str | None:
    """What the next post is about: outline item 1."""
    return state.outline[0].idea if state.outline else None


def consume(state: StoryState, plan: PostPlan) -> StoryState:
    """A post was published: outline item 1 leaves the story. Only a post that serves
    the story does: a plan that served nothing leaves it as it was."""
    if not fits(plan, state):
        return state
    return state.model_copy(update={"outline": state.outline[1:]})


FOLLOW_UP = "follow-up: "
"""How a plan's story_link names the follow-up it comes back to. Code writes it."""
MAX_FOLLOW_UPS = 3
MAX_RETURNS = 2
"""The second post that comes back to something is its ending."""
RETURN_EVERY_DAYS = 2
"""So that the next post about it comes within 3 days."""


def due_follow_up(state: StoryState, today: date) -> FollowUp | None:
    """The follow-up the next post must come back to, oldest first: from the day after it
    appeared, then every other day until it has an ending."""
    due = [
        f
        for f in state.follow_ups
        if (today - f.last_on).days >= (RETURN_EVERY_DAYS if f.returns else 1)
    ]
    return min(due, key=lambda f: f.last_on) if due else None


MAIN_EVERY = 3
"""At least one published post in this many serves the main arc."""


def main_due(state: StoryState) -> bool:
    """The next post must serve the main arc: the latest ones didn't."""
    return state.main_arc is not None and state.since_main >= MAIN_EVERY - 1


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


def published(
    state: StoryState,
    plan: PostPlan,
    today: date,
    *,
    nudged: bool,
    shown: tuple[str, ...] = (),
    said: str = "",
) -> StoryState:
    """The story once a post is out: a return moves (or ends) its follow-up, a post that
    followed a nudge opens one, and any other post uses up what it served."""
    link = (plan.story_link or "").strip()
    recent = (*state.recent_features, shown)[-WINDOW:]
    since = 0 if link.casefold() == MAIN_ARC else state.since_main + 1
    lines = (*state.recent_lines, said)[-POSTS_COUNTED:]
    looked = (*state.recent_posts, make_note(plan))[-LOOKED_BACK:]
    state = state.model_copy(
        update={
            "recent_features": recent,
            "recent_lines": lines,
            "recent_posts": looked,
            "since_main": since,
        }
    )
    if link.startswith(FOLLOW_UP):
        title = link.removeprefix(FOLLOW_UP)
        kept = []
        for f in state.follow_ups:
            if f.title != title:
                kept.append(f)
            elif not plan.ends_thread and f.returns + 1 < MAX_RETURNS:
                kept.append(
                    f.model_copy(update={"returns": f.returns + 1, "last_on": today})
                )
        return state.model_copy(update={"follow_ups": tuple(kept)})
    if nudged:
        new = FollowUp(
            title=plan.topic[:200], note=plan.angle, opened_on=today, last_on=today
        )
        others = tuple(f for f in state.follow_ups if f.title != new.title)
        return state.model_copy(update={"follow_ups": (*others, new)[-MAX_FOLLOW_UPS:]})
    return consume(state, plan)


def link_options(state: StoryState) -> list[str]:
    """What a post may serve."""
    options = [MAIN_ARC] if state.main_arc is not None else []
    return options + [f"thread: {t.title}" for t in state.side_threads]


def fits(plan: PostPlan, state: StoryState) -> bool:
    """The story fit check: the post serves the main arc or a side thread. With
    nothing to serve yet, any post fits."""
    options = link_options(state)
    if not options:
        return True
    return (plan.story_link or "").strip().casefold() in {o.casefold() for o in options}


# --- Video days (ADR 0028) ---

VIDEOS_PER_WEEK = 2
VIDEOS_PER_DAY = 2
"""Across every persona."""
FIRST_VIDEO_DUE = 2
SECOND_VIDEO_DUE = 4
"""Weekdays (Monday is 0) from which a persona asks for a video whatever its story: so
that the week's videos still fit, two a day across five personas."""


def key_beat(state: StoryState | None, today: date) -> bool:
    """A moment worth a video: the arc opens, turns or resolves."""
    arc = state.main_arc if state else None
    if arc is None:
        return False
    return arc.started_on == today or stage_for(arc, today) in ("turn", "resolution")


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
    return yesterday not in videos_this_week and key_beat(state, today)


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
