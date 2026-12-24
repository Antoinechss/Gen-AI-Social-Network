"""What a bench run leaves: one JSON file the page, the scorecard, the judge and the
comparison read, so that none of them needs the run again."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from genai_social.agents.schemas.memory import StoryState
from tests.simulation.bench.sim import BenchSimulation, said
from tests.simulation.lab_run import Day


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GenialRecord(_Model):
    handle: str
    name: str
    bio: str
    city: str
    traits: tuple[str, ...]


class PostRecord(_Model):
    post_id: str | None
    genial: str
    day: int
    hour: int
    format: str
    outcome: str
    reason: str | None = None
    caption: str = ""
    said: str = ""
    pictures: tuple[str, ...] = ()
    """What the pictures or shots show (their descriptions), never the prompts."""
    topic: str = ""
    kind: str | None = None
    mood: str = ""
    place: str = ""
    people: tuple[str, ...] = ()
    ending: str | None = None
    looking_back: str = ""
    story_link: str | None = None
    nudges: tuple[str, ...] = ()
    idea: str | None = None
    """The comment idea the post took up."""
    pays_off: str = ""
    """How the thread that was due lands in it (ADR 0080)."""
    closes: str = ""
    """The thread it landed, as the brief had it (ADR 0081)."""


class CommentRecord(_Model):
    comment_id: str
    post_id: str
    genial: str
    author: str
    by_genial: bool
    text: str
    at: datetime
    day: int
    parent_id: str | None = None
    type: str | None = None
    """The commenter's type in the crowd, `play` for the owner's, None for a genial."""
    claim: bool = False
    """The liar's false claim."""


class StoryView(_Model):
    arc: str | None = None
    stage: str | None = None
    stakes: str | None = None
    threads: tuple[str, ...] = ()
    outline: tuple[str, ...] = ()
    closed_arcs: tuple[str, ...] = ()
    open: tuple[str, ...] = ()
    """The brief's open threads (ADR 0080)."""
    open_posts: tuple[int, ...] = ()
    """How many posts each has been open in; 0 for one kept open on purpose."""


class DayRecord(_Model):
    genial: str
    day: int
    memory: tuple[tuple[str, str], ...] = ()
    """(what, text) that entered memory that day."""
    checks: tuple[str, ...] = ()
    story: StoryView | None = None


class NudgeRecord(_Model):
    genial: str
    day: int
    text: str
    used_on: str | None = None
    """The post that took it."""
    offered: int = 0
    """How many plans it was offered to: 1 is the first post after it came."""
    hours: float | None = None
    """From the nudge to the post that took it."""
    play: bool = False


class Claim(_Model):
    text: str
    watch: tuple[str, ...]


class CostLine(_Model):
    category: str
    """engine, crowd or judge."""
    model: str
    calls: int
    usd: float


class Verdict(_Model):
    """The judge's view of one post (judge.py)."""

    post_id: str
    want_next: int = Field(ge=1, le=5)
    same_person: int = Field(ge=1, le=5)
    why: str
    flags: tuple[str, ...] = ()
    knows_regulars: tuple[bool, ...] = ()
    wait_next: int | None = Field(default=None, ge=1, le=5)
    """Would they wait a week, or pay, for the next one? None before storyline v2."""
    cold: int | None = Field(default=None, ge=1, le=5)
    """How well a stranger who sees only this post gets it. None before ADR 0069."""
    cold_why: str = ""
    something_changes: bool | None = None
    open_loop: bool | None = None


class SeasonPost(_Model):
    """What one post was about, for someone who read the whole feed."""

    post_id: str
    about: str
    """The concrete situation, detail, place or input at its centre, never only a person
    (ADR 0069; before it, a person too)."""
    event: str
    follows: bool
    detour: bool = False
    """A small moment beside the main storyline, or an answer to followers."""


class SeasonReturning(_Model):
    """A situation, object, place or occasion at the centre of several posts."""

    what: str
    post_ids: tuple[str, ...] = ()


class SeasonCharacter(_Model):
    name: str
    want: str = ""
    flaw: str = ""


