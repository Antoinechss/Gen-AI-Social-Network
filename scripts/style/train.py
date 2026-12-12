#!/usr/bin/env python3
"""Trains the style LoRA on fal. PAID: a dry run unless you add `--paid`.

    python3 scripts/style/train.py STYLE.zip [--steps 1000] [--zip-url URL]          # dry run
    uv run --no-project --with fal-client python scripts/style/train.py STYLE.zip --paid
    python3 scripts/style/train.py --resume .style-runs/<run> --paid                  # keep waiting

Model: blackforestlabs/flux-3/klein/base/trainer (FLUX 3 Klein LoRA Trainer), USD 0.0043 a
training step (minimum 100): 1000 steps = USD 4.30 (fal's own page, read 2026-12-12; the
price is the owner's to confirm). The owner approves each run's cost before `--paid`.

The zip goes to fal's CDN first (public by default: anyone with the URL can download it),
through the `fal-client` package, which these scripts don't depend on: add it with
`uv run --with fal-client`, or host the zip yourself and pass `--zip-url`. The job is saved
in the run's ledger before it is sent and is never sent twice. The trained LoRA is asked to
never expire on fal's CDN (X-Fal-Object-Lifecycle-Preference) and a copy is downloaded to
the run folder, as `lora.safetensors`. The run's `lora.json` is what compare.py reads.

The key is only read from the environment (FAL_KEY), never from .env, and never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import zipfile
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from stylelib import (  # noqa: E402
    TRAIN_MAX_STEPS,
    TRAIN_MIN_STEPS,
    TRAIN_USD_PER_STEP,
    TRAINER,
    TRIGGER,
    FalQueue,
    Ledger,
    StyleError,
    download,
    is_fal_url,
    need_paid,
    new_run_dir,
    out,
    require_key,
    sha256_file,
)

RESOLUTION = 1024
NEVER_EXPIRES = {"X-Fal-Object-Lifecycle-Preference": json.dumps({"expiration_duration_seconds": None})}


def cost(steps: int) -> Decimal:
    return TRAIN_USD_PER_STEP * steps


def build_body(zip_url: str, steps: int) -> dict[str, Any]:
    """The trainer's input (fal's page: images_data_url, trigger_phrase, steps,
    resolution). learning_rate keeps fal's default (0.0001)."""
    return {
        "images_data_url": zip_url,
        "trigger_phrase": TRIGGER,
        "steps": steps,
        "resolution": RESOLUTION,
        "enable_safety_checker": True,
    }


def check_zip(path: Path) -> int:
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except (zipfile.BadZipFile, OSError):
        raise StyleError(f"{path} isn't a readable zip") from None
    if any("/" in n for n in names):
        raise StyleError("the zip isn't flat: make it with make_zip.py")
    images = [n for n in names if not n.endswith(".txt")]
    if len(images) < 10 or len(names) != 2 * len(images):
        raise StyleError("the zip needs at least 10 images, each with a .txt caption")
    return len(images)


def upload(path: Path) -> str:
    try:
        import fal_client  # noqa: PLC0415
    except ImportError:
        raise StyleError(
            "uploading needs the fal-client package: run with "
            "`uv run --no-project --with fal-client python scripts/style/train.py ...`, "
            "or host the zip yourself and pass --zip-url"
        ) from None
    url = str(fal_client.upload_file(str(path)))  # reads FAL_KEY from the environment
    if not is_fal_url(url, ("fal.media",)):
        raise StyleError("fal's upload gave an unexpected URL")
    return url


def lora_url(result: dict[str, Any]) -> tuple[str, str | None]:
    file = result.get("lora_file")
    url = file.get("url") if isinstance(file, dict) else None
    if not isinstance(url, str):
        raise StyleError("fal's result has no lora_file")
    config = result.get("config_file")
    config_url = config.get("url") if isinstance(config, dict) else None
    return url, config_url if isinstance(config_url, str) else None


def run(args: argparse.Namespace) -> int:
    if args.resume:
        run_dir = args.resume
        if not (run_dir / "ledger.json").exists():
            raise StyleError(f"{run_dir} has no ledger.json")
        steps = int(json.loads((run_dir / "plan.json").read_text())["steps"])
        zip_path = None
    else:
        if not args.zip:
            raise StyleError("give the zip, or --resume RUN_DIR")
        steps, zip_path = args.steps, args.zip
        if not TRAIN_MIN_STEPS <= steps <= TRAIN_MAX_STEPS:
            raise StyleError(f"--steps must be {TRAIN_MIN_STEPS} to {TRAIN_MAX_STEPS}")
        images = check_zip(zip_path)
        out(f"{zip_path.name}: {images} images, trigger '{TRIGGER}', model {TRAINER}")
        out("request: " + json.dumps(build_body("<the zip's URL>", steps)))

    if not need_paid(args.paid, f"training, {steps} steps", cost(steps)):
        return 0
    key = require_key("FAL_KEY")

    if not args.resume:
        assert zip_path is not None
        run_dir = args.out or new_run_dir(Path.cwd(), "lora")
        run_dir.mkdir(parents=True, exist_ok=False)
        (run_dir / "plan.json").write_text(
            json.dumps({"steps": steps, "zip": zip_path.name, "zip_sha256": sha256_file(zip_path)})
        )
    ledger = Ledger(run_dir / "ledger.json")
    queue = FalQueue(ledger, key)

    if ledger.get("train").get("state") in (None, "not_sent"):
        if zip_path is None:
            raise StyleError("nothing was sent in that run: start a new one with the zip")
        zip_url = args.zip_url or upload(zip_path)
        if args.zip_url and not args.zip_url.startswith("https://"):
            raise StyleError("--zip-url must be https")
        ledger.put("upload", state="done", url_host=zip_url.split("/")[2])
        out("zip uploaded")
        queue.submit(
            "train", TRAINER, build_body(zip_url, steps), extra_headers=NEVER_EXPIRES,
            meta={"steps": steps, "est_usd": str(cost(steps))},
        )
        out("training job sent and saved; waiting (usually a few minutes)")
    results = queue.wait(["train"], timeout_s=args.timeout)
    result = results["train"]
    (run_dir / "result.json").write_text(json.dumps(result, indent=2))
    url, config_url = lora_url(result)
    download(url, run_dir / "lora.safetensors")
    info = {
        "trainer": TRAINER,
        "trigger": TRIGGER,
        "steps": steps,
        "lora_url": url,
        "config_url": config_url,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "billable_units": ledger.get("train").get("billable_units"),
        "local_copy": "lora.safetensors",
    }
    (run_dir / "lora.json").write_text(json.dumps(info, indent=2))
    out(f"Trained. Run folder: {run_dir}")
    out("Next: python3 scripts/style/compare.py --run " + str(run_dir))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train the style LoRA on fal (paid).")
    parser.add_argument("zip", nargs="?", type=Path)
    parser.add_argument("--steps", type=int, default=1000)
    parser.add_argument("--zip-url", help="a zip you host: skips the upload")
    parser.add_argument("--out", type=Path, help="the run folder (default .style-runs/...)")
    parser.add_argument("--resume", type=Path, help="a run folder: keep waiting for its job")
    parser.add_argument("--timeout", type=float, default=2400, help="seconds to wait")
    parser.add_argument("--paid", action="store_true", help="really send it (owner approved)")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except StyleError as exc:
        out(f"error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
