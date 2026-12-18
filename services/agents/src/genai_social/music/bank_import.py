"""Import a folder of mood folders into the bank (ADR 0057): `python -m genai_social.music import`.

A dry run unless `--apply`: it reads and analyses every file (free and local) and says what it
would do, and which files it refuses and why. Importing again changes nothing (checksums). The
files go to the private storage only.
"""

import asyncio
import shutil
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from genai_social.media.storage import MediaStorage
from genai_social.music import bank
from genai_social.music.config import ENERGIES, Bank


class BankWriter(Protocol):
    async def hashes(self) -> set[str]: ...

    async def add(self, track: bank.BankTrack) -> bool: ...

    async def set_energy(self, sha256: str, energy: str) -> bool: ...


def _energy(item: bank.Candidate) -> str:
    if item.measured and item.energy != item.measured:
        return f"energy {item.energy} (your override; measured {item.measured})"
    if not item.measured:
        return f"energy {item.energy} (your override)"
    return f"energy {item.energy}"


def _line(item: bank.Candidate, root: Path) -> str:
    name = item.path.relative_to(root)
    if item.state == "refused":
        return f"  REFUSED  {name}: {item.reason}"
    if item.state == "known":
        return f"  known    {name}" + (f": {_energy(item)}" if item.energy else "")
    a = item.analysis
    assert a is not None
    return (
        f"  new      {name}: {a.seconds:.0f} s, {a.tempo}, {a.lufs:.1f} LUFS, "
        f"peak {a.true_peak_db:.1f} dB, "
        + (
            f"{len(a.strong)} strong sections, {len(a.starts)} starts, "
            if a.beat
            else f"{len(a.starts)} swells to start on, "
        )
        + f"strong level {bank.strong_db(a):.1f} dB, {_energy(item)}"
    )


def with_overrides(
    items: list[bank.Candidate], overrides: dict[str, str]
) -> tuple[list[bank.Candidate], list[str]]:
    """The owner's `--energy NAME=LEVEL`, by file name (the name alone, or its path in the
    folder), on a new or known file. Unknown names and levels are reported, not guessed."""
    problems = [
        f"--energy {name}={level}: the level must be one of {', '.join(ENERGIES)}"
        for name, level in overrides.items()
        if level not in ENERGIES
    ]
    used: set[str] = set()
    out = []
    for item in items:
        names = {item.path.name, item.path.stem}
        found = next((n for n in overrides if n in names), None)
        if found and item.state != "refused" and overrides[found] in ENERGIES:
            used.add(found)
            item = replace(item, energy=overrides[found])
        out.append(item)
    problems += [
        f"--energy {name}: no such file in the folder"
        for name in overrides
        if name not in used
    ]
    return out, problems


def split(new: list[bank.Candidate]) -> list[str]:
    """Energy per mood of the new files, calm to high."""
    moods = sorted({i.mood for i in new})
    counts = Counter((i.mood, i.energy) for i in new)
    return [
        f"  {mood}: " + ", ".join(f"{e} {counts[(mood, e)]}" for e in ENERGIES)
        for mood in moods
    ]


async def run_import(
    root: Path,
    config: Bank,
    storage: MediaStorage,
    store: BankWriter,
    *,
    apply: bool,
    say: Callable[[str], None] = print,
    owned: Counter[str] | None = None,
    energies: dict[str, str] | None = None,
) -> int:
    """0 if every file was imported or already known, 1 if any was refused or an override
    names no file. `energies`: the owner's overrides, file name to level."""
    if not root.is_dir():
        say(f"{root} isn't a folder")
        return 1
    known = await store.hashes()
    items, problems = await asyncio.to_thread(bank.scan, root, config, known)
    items, wrong = with_overrides(items, energies or {})
    for problem in problems + wrong:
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
    for line in split(new):
        say(line)
    if wrong:
        say("nothing was imported: fix the --energy overrides first.")
        return 1
    if not apply:
        say("a dry run: nothing was imported. Add --apply to import the new ones.")
        return 1 if refused else 0
    for item in items:
        overridden = item.state == "known" and bool(item.energy)
        if overridden and await store.set_energy(item.sha256, item.energy):
            say(f"energy of {item.path.name} set to {item.energy}")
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
                energy=item.energy,
            )
        )  # fmt: skip
        if added:
            imported += 1
        else:
            storage.delete(uri)
    say(f"imported {imported}")
    return 1 if refused else 0
