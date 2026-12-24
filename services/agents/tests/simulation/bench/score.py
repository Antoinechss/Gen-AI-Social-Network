"""A run's scorecard, by code from the run record, and its comparison with the previous
run of the same seed, genials and days.

Nothing here asks a model: the judge's own scores are read from its verdicts."""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Literal

from genai_social.agents.reasoning.brief import same_thread
from genai_social.agents.reasoning.improvise import PICK_STEP
from genai_social.agents.reasoning.repetition import _of
from genai_social.agents.reasoning.reply_checks import JOKE_DAYS, came_back
from tests.simulation.bench.record import (
    NudgeRecord,
    PostRecord,
    RunRecord,
    SeasonVerdict,
    load_record,
)

Better = Literal["higher", "lower"] | None
REPEATED_SHARE = 0.25
"""A word or expression is repeated when it is in this share of a genial's posts (and in
3 at least)."""


DOMINANT = 0.4
"""A season where more of its events than this are of one type is flagged: drama, or
comedy, has become a tic (docs/plans/storyline-v2.md)."""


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


def fixation(season: SeasonVerdict) -> tuple[float, str]:
    """The largest share of the feed about one concrete thing, and which."""
    if not season.posts:
        return 0.0, ""
    if season.returning is not None:
        if not season.returning:
            return 1 / len(season.posts), "nothing twice"
        top = max(season.returning, key=lambda r: len(r.post_ids))
        return len(top.post_ids) / len(season.posts), top.what
    about, count = Counter(p.about for p in season.posts).most_common(1)[0]
    return count / len(season.posts), about


DETOURS_A_WEEK = 3
"""Small moments beside the story that a genial may post in 7 days: they aren't expected to
change anything (ADR 0069). Past it they count like any other post."""


def detours(season: SeasonVerdict, days: int) -> list[str]:
    """The detours of a feed that are within what a genial may post in that time."""
    most = max(1, round(DETOURS_A_WEEK * days / 7))
    return [p.post_id for p in season.posts if p.detour][:most]


def top_event(season: SeasonVerdict) -> tuple[float, str]:
    """The share of the season's events that are of its most common type, and which."""
    events = [p.event for p in season.posts if p.event != "nothing"]
    if not events:
        return 0.0, ""
    event, count = Counter(events).most_common(1)[0]
    return count / len(events), event


def _share(values: Sequence[bool | None]) -> float | None:
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None


def _percent(value: float | None) -> str:
    return "" if value is None else f"{value:.0%}"


