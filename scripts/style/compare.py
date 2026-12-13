#!/usr/bin/env python3
"""Tests the trained style LoRA on the 10 fixed prompts and builds ONE comparison page.

    python3 scripts/style/compare.py --run .style-runs/<run>                 # dry run
    python3 scripts/style/compare.py --run .style-runs/<run> --paid          # the real run
    ... --columns lora,base,kling   (default lora,base)   --scale 1.0   --out DIR
    ... --columns lora@1.0,lora@1.2   one LoRA column per scale (same seeds, same prompt)
    ... --previous DIR   a column with the lora images of an earlier compare folder

Columns, each with the same seed for the same prompt (only the style differs):
  lora   the LoRA: `gnl-style, <house-style prompt>` on blackforestlabs/flux-3/klein/base/
         text-to-image/lora, USD 0.035 an image at 1K
  base   the same model and prompt without the LoRA and trigger: what the brief's prompt
         alone gets (does the LoRA add anything?), the same price
  kling  fal-ai/kling-image/o3/text-to-image, what photo posts use today (USD 0.028 an
         image, no seed): the baseline to beat

10 prompts x lora,base = 20 images, at most USD 0.70. With kling: 30 images, USD 0.98.
Paid, so a dry run unless `--paid`, and only after the owner approved the cost.

The prompts are in test_prompts.json and are fixed: the first 3 are the brief's examples, the
other 7 are new. Run the same command again to carry on: a job already sent is never sent
twice. The page is `<out>/index.html`; the images sit beside it.
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from stylelib import (  # noqa: E402
    KLEIN_USD_PER_IMAGE_1K,
    KLING_IMAGE,
    KLING_USD_PER_IMAGE,
    TEXT_TO_IMAGE_LORA,
    TRIGGER,
    FalQueue,
    Ledger,
    StyleError,
    download,
    fill_template,
    need_paid,
    new_run_dir,
    out,
    require_key,
)

PROMPTS_PATH = Path(__file__).with_name("test_prompts.json")
COLUMNS = ("lora", "base", "kling")
LABELS = {
    "lora": "LoRA (gnl-style)",
    "base": "Same model, no LoRA",
    "kling": "Kling image o3 (today)",
}
PRICE = {"lora": KLEIN_USD_PER_IMAGE_1K, "base": KLEIN_USD_PER_IMAGE_1K, "kling": KLING_USD_PER_IMAGE}
NO_PEOPLE = "no people in the frame"


def with_additions(data: dict[str, Any], source: dict[str, Any], where: str) -> dict[str, Any]:
    """`prompt_add` goes after the template's text, `negative_remove` takes terms out of the
    negative prompt and `negative_add` adds some. They come from `source`, else from the fixed
    set: a set file that wants none says `"prompt_add": ""`, `"negative_remove": []` and so on."""
    prompt_add = source.get("prompt_add", data.get("prompt_add", ""))
    remove = source.get("negative_remove", data.get("negative_remove", []))
    negative_add = source.get("negative_add", data.get("negative_add", ""))
    if not isinstance(prompt_add, str) or not isinstance(negative_add, str):
        raise StyleError(f"{where}: prompt_add and negative_add are text")
    if not isinstance(remove, list) or not all(isinstance(t, str) for t in remove):
        raise StyleError(f"{where}: negative_remove is a list of terms")
    terms = [t.strip() for t in data["negative"].split(",")]
    unknown = [t for t in remove if t.strip() not in terms]
    if unknown:
        raise StyleError(f"{where}: negative_remove: not in the negative prompt: {unknown}")
    gone = {t.strip() for t in remove}
    negative = ", ".join(t for t in terms if t not in gone)
    if negative_add.strip():
        negative = f"{negative}, {negative_add.strip()}"
    merged = {**data, "negative": negative}
    merged.pop("negative_remove", None)
    merged.pop("negative_add", None)
    merged.pop("prompt_add", None)
    if prompt_add.strip():  # words added to every prompt; the template is untouched
        merged["prompt_add"] = prompt_add.strip().rstrip(".")
    return merged


def load_prompts(path: Path | None = None) -> dict[str, Any]:
    """The fixed 10, or another set's prompts (`--prompts FILE`) with the fixed set's template,
    negative prompt, safeguard and additions, so every set is judged by the same brief."""
    data = json.loads(PROMPTS_PATH.read_text(encoding="utf-8"))
    if len(data["prompts"]) != 10:
        raise StyleError("the fixed test set has 10 prompts")
    if path is None or path.resolve() == PROMPTS_PATH.resolve():
        return with_additions(data, {}, PROMPTS_PATH.name)
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        extra = loaded.get("prompts")
    except (OSError, ValueError, AttributeError):
        raise StyleError(f"--prompts: can't read a prompt set from {path.name}") from None
    if not isinstance(extra, list) or not extra:
        raise StyleError(f"{path.name}: no prompts")
    ids = [p["id"] for p in extra]
    fixed_ids = {p["id"] for p in data["prompts"]}
    if len(set(ids)) != len(ids) or fixed_ids & set(ids):
        raise StyleError(f"{path.name}: prompt ids must be new and unique")
    return with_additions({**data, "prompts": extra}, loaded, path.name)


def house_prompt(data: dict[str, Any], item: dict[str, Any]) -> str:
    """The brief's template filled in. A character always carries the safeguard (ADR 0014)."""
    character = item["character"]
    if character != NO_PEOPLE:
        character = f"{character}, {data['safeguard']}"
    text = fill_template(
        data["template"],
        {
            "accent": item["accent"],
            "character": character,
            "action": item["action"],
            "setting": item["setting"],
            "shot_size": item["shot_size"],
        },
    )
    add = data.get("prompt_add")
    return f"{text.rstrip('.')}, {add}." if add else text


