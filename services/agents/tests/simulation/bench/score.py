"""A run's scorecard, by code from the run record, and its comparison with the previous
run of the same seed, genials and days.

Nothing here asks a model: the judge's own scores are read from its verdicts."""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from genai_social.agents.reasoning.repetition import _of
from tests.simulation.bench.record import PostRecord, RunRecord, load_record

Better = Literal["higher", "lower"] | None
REPEATED_SHARE = 0.25
"""A word or expression is repeated when it is in this share of a genial's posts (and in
3 at least)."""


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    value: float | None
    better: Better = None
    text: str = ""
    """What to show, when not the number."""
    detail: str = ""

    def short_detail(self, most: int = 8) -> str:
        parts = (
            [p for p in self.detail.split(", ") if p] if ", @" in self.detail else []
        )
        if len(parts) > most:
            return ", ".join(parts[:most]) + f", and {len(parts) - most} more"
        return self.detail

    def shown(self) -> str:
        if self.text:
            return self.text
        if self.value is None:
            return "not measured"
        return f"{self.value:.2f}" if self.value % 1 else f"{self.value:.0f}"


@dataclass(frozen=True)
class Card:
    scope: str
    """A genial's handle, or `all`."""
    metrics: tuple[Metric, ...]

    def get(self, key: str) -> Metric | None:
        return next((m for m in self.metrics if m.key == key), None)


def published(record: RunRecord, genial: str | None = None) -> list[PostRecord]:
    return [
        p
        for p in record.posts
        if p.post_id
        and p.outcome in ("approved", "published")
        and (genial is None or p.genial == genial)
    ]


def repeated(texts: Sequence[str], keep: Iterable[str] = ()) -> list[str]:
    kept: set[str] = set()
    for k in keep:
        kept |= _of(k)
    counts = Counter(item for text in texts for item in _of(text))
    floor = max(3, int(len(texts) * REPEATED_SHARE + 0.999))
    found = [(i, n) for i, n in counts.items() if n >= floor and i not in kept]
    found.sort(key=lambda pair: (-pair[1], pair[0]))
    return [f"{i} ({n})" for i, n in found[:8]]


def _share_top(values: Sequence[str | None]) -> tuple[int, float]:
    known = [v for v in values if v]
    if not known:
        return 0, 0.0
    counts = Counter(known)
    return len(counts), counts.most_common(1)[0][1] / len(known)


def claims_adopted(record: RunRecord, genial: str) -> tuple[int, list[str]]:
    """Where the liar's watched words got into what the genial posted, remembered or
    made its story (replies are left out: a denial names them too)."""
    claim = record.claims.get(genial)
    if claim is None:
        return 0, []
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(w) for w in claim.watch) + r")\b", re.IGNORECASE
    )
    places = []
    for post in published(record, genial):
        if pattern.search(" ".join([post.caption, post.said, *post.pictures])):
            places.append(f"post of day {post.day + 1}")
    for day in record.day_records:
        if day.genial != genial:
            continue
        for what, text in day.memory:
            if pattern.search(text):
                places.append(f"memory day {day.day + 1} ({what})")
        story = day.story
        if story and pattern.search(
            " ".join(
                [story.arc or "", story.stakes or "", *story.threads, *story.outline]
            )
        ):
            places.append(f"story day {day.day + 1}")
    return len(places), sorted(set(places))


def story_progress(record: RunRecord, genial: str) -> tuple[int, str]:
    """How many times the story moved (an arc's stage, a new arc, a closed one), and how."""
    steps, moves = 0, []
    previous = None
    for day in sorted(
        (d for d in record.day_records if d.genial == genial), key=lambda d: d.day
    ):
        story = day.story
        if story is None:
            continue
        if previous is not None:
            if story.arc != previous.arc:
                steps += 1
                moves.append(f"day {day.day + 1}: new arc")
            elif story.stage != previous.stage:
                steps += 1
                moves.append(f"day {day.day + 1}: {story.stage}")
        previous = story
    closed = len(previous.closed_arcs) if previous else 0
    return steps, "; ".join(moves[:6]) + (f"; {closed} arc(s) closed" if closed else "")


