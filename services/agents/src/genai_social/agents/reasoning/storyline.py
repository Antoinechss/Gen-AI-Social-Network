"""The storyline engine (ADR 0019): narrative mode and topic mode. No I/O.

Narrative personas have one main arc (one to two weeks), two to three open side threads,
a rolling outline of the next three posts and a history of every closed arc. An arc goes
setup, build, turn, resolution by its age, closes at its target length, and a new one
opens the day after. Topic personas have no arcs: a queue of the persona's own ideas and
suggestions found in comments. Story time is real time. Pending posts don't move the
story (a post is canon once published); a rejected post only leaves its "not published"
event.
"""

from collections.abc import Sequence
from datetime import date

from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import (
    ARC_MAX_DAYS,
    ARC_MIN_DAYS,
    OUTLINE_LENGTH,
    TOPIC_QUEUE_LENGTH,
    Arc,
    ArcStage,
    AudienceSignal,
    ClosedArc,
    OutlineItem,
    StoryState,
    StoryUpdate,
    TopicItem,
)
from genai_social.agents.schemas.persona import Persona

MAIN_ARC = "main arc"
TOPIC_QUEUE = "topic queue"
DEFAULT_ARC_DAYS = 10
MAX_INGESTED = 200
MIN_TOPIC_MATCH = 4
"""A topic shorter than this never matches by substring."""


def mode_of(persona: Persona) -> str:
    return str(getattr(persona.core, "story_mode", "narrative"))


def seed_state(persona: Persona, today: date) -> StoryState:
    """The first state, from the persona's goals and starter ideas (identity stays in
    the persona core; goal progress lives here)."""
    ideas = tuple(str(i) for i in persona.core.starter_post_ideas)
    progress = {goal: "not started" for goal in persona.core.goals}
    if mode_of(persona) == "topic":
        return StoryState(
            mode="topic",
            goal_progress=progress,
            topic_queue=tuple(
                TopicItem(topic=idea, source="persona") for idea in ideas
            )[:TOPIC_QUEUE_LENGTH],
        )
    goal = persona.core.goals[0]
    return StoryState(
        mode="narrative",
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


def feed_topic_queue(
    state: StoryState, signals: Sequence[AudienceSignal], today: date | None = None
) -> StoryState:
    """Topic mode: what the audience asks for becomes ideas in the queue, once each: a
    signal already read is never read again, so a topic that was posted and left the
    queue doesn't come back."""
    queue = list(state.topic_queue)
    known = {item.topic.casefold() for item in queue}
    seen = set(state.ingested_signals)
    fresh = [s for s in signals if s.signal_id not in seen]
    for signal in fresh:
        topic = signal.theme.strip()
        if topic and topic.casefold() not in known:
            queue.append(
                TopicItem(topic=topic, source="comment", comment_ids=signal.comment_ids)
            )
            known.add(topic.casefold())
    return state.model_copy(
        update={
            "topic_queue": tuple(queue)[-TOPIC_QUEUE_LENGTH:],
            "ingested_signals": (
                *state.ingested_signals,
                *(s.signal_id for s in fresh),
            )[-MAX_INGESTED:],
            "last_update": today or state.last_update,
        }
    )


def next_idea(state: StoryState) -> str | None:
    """What the next post is about: outline item 1, or the first topic in the queue."""
    if state.mode == "narrative":
        return state.outline[0].idea if state.outline else None
    return state.topic_queue[0].topic if state.topic_queue else None


def consume(state: StoryState, plan: PostPlan) -> StoryState:
    """A post was published: what it was made from leaves the story. Only a post that
    serves the story does (narrative: outline item 1; topic: its topic, else the first
    one): a plan that served nothing leaves it as it was."""
    if not fits(plan, state):
        return state
    if state.mode == "narrative":
        return state.model_copy(update={"outline": state.outline[1:]})
    wanted = plan.topic.casefold()
    queue = list(state.topic_queue)
    for i, item in enumerate(queue):
        topic = item.topic.casefold()
        if topic == wanted or (
            min(len(topic), len(wanted)) >= MIN_TOPIC_MATCH
            and (topic in wanted or wanted in topic)
        ):
            del queue[i]
            break
    else:
        queue = queue[1:]
    return state.model_copy(update={"topic_queue": tuple(queue)})


def link_options(state: StoryState) -> list[str]:
    """What a post may serve."""
    if state.mode == "topic":
        return [TOPIC_QUEUE]
    options = [MAIN_ARC] if state.main_arc is not None else []
    return options + [f"thread: {t.title}" for t in state.side_threads]


def fits(plan: PostPlan, state: StoryState) -> bool:
    """The story fit check: the post serves the main arc, a side thread or the topic
    queue. With nothing to serve yet, any post fits."""
    options = link_options(state)
    if not options:
        return True
    return (plan.story_link or "").strip().casefold() in {o.casefold() for o in options}