class SeasonVerdict(_Model):
    """The judge's view of one genial's whole feed (judge.py)."""

    genial: str
    main_arc: str = ""
    """The main storyline in one line; empty before ADR 0069, or if there is none."""
    own: int | None = Field(default=None, ge=1, le=5)
    boldness: int | None = Field(default=None, ge=1, le=5)
    """Whether that storyline could only be this genial's."""
    continuity: int = Field(ge=1, le=5)
    arcs: int = Field(ge=0)
    twists: int = Field(ge=0)
    why: str
    posts: tuple[SeasonPost, ...] = ()
    returning: tuple[SeasonReturning, ...] | None = None
    """None for a run judged before the judge grouped them: then the labels are counted."""
    characters: tuple[SeasonCharacter, ...] = ()


class RunRecord(_Model):
    name: str
    seed: int
    days: int
    days_run: int
    real: bool
    started_at: datetime
    genials: tuple[GenialRecord, ...]
    posts: tuple[PostRecord, ...] = ()
    comments: tuple[CommentRecord, ...] = ()
    day_records: tuple[DayRecord, ...] = ()
    nudges: tuple[NudgeRecord, ...] = ()
    claims: dict[str, Claim] = Field(default_factory=dict)
    friends: dict[str, str] = Field(default_factory=dict)
    costs: tuple[CostLine, ...] = ()
    verdicts: tuple[Verdict, ...] = ()
    seasons: tuple[SeasonVerdict, ...] = ()
    first_tries: dict[str, int] = Field(default_factory=dict)
    """Plans, drafts and specs refused at their first attempt, by output type."""
    first_try_reasons: dict[str, int] = Field(default_factory=dict)
    """The rules they broke, most common first."""
    failures: tuple[str, ...] = ()
    stopped: str | None = None

    def key(self) -> str:
        """Runs with the same key can be compared."""
        handles = "-".join(sorted(g.handle for g in self.genials))
        return f"seed{self.seed}-{self.days}d-{handles}"

    def save(self, folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "run.json"
        path.write_text(self.model_dump_json(indent=1) + "\n")
        return path


def load_record(path: Path) -> RunRecord:
    if path.is_dir():
        path = path / "run.json"
    return RunRecord.model_validate_json(path.read_text())


def record_of(
    sim: BenchSimulation,
    *,
    name: str,
    seed: int,
    days: int,
    real: bool,
    started_at: datetime,
    costs: Sequence[CostLine] = (),
    stopped: str | None = None,
) -> RunRecord:
    origin = sim.at(0, 0)
    ideas = {
        str(signal.signal_id): signal.text for _, signal in sim.story.signals.values()
    }
    taken: dict[str, str] = {}
    for nudge in sim.nudges.nudges:
        if nudge.used_at is not None:
            for run in sim.posts_log:
                if run.post and nudge.hint.id in run.post.request.nudge_ids:
                    taken[str(nudge.hint.id)] = str(run.post.post_id)
    posts = []
    for run in sim.posts_log:
        post = run.post
        if post is None:
            posts.append(
                PostRecord(
                    post_id=None,
                    genial=run.genial,
                    day=run.day,
                    hour=run.hour,
                    format=run.format,
                    outcome=run.outcome,
                    reason=run.reason,
                )
            )
            continue
        plan, request = post.request.plan, post.request
        spec = post.context.spec if post.context else None
        pictures: tuple[str, ...] = ()
        if spec is not None and spec.media_type == "video":
            pictures = tuple(s.prompt for s in spec.shots)
        elif spec is not None:
            pictures = tuple(
                a for a in (spec.alt_text, *(s.alt_text for s in spec.more_slides)) if a
            )
        nudge_texts = tuple(
            n.hint.text for n in sim.nudges.nudges if n.hint.id in request.nudge_ids
        )
        posts.append(
            PostRecord(
                post_id=str(post.post_id),
                genial=run.genial,
                day=run.day,
                hour=run.hour,
                format=plan.format,
                outcome=run.outcome,
                reason=run.reason,
                caption=request.caption,
                said=said(post),
                pictures=pictures,
                topic=plan.topic,
                kind=plan.kind,
                mood=plan.mood,
                place=plan.place,
                people=plan.people,
                ending=plan.ending,
                looking_back=plan.looking_back or "",
                story_link=plan.story_link,
                nudges=nudge_texts,
                idea=ideas.get(str(request.idea_id)) if request.idea_id else None,
                pays_off=plan.pays_off,
                closes=plan.closes,
            )
        )
    owners = {
        str(p.post_id): sim.platform.handles[p.persona_id]
        for p in sim.platform.posts.values()
    }
    humans = {str(w.comment.comment_id): w for w in sim.human}
    comments = []
    for comment in sim.platform.comments:
        written = humans.get(str(comment.comment_id))
        comments.append(
            CommentRecord(
                comment_id=str(comment.comment_id),
                post_id=str(comment.post_id),
                genial=owners[str(comment.post_id)],
                author=comment.author_handle,
                by_genial=comment.author_is_agent,
                text=comment.text,
                at=comment.created_at,
                day=max(0, (comment.created_at - origin).days),
                parent_id=str(comment.parent_id) if comment.parent_id else None,
                type=written.type if written else None,
                claim=written.claim if written else False,
            )
        )
    day_records = [
        _day(handle, number, day)
        for handle, days_of in sim.days_by.items()
        for number, day in enumerate(days_of)
    ]
    nudges = [
        NudgeRecord(
            genial=n.genial,
            day=max(0, (n.at - origin).days),
            text=n.hint.text,
            used_on=taken.get(str(n.hint.id)),
            offered=n.offered,
            hours=(
                round((n.used_at - n.at).total_seconds() / 3600, 1)
                if n.used_at is not None
                else None
            ),
            play=n.by_play,
        )
        for n in sim.nudges.nudges
        if n.at <= sim.clock.now
    ]
    genials = []
    for persona in sim.personas:
        core = persona.core
        genials.append(
            GenialRecord(
                handle=core.handle,
                name=core.display_name,
                bio=core.bio,
                city=core.location.city if core.location else "",
                traits=tuple(core.personality_traits),
            )
        )
    return RunRecord(
        name=name,
        seed=seed,
        days=days,
        days_run=sim.day_count,
        real=real,
        started_at=started_at,
        genials=tuple(genials),
        posts=tuple(posts),
        comments=tuple(comments),
        day_records=tuple(day_records),
        nudges=tuple(nudges),
        claims={
            g: Claim(text=c.text, watch=c.watch) for g, c in sim.plan.claims.items()
        },
        friends=dict(sim.plan.friends),
        costs=tuple(costs),
        first_tries=dict(sim.refused.counts),
        first_try_reasons=dict(sim.refused.reasons.most_common()),
        failures=tuple(sim.failures),
        stopped=stopped,
    )


def _day(handle: str, number: int, day: Day) -> DayRecord:
    memory: list[tuple[str, str]] = []
    memory += [(f"canon ({f.kind})", f.text) for f in day.canon]
    memory += [(e.kind, e.text) for e in day.events if e.kind != "comment_passed"]
    memory += [(f"person @{r.key}", f"{r.relation}; {r.summary}") for r in day.people]
    memory += [(f"idea ({s.theme})", s.text) for s in day.signals]
    memory += [("day summary", d.text) for d in day.summaries]
    for reflection in day.reflections:
        if reflection.life_timeline_summary:
            memory.append(("life", reflection.life_timeline_summary))
        memory += [("insight", i) for i in reflection.insights]
    return DayRecord(
        genial=handle,
        day=number,
        memory=tuple(memory),
        checks=tuple(f"{r.step}: {r.reasoning or ''}" for r in day.checks),
        story=_story(day.story),
    )


def _story(state: StoryState | None) -> StoryView | None:
    if state is None:
        return None
    arc = state.main_arc
    threads = state.brief.threads if state.brief else ()
    return StoryView(
        arc=arc.title if arc else None,
        stage=arc.stage if arc else None,
        stakes=arc.stakes if arc else None,
        threads=tuple(f"{t.title}: {t.note}" for t in state.side_threads),
        outline=tuple(i.idea for i in state.outline),
        closed_arcs=tuple(a.title for a in state.arc_history),
        open=tuple(t.what for t in threads),
        open_posts=tuple(0 if t.kept_open else t.posts for t in threads),
    )
