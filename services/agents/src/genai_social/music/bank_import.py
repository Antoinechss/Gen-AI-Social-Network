"""Import a folder of mood folders into the bank (ADR 0057): `python -m genai_social.music import`.

A dry run unless `--apply`: it reads and analyses every file (free and local) and says what it
would do, and which files it refuses and why. Importing again changes nothing (checksums). The
files go to the private storage only.
"""

import asyncio
import shutil
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from genai_social.media.storage import MediaStorage
from genai_social.music import bank
from genai_social.music.config import Bank


class BankWriter(Protocol):
    async def hashes(self) -> set[str]: ...

    async def add(self, track: bank.BankTrack) -> bool: ...


def _line(item: bank.Candidate, root: Path) -> str:
    name = item.path.relative_to(root)
    if item.state == "refused":
        return f"  REFUSED  {name}: {item.reason}"
    if item.state == "known":
        return f"  known    {name}"
    a = item.analysis
    assert a is not None
    return (
        f"  new      {name}: {a.seconds:.0f} s, {a.bpm:.0f} BPM, {a.lufs:.1f} LUFS, "
        f"peak {a.true_peak_db:.1f} dB, {len(a.strong)} strong sections, {len(a.starts)} starts"
    )


async def run_import(
    root: Path,
    config: Bank,
    storage: MediaStorage,
    store: BankWriter,
    *,
    apply: bool,
    say: Callable[[str], None] = print,
    owned: Counter[str] | None = None,
) -> int:
    """0 if every file was imported or already known, 1 if any was refused."""
    if not root.is_dir():
        say(f"{root} isn't a folder")
        return 1
    known = await store.hashes()
    items, problems = await asyncio.to_thread(bank.scan, root, config, known)
    for problem in problems:
        say(problem)
    for item in items:
        say(_line(item, root))
    new = [i for i in items if i.state == "new"]
    refused = [i for i in items if i.state == "refused"]
    per_mood = Counter(i.mood for i in new)
    say(
        f"{len(new)} new ({', '.join(f'{m} {n}' for m, n in sorted(per_mood.items())) or 'none'}), "
        f"{sum(i.state == 'known' for i in items)} already in the bank, {len(refused)} refused"
    )
    if not apply:
        say("a dry run: nothing was imported. Add --apply to import the new ones.")
        return 1 if refused else 0
    imported = 0
    for item in new:
        assert item.analysis is not None
        with storage.incoming() as incoming:
            await asyncio.to_thread(shutil.copyfile, item.path, incoming)
            track_id = uuid4()
            uri = storage.save(incoming, f"{track_id}.mp3")
        added = await store.add(
            bank.BankTrack(
                id=track_id, mood=item.mood, source_name=item.path.name, sha256=item.sha256,
                media_uri=uri, analysis=item.analysis, created_at=datetime.now(UTC),
            )
        )  # fmt: skip
        if added:
            imported += 1
        else:
            storage.delete(uri)
    say(f"imported {imported}")
    return 1 if refused else 0
