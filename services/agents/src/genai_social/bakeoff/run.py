"""Round 1: design a voice with each model for each character, say the same lines.

Every call is a paid fal job through `PaidCalls` (budgets, ledger, no persona). A job is
saved before it is sent, and one that may have been sent is never sent again: the state
file says "sending" until fal's answer is known. The labels (A, B, C) are drawn once and
kept, so a re-run keeps the page blind in the same way."""

import asyncio
import json
import os
import random
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from pydantic import SecretStr

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import TransientError
from genai_social.bakeoff.plan import (
    CHARACTERS,
    DESIGN_MODELS,
    TEXT,
    Character,
    audio_of,
    body_for,
)
from genai_social.llm.gateway import FailedCall
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import PriceBook, Units
from genai_social.llm.tracing import Usage
from genai_social.media.fal import KEEP_OUTPUT_S, QUEUE_HOST, REFS, error_types
from genai_social.media.frames import LOCAL_ONLY
from genai_social.media.http import (
    Answer,
    Auth,
    DownloadFailed,
    Http,
    NoAnswer,
    NotSent,
    is_allowed,
)

STEP = "BakeoffVoice"
NOT_ACCEPTED = (429, 503)
OUTPUT_HOSTS = ("fal.media",)
MAX_AUDIO_BYTES = 20_000_000
TIMEOUT_S = 600.0
LABELS = "ABC"


class Blocked(RuntimeError):
    """An item may already have been sent: it is not sent again."""


@dataclass(frozen=True)
class Item:
    character: Character
    model: str
    """A key of DESIGN_MODELS."""

    @property
    def key(self) -> str:
        return f"{self.character.key}/{self.model}"

    @property
    def model_id(self) -> str:
        return DESIGN_MODELS[self.model]

    @property
    def units(self) -> Units:
        requests = 1 if self.model == "minimax" else 0
        return Units(requests=requests, characters=len(TEXT))


def items() -> list[Item]:
    return [Item(c, m) for c in CHARACTERS for m in c.models]


def worst_case_usd(prices: PriceBook, at: datetime) -> dict[str, Decimal]:
    return {i.key: prices.cost(f"fal/{i.model_id}", i.units, at).usd for i in items()}


def draw_labels(rng: random.Random | None = None) -> dict[str, dict[str, str]]:
    """Each character's models get A, B, C in a random order. A draw that gives a model
    the same letter for every character is drawn again: the letters must say nothing
    from one character to the next."""
    rng = rng or random.SystemRandom()
    while True:
        labels: dict[str, dict[str, str]] = {}
        for character in CHARACTERS:
            models = list(character.models)
            rng.shuffle(models)
            labels[character.key] = {m: LABELS[n] for n, m in enumerate(models)}
        if all(
            len({labels[c.key][m] for c in CHARACTERS if m in c.models}) > 1
            for m in ("eleven", "qwen")
        ):
            return labels


def relabel(state: "State", labels: dict[str, dict[str, str]]) -> None:
    """New letters for voices that are made, with no new call: their files are renamed.
    The key in state.json follows."""
    audio = state.folder / "audio"
    moves: list[tuple[Path, Path]] = []
    for character in CHARACTERS:
        for model, label in labels[character.key].items():
            entry = state.item(f"{character.key}/{model}")
            if entry.get("status") != "done":
                continue
            old = state.folder / entry["audio"]
            new = audio / f"{character.key}_{label}.mp3"
            moves.append((old, audio / f".{new.name}.moving"))
            entry.update(label=label, audio=f"audio/{new.name}")
    for old, temporary in moves:  # through temporary names: two files swap letters
        old.rename(temporary)
    for _, temporary in moves:
        temporary.rename(
            temporary.with_name(temporary.name[1:].removesuffix(".moving"))
        )
    state.data["labels"] = labels
    state.save()


MAX_CLIP_S = "29.5"
"""The video model makes a voice from 5 to 30 s: a longer sample is cut."""


def to_mp3(source: Path, target: Path) -> float:
    """The same format, rate and no tags for every model, so a file says nothing about
    where it came from. Returns its length in seconds."""
    command = ["ffmpeg", "-y", *LOCAL_ONLY, "-i", str(source), "-vn", "-map_metadata"]
    command += ["-1", "-ar", "44100", "-ac", "1", "-b:a", "128k"]
    command += ["-t", MAX_CLIP_S, str(target)]
    subprocess.run(
        command, check=True, capture_output=True, timeout=120, stdin=subprocess.DEVNULL
    )
    probe = subprocess.run(
        [
            "ffprobe",
            *LOCAL_ONLY,
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(target),
        ],
        check=True,
        capture_output=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
    )
    return float(probe.stdout.decode().strip())


