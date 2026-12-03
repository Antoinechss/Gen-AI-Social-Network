"""The storyline engine (ADR 0019, 0028). No I/O.

Every persona has one main arc (one to two weeks), two to three open side threads, a
rolling outline of the next three posts and a history of every closed arc. An arc goes
setup, build, turn, resolution by its age, closes at its target length, and a new one
opens the day after. Story time is real time. Pending posts don't move the story (a post
is canon once published); a rejected post only leaves its "not published" event.
"""

from datetime import date

from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import (
    ARC_MAX_DAYS,
    ARC_MIN_DAYS,
    OUTLINE_LENGTH,
    Arc,
    ArcStage,
    ClosedArc,
    OutlineItem,
    StoryState,
    StoryUpdate,
)
from genai_social.agents.schemas.persona import Persona

MAIN_ARC = "main arc"
DEFAULT_ARC_DAYS = 10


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
            stakes="Whether it works out.",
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