def build_request(
    column: str, data: dict[str, Any], item: dict[str, Any], lora_url: str, scale: float
) -> tuple[str, dict[str, Any]]:
    prompt = house_prompt(data, item)
    if column == "kling":  # the body of media/fal.py's _image
        return KLING_IMAGE, {
            "prompt": f"{prompt}\nAvoid: {data['negative']}",
            "aspect_ratio": "1:1",
            "resolution": "1K",
            "result_type": "single",
            "num_images": 1,
            "output_format": "png",
            "enable_safety_checker": True,
        }
    body: dict[str, Any] = {
        "prompt": f"{TRIGGER}, {prompt}" if column == "lora" else prompt,
        "negative_prompt": data["negative"],
        "image_size": "square_hd",
        "num_images": 1,
        "seed": item["seed"],
        "output_format": "png",
        "enable_safety_checker": True,
        # fal rewrites prompts by default: that would hide the trigger word and the brief's
        # words, and make the columns incomparable.
        "enable_prompt_expansion": False,
    }
    if column == "lora":
        body["loras"] = [{"path": lora_url, "scale": scale}]
    return TEXT_TO_IMAGE_LORA, body


def split_column(column: str, default_scale: float) -> tuple[str, float]:
    """`lora@1.2` is the lora column at scale 1.2; any other column keeps the default scale."""
    kind, _, scale = column.partition("@")
    if not scale:
        return kind, default_scale
    try:
        value = float(scale)
    except ValueError:
        raise StyleError(f"--columns: {column!r}: the scale after @ is a number") from None
    if kind != "lora" or not 0 < value <= 4:
        raise StyleError(f"--columns: {column!r}: only lora takes @scale, from 0 to 4")
    return kind, value


def label(column: str) -> str:
    kind, _, scale = column.partition("@")
    if column == "previous":
        return "Previous LoRA images (earlier run)"
    return f"{LABELS[kind]}, scale {scale}" if scale else LABELS[kind]


def worst_case(columns: list[str], count: int) -> Decimal:
    return sum((PRICE[split_column(c, 1.0)[0]] for c in columns), Decimal(0)) * count


def image_url(result: dict[str, Any]) -> str:
    images = result.get("images")
    url = images[0].get("url") if isinstance(images, list) and images else None
    if not isinstance(url, str):
        raise StyleError("a result has no image")
    return url


def page(
    data: dict[str, Any], columns: list[str], out_dir: Path, lora_info: dict[str, Any]
) -> str:
    """`columns` may start with "previous": images copied from an earlier folder."""
    rows = []
    for item in data["prompts"]:
        cells = []
        for column in columns:
            file = f"{item['id']}-{column}.png"
            if (out_dir / file).exists():
                cells.append(f'<td><a href="{file}"><img src="{file}" alt=""></a></td>')
            else:
                cells.append("<td class=missing>not made</td>")
        rows.append(
            f"<tr><th scope=row><b>{html.escape(item['id'])}</b> "
            f"<span>{html.escape(item['source'])}, seed {item['seed']}</span>"
            f"<details><summary>prompt</summary>{html.escape(house_prompt(data, item))}</details>"
            f"</th>{''.join(cells)}</tr>"
        )
    heads = "".join(f"<th>{html.escape(label(c))}</th>" for c in columns)
    donts = (
        "Big round glossy eyes, babyish faces · plastic, waxy, airbrushed skin · a default "
        "toothy grin, the same expression everywhere · golden glow, heavy bokeh, oversaturated "
        "colour · centred, front-facing, symmetrical posing · any existing character, film, "
        "studio or brand, readable text or logos · anyone who doesn't look clearly 18+"
    )
    return (
        "<!doctype html><meta charset=utf-8><title>Style LoRA: comparison</title><style>"
        "body{font:14px/1.45 system-ui;margin:24px;color:#222}"
        "table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;padding:8px;"
        "vertical-align:top}th{text-align:left;width:220px}th span{color:#666;font-weight:400;"
        "display:block}img{width:100%;max-width:420px;display:block}.missing{color:#999}"
        "details{font-weight:400;margin-top:6px;color:#444}</style>"
        f"<h1>Style LoRA: {len(data['prompts'])} prompts</h1>"
        f"<p>LoRA from {html.escape(str(lora_info.get('finished_at', 'unknown date')))}, "
        f"{html.escape(str(lora_info.get('steps', '?')))} steps, trigger "
        f"<code>{html.escape(TRIGGER)}</code>. Same seed in every Klein column; Kling has "
        "no seed.</p>"
        + (f"<p>Added to every prompt: {html.escape(data['prompt_add'])}. Negative prompt: "
           f"{html.escape(data['negative'])}</p>" if data.get("prompt_add") else "")
        +
        f"<p><b>Judge each image against the brief's Don'ts:</b> {html.escape(donts)}.</p>"
        f"<table><tr><th>Prompt</th>{heads}</tr>{''.join(rows)}</table>"
    )


