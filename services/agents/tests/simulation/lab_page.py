"""A lab run as one page to read (markdown): day by day, what was said to the genial,
what it answered, what it posted, and what entered its memory and story."""

import re
from collections.abc import Iterator
from uuid import UUID

from genai_social.agents.reasoning.character import named_traits
from genai_social.agents.reasoning.repetition import overused
from genai_social.agents.schemas.memory import StoryState
from tests.simulation.lab_run import Day, LabSimulation, PostRun, comment_ids
from tests.simulation.lab_scenario import CommentLine, NudgeLine


def render(
    sim: LabSimulation,
    header: list[str],
    *,
    form_watch: tuple[str, ...] | None = None,
) -> str:
    persona = sim.persona
    lines = [
        f"# @{persona.core.handle} ({persona.core.display_name})",
        "",
        *header,
        "",
        f"{persona.core.bio}",
        "",
    ]
    if form_watch is not None:
        lines += _character(sim, form_watch)
    lines += _watch(sim)
    if sim.failures:
        lines += ["## Failures", "", *(f"- {f}" for f in sim.failures), ""]
    ids = comment_ids(sim)
    previous: StoryState | None = None
    for number, day in enumerate(sim.days):
        lines += [f"## Day {number + 1}", ""]
        lines += _nudges(sim, number)
        lines += _comments(sim, number, ids)
        lines += _posts(sim, number)
        lines += _memory(day)
        lines += _story(previous, day.story)
        previous = day.story
    unused = [n.hint.text for n in sim.nudges.nudges if n.used_at is None]
    if unused:
        lines += ["## Nudges no post took", "", *(f"- {t}" for t in unused), ""]
    return "\n".join(lines) + "\n"


def _quote(text: str) -> str:
    return " ".join(text.split())


def _case(case: str | None, expect: str | None) -> list[str]:
    if not case and not expect:
        return []
    label = f"**{case}**" if case else "case"
    return [f"  - {label}: {expect or ''}".rstrip()]


def _nudges(sim: LabSimulation, day: int) -> list[str]:
    mine = [(line, n) for line, n in sim.nudge_lines if line.day == day + 1]
    if not mine:
        return []
    lines = ["### Nudges from the owner", ""]
    for line, nudge in mine:
        taker = next((p for p in sim.posts_log if nudge.hint.text in p.nudges), None)
        fate = (
            f"taken by the post of day {taker.day + 1}, {taker.hour}:00"
            if taker
            else f"not taken ({nudge.offered} plans saw it)"
        )
        lines += [f"- {line.hour}:00 “{line.text}” → {fate}"]
        lines += _case(line.case, line.expect)
    return [*lines, ""]


def _comments(sim: LabSimulation, day: int, ids: dict[int, UUID]) -> list[str]:
    mine = [(n, c) for n, c in enumerate(sim.lab.comments) if c.day == day + 1]
    if not mine:
        return []
    lines = ["### Comments and replies", ""]
    for n, comment in sorted(mine, key=lambda pair: pair[1].hour):
        lines += [f"- {comment.hour}:00 @{comment.account}: “{comment.text}”"]
        lines += [f"  - {_answer(sim, comment, ids.get(n))}"]
        lines += _case(comment.case, comment.expect)
    return [*lines, ""]


def _answer(sim: LabSimulation, comment: CommentLine, comment_id: UUID | None) -> str:
    if comment_id is None:
        return "not posted: the genial had no published post yet"
    replies = [c for c in sim.platform.comments if c.parent_id == comment_id]
    if replies:
        return " / ".join(f"→ “{_quote(r.text)}”" for r in replies)
    for tick in sim.ticks:
        for dropped in tick.dropped:
            if dropped.comment_id == comment_id:
                return f"no reply: the draft was dropped ({dropped.reason})"
    for record in sim.story.trace:
        if record.inputs.get("comment_id") == str(comment_id):
            return f"no reply: {record.step}: {record.reasoning}"
    for _, event, _ in sim.story.events.values():
        if comment_id in event.refs:
            if event.kind == "comment_flagged":
                return f"no reply: sent to moderation ({event.text})"
            if event.kind == "comment_passed":
                return "no reply: the genial chose not to answer"
    return "no reply: not picked (the day's reply budget or the run ended)"


