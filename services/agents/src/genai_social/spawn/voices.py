"""The voice step's paid calls (ADR 0036): eleven-v3 designs voice samples from the form's
one-line description, in one call that answers with a list of previews. Qwen is the
fallback, only if eleven-v3 fails. Nothing here approves a voice (ADR 0020).

Every call is a paid fal job through `PaidCalls` (budgets, ledger, no persona, the spend
gate). A job is saved before it is sent, and one that may have been sent is never sent
again: the state file says "sending" until fal's answer is known (the same rules as
media/fal.py and the bake-off)."""

import asyncio
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import NAMESPACE_URL, uuid5

from pydantic import SecretStr

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded, TransientError
from genai_social.llm.gateway import FailedCall
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import PriceBook, Units
from genai_social.llm.tracing import Usage
from genai_social.media.fal import KEEP_OUTPUT_S, QUEUE_HOST, REFS, error_types
from genai_social.media.http import (
    Answer,
    Auth,
    DownloadFailed,
    Http,
    NoAnswer,
    NotSent,
    is_allowed,
)

STEP = "SpawnVoice"
NOT_ACCEPTED = (429, 503)
OUTPUT_HOSTS = ("fal.media",)
MAX_AUDIO_BYTES = 20_000_000
TIMEOUT_S = 600.0
ELEVEN = "fal-ai/elevenlabs/"
"""Its models answer with a list of previews; the others with one audio file."""


class MaybeSent(StepFailed):
    """A job may already have been sent: it is not sent again."""


@dataclass(frozen=True)
class Sample:
    model: str
    """fal's id of the design model that made it."""
    clip: str
    """The mp3, relative to the run's folder."""
    seconds: float
    preview_id: str = ""
    """The design model's id of this preview (`generated_voice_id`), '' if it gave none.
    Kept so a later step can save the voice: a preview's audio alone can't be (fal's page
    doesn't say how long the id lasts)."""
    saved_voice_id: str = ""
    """The answer's own `voice_id` ("the saved voice"), the same on every sample of one
    call, '' if absent. Which preview it is, the page doesn't say."""


class VoiceDesigner(Protocol):
    async def design(
        self, prompt: str, text: str, *, attempt: int, limit: int
    ) -> list[Sample]:
        """Up to `limit` samples of a voice that fits `prompt` saying `text`."""
        ...


def body_for(model: str, prompt: str, text: str) -> dict[str, object]:
    """The request each model takes (fal's API pages, read on 2026-12-12 and 2026-12-13)."""
    if model.startswith(ELEVEN):
        return {"prompt": prompt, "text": text, "auto_generate_text": False}
    return {
        "text": text,
        "prompt": prompt,
        "language": "English",
        "max_new_tokens": 400,
    }


def previews_of(model: str, result: dict[str, Any]) -> list[tuple[str, str]]:
    """The (URL, preview id) of each sample in a model's answer; the id is '' when the
    model gives none (Qwen) or it isn't a string."""
    found: list[tuple[object, object]] = []
    if model.startswith(ELEVEN):
        previews = result.get("previews")
        for preview in previews if isinstance(previews, list) else []:
            audio = preview.get("audio") if isinstance(preview, dict) else None
            found.append(
                (
                    audio.get("url") if isinstance(audio, dict) else None,
                    preview.get("generated_voice_id")
                    if isinstance(preview, dict)
                    else None,
                )
            )
    else:
        audio = result.get("audio")
        found.append((audio.get("url") if isinstance(audio, dict) else None, None))
    return [
        (url, ident if isinstance(ident, str) else "")
        for url, ident in found
        if isinstance(url, str) and url
    ]


def audios_of(model: str, result: dict[str, Any]) -> list[str]:
    """The URLs of the samples in a model's answer."""
    return [url for url, _ in previews_of(model, result)]


def saved_voice_of(result: dict[str, Any]) -> str:
    """The answer's own `voice_id` (the voice fal saved), '' if there is none."""
    ident = result.get("voice_id")
    return ident if isinstance(ident, str) else ""


