"""Speech to text: fal's Whisper, one synchronous request (https://fal.ai/models/fal-ai/whisper/api
and https://fal.ai/docs, read 2026-12-19).

- The audio goes inside the request, as a data URI: nothing is uploaded or written first.
- `X-Fal-Store-IO: 0` tells fal to keep neither the request nor the answer.
- The audio and the text are never logged or traced, and errors never quote them: an
  error says the status and fal's error types, and fal's own words only for an account or
  routing refusal (401, 403, 404), where they say which.
"""

import base64
from typing import Protocol

from pydantic import SecretStr

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import TransientError
from genai_social.llm.gateway import FailedCall
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units
from genai_social.llm.tracing import Usage
from genai_social.media.fal import error_types
from genai_social.media.http import Answer, Auth, Http, NoAnswer, NotSent

STEP = "VisionTranscription"
"""The name in the cost ledger; the daily limit counts it."""
URL = "https://fal.run/"
NOT_BILLED_STATUSES = (401, 403, 404, 429)
"""Refused before any work, like a server error (5xx), which fal never bills."""
REFUSED = (401, 403, 404)
"""A bad key, a locked or empty account, or no such endpoint: fal's words say which, and
they are about the account. Other statuses can quote the request."""
MAX_REASON = 200


class Transcriber(Protocol):
    async def transcribe(self, audio: bytes, content_type: str) -> str:
        """What was said; empty if nothing was. Raises BudgetExceeded, TransientError
        or StepFailed."""
        ...


class FalWhisper:
    def __init__(
        self, calls: PaidCalls, http: Http, key: SecretStr, model: str
    ) -> None:
        """`model` is "fal/<endpoint>", as prices.toml names it."""
        calls.check_price(model, Units(requests=1))
        self._calls = calls
        self._http = http
        self._key = key
        self._model = model

    async def transcribe(self, audio: bytes, content_type: str) -> str:
        return await self._calls.run(
            category="llm",
            persona_id=None,
            tier=None,
            step=STEP,
            model=self._model,
            worst_case=Units(requests=1),
            send=lambda: self._send(audio, content_type),
            usage_of=lambda _: Usage(Units(requests=1), None),
            secrets=(self._key,),
        )

    async def _send(self, audio: bytes, content_type: str) -> str:
        endpoint = self._model.partition("/")[2]
        data = base64.b64encode(audio).decode()
        answer: Answer | None = None
        sent, problem = True, ""
        try:
            answer = await self._http.request(
                "POST",
                URL + endpoint,
                Auth("Key", self._key),
                body={
                    "audio_url": f"data:{content_type};base64,{data}",
                    "task": "transcribe",
                    "chunk_level": "none",
                },
                headers={"X-Fal-Store-IO": "0"},
            )
        except NotSent as exc:
            sent, problem = False, str(exc)  # a host and an error's class
        except NoAnswer as exc:
            problem = str(exc)
        # Outside the except blocks, so that no exception is attached (see PaidCalls).
        if answer is None:
            error = TransientError(f"{self._model}: no answer ({problem})")
            raise FailedCall(error, billed=sent)
        if answer.status != 200:
            server = answer.status >= 500
            billed = not (server or answer.status in NOT_BILLED_STATUSES)
            kind = TransientError if server or answer.status == 429 else StepFailed
            raise FailedCall(
                kind(f"{self._model}: {self._reason(answer)}"), billed=billed
            )
        text = answer.json().get("text")
        if not isinstance(text, str):
            raise FailedCall(StepFailed(f"{self._model}: no text"), billed=True)
        return text

    def _reason(self, answer: Answer) -> str:
        notes = error_types(answer)
        detail = answer.json().get("detail")
        if answer.status in REFUSED and isinstance(detail, str):
            key = self._key.get_secret_value()
            for secret in (key, *(part for part in key.split(":") if len(part) >= 8)):
                detail = detail.replace(secret, "[redacted]")
            notes.append(" ".join(detail.split())[:MAX_REASON])
        return f"HTTP {answer.status}" + (f" ({'; '.join(notes)})" if notes else "")
