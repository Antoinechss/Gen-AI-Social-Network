"""Play mode: the owner picks a genial, writes comments and nudges as different people,
moves time on by a day or a week, and reads what happened, in the terminal.

    python -m tests.simulation.bench play capucine [--with malo,yanis] [--crowd]
        [--fake-characters] [--max-usd USD]

Without --max-usd it plays on the canned model (free: to learn the commands)."""

import shlex
import textwrap
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from genai_social.agents.schemas.loop import Comment
from tests.simulation.bench.record import (
    CommentRecord,
    RunRecord,
    StoryView,
    record_of,
)
from tests.simulation.bench.sim import BenchSimulation

WIDTH = 88
HELP = """Commands (time only moves when you say so):
  c USER TEXT        comment as USER on the genial's latest post
  r N USER TEXT      answer comment number N as USER
  n TEXT             nudge the genial, as the owner
  d [N]              move on 1 day (or N); w = a week
  s                  show the last day again    story   the story now
  mem                what entered memory on the last day
  g HANDLE           look at another genial of the run
  page               write the run's page now   cost    what was spent
  help               this                        q       quit"""


def _wrap(text: str, indent: str = "    ") -> list[str]:
    return textwrap.wrap(
        " ".join(text.split()), WIDTH, initial_indent=indent, subsequent_indent=indent
    ) or [indent]