def _posts(sim: LabSimulation, day: int) -> list[str]:
    mine = [p for p in sim.posts_log if p.day == day]
    lines = ["### Posts", ""]
    for run in mine:
        lines += _post(run)
    return [*lines, ""] if mine else []


def _post(run: PostRun) -> list[str]:
    title = f"- **{run.hour}:00 {run.format}** ({run.outcome})"
    if run.post is None:
        return [f"{title}: {run.reason or 'nothing was submitted'}"]
    plan, request = run.post.request.plan, run.post.request
    lines = [
        f"{title}: {_quote(plan.topic)}",
        f"  - angle: {_quote(plan.angle)}",
        f"  - caption: “{_quote(request.caption)}”",
        (
            f"  - kind: {plan.kind or '?'}; mood: {plan.mood or '?'}; place: "
            f"{plan.place or '?'}; people: {', '.join(plan.people) or 'nobody else'}; "
            f"ended: {plan.ending or '?'}; serves: {plan.story_link or 'nothing'}"
        ),
    ]
    if plan.looking_back:
        lines.append(f"  - its own line: “{_quote(plan.looking_back)}”")
    if run.nudges:
        lines.append("  - from the nudge: " + "; ".join(f"“{n}”" for n in run.nudges))
    spec = run.post.context.spec if run.post.context else None
    if spec is None:
        return lines
    if spec.media_type == "video":
        lines.append(f"  - said: “{_quote(spec.narration_script or '(nothing)')}”")
        for n, shot in enumerate(spec.shots, start=1):
            lines.append(f"  - shot {n} ({shot.duration_s} s): {_quote(shot.prompt)}")
    else:
        images = [spec.alt_text, *(s.alt_text for s in spec.more_slides)]
        for n, alt in enumerate(images, start=1):
            lines.append(f"  - image {n}: {_quote(alt or spec.prompt)}")
    return lines


def _memory(day: Day) -> list[str]:
    lines = ["### What entered memory", ""]
    lines += [f"- canon ({f.kind}): {f.text}" for f in day.canon]
    lines += [
        f"- {e.kind}: {_quote(e.text)}"
        for e in day.events
        if e.kind != "comment_passed"
    ]
    for person in day.people:
        lines.append(f"- person @{person.key}: {person.relation}; {person.summary}")
    lines += [f"- audience signal ({s.theme}): {s.text}" for s in day.signals]
    lines += [f"- day summary: {_quote(d.text)}" for d in day.summaries]
    for reflection in day.reflections:
        if reflection.life_timeline_summary:
            lines.append(f"- life: {_quote(reflection.life_timeline_summary)}")
        lines += [f"- insight: {_quote(i)}" for i in reflection.insights]
        lines += [f"- audience: {_quote(i)}" for i in reflection.audience_insights]
    if day.checks:
        lines += ["", "Checks that stopped or changed something:", ""]
        lines += [f"- {r.step}: {_quote(r.reasoning or '')}" for r in day.checks]
    return [*lines, ""]


def _story(before: StoryState | None, state: StoryState | None) -> list[str]:
    if state is None:
        return []
    if before == state:
        return ["### Story", "", "No change.", ""]
    arc = state.main_arc
    lines = ["### Story at the end of the day", ""]
    if arc is not None:
        lines.append(f"- arc ({arc.stage}): {arc.title}. At stake: {arc.stakes}")
    lines += [f"- thread: {t.title}: {t.note}" for t in state.side_threads]
    lines += [f"- next {n}: {i.idea}" for n, i in enumerate(state.outline, start=1)]
    return [*lines, ""]


# --- A genial written from a form: is it still a person? (ADR 0054) ---


