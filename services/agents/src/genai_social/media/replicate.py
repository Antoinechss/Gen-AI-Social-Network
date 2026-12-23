"""Kling on Replicate (https://replicate.com/docs/reference/http, read 2026-11-30).

Less complete than fal. Its documentation has no custom voices (so no narration), no
Kling image model, and no cost per job. Only tested with fakes.
"""

import json
import re
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from pydantic import SecretStr

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.llm.prices import Units
from genai_social.media.client import (
    Asset,
    Done,
    JobFailed,
    PaidMediaClient,
    Request,
    whole_seconds,
)
from genai_social.media.fal import data_uri
from genai_social.media.http import Answer, Auth, NoAnswer
from genai_social.media.jobs import MediaJob

API = "https://api.replicate.com/v1"
MAX_REFERENCES = 7
MAX_INLINE_BYTES = 256_000
"""Larger files need a public URL, which our files don't have."""
PREDICTION_ID = re.compile(r"^[a-z0-9]{8,64}$")
TRANSIENT_CODES = ("E1000", "E6716")
"""Error codes for which Replicate suggests trying again."""


class ReplicateMediaClient(PaidMediaClient):
    provider = "replicate"

    def __init__(self, *, api_key: SecretStr, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._auth = Auth("Bearer", api_key)

    def _build(
        self,
        spec: GenerationSpec,
        references: list[Asset],
        voice_id: str | None,
        cast: Sequence[tuple[str, Asset]] = (),
    ) -> Request:
        """Replicate's Kling has no elements: portraits (`cast`) aren't sent."""
        if spec.media_type != "video":
            raise StepFailed("replicate can't make images: it has no Kling image model")
        if spec.narration_script:
            raise StepFailed("replicate can't narrate in the persona's own voice")
        ratios = self._config.video_aspect_ratios
        if spec.aspect_ratio not in ratios:
            raise StepFailed(f"replicate can't make a {spec.aspect_ratio} video")
        if len(references) > MAX_REFERENCES:
            raise StepFailed(f"replicate takes at most {MAX_REFERENCES} images")
        if any(len(image.data) > MAX_INLINE_BYTES for image in references):
            raise StepFailed("replicate needs reference images under 256 KB")
        seconds = whole_seconds(spec)
        audio = spec.audio is not None
        prompt, model = spec.prompt, self._config.video
        if references:
            model = self._config.video_with_references
            names = ", ".join(f"<<<image_{n + 1}>>>" for n in range(len(references)))
            prompt = f"{names} show the same main character. {prompt}"
        if spec.negative_prompt:
            prompt += f"\nAvoid: {spec.negative_prompt}"
        body: dict[str, Any] = {
            "prompt": prompt,
            "duration": seconds,
            "mode": "standard",  # 720p
            "aspect_ratio": ratios[spec.aspect_ratio],
            "generate_audio": audio,
        }
        if references:
            body["reference_images"] = [data_uri(image) for image in references]
        length = Decimal(seconds)
        units = Units(audio_seconds=length) if audio else Units(seconds=length)
        return Request("video", model, body, units)

    async def _submit(self, request: Request) -> dict[str, str]:
        answer = await self._http.request(
            "POST",
            f"{API}/models/{request.model}/predictions",
            self._auth,
            body={"input": request.body},
            headers={"Cancel-After": f"{int(self._generation.job_timeout_s)}s"},
        )
        if answer.status == 429:
            raise JobFailed("HTTP 429", billed=False, can_retry=True)
        if 400 <= answer.status < 500 and answer.status != 408:
            raise JobFailed(f"HTTP {answer.status}", billed=False)
        prediction_id = answer.json().get("id")
        if (
            answer.status not in (200, 201, 202)
            or not isinstance(prediction_id, str)
            or not PREDICTION_ID.match(prediction_id)
        ):
            raise NoAnswer(f"HTTP {answer.status}")
        return {"id": prediction_id}

    async def _poll(self, job: MediaJob) -> Done | None:
        answer = await self._http.request("GET", self._url(job), self._auth)
        if answer.status == 404:
            raise JobFailed("replicate doesn't have the job any more", billed=True)
        data = answer.json()
        match data.get("status") if answer.status == 200 else None:
            case "starting" | "processing":
                return None
            case "succeeded":
                output = data.get("output")
                if isinstance(output, str) and output:
                    return Done(output)
                raise JobFailed("no output in its answer", billed=True)
            case "failed":  # "if a run fails, we don't charge you"
                code = self._error_code(answer)
                raise JobFailed(
                    f"failed ({code or 'no error code'})",
                    billed=False,
                    can_retry=code in TRANSIENT_CODES,
                )
            case "aborted":  # it never started: not charged
                raise JobFailed("aborted before it started", billed=False)
            case "canceled":  # may be charged
                raise JobFailed("cancelled", billed=True)
            case _:
                raise NoAnswer(f"HTTP {answer.status}")

    async def _cancel(self, job: MediaJob) -> None:
        await self._http.request("POST", f"{self._url(job)}/cancel", self._auth)

    @staticmethod
    def _url(job: MediaJob) -> str:
        return f"{API}/predictions/{job.ref['id']}"

    @staticmethod
    def _error_code(answer: Answer) -> str | None:
        """Only the code: the message can quote the request."""
        found = re.search(r"\bE\d{4}\b", json.dumps(answer.json().get("error")))
        return found[0] if found else None