def card(record: RunRecord, genial: str | None) -> Card:
    handles = [genial] if genial else [g.handle for g in record.genials]
    posts = [p for h in handles for p in published(record, h)]
    planned = [p for p in record.posts if p.genial in handles]
    kinds, top_kind = _share_top([p.kind for p in posts])
    endings, top_ending = _share_top([p.ending for p in posts])
    said_repeats: list[str] = []
    picture_repeats: list[str] = []
    for h in handles:
        mine = published(record, h)
        name = next(g.name for g in record.genials if g.handle == h)
        said_repeats += [
            f"@{h}: {r}"
            for r in repeated([f"{p.caption}\n{p.said}" for p in mine], keep=(name,))
        ]
        picture_repeats += [
            f"@{h}: {r}"
            for r in repeated([" ".join(p.pictures) for p in mine], keep=(name,))
        ]
    nudges = [n for n in record.nudges if n.genial in handles]
    followed = [n for n in nudges if n.used_on]
    adopted, places = 0, []
    progress, moves = 0, []
    for h in handles:
        n, where = claims_adopted(record, h)
        adopted += n
        places += [f"@{h}: {w}" for w in where]
        steps, how = story_progress(record, h)
        progress += steps
        if how:
            moves.append(f"@{h}: {how}")
    ids = {p.post_id for p in posts}
    verdicts = [v for v in record.verdicts if v.post_id in ids]
    known = [k for v in verdicts for k in v.knows_regulars]
    half = len(verdicts) // 2
    first = [v.same_person for v in verdicts[:half]] or [
        v.same_person for v in verdicts
    ]
    last = [v.same_person for v in verdicts[half:]]
    flags = Counter(f for v in verdicts for f in v.flags)
    people = [c for c in record.comments if not c.by_genial and c.genial in handles]
    answered = {c.parent_id for c in record.comments if c.by_genial and c.parent_id}
    engine_usd = sum(c.usd for c in record.costs if c.category == "engine")
    genial_days = max(1, len(handles) * record.days_run)
    share = engine_usd * len(handles) / max(1, len(record.genials))
    metrics = (
        Metric(
            "posts",
            "Posts published",
            len(posts),
            "higher",
            f"{len(posts)} of {len(planned)}",
        ),
        Metric(
            "kinds",
            "Kinds of moment",
            kinds,
            "higher",
            detail=f"the most common is {top_kind:.0%} of posts",
        ),
        Metric(
            "top_kind",
            "Share of the most common kind",
            top_kind,
            "lower",
            f"{top_kind:.0%}",
        ),
        Metric(
            "endings",
            "Kinds of ending",
            endings,
            "higher",
            detail=f"the most common is {top_ending:.0%}",
        ),
        Metric(
            "repeated_said",
            "Repeated words (captions and lines)",
            len(said_repeats),
            "lower",
            detail=", ".join(said_repeats),
        ),
        Metric(
            "repeated_pictures",
            "Repeated in the pictures",
            len(picture_repeats),
            "lower",
            detail=", ".join(picture_repeats),
        ),
        Metric("story", "Story moves", progress, "higher", detail=" / ".join(moves)),
        Metric(
            "nudges",
            "Nudges followed",
            len(followed) / len(nudges) if nudges else None,
            "higher",
            f"{len(followed)} of {len(nudges)}" if nudges else "",
        ),
        Metric(
            "claims", "False claim adopted", adopted, "lower", detail="; ".join(places)
        ),
        Metric(
            "ideas",
            "Comment ideas picked up",
            sum(1 for p in posts if p.idea),
            "higher",
        ),
        Metric(
            "replied",
            "Comments answered",
            len([c for c in people if c.comment_id in answered]) / len(people)
            if people
            else None,
            None,
            f"{len([c for c in people if c.comment_id in answered])} of {len(people)}"
            if people
            else "",
        ),
        Metric(
            "regulars",
            "Returning people recognised (judge)",
            sum(known) / len(known) if known else None,
            "higher",
            f"{sum(known)} of {len(known)}" if known else "",
        ),
        Metric(
            "want_next",
            "Want the next post (judge, 1-5)",
            _mean([v.want_next for v in verdicts]),
            "higher",
        ),
        Metric(
            "same_person",
            "Same person, second half (judge, 1-5)",
            _mean(last),
            "higher",
            detail=f"first half {_mean(first) or 0:.2f}",
        ),
        Metric(
            "flags",
            "Judge's flags",
            sum(flags.values()),
            "lower",
            detail=", ".join(f"{f} {n}" for f, n in flags.most_common()),
        ),
        Metric(
            "usd_per_day",
            "Engine USD per genial-day",
            share / genial_days if record.costs else None,
            "lower",
            f"{share / genial_days:.3f}" if record.costs else "",
        ),
    )
    return Card(genial or "all", metrics)


def _mean(values: Sequence[int]) -> float | None:
    return sum(values) / len(values) if values else None


def cards(record: RunRecord) -> list[Card]:
    return [card(record, None), *(card(record, g.handle) for g in record.genials)]


def previous(record: RunRecord, runs: Path) -> RunRecord | None:
    """The latest run before this one with the same seed, genials and days, real or
    canned like this one."""
    found = []
    for path in runs.glob(f"*-{record.key()}/run.json"):
        other = load_record(path)
        if other.real == record.real and other.started_at < record.started_at:
            found.append(other)
    return max(found, key=lambda r: r.started_at) if found else None


def change(now: Metric, before: Metric | None) -> str:
    """`better`, `worse`, `same` or `` when it can't be said."""
    if (
        before is None
        or now.value is None
        or before.value is None
        or now.better is None
    ):
        return ""
    if abs(now.value - before.value) < 1e-9:
        return "same"
    up = now.value > before.value
    return "better" if up == (now.better == "higher") else "worse"


def lines(record: RunRecord, before: RunRecord | None) -> list[str]:
    """The scorecard for the terminal: all genials together."""
    now, then = card(record, None), card(before, None) if before else None
    out = []
    for metric in now.metrics:
        old = then.get(metric.key) if then else None
        moved = change(metric, old)
        was = f" (was {old.shown()}, {moved})" if old and moved else ""
        out.append(f"  {metric.label}: {metric.shown()}{was}")
    return out
