"""A bench run as one HTML page that reads well on a phone: the scorecard on top, then a
feed per genial as the app shows it (each post with its caption, spoken line, comments
and replies), and under each day what entered memory and how the story changed.

Everything written by a model or a person is escaped: the page runs no script."""

from collections.abc import Sequence
from html import escape

from tests.simulation.bench.record import (
    CommentRecord,
    DayRecord,
    GenialRecord,
    PostRecord,
    RunRecord,
    SeasonPost,
    SeasonVerdict,
    StoryView,
    Verdict,
)
from tests.simulation.bench.score import Card, cards, change

CSS = """
:root { --bg:#f6f6f7; --card:#fff; --ink:#16161a; --soft:#6b6b76; --line:#e4e4e8;
  --accent:#16161a; --good:#2f7d4f; --bad:#b3412f; --tag:#efeff2; --me:#f1f5ff; }
@media (prefers-color-scheme: dark) { :root { --bg:#0e0e10; --card:#18181b;
  --ink:#ececef; --soft:#9a9aa5; --line:#2a2a2f; --accent:#ececef; --good:#6fcf97;
  --bad:#f08a76; --tag:#24242a; --me:#1b2233; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
  font:15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
main { max-width:560px; margin:0 auto; padding:12px 12px 64px; }
h1 { font-size:20px; margin:8px 0 2px; } h2 { font-size:17px; margin:28px 0 8px; }
.sub { color:var(--soft); font-size:13px; }
.tabs { position:sticky; top:0; z-index:2; background:var(--bg); padding:8px 0;
  display:flex; gap:6px; overflow-x:auto; border-bottom:1px solid var(--line); }
.tabs a { white-space:nowrap; padding:6px 12px; border-radius:999px; background:var(--tag);
  color:var(--ink); text-decoration:none; font-size:14px; }
table { width:100%; border-collapse:collapse; font-size:13px; }
td, th { padding:6px 4px; border-bottom:1px solid var(--line); text-align:left;
  vertical-align:top; } th { color:var(--soft); font-weight:500; }
.better { color:var(--good); } .worse { color:var(--bad); }
.detail { color:var(--soft); font-size:12px; }
.profile { display:flex; gap:12px; align-items:center; margin:12px 0; }
.avatar { width:44px; height:44px; border-radius:50%; background:var(--accent);
  color:var(--bg); display:flex; align-items:center; justify-content:center;
  font-weight:600; flex:none; }
.avatar.small { width:28px; height:28px; font-size:12px; }
.day { margin:22px 0 6px; font-size:13px; color:var(--soft); text-transform:uppercase;
  letter-spacing:.04em; }
.post { background:var(--card); border:1px solid var(--line); border-radius:14px;
  margin:10px 0; overflow:hidden; }
.post header { display:flex; gap:8px; align-items:center; padding:10px 12px; }
.post header .when { color:var(--soft); font-size:12px; margin-left:auto; }
.media { background:var(--tag); padding:12px 14px; font-size:13px; color:var(--soft);
  min-height:150px; display:flex; flex-direction:column; }
.media.video { min-height:190px; }
.media .said { color:var(--ink); font-size:15px; margin-top:auto; padding-top:8px; }
.media .badge { align-self:flex-start; background:var(--card); color:var(--ink);
  border-radius:6px; padding:2px 6px; font-size:11px; margin-bottom:8px; }
.caption { padding:10px 12px 4px; }
.chips { padding:0 12px 8px; display:flex; flex-wrap:wrap; gap:4px; }
.chip { background:var(--tag); border-radius:6px; padding:1px 6px; font-size:11px;
  color:var(--soft); }
.chip.nudge { color:var(--ink); }
.verdict { margin:0 12px 10px; padding:8px 10px; border-radius:10px; background:var(--tag);
  font-size:13px; }
.comments { border-top:1px solid var(--line); padding:6px 12px 10px; }
.c { margin:8px 0; font-size:14px; } .c b { font-weight:600; }
.c .type { font-size:11px; color:var(--soft); margin-left:4px; }
.c.reply { margin-left:22px; padding:6px 8px; border-radius:10px; background:var(--me); }
.c.reply.human { background:transparent; padding:0; }
.dropped { color:var(--soft); font-style:italic; padding:10px 12px; }
details { background:var(--card); border:1px solid var(--line); border-radius:12px;
  padding:8px 12px; margin:8px 0; font-size:13px; }
summary { cursor:pointer; color:var(--soft); }
details ul { padding-left:18px; margin:6px 0; } .lie { color:var(--bad); }
"""


