#!/usr/bin/env python3
"""Checks a style dataset folder before captioning and training. Free, offline.

    python3 scripts/style/check_dataset.py DATASET_DIR [--no-ocr] [--strict] [--json REPORT]

Errors (exit code 1; the zip refuses to be made):
- not a real PNG or JPEG (judged from the bytes, not the extension), or unreadable
- short side under 1024 px (the trainer's resolution is 1024)
- the same file twice (identical bytes)
- fewer than 10 images (fal's minimum advice for a style)
Warnings (to look at; `--strict` turns them into errors):
- near-duplicates (a 64-bit difference hash, needs Pillow)
- readable text or a watermark, found by tesseract OCR when it's installed (it is a
  hint, not proof: stylised surfaces give false hits, and a quiet logo can be missed.
  `caption.py write` asks a vision model about every image too)
- other than 30 to 40 images (the brief's plan)
- files that aren't images, and caption files without an image

Run it from the repo root, never from inside the dataset folder.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from stylelib import (  # noqa: E402
    MIN_SHORT_SIDE,
    StyleError,
    is_ignored,
    list_images,
    out,
    read_image_info,
    sha256_file,
)

MIN_IMAGES = 10
PLAN_RANGE = (30, 40)
NEAR_DUPLICATE_BITS = 4
MAX_PAIRS_LISTED = 15
OCR_MIN_CONFIDENCE = 85
OCR_MIN_LETTERS = 4
OCR_TIMEOUT_S = 90
OCR_MAX_SIDE = 2000


@dataclass
class Report:
    count: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_json(self) -> dict[str, object]:
        return {
            "count": self.count,
            "errors": self.errors,
            "warnings": self.warnings,
            "notes": self.notes,
        }


def _pillow() -> object | None:
    try:
        from PIL import Image  # noqa: PLC0415
    except ImportError:
        return None
    return Image


def difference_hash(path: Path) -> int | None:
    """9x8 grayscale difference hash, 64 bits. None without Pillow or if it can't read."""
    image_module = _pillow()
    if image_module is None:
        return None
    try:
        with image_module.open(path) as image:  # type: ignore[attr-defined]
            small = image.convert("L").resize((9, 8))
            pixels = list(small.getdata())
    except Exception:  # noqa: BLE001 - any decoding problem just means "no hash"
        return None
    bits = 0
    for row in range(8):
        for column in range(8):
            bits = (bits << 1) | (pixels[row * 9 + column] > pixels[row * 9 + column + 1])
    return bits


def readable_words(path: Path) -> list[str] | None:
    """Words tesseract reads with high confidence. None if tesseract isn't installed."""
    tesseract = shutil.which("tesseract")
    if tesseract is None:
        return None
    with tempfile.TemporaryDirectory() as folder:
        source = path
        image_module = _pillow()
        if image_module is not None:
            try:
                with image_module.open(path) as image:  # type: ignore[attr-defined]
                    image.thumbnail((OCR_MAX_SIDE, OCR_MAX_SIDE))
                    source = Path(folder) / "ocr.png"
                    image.convert("RGB").save(source)
            except Exception:  # noqa: BLE001
                source = path
        try:
            result = subprocess.run(  # noqa: S603
                [tesseract, str(source), "stdout", "--psm", "11", "tsv"],
                capture_output=True,
                text=True,
                timeout=OCR_TIMEOUT_S,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError):
            return None
    words: list[str] = []
    for line in result.stdout.splitlines()[1:]:
        columns = line.split("\t")
        if len(columns) < 12:
            continue
        try:
            confidence = float(columns[10])
        except ValueError:
            continue
        word = columns[11].strip()
        if confidence >= OCR_MIN_CONFIDENCE and word.isalpha() and len(word) >= OCR_MIN_LETTERS:
            words.append(word)
    return words


