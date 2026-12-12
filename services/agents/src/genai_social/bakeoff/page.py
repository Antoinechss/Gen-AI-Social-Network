"""The blind page of round 1: audio labelled A, B, C for each character, and, closed
until the owner has listened, which model each label is, and what each cost."""

import shutil
from decimal import Decimal
from html import escape
from pathlib import Path

from genai_social.bakeoff.plan import CHARACTERS, DESIGN_MODELS, LINE_1, LINE_2
from genai_social.bakeoff.run import State

CSS = """
:root{--bg:#fbfbfa;--fg:#1d1d1f;--muted:#5d5d63;--line:#dcdcd8;--card:#f3f3f0;--accent:#5b3fd1;--focus:#5b3fd1}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#151517;--fg:#ececee;--muted:#a0a0a8;--line:#34343a;--card:#1d1d20;--accent:#a592ff;--focus:#a592ff;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#151517;--fg:#ececee;--muted:#a0a0a8;--line:#34343a;--card:#1d1d20;--accent:#a592ff;--focus:#a592ff;color-scheme:dark}
body{background:var(--bg);color:var(--fg);font:16px/1.55 Inter,system-ui,sans-serif;margin:0;
padding-block:2rem 4rem;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
main{max-width:46rem;margin:0 auto}
h1{font:600 1.7rem/1.2 "Space Grotesk",Inter,system-ui,sans-serif;margin:0 0 .5rem;text-wrap:balance}
h2{font:600 1.2rem/1.3 "Space Grotesk",Inter,system-ui,sans-serif;margin:2.2rem 0 .2rem;padding-top:1.1rem;border-top:1px solid var(--line)}
.note,.look{color:var(--muted);font-size:.93rem;margin:.2rem 0}
.row{display:flex;align-items:center;gap:1rem;margin:.7rem 0;min-width:0}
.row b{flex:none;width:2rem;height:2rem;border-radius:50%;display:grid;place-items:center;background:var(--card);border:1px solid var(--line)}
audio{flex:1;min-width:0;max-width:100%}
blockquote{margin:1rem 0;padding:.4rem 1rem;border-left:3px solid var(--accent);background:var(--card)}
.scroll{overflow-x:auto}table{border-collapse:collapse;margin:.6rem 0;font-variant-numeric:tabular-nums}
td,th{padding:.3rem .9rem .3rem 0;border-bottom:1px solid var(--line);text-align:left}
details{margin-top:2.4rem;border-top:1px solid var(--line);padding-top:1rem}summary{cursor:pointer;font-weight:600}
:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
"""
HEAD = (
    "<title>Voice bake-off round 1</title>"
    "<meta name='claude:viewport-fit-sides' content='cover'>"
    "<link rel='stylesheet' href='https://fonts.googleapis.com/css2?"
    "family=Inter:wght@400;600&family=Space+Grotesk:wght@600&display=swap'>"
)
"""The file is published as an artifact page: its skeleton (doctype, charset, viewport)
is added when it is published."""


def write_page(state: State, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    (out / "audio").mkdir(exist_ok=True)
    labels = state.data["labels"]
    parts = [
        (
            "<h1>Voice bake-off, round 1</h1>"
            "<p class=note>Each character was given to every model as the same short "
            "description, and every voice says the same two lines (one laughing and "
            "hesitating, one shouting). Labels are drawn at random for each character: "
            "A for one character is not A for another. Listen first; the key is at the "
            "bottom.</p>"
            f"<blockquote>{escape(LINE_1)}<br>{escape(LINE_2)}</blockquote>"
        )
    ]
    for character in CHARACTERS:
        rows = ""
        for model, label in sorted(labels[character.key].items(), key=lambda m: m[1]):
            entry = state.item(f"{character.key}/{model}")
            if entry.get("status") != "done":
                continue
            shutil.copyfile(state.folder / entry["audio"], out / entry["audio"])
            rows += (
                f"<div class=row><b>{label}</b>"
                f"<audio controls preload=none src='{escape(entry['audio'])}'></audio></div>"
            )
        parts.append(
            f"<h2>{escape(character.name)}</h2>"
            f"<p class=look>{escape(character.look)}</p>"
            f"<p class=look>Voice brief: {escape(character.voice)}.</p>{rows}"
        )
    parts.append(_key(state))
    page = out / "index.html"
    page.write_text(
        f"{HEAD}<style>{CSS}</style>" + "".join(parts) + "</main>", encoding="utf-8"
    )
    return page


def _key(state: State) -> str:
    lines, total = "", Decimal(0)
    for character in CHARACTERS:
        for model, label in sorted(
            state.data["labels"][character.key].items(), key=lambda m: m[1]
        ):
            entry = state.item(f"{character.key}/{model}")
            cost = Decimal(entry.get("cost_usd", "0"))
            total += cost
            lines += (
                f"<tr><td>{escape(character.name)}<td>{label}"
                f"<td>{escape(DESIGN_MODELS[model])}<td>{entry.get('seconds', '')}"
                f"<td>{cost:.4f}"
            )
    return (
        "<details><summary>Key and costs (open after listening)</summary>"
        "<div class=scroll><table><tr><th>Character<th>Label<th>Model<th>Seconds<th>USD"
        f"{lines}<tr><th>Total<td><td><td><td>{total:.4f}</table></div>"
        "<p class=note>Costs are fal's prices from prices.toml for what each call "
        "used. fal's own bill is the check: its price lookup was refused for the "
        "server's key, so compare with the dashboard.</p></details>"
    )