class Play:
    def __init__(
        self,
        sim: BenchSimulation,
        focus: str,
        *,
        seed: int,
        real: bool,
        spent: Callable[[], str] = lambda: "nothing (canned model)",
    ) -> None:
        self.sim = sim
        self.focus = focus
        self.seed = seed
        self.real = real
        self.spent = spent
        self.started = datetime.now(UTC)
        self.numbered: list[Comment] = []

    def record(self) -> RunRecord:
        return record_of(
            self.sim,
            name="play",
            seed=self.seed,
            days=max(1, self.sim.day_count),
            real=self.real,
            started_at=self.started,
        )

    async def step(self, line: str) -> list[str]:
        """Do one command; returns what to print. Raises SystemExit on q."""
        try:
            words = shlex.split(line)
        except ValueError:
            words = line.split()
        if not words:
            return []
        command, rest = words[0].lower(), words[1:]
        match command:
            case "q" | "quit" | "exit":
                raise SystemExit(0)
            case "help" | "h" | "?":
                return HELP.splitlines()
            case "c" | "comment":
                return self.comment(rest)
            case "r" | "reply":
                return self.reply(rest)
            case "n" | "nudge":
                return self.nudge(" ".join(rest))
            case "d" | "day":
                return await self.advance(int(rest[0]) if rest else 1)
            case "w" | "week":
                return await self.advance(7)
            case "s" | "show":
                return self.show()
            case "story":
                return self.story()
            case "mem" | "memory":
                return self.memory()
            case "g" | "genial":
                return self.switch(rest)
            case "cost":
                return [f"spent: {self.spent()}"]
            case "page":
                return [self.write_page()]
            case _:
                return [f"unknown command {command!r}: type help"]

    # --- Writing ---

    def comment(self, rest: Sequence[str]) -> list[str]:
        if len(rest) < 2:
            return ["usage: c USER TEXT"]
        made = self.sim.write_by_hand(self.focus, rest[0], " ".join(rest[1:]))
        if made is None:
            return ["no post yet: move on a day first (d)"]
        return [f"@{rest[0]} commented; the genial reads comments at 11, 15 and 19:00"]

    def reply(self, rest: Sequence[str]) -> list[str]:
        if len(rest) < 3 or not rest[0].isdigit():
            return ["usage: r N USER TEXT (N from s)"]
        number = int(rest[0])
        if not 1 <= number <= len(self.numbered):
            return [f"no comment number {number}: s shows them"]
        target = self.numbered[number - 1]
        self.sim.write_by_hand(
            self.focus, rest[1], " ".join(rest[2:]), answering=target
        )
        return [f"@{rest[1]} answered @{target.author_handle}"]

    def nudge(self, text: str) -> list[str]:
        if not text:
            return ["usage: n TEXT"]
        if len(text) > 200:
            return ["a nudge is 200 characters at most"]
        self.sim.nudges.add(self.focus, text, self.sim.clock.now, play=True)
        return ["nudged: the next post can take it"]

    def switch(self, rest: Sequence[str]) -> list[str]:
        if not rest or rest[0].lstrip("@") not in self.sim.by_handle:
            return [f"genials in this run: {', '.join(self.sim.by_handle)}"]
        self.focus = rest[0].lstrip("@")
        return [f"now looking at @{self.focus}", *self.show()]

    # --- Time ---

    async def advance(self, days: int) -> list[str]:
        days = max(1, min(days, 30))
        out: list[str] = []
        for _ in range(days):
            await self.sim.advance(1)
            if self.sim.over_cap():
                out.append("stopped: the cap was reached")
                break
        return [*out, *self.show()]

    # --- Reading ---

    def show(self) -> list[str]:
        if self.sim.day_count == 0:
            return ["day 0: nothing has happened yet (d moves on a day)"]
        record = self.record()
        day = self.sim.day_count - 1
        out = [f"=== @{self.focus}, day {day + 1} ==="]
        self.numbered = []
        by_id = {str(c.comment_id): c for c in self.sim.platform.comments}
        for post in record.posts:
            if post.genial != self.focus or post.day != day:
                continue
            out.append(
                f"[{post.hour}:00 {'video' if post.format == 'video' else 'photo'}] ({post.outcome})"
            )
            if post.post_id is None:
                out += _wrap(post.reason or "not posted")
                continue
            if post.said:
                out += _wrap(f"says: “{post.said}”")
            out += _wrap(f"caption: {post.caption}")
            if post.nudges:
                out += _wrap(f"from the nudge: {'; '.join(post.nudges)}")
            if post.idea:
                out += _wrap(f"idea from comments: {post.idea}")
            out += self._thread(record, post.post_id, by_id)
        today = {p.post_id for p in record.posts if p.day == day}
        earlier = [
            c
            for c in record.comments
            if c.genial == self.focus
            and c.parent_id is None
            and c.post_id not in today
            and self._touched(record, c, day)
        ]
        if earlier:
            out.append("on earlier posts:")
            for comment in earlier:
                out += self._comment(record, comment.comment_id, by_id, "  ")
        return out

    def _touched(self, record: RunRecord, root: CommentRecord, day: int) -> bool:
        """A thread on an earlier post with something new today, or one the owner
        started since the day before."""
        if root.type == "play" and root.day >= day - 1:
            return True
        found, todo = False, [root.comment_id]
        while todo and not found:
            parent = todo.pop()
            for c in record.comments:
                if c.comment_id == parent and c.day == day:
                    found = True
                if c.parent_id == parent:
                    todo.append(c.comment_id)
        return found

    def _thread(
        self, record: RunRecord, post_id: str, by_id: dict[str, Comment]
    ) -> list[str]:
        out = []
        for comment in record.comments:
            if comment.post_id == post_id and comment.parent_id is None:
                out += self._comment(record, comment.comment_id, by_id, "  ")
        return out

    def _comment(
        self, record: RunRecord, comment_id: str, by_id: dict[str, Comment], indent: str
    ) -> list[str]:
        comment = next(c for c in record.comments if c.comment_id == comment_id)
        self.numbered.append(by_id[comment_id])
        number = len(self.numbered)
        who = f"@{comment.author}" + (f" ({comment.type})" if comment.type else "")
        out = _wrap(f"{number}. {who}: {comment.text}", indent)
        for child in record.comments:
            if child.parent_id == comment_id:
                out += self._comment(record, child.comment_id, by_id, indent + "  ")
        return out

    def memory(self) -> list[str]:
        days = self.sim.days_by[self.focus]
        if not days:
            return ["nothing yet"]
        record = self.record()
        last = [d for d in record.day_records if d.genial == self.focus][-1]
        out = [f"entered memory on day {last.day + 1}:"]
        for what, text in last.memory:
            out += _wrap(f"{what}: {text}")
        out += [f"    check: {c}" for c in last.checks]
        return out if len(out) > 1 else ["nothing entered memory"]

    def story(self) -> list[str]:
        record = self.record()
        days = [d for d in record.day_records if d.genial == self.focus and d.story]
        if not days:
            return ["no story yet"]
        story: StoryView = days[-1].story  # type: ignore[assignment]
        out = ["the story now:"]
        if story.arc:
            out += _wrap(f"arc ({story.stage}): {story.arc}. At stake: {story.stakes}")
        out += [line for t in story.threads for line in _wrap(f"thread: {t}")]
        out += [line for i in story.outline for line in _wrap(f"next: {i}")]
        out += [line for a in story.closed_arcs for line in _wrap(f"closed: {a}")]
        return out

    def write_page(self) -> str:
        from tests.simulation.bench.__main__ import RUNS
        from tests.simulation.bench.output import write_outputs

        record = self.record()
        folder = RUNS / f"{self.started:%Y%m%d-%H%M%S}-play-{record.key()}"
        record.save(folder)
        write_outputs(record, folder, RUNS)
        return str(folder / "page.html")
