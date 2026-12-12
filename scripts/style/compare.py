#!/usr/bin/env python3
"""Tests the trained style LoRA on the 10 fixed prompts and builds ONE comparison page.

    python3 scripts/style/compare.py --run .style-runs/<run>                 # dry run
    python3 scripts/style/compare.py --run .style-runs/<run> --paid          # the real run
    ... --columns lora,base,kling   (default lora,base)   --scale 1.0   --out DIR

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


def load_prompts(path: Path | None = None) -> dict[str, Any]:
    """The fixed 10, or another set's prompts (`--prompts FILE`) with the fixed set's template,
    negative prompt and safeguard, so every set is judged by the same brief."""
    data = json.loads(PROMPTS_PATH.read_text(encoding="utf-8"))
    if len(data["prompts"]) != 10:
        raise StyleError("the fixed test set has 10 prompts")
    if path is None or path.resolve() == PROMPTS_PATH.resolve():
        return data  # type: ignore[no-any-return]
    try:
        extra = json.loads(path.read_text(encoding="utf-8")).get("prompts")
    except (OSError, ValueError, AttributeError):
        raise StyleError(f"--prompts: can't read a prompt set from {path.name}") from None
    if not isinstance(extra, list) or not extra:
        raise StyleError(f"{path.name}: no prompts")
    ids = [p["id"] for p in extra]
    fixed_ids = {p["id"] for p in data["prompts"]}
    if len(set(ids)) != len(ids) or fixed_ids & set(ids):
        raise StyleError(f"{path.name}: prompt ids must be new and unique")
    return {**data, "prompts": extra}


def house_prompt(data: dict[str, Any], item: dict[str, Any]) -> str:
    """The brief's template filled in. A character always carries the safeguard (ADR 0014)."""
    character = item["character"]
    if character != NO_PEOPLE:
        character = f"{character}, {data['safeguard']}"
    return fill_template(
        data["template"],
        {
            "accent": item["accent"],
            "character": character,
            "action": item["action"],
            "setting": item["setting"],
            "shot_size": item["shot_size"],
        },
    )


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


def worst_case(columns: list[str], count: int) -> Decimal:
    return sum((PRICE[c] for c in columns), Decimal(0)) * count


def image_url(result: dict[str, Any]) -> str:
    images = result.get("images")
    url = images[0].get("url") if isinstance(images, list) and images else None
    if not isinstance(url, str):
        raise StyleError("a result has no image")
    return url


def page(
    data: dict[str, Any], columns: list[str], out_dir: Path, lora_info: dict[str, Any]
) -> str:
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
    heads = "".join(f"<th>{html.escape(LABELS[c])}</th>" for c in columns)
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
        f"<h1>Style LoRA: {len(data['prompts'])} fixed prompts</h1>"
        f"<p>LoRA from {html.escape(str(lora_info.get('finished_at', 'unknown date')))}, "
        f"{html.escape(str(lora_info.get('steps', '?')))} steps, trigger "
        f"<code>{html.escape(TRIGGER)}</code>. Same seed in the first two columns.</p>"
        f"<p><b>Judge each image against the brief's Don'ts:</b> {html.escape(donts)}.</p>"
        f"<table><tr><th>Prompt</th>{heads}</tr>{''.join(rows)}</table>"
    )


def run(args: argparse.Namespace) -> int:
    columns = [c.strip() for c in args.columns.split(",") if c.strip()]
    if not columns or any(c not in COLUMNS for c in columns) or "lora" not in columns:
        raise StyleError(f"--columns: a list of {', '.join(COLUMNS)} that includes lora")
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
            model, body = build_request(column, data, item, "<the LoRA's URL>", args.scale)
            out(f"  e.g. {job_id}: {model}\n    {json.dumps(body)[:300]}")
        return 0

    key = require_key("FAL_KEY")
    out_dir = args.out or new_run_dir(args.run or Path.cwd(), "compare")
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(out_dir / "ledger.json")
    queue = FalQueue(ledger, key)
    for job_id, column, item in jobs:
        model, body = build_request(column, data, item, lora_url, args.scale)
        queue.submit(job_id, model, body, meta={"est_usd": str(PRICE[column])})
    out(f"{len(jobs)} jobs sent and saved in {out_dir}; waiting")
    results = queue.wait([j[0] for j in jobs], timeout_s=args.timeout)
    for job_id, result in results.items():
        download(image_url(result), out_dir / f"{job_id}.png")
    (out_dir / "index.html").write_text(page(data, columns, out_dir, lora_info), encoding="utf-8")
    out(f"Done at {time.strftime('%H:%M')}. Open {out_dir / 'index.html'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Test the style LoRA on 10 fixed prompts (paid).")
    parser.add_argument("--run", type=Path, help="a train.py run folder (has lora.json)")
    parser.add_argument("--lora-url", help="a LoRA file's https URL instead of --run")
    parser.add_argument("--columns", default="lora,base")
    parser.add_argument("--prompts", type=Path, help="another prompt set (default: the fixed 10)")
    parser.add_argument("--scale", type=float, default=1.0)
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