def run(args: argparse.Namespace) -> int:
    columns = [c.strip() for c in args.columns.split(",") if c.strip()]
    kinds = [split_column(c, args.scale)[0] for c in columns]
    if not columns or any(k not in COLUMNS for k in kinds) or "lora" not in kinds:
        raise StyleError(f"--columns: a list of {', '.join(COLUMNS)} that includes lora")
    if len(set(columns)) != len(columns):
        raise StyleError("--columns: a column twice")
    data = load_prompts(args.prompts)
    lora_info: dict[str, Any] = {}
    lora_url = args.lora_url
    if args.run and (args.run / "lora.json").exists():
        lora_info = json.loads((args.run / "lora.json").read_text(encoding="utf-8"))
        lora_url = lora_url or lora_info["lora_url"]
    if not args.paid and not lora_url:  # a dry run before there is a LoRA
        lora_url = "https://<the-trained-lora>/lora.safetensors"
    if not lora_url or not lora_url.startswith("https://"):
        raise StyleError("give --run RUN_DIR (with lora.json) or --lora-url https://...")
    if not 0 < args.scale <= 4:
        raise StyleError("--scale is 0 to 4 (fal's range); 1.0 is the default")

    jobs = [(f"{item['id']}-{c}", c, item) for item in data["prompts"] for c in columns]
    out(f"{len(data['prompts'])} prompts x {len(columns)} columns ({', '.join(columns)})")
    if not need_paid(args.paid, f"{len(jobs)} images", worst_case(columns, len(data["prompts"]))):
        for job_id, column, item in jobs[:3]:
            kind, scale = split_column(column, args.scale)
            model, body = build_request(kind, data, item, "<the LoRA's URL>", scale)
            out(f"  e.g. {job_id}: {model}\n    {json.dumps(body)[:300]}")
        return 0

    key = require_key("FAL_KEY")
    out_dir = args.out or new_run_dir(args.run or Path.cwd(), "compare")
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(out_dir / "ledger.json")
    queue = FalQueue(ledger, key)
    for job_id, column, item in jobs:
        kind, scale = split_column(column, args.scale)
        model, body = build_request(kind, data, item, lora_url, scale)
        queue.submit(job_id, model, body, meta={"est_usd": str(PRICE[kind])})
    out(f"{len(jobs)} jobs sent and saved in {out_dir}; waiting")
    results = queue.wait([j[0] for j in jobs], timeout_s=args.timeout)
    for job_id, result in results.items():
        download(image_url(result), out_dir / f"{job_id}.png")
    shown = columns
    if args.previous:  # a free column: the images of an earlier compare folder, copied here
        copied = 0
        for item in data["prompts"]:
            source = args.previous / f"{item['id']}-lora.png"
            if source.is_file():
                shutil.copyfile(source, out_dir / f"{item['id']}-previous.png")
                copied += 1
        if copied:
            shown = ["previous", *columns]
        out(f"{copied} earlier image(s) added from {args.previous.name}")
    (out_dir / "index.html").write_text(page(data, shown, out_dir, lora_info), encoding="utf-8")
    out(f"Done at {time.strftime('%H:%M')}. Open {out_dir / 'index.html'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Test the style LoRA on 10 fixed prompts (paid).")
    parser.add_argument("--run", type=Path, help="a train.py run folder (has lora.json)")
    parser.add_argument("--lora-url", help="a LoRA file's https URL instead of --run")
    parser.add_argument("--columns", default="lora,base")
    parser.add_argument("--prompts", type=Path, help="another prompt set (default: the fixed 10)")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--previous", type=Path, help="an earlier compare folder: its lora images "
                        "are shown next to the new ones (free)")
    parser.add_argument("--out", type=Path, help="reuse a folder to carry on a run")
    parser.add_argument("--timeout", type=float, default=2400)
    parser.add_argument("--paid", action="store_true", help="really send it (owner approved)")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except StyleError as exc:
        out(f"error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