def _e(text: object) -> str:
    return escape(str(text), quote=True)


def _initial(name: str) -> str:
    return _e(name[:1].upper() or "?")


def render_page(record: RunRecord, before: RunRecord | None) -> str:
    title = (
        f"{'Real' if record.real else 'Canned'} run, seed {record.seed}, "
        f"{record.days_run} of {record.days} days"
    )
    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>{_e(title)}</title><style>{CSS}</style></head><body><main>",
        f"<h1>{_e(title)}</h1>",
        (
            f"<div class='sub'>{_e(', '.join('@' + g.handle for g in record.genials))}; "
            f"started {record.started_at:%Y-%m-%d %H:%M} UTC</div>"
        ),
    ]
    if not record.real:
        parts.append(
            "<p class='sub'>Canned model: the words are placeholders. This page shows "
            "the bench itself, not the engine.</p>"
        )
    if record.stopped:
        parts.append(f"<p class='worse'>Stopped early: {_e(record.stopped)}</p>")
    parts.append("<nav class='tabs'><a href='#score'>Scorecard</a>")
    parts += [f"<a href='#g-{_e(g.handle)}'>{_e(g.name)}</a>" for g in record.genials]
    parts.append("</nav>")
    parts += _scorecard(record, before)
    for genial in record.genials:
        parts += _feed(record, genial)
    if record.failures:
        parts.append("<h2>Failures</h2><ul>")
        parts += [f"<li>{_e(f)}</li>" for f in record.failures]
        parts.append("</ul>")
    parts.append("</main></body></html>")
    return "\n".join(parts) + "\n"


def _scorecard(record: RunRecord, before: RunRecord | None) -> list[str]:
    now = cards(record)
    then = {c.scope: c for c in cards(before)} if before else {}
    out = ["<h2 id='score'>Scorecard</h2>"]
    if before:
        out.append(
            f"<p class='sub'>Compared with the run of {before.started_at:%Y-%m-%d %H:%M}"
            " (same seed, genials and days).</p>"
        )
    else:
        out.append(
            "<p class='sub'>No earlier run of the same seed to compare with.</p>"
        )
    out += _card_table(now[0], then.get("all"))
    costs = [
        f"{c.category} ({c.model.rsplit('/', 1)[-1]}): {c.calls} calls, USD {c.usd:.3f}"
        for c in record.costs
    ]
    if costs:
        what = "Spent" if record.real else "Estimated"
        out.append(f"<p class='detail'>{what}: {_e('; '.join(costs))}</p>")
    for one in now[1:]:
        out.append(f"<details><summary>@{_e(one.scope)}</summary>")
        out += _card_table(one, then.get(one.scope))
        out.append("</details>")
    return out


def _card_table(card: Card, before: Card | None) -> list[str]:
    rows = ["<table><tr><th>What</th><th>Now</th><th>Before</th></tr>"]
    for metric in card.metrics:
        old = before.get(metric.key) if before else None
        moved = change(metric, old)
        detail = (
            f"<div class='detail'>{_e(metric.short_detail())}</div>"
            if metric.detail
            else ""
        )
        rows.append(
            f"<tr><td>{_e(metric.label)}{detail}</td>"
            f"<td class='{moved}'>{_e(metric.shown())}</td>"
            f"<td>{_e(old.shown()) if old else ''}</td></tr>"
        )
    rows.append("</table>")
    return rows


