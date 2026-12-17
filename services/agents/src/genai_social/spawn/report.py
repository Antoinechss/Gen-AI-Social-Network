"""A page that shows every step of a run, with its cost: `spawn report`.

Static HTML in the run's folder, with its images and video beside it, so that it can be
opened as it is, or published as an artifact."""

import shutil
from html import escape
from pathlib import Path

from genai_social.media.storage import MediaStorage
from genai_social.spawn.run import RunStorage, SpawnRun

CSS = """
:root{--bg:#fbfbfa;--fg:#1d1d1f;--muted:#5d5d63;--line:#dcdcd8;--card:#f3f3f0;--accent:#5b3fd1;--focus:#5b3fd1}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#151517;--fg:#ececee;--muted:#a0a0a8;--line:#34343a;--card:#1d1d20;--accent:#a592ff;--focus:#a592ff;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#151517;--fg:#ececee;--muted:#a0a0a8;--line:#34343a;--card:#1d1d20;--accent:#a592ff;--focus:#a592ff;color-scheme:dark}
body{background:var(--bg);color:var(--fg);font:16px/1.55 Inter,system-ui,sans-serif;margin:0;
padding-block:2rem 4rem;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
main{max-width:62rem;margin:0 auto}
h1{font:600 1.7rem/1.2 "Space Grotesk",Inter,system-ui,sans-serif;margin:0 0 .4rem;text-wrap:balance}
h1 small{font-weight:400;color:var(--muted);font-size:1rem}
h2{font:600 1.2rem/1.3 "Space Grotesk",Inter,system-ui,sans-serif;margin:2.2rem 0 .2rem;padding-top:1.1rem;border-top:1px solid var(--line)}
.cost{color:var(--muted);font-size:.9rem;margin:.1rem 0 .6rem}
.grid{display:flex;gap:1rem;flex-wrap:wrap}
figure{margin:0;min-width:0;flex:1 1 15rem;max-width:20rem}
img,video{width:100%;max-width:100%;border-radius:6px;display:block;background:var(--card)}
figcaption{font-size:.9rem;color:var(--muted);margin-top:.35rem}
.picked img{outline:3px solid var(--accent);outline-offset:3px}
.scroll{overflow-x:auto}table{border-collapse:collapse;margin:.4rem 0;font-variant-numeric:tabular-nums}
audio{width:min(24rem,100%)}
td,th{padding:.3rem .9rem .3rem 0;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
details{margin:.6rem 0}pre{white-space:pre-wrap;background:var(--card);padding:.8rem;border-radius:6px;font-size:.85rem;overflow-x:auto}
:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
"""
HEAD = (
    "<meta name='claude:viewport-fit-sides' content='cover'>"
    "<link rel='stylesheet' href='https://fonts.googleapis.com/css2?"
    "family=Inter:wght@400;600&family=Space+Grotesk:wght@600&display=swap'>"
)
"""The page is published as an artifact page: its skeleton (doctype, charset, viewport)
is added when it is published."""


def _usd(value: object) -> str:
    return f"USD {float(str(value)):.3f}"