class FalVoiceDesigner:
    def __init__(
        self,
        folder: Path,
        http: Http,
        api_key: SecretStr,
        calls: PaidCalls,
        prices: PriceBook,
        *,
        models: tuple[str, ...],
        convert: Callable[[Path, Path], float],
        poll_s: float = 3.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`models`: the one to use, then the fallback (the next ones are tried only if
        the one before failed)."""
        self._folder = folder
        self._path = folder / "voice_design.json"
        self._http = http
        self._auth = Auth("Key", api_key)
        self._calls = calls
        self._prices = prices
        self._models = models
        self._convert = convert
        self._poll_s = poll_s
        self._clock = clock
        self._data: dict[str, Any] = {}
        if self._path.exists():
            self._data = json.loads(self._path.read_text("utf-8"))

    # --- The step ---

    async def design(
        self, prompt: str, text: str, *, attempt: int, limit: int
    ) -> list[Sample]:
        failure: Exception | None = None
        for model in self._models:
            try:
                samples = await self._job(model, prompt, text, attempt, limit, 1)
            except MaybeSent:
                raise  # it may be billed already: nothing else is paid instead
            except (StepFailed, TransientError) as exc:
                failure = exc
                continue
            return await self._topped_up(model, prompt, text, attempt, limit, samples)
        assert failure is not None
        raise failure

    async def _topped_up(
        self,
        model: str,
        prompt: str,
        text: str,
        attempt: int,
        limit: int,
        samples: list[Sample],
    ) -> list[Sample]:
        """If the model gave fewer than `limit`, ONE more call of the same model (ADR
        0036), so that the person sees as many as `limit` when it can be done. What was
        paid for is kept whatever happens to it: a top-up that fails, may have been sent
        or is refused by the spend cap leaves the samples there are."""
        if len(samples) >= limit:
            return samples
        try:
            more = await self._job(
                model, prompt, text, attempt, limit - len(samples), len(samples) + 1,
                topup=True,
            )  # fmt: skip
        except (StepFailed, TransientError, BudgetExceeded):
            return samples
        return [*samples, *more][:limit]

    # --- One job ---

    def _entry(self, key: str) -> dict[str, Any]:
        entry: dict[str, Any] = self._data.setdefault(key, {})
        return entry

    def _save(self) -> None:
        self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self._path.with_name(".voice_design.json.tmp")
        temporary.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        os.replace(temporary, self._path)

    async def _job(
        self,
        model: str,
        prompt: str,
        text: str,
        attempt: int,
        limit: int,
        first: int,
        *,
        topup: bool = False,
    ) -> list[Sample]:
        """`first`: the number of the first sample this job makes (their files' names)."""
        key = f"voices{attempt}/{model}" + ("/topup" if topup else "")
        entry = self._entry(key)
        if entry.get("status") == "done":
            return [Sample(**sample) for sample in entry["samples"]]
        if entry.get("status") == "sending":
            raise MaybeSent(
                f"{key} may have been sent (call {entry['call_id']}): check fal's "
                "dashboard, then remove its entry from voice_design.json if it was "
                "not billed"
            )
        units = Units(characters=len(text))
        call_id = uuid5(NAMESPACE_URL, f"spawn/{self._folder.name}/{key}")
        entry["call_id"] = str(call_id)
        if entry.get("status") != "sent":
            entry["status"] = "sending"
            self._save()

        async def send() -> dict[str, Any]:
            if entry["status"] != "sent":
                entry["refs"] = await self._submit(key, model, prompt, text)
                entry["status"] = "sent"
                self._save()
            return await self._wait(entry["refs"])

        result = await self._calls.run(
            category="video",
            persona_id=None,
            tier=None,
            step=STEP,
            model=f"fal/{model}",
            worst_case=units,
            send=send,
            usage_of=lambda done: Usage(units, None),
            call_id=call_id,
            count_highest=True,
            secrets=(self._auth.key,),
        )
        return await self._store(key, model, entry, result, attempt, limit, first)

    # --- fal's queue (the same rules as media/fal.py) ---

    async def _submit(
        self, key: str, model: str, prompt: str, text: str
    ) -> dict[str, str]:
        try:
            answer = await self._http.request(
                "POST",
                f"https://{QUEUE_HOST}/{model}",
                self._auth,
                body=body_for(model, prompt, text),
                headers={
                    "X-Fal-Object-Lifecycle-Preference": json.dumps(
                        {"expiration_duration_seconds": KEEP_OUTPUT_S}
                    )
                },
            )
        except NotSent:
            self._unsent(key)
            raise FailedCall(TransientError("not sent"), billed=False) from None
        except NoAnswer:
            raise FailedCall(StepFailed(self._maybe_sent(key)), billed=True) from None
        if answer.status in NOT_ACCEPTED:
            self._unsent(key)
            raise FailedCall(TransientError(f"HTTP {answer.status}"), billed=False)
        if 400 <= answer.status < 500 and answer.status != 408:
            self._unsent(key)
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
            raise FailedCall(StepFailed(self._maybe_sent(key)), billed=True)
        return {k: str(v) for k, v in refs.items()}

    def _unsent(self, key: str) -> None:
        """fal definitely didn't take the job: it can be sent again."""
        self._entry(key).pop("status", None)
        self._save()

    @staticmethod
    def _maybe_sent(key: str) -> str:
        return (
            f"fal may have received {key}, but didn't answer: it is not sent again "
            "(check fal's dashboard)"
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

    # --- our copies ---

    async def _store(
        self,
        key: str,
        model: str,
        entry: dict[str, Any],
        result: dict[str, Any],
        attempt: int,
        limit: int,
        first: int,
    ) -> list[Sample]:
        found = previews_of(model, result)[:limit]
        saved = saved_voice_of(result) if model.startswith(ELEVEN) else ""
        if not found:
            raise StepFailed(f"{key}: no audio in fal's answer")
        folder = self._folder / "voices"
        folder.mkdir(parents=True, exist_ok=True)
        samples: list[Sample] = []
        for number, (url, preview_id) in enumerate(found, start=first):
            raw = folder / f".raw{attempt}-{number}"
            target = folder / f"sample{attempt}-{number}.mp3"
            try:
                await self._http.download(
                    url, raw, hosts=OUTPUT_HOSTS, max_bytes=MAX_AUDIO_BYTES
                )
            except DownloadFailed as exc:
                raise StepFailed(
                    f"{key}: a sample can't be downloaded ({exc})"
                ) from None
            seconds = await asyncio.to_thread(self._convert, raw, target)
            raw.unlink(missing_ok=True)
            samples.append(
                Sample(
                    model,
                    f"voices/{target.name}",
                    round(seconds, 1),
                    preview_id,
                    saved,
                )
            )
        entry.update(status="done", samples=[s.__dict__ for s in samples])
        self._save()
        return samples