class State:
    """state.json in the bake-off's folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.path = folder / "state.json"
        self.data: dict[str, Any] = {"labels": {}, "items": {}}
        if self.path.exists():
            self.data = json.loads(self.path.read_text("utf-8"))

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.path.with_name(".state.json.tmp")
        temporary.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    def item(self, key: str) -> dict[str, Any]:
        found: dict[str, Any] = self.data["items"].setdefault(key, {})
        return found


class Round1:
    def __init__(
        self,
        folder: Path,
        http: Http,
        api_key: SecretStr,
        calls: PaidCalls,
        prices: PriceBook,
        *,
        convert: Callable[[Path, Path], float] = to_mp3,
        poll_s: float = 3.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._state = State(folder)
        self._http = http
        self._auth = Auth("Key", api_key)
        self._calls = calls
        self._prices = prices
        self._convert = convert
        self._poll_s = poll_s
        self._clock = clock

    async def run(self, only: set[str] | None = None) -> list[str]:
        """Every item not done. Returns the keys that were made now."""
        state = self._state
        if not state.data["labels"]:
            state.data["labels"] = draw_labels()
            state.save()
        made: list[str] = []
        for item in items():
            if only and item.key not in only:
                continue
            if state.item(item.key).get("status") == "done":
                continue
            await self._one(item)
            made.append(item.key)
        return made

    async def _one(self, item: Item) -> None:
        state, entry = self._state, self._state.item(item.key)
        if entry.get("status") == "sending":
            raise Blocked(
                f"{item.key} may have been sent (call {entry['call_id']}): check fal's "
                "dashboard, then remove its entry from state.json if it was not billed"
            )
        entry.setdefault("call_id", str(uuid5(NAMESPACE_URL, f"bakeoff/{item.key}")))
        if entry.get("status") != "sent":
            entry["status"] = "sending"
            state.save()

        async def send() -> dict[str, Any]:
            if entry["status"] != "sent":
                entry["refs"] = await self._submit(item)
                entry["status"] = "sent"
                state.save()
            return await self._wait(entry["refs"])

        result = await self._calls.run(
            category="video",
            persona_id=None,
            tier=None,
            step=STEP,
            model=f"fal/{item.model_id}",
            worst_case=item.units,
            send=send,
            usage_of=lambda done: Usage(item.units, None),
            call_id=uuid5(NAMESPACE_URL, f"bakeoff/{item.key}"),
            count_highest=True,
            secrets=(self._auth.key,),
        )
        await self._store(item, entry, result)

    # --- fal's queue (the same rules as media/fal.py) ---

    async def _submit(self, item: Item) -> dict[str, str]:
        body = body_for(item.model, item.character)
        try:
            answer = await self._http.request(
                "POST",
                f"https://{QUEUE_HOST}/{item.model_id}",
                self._auth,
                body=body,
                headers={
                    "X-Fal-Object-Lifecycle-Preference": json.dumps(
                        {"expiration_duration_seconds": KEEP_OUTPUT_S}
                    )
                },
            )
        except NotSent:
            self._unsent(item)
            raise FailedCall(TransientError("not sent"), billed=False) from None
        except NoAnswer:
            raise FailedCall(StepFailed(self._maybe_sent(item)), billed=True) from None
        if answer.status in NOT_ACCEPTED:
            self._unsent(item)
            raise FailedCall(TransientError(f"HTTP {answer.status}"), billed=False)
        if 400 <= answer.status < 500 and answer.status != 408:
            self._unsent(item)
            types = ", ".join(error_types(answer))
            # fal may bill a rejected request: it counts at its worst case.
            raise FailedCall(StepFailed(f"HTTP {answer.status} ({types})"), billed=True)
        data = answer.json()
        refs = {name: data.get(name) for name in ("request_id", *REFS)}
        urls = [v for k, v in refs.items() if k in REFS]
        if (
            answer.status != 200
            or not all(isinstance(v, str) for v in refs.values())
            or not all(
                isinstance(u, str) and is_allowed(u, (QUEUE_HOST,)) for u in urls
            )
        ):
            raise FailedCall(StepFailed(self._maybe_sent(item)), billed=True)
        return {k: str(v) for k, v in refs.items()}

    def _unsent(self, item: Item) -> None:
        """fal definitely didn't take the job: it can be sent again."""
        self._state.item(item.key).pop("status", None)
        self._state.save()

    @staticmethod
    def _maybe_sent(item: Item) -> str:
        return (
            f"fal may have received {item.key}, but didn't answer: it is not sent "
            "again (check fal's dashboard)"
        )

    async def _wait(self, refs: dict[str, str]) -> dict[str, Any]:
        waited = 0.0
        while waited <= TIMEOUT_S:
            try:
                status = await self._get(refs["status_url"])
                state = status.json().get("status")
                if status.status in (200, 202) and state == "COMPLETED":
                    result = await self._get(refs["response_url"])
                    if result.status == 200:
                        data = result.json()
                        if isinstance(data, dict):
                            return data
                    elif 400 <= result.status < 500 and result.status != 400:
                        raise FailedCall(
                            StepFailed(f"HTTP {result.status}"), billed=True
                        )
            except (NotSent, NoAnswer):
                pass  # asked again: the job is saved, and only asked about
            await asyncio.sleep(self._poll_s)
            waited += self._poll_s
        raise FailedCall(StepFailed("not finished in 10 minutes"), billed=True)

    async def _get(self, url: str) -> Answer:
        return await self._http.request("GET", url, self._auth)

    # --- our copy ---

    async def _store(
        self, item: Item, entry: dict[str, Any], result: dict[str, Any]
    ) -> None:
        url = audio_of(item.model, result)
        if url is None:
            raise StepFailed(f"{item.key}: no audio in fal's answer")
        label = self._state.data["labels"][item.character.key][item.model]
        raw = self._state.folder / "raw" / f"{item.character.key}_{label}.src"
        target = self._state.folder / "audio" / f"{item.character.key}_{label}.mp3"
        raw.parent.mkdir(parents=True, exist_ok=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            await self._http.download(
                url, raw, hosts=OUTPUT_HOSTS, max_bytes=MAX_AUDIO_BYTES
            )
        except DownloadFailed as exc:
            raise StepFailed(
                f"{item.key}: the audio can't be downloaded ({exc})"
            ) from None
        seconds = await asyncio.to_thread(self._convert, raw, target)
        entry.update(
            status="done",
            label=label,
            audio=f"audio/{target.name}",
            seconds=round(seconds, 1),
            cost_usd=str(
                self._prices.cost(f"fal/{item.model_id}", item.units, self._clock()).usd
            ),
        )
        if item.model == "minimax":
            entry["voice_id"] = str(result.get("custom_voice_id") or "")
        self._state.save()
