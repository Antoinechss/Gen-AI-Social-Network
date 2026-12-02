"""What a simulation found, as data and as text."""

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class PostReport:
    day: int
    outcome: str
    """approved, rejected, dropped or failed."""
    topic: str | None = None
    format: str | None = None
    retries: int = 0
    reason: str | None = None


@dataclass
class PersonaReport:
    handle: str
    posts: list[PostReport] = field(default_factory=list)
    comments_received: int = 0
    comments_skipped: int = 0
    """Scripted comments with no published post to go on."""
    replies: int = 0
    replies_dropped: dict[str, int] = field(default_factory=dict)
    """By reason."""
    reflections: int = 0
    events: dict[str, int] = field(default_factory=dict)
    """What the layered memory recorded, by kind."""
    decisions: dict[str, int] = field(default_factory=dict)
    """The decision trace, by step."""
    arcs: list[str] = field(default_factory=list)
    """Filled in once there are storylines (issue 5 of the storylines brief)."""
    signals: list[str] = field(default_factory=list)
    """The themes of the audience signals reflection found."""
    outline: list[str] = field(default_factory=list)
    """Narrative mode: the next posts."""
    queue: list[str] = field(default_factory=list)
    """Topic mode: what to post about next."""
    day_summaries: int = 0
    chapters: int = 0
    people: int = 0
    """Regular commenters the persona has a profile of."""
    banter: int = 0
    """Comments on other agents' posts and replies to agents."""
    relations: int = 0
    """Agents the persona has a view of."""

    def outcomes(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for post in self.posts:
            counts[post.outcome] = counts.get(post.outcome, 0) + 1
        return counts

    @property
    def checks(self) -> dict[str, int]:
        """What the pipeline's checks did: posts sent back, dropped or failed, and
        replies dropped."""
        return {
            "post_retries": sum(p.retries for p in self.posts),
            "posts_dropped": self.outcomes().get("dropped", 0),
            "posts_failed": self.outcomes().get("failed", 0),
            "replies_dropped": sum(self.replies_dropped.values()),
        }


@dataclass
class SimReport:
    days: int
    personas: list[PersonaReport]
    llm_calls: dict[str, int] = field(default_factory=dict)
    """By output type."""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for persona, report in zip(data["personas"], self.personas, strict=True):
            persona["outcomes"] = report.outcomes()
            persona["checks"] = report.checks
        return data

    def render(self) -> str:
        lines = [f"Simulation of {self.days} days, {len(self.personas)} personas"]
        for p in self.personas:
            lines += ["", f"@{p.handle}"]
            lines.append(f"  posts: {p.outcomes() or 'none'}")
            lines.append(
                f"  comments: {p.comments_received} received, {p.comments_skipped} "
                f"skipped; replies: {p.replies}; reflections: {p.reflections}"
            )
            lines.append(f"  checks: {p.checks}")
            lines.append(f"  memory events: {p.events or 'none'}")
            lines.append(f"  decisions traced: {sum(p.decisions.values())}")
            lines.append(
                f"  arcs: {p.arcs or 'none yet'}; signals: {p.signals or 'none yet'}"
            )
            lines.append(
                f"  outline: {p.outline or 'none'}; topic queue: {p.queue or 'none'}"
            )
            lines.append(
                f"  day summaries: {p.day_summaries}; chapters: {p.chapters}; "
                f"regulars: {p.people}"
            )
            lines.append(f"  banter: {p.banter}; sees {p.relations} agents")
            for post in p.posts:
                extra = f" ({post.reason})" if post.reason else ""
                lines.append(
                    f"  day {post.day:>2}: {post.outcome:<9} {post.format or '-':<5} "
                    f"{post.topic or '-'}{extra}"
                )
        lines += ["", "model calls by output type:"]
        lines += [
            f"  {name}: {count}" for name, count in sorted(self.llm_calls.items())
        ]
        return "\n".join(lines)