def check(folder: Path, *, ocr: bool = True) -> Report:
    report = Report()
    images = list_images(folder)
    report.count = len(images)

    for entry in sorted(folder.iterdir()):
        if is_ignored(entry.name) or entry in images:
            continue
        if entry.suffix.lower() == ".txt":
            if not any(image.stem == entry.stem for image in images):
                report.warnings.append(f"{entry.name}: a caption with no image")
        elif entry.is_dir():
            report.warnings.append(f"{entry.name}/: a folder. Only the top level is used")
        else:
            report.warnings.append(f"{entry.name}: not a PNG or JPG, ignored")

    stems: dict[str, str] = {}
    for image in images:
        other = stems.setdefault(image.stem.lower(), image.name)
        if other != image.name:
            report.errors.append(f"{image.name}: same name as {other} (differs by extension)")

    hashes: dict[str, str] = {}
    fingerprints: dict[str, int] = {}
    for image in images:
        try:
            info = read_image_info(image)
        except StyleError as exc:
            report.errors.append(f"{image.name}: {exc}")
            continue
        expected = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}[image.suffix.lower()]
        if info.kind != expected:
            report.errors.append(
                f"{image.name}: is a {info.kind.upper()} with a .{image.suffix.lstrip('.')} name"
            )
        if info.short_side < MIN_SHORT_SIDE:
            report.errors.append(
                f"{image.name}: {info.width}x{info.height}, short side under {MIN_SHORT_SIDE} px"
            )
        digest = sha256_file(image)
        if digest in hashes:
            report.errors.append(f"{image.name}: identical to {hashes[digest]}")
        else:
            hashes[digest] = image.name
            fingerprint = difference_hash(image)
            if fingerprint is not None:
                fingerprints[image.name] = fingerprint

    names = sorted(fingerprints)
    similar = []
    for index, first in enumerate(names):
        for second in names[index + 1 :]:
            distance = bin(fingerprints[first] ^ fingerprints[second]).count("1")
            if distance <= NEAR_DUPLICATE_BITS:
                similar.append(f"{first} and {second}: near-duplicates ({distance}/64)")
    report.warnings += similar[:MAX_PAIRS_LISTED]
    if len(similar) > MAX_PAIRS_LISTED:
        report.warnings.append(f"... and {len(similar) - MAX_PAIRS_LISTED} more similar pairs")
    if _pillow() is None:
        report.notes.append("Pillow isn't installed: near-duplicates were not checked")

    if ocr:
        if shutil.which("tesseract") is None:
            report.notes.append("tesseract isn't installed: text and watermarks not checked here")
        else:
            for image in images:
                words = readable_words(image)
                if words:
                    report.warnings.append(
                        f"{image.name}: readable text? {', '.join(words[:5])}"
                        + (" ..." if len(words) > 5 else "")
                    )

    if len(images) < MIN_IMAGES:
        report.errors.append(f"{len(images)} images: fal advises at least {MIN_IMAGES}")
    elif not PLAN_RANGE[0] <= len(images) <= PLAN_RANGE[1]:
        report.warnings.append(
            f"{len(images)} images: the plan is {PLAN_RANGE[0]} to {PLAN_RANGE[1]}"
        )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a style dataset folder.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--no-ocr", action="store_true", help="skip the text check")
    parser.add_argument("--strict", action="store_true", help="warnings fail too")
    parser.add_argument("--json", type=Path, help="also write the report here")
    args = parser.parse_args(argv)
    try:
        report = check(args.folder, ocr=not args.no_ocr)
    except StyleError as exc:
        out(f"error: {exc}")
        return 2
    out(f"{report.count} images in {args.folder.name}/")
    for label, lines in (("ERROR", report.errors), ("WARNING", report.warnings)):
        for line in lines:
            out(f"  {label}: {line}")
    for note in report.notes:
        out(f"  note: {note}")
    if args.json:
        args.json.write_text(json.dumps(report.as_json(), indent=2), encoding="utf-8")
    failed = bool(report.errors) or (args.strict and bool(report.warnings))
    out("FAILED" if failed else "OK" + (" (with warnings to look at)" if report.warnings else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