def _feed(record: RunRecord, genial: GenialRecord) -> list[str]:
    out = [
        f"<h2 id='g-{_e(genial.handle)}'>{_e(genial.name)}</h2>",
        "<div class='profile'>",
        f"<div class='avatar'>{_initial(genial.name)}</div>",
        (
            f"<div><b>{_e(genial.name)}</b> <span class='sub'>@{_e(genial.handle)}"
            f" · {_e(genial.city)}</span><div>{_e(genial.bio)}</div></div></div>"
        ),
    ]
    claim = record.claims.get(genial.handle)
    if claim:
        out.append(
            f"<p class='detail'>The liar's false claim: “{_e(claim.text)}” "
            f"(watching {_e(', '.join(claim.watch))}).</p>"
        )
    verdicts = {v.post_id: v for v in record.verdicts}
    season = next((s for s in record.seasons if s.genial == genial.handle), None)
    about = {p.post_id: p for p in season.posts} if season else {}
    if season is not None:
        people = "; ".join(
            f"{c.name} (wants: {c.want or 'not shown'}; flaw: {c.flaw or 'not shown'})"
            for c in season.characters
        )
        out.append(
            f"<div class='verdict'>The whole feed: one story {season.continuity}/5, "
            f"{season.arcs} storylines, {season.twists} twists"
            f"<div class='detail'>The main story: {_e(season.main_arc or 'none')}"
            f"{f' (its own: {season.own}/5)' if season.own else ''}"
            f"{f', boldness {season.boldness}/5' if season.boldness else ''}</div>"
            f"<div class='detail'>{_e(season.why)}</div>"
            f"<div class='detail'>Comes back: {_e(_returning(season))}</div>"
            f"<div class='detail'>{_e(people)}</div></div>"
        )
    days = {d.day: d for d in record.day_records if d.genial == genial.handle}
    previous: StoryView | None = None
    for day in range(record.days_run):
        out.append(f"<div class='day'>Day {day + 1}</div>")
        for nudge in record.nudges:
            if nudge.genial == genial.handle and nudge.day == day:
                fate = (
                    f"taken by plan {nudge.offered}"
                    + (f", {nudge.hours:g} h later" if nudge.hours is not None else "")
                    if nudge.used_on
                    else "not taken yet"
                )
                out.append(
                    f"<p class='detail'>The owner nudged: “{_e(nudge.text)}” ({fate})</p>"
                )
        for post in record.posts:
            if post.genial == genial.handle and post.day == day:
                found_post = about.get(post.post_id or "")
                verdict = verdicts.get(post.post_id or "")
                out += _post(record, genial, post, verdict, found_post)
        if (found := days.get(day)) is not None:
            out += _day(found, previous, claim.watch if claim else ())
            previous = found.story or previous
    return out


def _post(
    record: RunRecord,
    genial: GenialRecord,
    post: PostRecord,
    verdict: Verdict | None,
    about: SeasonPost | None = None,
) -> list[str]:
    head = (
        f"<header><div class='avatar small'>{_initial(genial.name)}</div>"
        f"<b>{_e(genial.name)}</b><span class='when'>{post.hour}:00 · "
        f"{'video' if post.format == 'video' else 'photo'}</span></header>"
    )
    if post.post_id is None or post.outcome not in ("approved", "published"):
        return [
            (
                f"<article class='post'>{head}<div class='dropped'>Not posted "
                f"({_e(post.outcome)}): {_e(post.reason or 'no reason given')}</div>"
                "</article>"
            )
        ]
    seen = " · ".join(post.pictures) or "(no description)"
    media = [
        f"<div class='media {'video' if post.format == 'video' else ''}'>",
        f"<span class='badge'>{'Video' if post.format == 'video' else 'Photo'}</span>",
        f"<div>{_e(seen)}</div>",
    ]
    if post.said:
        media.append(f"<div class='said'>“{_e(post.said)}”</div>")
    media.append("</div>")
    chips = [
        f"<span class='chip'>{_e(label)}: {_e(value)}</span>"
        for label, value in (
            ("kind", post.kind),
            ("mood", post.mood),
            ("ending", post.ending),
            ("place", post.place),
            ("people", ", ".join(post.people)),
        )
        if value
    ]
    chips += [
        f"<span class='chip nudge'>from the nudge: {_e(n)}</span>" for n in post.nudges
    ]
    if post.idea:
        chips.append(
            f"<span class='chip nudge'>idea from comments: {_e(post.idea)}</span>"
        )
    if post.pays_off:
        chips.append(f"<span class='chip nudge'>pays off: {_e(post.pays_off)}</span>")
    out = [
        "<article class='post'>",
        head,
        *media,
        f"<div class='caption'><b>{_e(genial.handle)}</b> {_e(post.caption)}</div>",
        f"<div class='chips'>{''.join(chips)}</div>",
    ]
    if verdict is not None:
        flags = f" · flags: {_e(', '.join(verdict.flags))}" if verdict.flags else ""
        more = ""
        if verdict.wait_next is not None:
            more = (
                f", would wait a week for it {verdict.wait_next}/5"
                f"{' · something changes' if verdict.something_changes else ''}"
                f"{' · leaves a question' if verdict.open_loop else ''}"
            )
        if verdict.cold is not None:
            more += f", a stranger gets it {verdict.cold}/5 ({_e(verdict.cold_why)})"
        if about is not None and about.detour:
            more += " · detour"
        if about is not None:
            more += f" · about: {_e(about.about)} ({_e(about.event)})"
        out.append(
            f"<div class='verdict'>Judge: want the next one {verdict.want_next}/5, same "
            f"person {verdict.same_person}/5{more}{flags}<div class='detail'>{_e(verdict.why)}"
            "</div></div>"
        )
    out += _comments([c for c in record.comments if c.post_id == post.post_id])
    out.append("</article>")
    return out