def write_report(run: SpawnRun, store: RunStorage, storage: MediaStorage) -> Path:
    folder = store.folder(run.run_id) / "report"
    folder.mkdir(exist_ok=True)

    def media(uri: str, name: str) -> str:
        shutil.copyfile(storage.path(uri), folder / name)
        return name

    persona = run.persona
    parts = [
        (
            f"<h1>{escape(persona.core.display_name)} "
            f"<small>@{escape(persona.core.handle)}</small></h1>"
            f"<p class=cost>Run {run.run_id}. Total {_usd(run.total_usd)}.</p>"
        ),
        (
            "<h2>1. The form</h2>"
            f"<p class=cost>Moderation: {escape(run.moderation.tier)} "
            "(kind spawn, fails closed).</p>"
            f"<table>{_rows(run)}</table>"
        ),
        (
            f"<h2>2. The persona file</h2><p class=cost>{_usd(run.cost_of('persona'))}</p>"
            f"<details><summary>{escape(persona.core.bio)}</summary>"
            f"<pre>{escape(persona.model_dump_json(indent=2))}</pre></details>"
        ),
    ]
    if run.looks:
        figures = "".join(
            f"<figure class='{'picked' if run.picked == look.index else ''}'>"
            f"<img src='{media(look.media_uri, f'look{look.index}.png')}'>"
            f"<figcaption>Option {look.index}, {escape(look.accent)} accent"
            f"{' (picked)' if run.picked == look.index else ''}</figcaption></figure>"
            for look in run.looks
        )
        parts.append(
            f"<h2>3. Three looks</h2><p class=cost>{_usd(run.cost_of('looks'))}</p>"
            f"<div class=grid>{figures}</div>"
            f"<details><summary>The prompt of option 1</summary>"
            f"<pre>{escape(run.looks[0].prompt)}</pre></details>"
        )
    if run.angles:
        figures = "".join(
            f"<figure><img src='{media(a.media_uri, f'angle_{a.name}.png')}'>"
            f"<figcaption>{escape(a.name.replace('_', ' '))}</figcaption></figure>"
            for a in run.angles
        )
        parts.append(
            f"<h2>4. Reference set</h2><p class=cost>{_usd(run.cost_of('angles'))}</p>"
            f"<div class=grid>{figures}</div>"
        )
    if run.voice_options:
        rows = ""
        for option in run.voice_options:
            name = f"voice{option.index}.mp3"
            shutil.copyfile(store.folder(run.run_id) / option.clip, folder / name)
            mark = " (picked)" if run.voice_picked == option.index else ""
            watch = ""
            if option.video_uri:  # a clip: the video, and whether it can be kept
                video = media(option.video_uri, f"clip{option.index}.mp4")
                watch = (
                    f"<td><video controls preload=none width=240 src='{video}'></video>"
                )
                if not option.keepable:
                    mark += " (too little speech)"
            rows += (
                f"<tr><th>{option.index}{mark}{watch}"
                f"<td><audio controls preload=none src='{name}'></audio>"
                f"<td>{option.seconds:.1f} s"
            )
        parts.append(
            f"<h2>5. Voice {'clips' if run.voice_kind == 'clip' else 'samples'}</h2><p class=cost>{_usd(run.cost_of('voices'))}. "
            f"Made by {escape(run.voice_options[0].model)}.</p>"
            f"<div class=scroll><table>{rows}</table></div>"
        )
    if run.voice:
        parts.append(f"<h2>5. Voice</h2><p>{escape(run.voice.source)}</p>")
    if run.intro:
        shots = "".join(
            f"<tr><td>{s.duration_s} s<td>{escape(s.prompt)}<td>{escape(s.says)}"
            for s in run.intro.shots
        )
        parts.append(
            f"<h2>6. The {run.intro.seconds} s intro</h2>"
            f"<p class=cost>{_usd(run.cost_of('intro'))}. "
            f"{'Silent.' if run.intro.silent else 'With the voice.'}</p>"
            f"<video controls playsinline src='{media(run.intro.media_uri, 'intro.mp4')}'>"
            f"</video><div class=scroll><table><tr><th>Shot<th>Shows<th>Says{shots}</table></div>"
        )
    parts.append(
        "<h2>Costs per step</h2><div class=scroll><table><tr><th>Step<th>Ledger name<th>Model<th>USD"
        + "".join(
            f"<tr><td>{escape(c.stage)}<td>{escape(c.step)}<td>{escape(c.model)}"
            f"<td>{float(c.usd):.4f}"
            for c in run.costs
        )
        + f"<tr><th>Total<td><td><td>{float(run.total_usd):.4f}</table></div>"
    )
    page = folder / "index.html"
    title = f"<title>{escape(persona.core.display_name)} spawn run</title>"
    page.write_text(
        f"{title}{HEAD}<style>{CSS}</style><main>{''.join(parts)}</main>",
        encoding="utf-8",
    )
    return page


def _rows(run: SpawnRun) -> str:
    return "".join(f"<tr><th>{escape(k)}<td>{escape(v)}" for k, v in _form_rows(run))


def _form_rows(run: SpawnRun) -> list[tuple[str, str]]:
    form = run.form
    return [
        ("Name", form.name),
        ("Look", form.look),
        ("Personality", form.personality),
        ("Voice", form.voice),
        ("Story", form.story),
        ("City", form.city),
    ]