def story_metrics(
    record: RunRecord, handles: Sequence[str], ids: set[str | None]
) -> list[Metric]:
    """The judge's view of the story (storyline v2). Over several genials, the fixation
    and the dominant type are the worst one's: an average would hide it."""
    verdicts = [v for v in record.verdicts if v.post_id in ids]
    seasons = [s for s in record.seasons if s.genial in handles]
    beside = {i for s in seasons for i in detours(s, record.days_run)}
    events = _share([v.something_changes for v in verdicts if v.post_id not in beside])
    strange = [v.cold for v in verdicts if v.cold is not None]
    own = [s.own for s in seasons if s.own is not None]
    bold = [s.boldness for s in seasons if s.boldness is not None]
    loops = _share([v.open_loop for v in verdicts])
    follows = _share([p.follows for s in seasons for p in s.posts])
    fixed = {s.genial: fixation(s) for s in seasons}
    types = {s.genial: top_event(s) for s in seasons}
    arcs = sum(s.arcs for s in seasons)
    full = [
        f"@{s.genial}: {c.name}"
        for s in seasons
        for c in s.characters
        if c.want and c.flaw
    ]
    worst = max((share for share, _ in fixed.values()), default=None)
    top = max((share for share, _ in types.values()), default=None)
    return [
        Metric(
            "wait_next",
            "Would wait a week, or pay, for the next (judge, 1-5)",
            _mean([v.wait_next for v in verdicts if v.wait_next is not None]),
            "higher",
        ),
        Metric(
            "events",
            "Posts where something changes (detours left out)",
            events,
            "higher",
            _percent(events),
        ),
        Metric(
            "cold",
            "A stranger gets the post by itself (judge, 1-5)",
            _mean(strange),
            "higher",
            detail=f"{sum(c >= 4 for c in strange)} of {len(strange)} at 4 or 5"
            if strange
            else "",
        ),
        Metric(
            "own_arc",
            "The main story comes from who the genial is (judge, 1-5)",
            _mean(own),
            "higher",
            detail="; ".join(
                f"@{s.genial} ({s.own}/5): {s.main_arc or 'none'}"
                for s in seasons
                if s.own is not None
            ),
        ),
        Metric(
            "boldness",
            "Moments a stranger would stop for (judge, 1-5)",
            _mean(bold),
            "higher",
            detail=", ".join(
                f"@{s.genial} {s.boldness}" for s in seasons if s.boldness is not None
            ),
        ),
        Metric(
            "detours",
            "Posts beside the main story",
            sum(p.detour for s in seasons for p in s.posts) if seasons else None,
            "lower",
            detail=", ".join(
                f"@{s.genial}: {sum(p.detour for p in s.posts)}" for s in seasons
            ),
        ),
        Metric(
            "open_loops",
            "Posts that leave a question",
            loops,
            "higher",
            _percent(loops),
        ),
        Metric(
            "fixation",
            "Fixation index (worst genial)",
            worst,
            "lower",
            _percent(worst),
            ", ".join(f"@{g}: {what} {s:.0%}" for g, (s, what) in fixed.items()),
        ),
        Metric(
            "event_type",
            "Share of the most common type of event (worst genial)",
            top,
            "lower",
            _percent(top),
            ", ".join(
                f"@{g}: {what} {s:.0%}" + (" (dominates)" if s > DOMINANT else "")
                for g, (s, what) in types.items()
            ),
        ),
        Metric(
            "continuity",
            "The feed is one story (judge, 1-5)",
            _mean([s.continuity for s in seasons]),
            "higher",
        ),
        Metric(
            "follows",
            "Posts that follow from an earlier one",
            follows,
            "higher",
            _percent(follows),
        ),
        Metric(
            "twists",
            "Twists per storyline",
            sum(s.twists for s in seasons) / arcs if arcs else None,
            "higher",
            detail=f"{arcs} storylines" if seasons else "",
        ),
        Metric(
            "characters",
            "Side characters with a want and a flaw",
            len(full) if seasons else None,
            "higher",
            detail=", ".join(full),
        ),
    ]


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
    landed = [p for p in posts if p.pays_off]
    most_open, longest_open = open_threads(record, handles)
    closed, reopened = still_open(record, handles)
    picks, retelling, kept_retelling = retold(record, handles)
    again = lines_again(record, handles)
    answered = {c.parent_id for c in record.comments if c.by_genial and c.parent_id}
    engine_usd = sum(c.usd for c in record.costs if c.category == "engine")
    genial_days = max(1, len(handles) * record.days_run)
    share = engine_usd * len(handles) / max(1, len(record.genials))
    tries = sum(record.first_tries.values())
    refused = (
        tries / (3 * len(planned))
        if record.first_tries and planned and not genial
        else None
    )
    metrics = (
        *story_metrics(record, handles, ids),
        Metric(
            "posts",
            "Posts published",
            len(posts),
            "higher",
            f"{len(posts)} of {len(planned)}",
        ),
        Metric("dropped", "Posts dropped", len(planned) - len(posts), "lower"),
        Metric(
            "first_tries",
            "Plans, drafts and specs refused at the first try",
            refused,
            "lower",
            _percent(refused),
            ", ".join(f"{k} {n}" for k, n in sorted(record.first_tries.items())),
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
            "nudge_delay",
            "Nudge delay (plans offered, until taken)",
            _mean([n.offered for n in followed]),
            "lower",
            _delay(followed),
        ),
        Metric(
            "payoffs",
            "Posts that landed a due thread",
            len(landed) / len(posts) if posts else None,
            "higher",
            f"{len(landed)} of {len(posts)}" if posts else "",
        ),
        Metric(
            "still_open",
            "Threads still open after their payoff",
            reopened,
            "lower",
            detail=f"of {closed} paid off",
        ),
        Metric("open_most", "Threads open at once, most", most_open, "lower"),
        Metric(
            "open_longest",
            "Longest a thread stayed open (posts)",
            longest_open,
            "lower",
        ),
        Metric(
            "retold",
            "Candidates retelling a posted moment",
            retelling,
            "lower",
            detail=f"{kept_retelling} kept, in {picks} picks",
        ),
        Metric(
            "reply_lines",
            f"Replies saying a line again within {JOKE_DAYS} days",
            len(again),
            "lower",
            detail=", ".join(sorted(set(again))[:8]),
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


def open_threads(record: RunRecord, handles: Sequence[str]) -> tuple[int, int]:
    """(the most threads a brief had open at once; the most posts a thread not kept open
    had been open in), over the run (ADR 0080)."""
    stories = [d.story for d in record.day_records if d.genial in handles and d.story]
    most = max((len(s.open) for s in stories), default=0)
    longest = max((n for s in stories for n in s.open_posts), default=0)
    return most, longest


def still_open(record: RunRecord, handles: Sequence[str]) -> tuple[int, int]:
    """(threads paid off, followed by another post; of them, those the brief of that next
    post still had open, in any words) (ADR 0081)."""
    briefs = {
        (d.genial, d.day): d.story.open
        for d in record.day_records
        if d.genial in handles and d.story
    }
    closed = reopened = 0
    for handle in handles:
        posts = [p for p in record.posts if p.genial == handle]
        for post, after in pairwise(posts):
            if not post.closes:
                continue
            closed += 1
            if any(
                same_thread(t, post.closes) for t in briefs.get((handle, after.day), ())
            ):
                reopened += 1
    return closed, reopened


_KEPT = re.compile(r"kept (\d+) \((.*?)\);")


def retold(record: RunRecord, handles: Sequence[str]) -> tuple[int, int, int]:
    """(picks; candidates the reader found retelling a posted moment; of them, kept)."""
    picks = marked = kept = 0
    for day in record.day_records:
        if day.genial not in handles:
            continue
        for check in day.checks:
            found = _KEPT.search(check) if check.startswith(PICK_STEP) else None
            if not found:
                continue
            picks += 1
            marks = found.group(2).split(" | ")
            retelling = [m.split(":")[0] for m in marks if m.endswith("retells")]
            marked += len(retelling)
            kept += found.group(1) in retelling
    return picks, marked, kept


def lines_again(record: RunRecord, handles: Sequence[str]) -> list[str]:
    """The lines replies of a genial said again within JOKE_DAYS days, one per reply that
    did: what neither its posts nor the comment answered say (ADR 0080)."""
    said = {
        c.comment_id: f"{c.text} {c.author.replace('_', ' ')}" for c in record.comments
    }
    found: list[str] = []
    for h in handles:
        posts = " ".join(f"{p.caption} {p.said}" for p in published(record, h))
        replies = sorted(
            (c for c in record.comments if c.by_genial and c.author == h),
            key=lambda c: c.at,
        )
        for n, reply in enumerate(replies):
            lately = [
                r.text
                for r in replies[:n]
                if (reply.at - r.at).total_seconds() < JOKE_DAYS * 86400
            ]
            allowed = f"{posts} {said.get(reply.parent_id or '', '')}"
            if line := came_back(reply.text, lately, allowed):
                found.append(f"@{h}: {line}")
    return found


def _delay(followed: Sequence[NudgeRecord]) -> str:
    """How long the nudges that were taken waited: in plans offered, and in hours."""
    if not followed:
        return ""
    plans = [n.offered for n in followed]
    hours = [n.hours for n in followed if n.hours is not None]
    text = f"{sum(plans) / len(plans):.1f} plans on average, at most {max(plans)}"
    if hours:
        text += (
            f"; {sum(hours) / len(hours):.0f} h on average, at most {max(hours):g} h"
        )
    return text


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
    # The same run judged again (`judge`) has the same start: the one with the newer view.
    return max(found, key=lambda r: (r.started_at, bool(r.seasons))) if found else None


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