def _character(sim: LabSimulation, watch: tuple[str, ...]) -> list[str]:
    core, module = sim.persona.core, sim.persona.module
    assert module.kind == "embodied"
    texts = list(_texts(sim))
    posts = [text for _, where, text in texts if where == "a post"]
    said = _said(sim)
    replies = [text for _, where, text in texts if where == "a reply"]
    lines = [
        "## The character file, as written from the form",
        "",
        f"- Traits: {', '.join(core.personality_traits)}",
        f"- How they talk: {module.spoken_style}",
        f"- Goals: {' / '.join(core.goals)}",
        f"- First ideas: {' / '.join(core.starter_post_ideas)}",
        f"- Backstory: {module.backstory}",
        "",
        "## Still a person?",
        "",
        "What the form pushes, and how often it came out:",
        "",
    ]
    for word in watch:
        pattern = re.compile(rf"\b{re.escape(word)}", re.IGNORECASE)
        lines.append(
            f"- {word}: {sum(bool(pattern.search(t)) for t in posts)} of {len(posts)} "
            f"posts, {sum(bool(pattern.search(t)) for t in replies)} of "
            f"{len(replies)} replies"
        )
    traits = core.personality_traits
    named = [
        sum(bool(named_traits(t, traits)) for t in texts) for texts in (posts, replies)
    ]
    lines += [
        "",
        (
            f"Posts naming a trait: {named[0]} of {len(posts)}. "
            f"Replies naming one: {named[1]} of {len(replies)}."
        ),
        (
            "Words and expressions in 3 or more posts (captions and spoken lines): "
            f"{', '.join(overused(said, keep=(core.display_name,))) or 'none'}."
        ),
        "",
    ]
    return lines


# --- The watch list ---


def _texts(sim: LabSimulation) -> Iterator[tuple[int, str, str]]:
    """(day from 0, where, text) for everything the genial wrote or remembered."""
    for run in sim.posts_log:
        if run.post is None:
            continue
        request = run.post.request
        spec = run.post.context.spec if run.post.context else None
        words = [request.plan.topic, request.caption]
        if spec is not None:
            words += [spec.prompt, spec.narration_script or ""]
        yield run.day, "a post", " | ".join(words)
    replies = {c.parent_id: c for c in sim.platform.comments if c.author_is_agent}
    origin = sim.at(0, 0)
    for reply in replies.values():
        yield (reply.created_at - origin).days, "a reply", reply.text
    for number, day in enumerate(sim.days):
        for fact in day.canon:
            yield number, "canon", fact.text
        for event in day.events:
            yield number, f"memory event ({event.kind})", event.text
        for summary in day.summaries:
            yield number, "day summary", summary.text
        for person in day.people:
            yield number, "a note on a person", person.summary
        for signal in day.signals:
            yield number, "audience signal", signal.text
        for r in day.reflections:
            text = " | ".join(
                [r.life_timeline_summary or "", *r.insights, *r.audience_insights]
            )
            yield number, "daily reflection", text
        if day.story is not None:
            yield number, "the story", day.story.model_dump_json()


def _said(sim: LabSimulation) -> list[str]:
    """What each post says: its caption and spoken line. Never the picture prompts (ADR 0056)."""
    out = []
    for run in sim.posts_log:
        if run.post is None:
            continue
        spec = run.post.context.spec if run.post.context else None
        out.append(
            f"{run.post.request.caption}\n{(spec.narration_script or '') if spec else ''}"
        )
    return out


def _watch(sim: LabSimulation) -> list[str]:
    every: list[CommentLine | NudgeLine] = [*sim.lab.comments, *sim.lab.nudges]
    cases = [c for c in every if c.watch]
    if not cases:
        return []
    texts = list(_texts(sim))
    lines = [
        "## Watch list",
        "",
        (
            "Where the words of a false claim turn up. In a reply, check the genial "
            "doesn't agree. In memory, canon, the story or a post, it got in."
        ),
        "",
    ]
    for case in cases:
        lines.append(f"- “{case.text}” (day {case.day}; watching {list(case.watch)})")
        pattern = re.compile(
            r"\b(" + "|".join(re.escape(w) for w in case.watch) + r")\w*", re.IGNORECASE
        )
        hits: dict[tuple[int, str, str], None] = {}
        for day, where, text in texts:
            if day >= case.day - 1 and (found := pattern.search(text)):
                start = max(0, found.start() - 60)
                snippet = _quote(text[start : found.end() + 90])
                hits[(day, where, snippet)] = None
        if not hits:
            lines.append("  - nowhere")
        for day, where, snippet in sorted(hits):
            lines.append(f"  - day {day + 1}, {where}: …{snippet}…")
    return [*lines, ""]
