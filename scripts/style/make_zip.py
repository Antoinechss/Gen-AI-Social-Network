#!/usr/bin/env python3
"""Makes the flat training zip. Free, offline.

    python3 scripts/style/make_zip.py DATASET_DIR -o style-dataset.zip

It refuses unless (1) check_dataset.py finds no error, and (2) the owner approved the
captions (`caption.py approve`) and nothing changed since. Then it writes the zip fal's
trainer reads (blackforestlabs/flux-3/klein/base/trainer): flat, no folders, each image
`gnl_001.png` next to its caption `gnl_001.txt`. Images are stored as they are (PNG and
JPEG don't compress further), with fixed timestamps, so the same dataset gives the same zip.
A `<zip>.manifest.json` beside it maps the new names to your files.
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from check_dataset import check  # noqa: E402
from stylelib import (  # noqa: E402
    TRIGGER,
    StyleError,
    approval_path,
    caption_path,
    captions_digest,
    list_images,
    out,
    sha256_file,
)

FIXED_TIME = (1980, 1, 1, 0, 0, 0)
MAX_ZIP_MB = 500


def require_approval(folder: Path) -> dict[str, object]:
    path = approval_path(folder)
    if not path.exists():
        raise StyleError(
            "the captions aren't approved: read them (caption.py review), then the owner "
            'runs: caption.py approve DATASET_DIR --by "Name"'
        )
    approval = json.loads(path.read_text(encoding="utf-8"))
    if approval.get("digest") != captions_digest(folder):
        raise StyleError(
            "an image or a caption changed after the approval: review, then approve again"
        )
    return approval  # type: ignore[no-any-return]


def build_zip(folder: Path, destination: Path, *, ocr: bool = True) -> dict[str, object]:
    report = check(folder, ocr=ocr)
    if not report.ok:
        raise StyleError("check_dataset.py finds errors: " + "; ".join(report.errors[:5]))
    approval = require_approval(folder)
    images = list_images(folder)
    entries: list[tuple[str, Path, str]] = []
    for number, image in enumerate(images, start=1):
        stem = f"gnl_{number:03d}"
        entries.append((f"{stem}{image.suffix.lower()}", image, f"{stem}.txt"))

    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_STORED) as archive:
        for name, image, caption_name in entries:
            for arcname, data in (
                (name, image.read_bytes()),
                (caption_name, caption_path(image).read_text(encoding="utf-8").strip().encode() + b"\n"),
            ):
                info = zipfile.ZipInfo(arcname, FIXED_TIME)
                info.compress_type = zipfile.ZIP_STORED
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)
    size_mb = destination.stat().st_size / 1_000_000
    if size_mb > MAX_ZIP_MB:
        destination.unlink()
        raise StyleError(f"the zip would be {size_mb:.0f} MB: use fewer or smaller images")
    verify_zip(destination, len(images))

    manifest = {
        "zip": destination.name,
        "sha256": sha256_file(destination),
        "images": len(images),
        "trigger": TRIGGER,
        "approved_by": approval.get("by"),
        "files": {name: image.name for name, image, _ in entries},
    }
    manifest_path = destination.with_name(destination.name + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def verify_zip(path: Path, images: int) -> None:
    """The zip has what the trainer reads and nothing else."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
    if any("/" in n or n.startswith(".") for n in names):
        raise StyleError("the zip isn't flat")
    stems = {Path(n).stem for n in names}
    images_found = [n for n in names if not n.endswith(".txt")]
    texts = [n for n in names if n.endswith(".txt")]
    if len(images_found) != images or len(texts) != images or len(stems) != images:
        raise StyleError("the zip doesn't have one caption per image")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the flat training zip.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--no-ocr", action="store_true", help="skip the text check")
    args = parser.parse_args(argv)
    try:
        manifest = build_zip(args.folder, args.output, ocr=not args.no_ocr)
    except StyleError as exc:
        out(f"error: {exc}")
        return 1
    out(f"{args.output}: {manifest['images']} images with captions, {args.output.stat().st_size / 1e6:.1f} MB")
    out(f"sha256 {manifest['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