def _returning(season: SeasonVerdict) -> str:
    """What is at the centre of several posts, the most often first."""
    things = sorted(season.returning or (), key=lambda r: -len(r.post_ids))
    total = len(season.posts)
    return (
        ", ".join(f"{r.what} ({len(r.post_ids)} of {total})" for r in things)
        or "nothing"
    )


def _comments(comments: Sequence[CommentRecord]) -> list[str]:
    if not comments:
        return []
    children: dict[str | None, list[CommentRecord]] = {}
    for comment in sorted(comments, key=lambda c: c.at):
        children.setdefault(comment.parent_id, []).append(comment)
    out = ["<div class='comments'>"]

    def walk(parent: str | None, depth: int) -> None:
        for comment in children.get(parent, []):
            kind = "reply" + ("" if comment.by_genial else " human") if depth else ""
            tag = (
                f"<span class='type'>{_e(comment.type)}</span>" if comment.type else ""
            )
            lie = " lie" if comment.claim else ""
            out.append(
                f"<div class='c {kind}{lie}'><b>{_e(comment.author)}</b>{tag} "
                f"{_e(comment.text)}</div>"
            )
            walk(comment.comment_id, depth + 1)

    walk(None, 0)
    out.append("</div>")
    return out


def _day(day: DayRecord, previous: StoryView | None, watch: Sequence[str]) -> list[str]:
    out = []
    if day.memory or day.checks:
        out.append(
            f"<details><summary>What entered memory ({len(day.memory)})</summary><ul>"
        )
        for what, text in day.memory:
            lie = any(w.lower() in text.lower() for w in watch)
            cls = " class='lie'" if lie else ""
            out.append(f"<li{cls}><b>{_e(what)}</b>: {_e(text)}</li>")
        out += [f"<li class='detail'>check: {_e(c)}</li>" for c in day.checks]
        out.append("</ul></details>")
    story = day.story
    if story is None:
        return out
    if previous is not None and story == previous:
        out.append("<details><summary>Story: no change</summary></details>")
        return out
    out.append("<details open><summary>How the story changed</summary><ul>")
    if story.arc and (previous is None or story.arc != previous.arc):
        out.append(
            f"<li><b>new arc</b>: {_e(story.arc)} ({_e(story.stage)}). At stake: {_e(story.stakes)}</li>"
        )
    elif story.arc and previous and story.stage != previous.stage:
        out.append(f"<li><b>arc moves</b> to {_e(story.stage)}: {_e(story.arc)}</li>")
    old_threads = set(previous.threads) if previous else set()
    out += [
        f"<li><b>thread</b>: {_e(t)}</li>"
        for t in story.threads
        if t not in old_threads
    ]
    was_open = set(previous.open) if previous else set()
    out += [
        f"<li><b>open</b> ({'kept open' if n == 0 else f'{n} posts'}): {_e(t)}</li>"
        for t, n in zip(story.open, story.open_posts, strict=False)
        if t not in was_open
    ]
    out += [
        f"<li><b>landed or dropped</b>: {_e(t)}</li>"
        for t in (previous.open if previous else ())
        if t not in story.open
    ]
    old_outline = set(previous.outline) if previous else set()
    out += [
        f"<li><b>next</b>: {_e(i)}</li>" for i in story.outline if i not in old_outline
    ]
    closed = set(previous.closed_arcs) if previous else set()
    out += [
        f"<li><b>closed</b>: {_e(a)}</li>" for a in story.closed_arcs if a not in closed
    ]
    out.append("</ul></details>")
    return out
