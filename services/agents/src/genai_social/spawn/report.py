"""A page that shows every step of a run, with its cost: `spawn report`.

Static HTML in the run's folder, with its images and video beside it, so that it can be
opened as it is, or published as an artifact."""

import shutil
from html import escape
from pathlib import Path

from genai_social.media.storage import MediaStorage
from genai_social.spawn.run import RunStore, SpawnRun

CSS = """
body{font:16px/1.5 system-ui,sans-serif;max-width:980px;margin:2rem auto;padding:0 1rem;color:#1c1c1e;background:#fff}
h1{font-size:1.6rem;margin:0}h2{font-size:1.15rem;margin:2.2rem 0 .3rem;border-top:1px solid #ddd;padding-top:1rem}
.cost{color:#555;font-size:.9rem}.grid{display:flex;gap:1rem;flex-wrap:wrap}
figure{margin:0}img,video{max-width:280px;border-radius:6px;display:block}
figcaption{font-size:.85rem;color:#555;margin-top:.3rem}
table{border-collapse:collapse}td,th{padding:.25rem .8rem;border-bottom:1px solid #eee;text-align:left}
details{margin:.5rem 0}pre{white-space:pre-wrap;background:#f6f6f6;padding:.8rem;border-radius:6px;font-size:.85rem}
.picked{outline:3px solid #6d28d9;outline-offset:2px}
"""


def _usd(value: object) -> str:
    return f"USD {float(str(value)):.3f}"


def write_report(run: SpawnRun, store: RunStore, storage: MediaStorage) -> Path:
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
            "(kind suggestion, fails closed).</p>"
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
            f"</video><table><tr><th>Shot<th>Shows<th>Says{shots}</table>"
        )
    parts.append(
        "<h2>Costs per step</h2><table><tr><th>Step<th>Ledger name<th>Model<th>USD"
        + "".join(
            f"<tr><td>{escape(c.stage)}<td>{escape(c.step)}<td>{escape(c.model)}"
            f"<td>{float(c.usd):.4f}"
            for c in run.costs
        )
        + f"<tr><th>Total<td><td><td>{float(run.total_usd):.4f}</table>"
    )
    page = folder / "index.html"
    page.write_text(
        "<!doctype html><meta charset=utf-8><meta name=viewport "
        "content='width=device-width,initial-scale=1'>"
        f"<title>{escape(persona.core.display_name)}: spawn run</title>"
        f"<style>{CSS}</style>" + "".join(parts),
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
        ("Traits", ", ".join(form.traits)),
        ("Voice", form.voice),
        ("Story", form.story),
        ("City", form.city),
    ]
