"""Kling on fal.ai, through its queue API (https://fal.ai/docs, read 2026-11-30; the
video model's page, https://fal.ai/models/kling/v4/reference-to-video/api, read
2026-12-03).

- Files are sent inside each request, from our copies: nothing is uploaded first.
- A voice is bound to a character ("element"), which needs reference images.
- fal doesn't recognise a request sent twice: see client.py.
- It never bills server errors (5xx). It may bill rejected requests (422), moderated
  ones included, so those count at their worst case unless it says what it billed.
"""

import base64
import json
import logging
import mimetypes
import re
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlencode

from pydantic import SecretStr

from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.added_prompt import without_identity
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.loop import MAX_CAST_LOOKS, GenerationSpec
from genai_social.llm.prices import Units
from genai_social.media.client import (
    Asset,
    Done,
    JobFailed,
    PaidMediaClient,
    Request,
    whole_seconds,
    work_seed,
)
from genai_social.media.config import LoraWeight
from genai_social.media.http import Answer, Auth, NoAnswer, NotSent, is_allowed
from genai_social.media.jobs import MediaJob

logger = logging.getLogger(__name__)

QUEUE_HOST = "queue.fal.run"
PRICING_URL = "https://api.fal.ai/v1/models/pricing"
MAX_BODY_BYTES = 60_000_000
"""fal's limit is 64 MiB."""
MAX_ELEMENT_IMAGES = 4
MAX_LORAS = 3
"""One from the front, and up to 3 others."""
VIDEO_RESOLUTION = "720p"
"""The provider's default is 1080p, which costs more."""
VIDEO_ASPECT_RATIO = "9:16"
SHOT_PROMPT_CHARS = 512
"""What fal accepts in the prompt of one `multi_prompt` shot (KlingV4Shot)."""
SHOT_PROMPT_MARGIN = 32
MIN_ACTION_CHARS = 40
"""Below this, a shot is refused, not cut short."""
SINGLE_TAKE = "One continuous take, with no cuts."
RETAKE_SECONDS = (3, 10)
"""How long a shot made again may be: Kling's shortest video is 3 s."""
KEEP_OUTPUT_S = 24 * 3600
"""How long fal keeps the file: we download it at once."""
MODERATED = "content_policy_violation"
NOT_ACCEPTED = (429, 503)
"""Answers to a new job that mean it wasn't queued, and can be sent again."""
REFS = ("status_url", "response_url", "cancel_url")


def tagged(text: str, tags: Mapping[str, str]) -> str:
    """The text with each recurring person's name as their Kling element's tag."""
    for name, tag in tags.items():
        text = re.sub(rf"\b{re.escape(name)}\b", tag, text, flags=re.IGNORECASE)
    return text


def data_uri(asset: Asset) -> str:
    kind = mimetypes.guess_type(asset.path.name)[0] or "application/octet-stream"
    return f"data:{kind};base64,{base64.b64encode(asset.data).decode()}"


FIELD_PART = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}")


def error_fields(answer: Answer) -> list[str]:
    """Where in the request the error is (`elements.1.reference_image_urls`): its field names
    and indexes only, never a value. A part that isn't a plain name or index is left out."""
    detail = answer.json().get("detail")
    found = []
    for error in detail if isinstance(detail, list) else []:
        loc = error.get("loc") if isinstance(error, dict) else None
        if not isinstance(loc, list):
            continue
        parts = [
            str(p)
            for p in loc
            if (isinstance(p, int) and not isinstance(p, bool))
            or (isinstance(p, str) and FIELD_PART.fullmatch(p))
        ]
        if parts and parts[0] == "body":
            parts = parts[1:]
        if parts:
            found.append(".".join(parts)[:80])
    return list(dict.fromkeys(found))[:5]


def error_types(answer: Answer) -> list[str]:
    """The error's types. Never its messages: they can quote the request."""
    data = answer.json()
    detail = data.get("detail")
    found = (
        [e.get("type") for e in detail if isinstance(e, dict)]
        if isinstance(detail, list)
        else []
    )
    if isinstance(error := data.get("error"), dict):  # the platform API's errors
        found.append(error.get("type"))
    found += [data.get("error_type"), answer.headers.get("x-fal-error-type")]
    return list(dict.fromkeys(t[:60] for t in found if isinstance(t, str)))


class FalMediaClient(PaidMediaClient):
    provider = "fal"
    _delivery = ""
    _prompt_budget: int | None = None
    """What all the shots' prompts may add up to (config/media.toml `max_prompt_chars`)."""

    def __init__(
        self,
        *,
        api_key: SecretStr,
        video_seconds: int | None = None,
        loras: tuple[LoraWeight, ...] = (),
        **kwargs: Any,
    ) -> None:
        """`video_seconds`: the length of every video this client makes: media.toml's for the
        agents' posts (it was 30 here while posts were 25 s, ADR 0043, so a post video was
        refused before it was paid); the intro of a spawned genial is shorter (ADR 0034). `loras`: a
        style LoRA (at most 3): every image is then made by the LoRA endpoints of
        media.toml, with their own request."""
        super().__init__(**kwargs)
        if len(loras) > MAX_LORAS:
            raise ValueError(f"fal's LoRA endpoints take at most {MAX_LORAS} LoRAs")
        self._auth = Auth("Key", api_key)
        self._video_seconds = video_seconds or round(
            load_video_limits().default_duration_s
        )
        self._loras = loras
        self._delivery = load_video_limits().delivery
        self._prompt_budget = self._config.max_prompt_chars

    # --- Requests ---

    def _build(
        self,
        spec: GenerationSpec,
        references: list[Asset],
        voice_id: str | None,
        cast: Sequence[tuple[str, Asset]] = (),
    ) -> Request:
        if spec.media_type == "video":
            request = self._video(spec, references, voice_id, cast)
        else:
            request = self._image(spec, references, cast)
        return request

    def _video(
        self,
        spec: GenerationSpec,
        references: list[Asset],
        voice_id: str | None,
        cast: Sequence[tuple[str, Asset]] = (),
    ) -> Request:
        """Kling 4.0: 30 s at 720p and 9:16, in shots (`multi_prompt`, ADR 0031) or one take, with the character bound to
        @Element1 and its reference images sent on every call. Every setting that
        changes the price or the shape is sent, so none falls back to the provider's
        default (1080p, 16:9). The model makes its own audio. Never `video_urls`."""
        if len(references) < 2:
            raise StepFailed("fal needs the character's reference images for a video")
        if spec.narration_script and not voice_id:
            raise StepFailed("fal can only narrate with the character's voice")
        seconds = whole_seconds(spec)
        if spec.retake:  # one shot made again, spliced into its clip (ADR 0079)
            if not RETAKE_SECONDS[0] <= seconds <= RETAKE_SECONDS[1]:
                raise StepFailed(
                    f"a shot made again lasts {RETAKE_SECONDS[0]} to "
                    f"{RETAKE_SECONDS[1]} s"
                )
        elif seconds != self._video_seconds:
            raise StepFailed(f"a video lasts {self._video_seconds} s")
        front, *others = references[:MAX_ELEMENT_IMAGES]
        element: dict[str, Any] = {
            "frontal_image_url": data_uri(front),
            "reference_image_urls": [data_uri(image) for image in others],
        }
        if voice_id:
            element["voice_id"] = voice_id
        body: dict[str, Any] = {
            "duration": seconds,
            "resolution": VIDEO_RESOLUTION,
            "aspect_ratio": VIDEO_ASPECT_RATIO,
            "hdr": False,
            "keep_audio": False,
            "elements": [element],
        }
        # The recurring people's portraits (ADR 0078): one element each, named by tag. Kling
        # refuses an element without 1 to 3 more views (HTTP 422, every post with a named
        # side character on 2026-12-26): a portrait is its only view, so it is that view too.
        tags = {}
        for number, (name, portrait) in enumerate(cast[:MAX_CAST_LOOKS], start=2):
            seen = data_uri(portrait)
            body["elements"].append(
                {"frontal_image_url": seen, "reference_image_urls": [seen]}
            )
            tags[name] = f"@Element{number}"
        if spec.shots:
            body["multi_prompt"] = self._shots(spec, tags)
        else:
            shown = tagged(spec.prompt, tags)
            prompt = f"@Element1 is the main character. {SINGLE_TAKE} {shown}"
            if spec.narration_script:
                prompt += f'\n@Element1 says: "{spec.narration_script}"'
            body["prompt"] = self._with_negative(prompt, spec)
            if (
                spec.narration_script
            ):  # optional, like the shots': only if it still fits
                delivered = self._with_negative(prompt + self._delivered(), spec)
                if len(delivered) <= self._config.max_prompt_chars:
                    body["prompt"] = delivered
        units = Units(audio_seconds=Decimal(seconds))
        return Request("video", self._config.video_with_references, body, units)

    def _delivered(self) -> str:
        """The delivery of a spoken line (config/media.toml `delivery`), on a line of its own."""
        return f"\nDelivery: {self._delivery}." if self._delivery else ""

    def _shots(
        self, spec: GenerationSpec, tags: Mapping[str, str] | None = None
    ) -> list[dict[str, Any]]:
        """Kling's `multi_prompt`: one entry per shot, whose lengths add up to the video's.
        Who the character is comes from the element (reference images and voice), so a
        shot has a tag, what it shows and what is said, as a single take would. Each
        one is at most SHOT_PROMPT_CHARS, fal's limit, with a margin: what's optional
        (the shared setting, what to avoid) goes in only if it fits. Together they must
        fit `_prompt_budget`: past it, the delivery goes from the later speaking shots
        (the first keeps it), then the setting from the later shots (ADR 0078)."""
        room = SHOT_PROMPT_CHARS - SHOT_PROMPT_MARGIN
        setting = tagged(without_identity(spec.prompt), tags or {})
        shots = []
        for number, shot in enumerate(spec.shots, start=1):
            tag = f"@Element1 ({FICTIONAL_PERSON}):" if number == 1 else "@Element1:"
            says = shot.says.strip()
            spoken = f'\n@Element1 says: "{says}"' if says else ""
            action = tagged(shot.prompt.strip(), tags or {})
            spare = room - len(f"{tag} {spoken}")
            if len(action) > spare >= MIN_ACTION_CHARS:  # the words matter more
                action = action[:spare].rsplit(" ", 1)[0].rstrip(",;:- ")
            text = f"{tag} {action}{spoken}"
            if setting and len(f"{tag} {setting}. {action}{spoken}") <= room:
                text = f"{tag} {setting}. {action}{spoken}"
            if says and len(text + self._delivered()) <= room:
                text += (
                    self._delivered()
                )  # last: the words, the action and the place come first
            avoid = f"\nAvoid: {spec.negative_prompt}"
            if number == len(spec.shots) and spec.negative_prompt:
                text += avoid if len(text + avoid) <= room else ""
            if len(text) > room:
                raise StepFailed(
                    f"shot {number}'s prompt has {len(text)} characters, but "
                    f"{self.provider} accepts {SHOT_PROMPT_CHARS} (and "
                    f"{SHOT_PROMPT_MARGIN} are kept spare)"
                )
            shots.append({"prompt": text, "duration": shot.duration_s})
        return self._within_budget(shots, setting)

    def _within_budget(
        self, shots: list[dict[str, Any]], setting: str
    ) -> list[dict[str, Any]]:
        """The shots, with optional parts taken out of the later ones until all their
        prompts fit the budget. What still doesn't fit is refused by `_check`."""
        budget = self._prompt_budget

        def over() -> bool:
            return budget is not None and sum(len(s["prompt"]) for s in shots) > budget

        delivery = self._delivered()
        speaking = [s for s in shots if delivery and delivery in s["prompt"]]
        for shot in reversed(speaking[1:]):
            if not over():
                break
            shot["prompt"] = shot["prompt"].replace(delivery, "", 1)
        for shot in reversed(shots[1:]):
            if not over() or not setting:
                break
            shot["prompt"] = shot["prompt"].replace(
                f"@Element1: {setting}. ", "@Element1: ", 1
            )
        return shots

    def _image(
        self,
        spec: GenerationSpec,
        references: list[Asset],
        cast: Sequence[tuple[str, Asset]] = (),
    ) -> Request:
        if (
            self._loras
        ):  # a cartoon still sends no references: the look is in its prompt
            return self._lora_image(spec, references)
        cast = cast[:MAX_CAST_LOOKS]
        references = [*references, *(portrait for _, portrait in cast)]
        mine = len(references) - len(cast)
        model = self._config.image_with_references if references else self._config.image
        if model is None:
            raise StepFailed("fal has no image model in config/media.toml")
        body: dict[str, Any] = {
            "aspect_ratio": self._aspect_ratio(spec),
            "resolution": "1K",
            "result_type": "single",
            "num_images": 1,
            "output_format": "png",
            "enable_safety_checker": True,
        }
        prompt = spec.prompt
        if references:
            body["image_urls"] = [data_uri(image) for image in references]
            names = ", ".join(f"@Image{n}" for n in range(1, mine + 1))
            who = " ".join(
                f"{name} is @Image{n}."
                for n, (name, _) in enumerate(cast, start=mine + 1)
            )
            main = f"{names} show the same main character. " if mine else ""
            prompt = f"{main}{who} {prompt}".strip()
        body["prompt"] = self._with_negative(prompt, spec)
        return Request("image", model, body, Units(images=1))

    def _lora_image(self, spec: GenerationSpec, references: list[Asset]) -> Request:
        """FLUX 3 Klein with a style LoRA (docs/plans/style-lora.md). Its request isn't
        Kling's: a size in pixels (at most 1 megapixel, the USD 0.035 tier), a native
        negative prompt, the LoRAs, a seed of the job's own, and no prompt rewriting, which
        would drop the trigger word and the brief's words. References are named in the prompt as "the
        first image", not @Image1."""
        config = self._config
        model = config.image_lora_with_references if references else config.image_lora
        if model is None:
            raise StepFailed("media.toml has no LoRA image model for fal")
        size = config.lora_image_sizes.get(spec.aspect_ratio)
        if size is None:
            raise StepFailed(f"fal's LoRA model can't make a {spec.aspect_ratio} image")
        width, height = size
        prompt = spec.prompt
        body: dict[str, Any] = {
            "image_size": {"width": width, "height": height},
            "num_images": 1,
            "output_format": "png",
            "enable_safety_checker": True,
            "enable_prompt_expansion": False,
            "loras": [{"path": lora.url, "scale": lora.scale} for lora in self._loras],
            # Without one, the same prompt gave the same picture: a new try of the looks
            # brought back the three it had.
            "seed": work_seed(),
        }
        if spec.negative_prompt:
            body["negative_prompt"] = spec.negative_prompt
        if references:
            body["image_urls"] = [data_uri(image) for image in references]
            who = (
                "the first image"
                if len(references) == 1
                else f"the {len(references)} images"
            )
            prompt = f"The same main character as in {who}. {prompt}"
        body["prompt"] = prompt
        return Request("image", model, body, Units(images=1))

    def _build_music(self, prompt: str) -> Request:
        """MiniMax Music 2.6: an instrumental track (no vocals, no lyrics). It takes no duration."""
        if self._config.music is None:
            return super()._build_music(prompt)
        body = {
            "prompt": prompt,
            "is_instrumental": True,
            "audio_setting": {"sample_rate": 44100, "bitrate": 256000, "format": "mp3"},
            "enable_safety_checker": True,
        }
        return Request("music", self._config.music, body, Units(requests=1))

    def _build_clip(self, prompt: str, start: Asset, seconds: int) -> Request:
        """The video endpoint posts use, with a first image instead of an element: nobody's
        reference set exists yet. No voice id: the voice is the model's, from the prompt."""
        body: dict[str, Any] = {
            "prompt": prompt,
            "start_image_url": data_uri(start),
            "duration": seconds,
            "resolution": VIDEO_RESOLUTION,
            "aspect_ratio": VIDEO_ASPECT_RATIO,
            "hdr": False,
            "keep_audio": False,
        }
        units = Units(audio_seconds=Decimal(seconds))
        return Request("video", self._config.video_with_references, body, units)

    def _build_voice(self, clip: Asset) -> Request:
        if self._config.voice is None:
            return super()._build_voice(clip)
        body = {"voice_url": data_uri(clip), "enable_safety_checker": True}
        return Request("voice", self._config.voice, body, Units(requests=1))

    def _aspect_ratio(self, spec: GenerationSpec) -> str:
        ratios = (
            self._config.video_aspect_ratios
            if spec.media_type == "video"
            else self._config.image_aspect_ratios
        )
        if spec.aspect_ratio not in ratios:
            raise StepFailed(f"fal can't make a {spec.aspect_ratio} {spec.media_type}")
        return ratios[spec.aspect_ratio]

    @staticmethod
    def _with_negative(prompt: str, spec: GenerationSpec) -> str:
        """These models have no field for it."""
        negative = spec.negative_prompt
        return f"{prompt}\nAvoid: {negative}" if negative else prompt

    # --- Jobs ---

    async def _submit(self, request: Request) -> dict[str, str]:
        if len(json.dumps(request.body)) > MAX_BODY_BYTES:
            raise JobFailed("the persona's files are too large to send", billed=False)
        answer = await self._http.request(
            "POST",
            f"https://{QUEUE_HOST}/{request.model}",
            self._auth,
            body=request.body,
            headers={
                "X-Fal-Object-Lifecycle-Preference": json.dumps(
                    {"expiration_duration_seconds": KEEP_OUTPUT_S}
                )
            },
        )
        if answer.status in NOT_ACCEPTED:
            raise JobFailed(f"HTTP {answer.status}", billed=False, can_retry=True)
        if 400 <= answer.status < 500 and answer.status != 408:
            raise JobFailed(self._describe(answer), billed=False)
        data = answer.json()
        ref = {name: data.get(name) for name in ("request_id", *REFS)}
        if answer.status != 200 or not all(isinstance(v, str) for v in ref.values()):
            # It may be queued, e.g. if a proxy failed after passing it on.
            raise NoAnswer(f"HTTP {answer.status}")
        urls = {name: str(value) for name, value in ref.items()}
        if not all(is_allowed(urls[name], (QUEUE_HOST,)) for name in REFS):
            raise NoAnswer("its URLs aren't on fal's queue")  # they'd get our key
        return urls

    async def _poll(self, job: MediaJob) -> Done | None:
        status = await self._get(job.ref["status_url"])
        if status.status == 404:
            raise JobFailed("fal doesn't have the job any more", billed=True)
        data = status.json()
        state = data.get("status")
        if status.status not in (200, 202) or state not in (
            "IN_QUEUE",
            "IN_PROGRESS",
            "COMPLETED",
        ):
            raise NoAnswer(f"HTTP {status.status}")
        if state != "COMPLETED":
            return None
        # Failed jobs are completed too: only the result says what happened.
        result = await self._get(job.ref["response_url"])
        if result.status == 400:
            return None  # "still in progress"
        reported = await self._reported_usd(job, result)
        if result.status == 200:
            if output := self._output(job, result.json()):
                return Done(output, reported)
            raise JobFailed("no output in its answer", billed=True, cost_usd=reported)
        if result.status in (401, 403, 408, 429):
            raise NoAnswer(f"HTTP {result.status}")
        if result.status >= 500 and not (data.get("error") or data.get("error_type")):
            # A problem reaching the result, not a failed job: the job may be paid.
            raise NoAnswer(f"HTTP {result.status}")
        raise JobFailed(
            self._describe(result),
            billed=result.status < 500,
            moderated=MODERATED in error_types(result),
            can_retry=result.status >= 500,
            cost_usd=reported if result.status < 500 else None,
        )

    async def _cancel(self, job: MediaJob) -> None:
        await self._http.request("PUT", job.ref["cancel_url"], self._auth)

    async def _get(self, url: str) -> Answer:
        return await self._http.request("GET", url, self._auth)

    @staticmethod
    def _describe(answer: Answer) -> str:
        """The status, the error's types and where in the request it is: never a message."""
        types = ", ".join(error_types(answer))
        where = ", ".join(error_fields(answer))
        said = "; ".join(x for x in (types, f"at {where}" if where else "") if x)
        return f"HTTP {answer.status}" + (f" ({said})" if said else "")

    @staticmethod
    def _output(job: MediaJob, data: dict[str, Any]) -> str | None:
        found: object = None
        if job.kind == "voice":
            found = data.get("voice_id")
        elif job.kind == "music" and isinstance(audio := data.get("audio"), dict):
            found = audio.get("url")
        elif job.kind == "video" and isinstance(video := data.get("video"), dict):
            found = video.get("url")
        elif isinstance(images := data.get("images"), list) and images:
            found = images[0].get("url") if isinstance(images[0], dict) else None
        return found if isinstance(found, str) and found else None

    async def _reported_usd(self, job: MediaJob, result: Answer) -> Decimal | None:
        """What fal says it billed: its units at its current price. None if it doesn't
        say, or if the price can't be read: the ledger then counts our own price. Used
        to check prices.toml, so it never uses ours."""
        header = result.headers.get("x-fal-billable-units")
        if header is None:
            return None
        units: Decimal | None = None
        try:
            units = Decimal(header)
            if units == 0:
                return Decimal(0)
            query = urlencode({"endpoint_id": job.model})
            answer = await self._get(f"{PRICING_URL}?{query}")
            if answer.status != 200:
                return self._no_cost(job, units, self._describe(answer))
            [price] = [
                p for p in answer.json()["prices"] if p["endpoint_id"] == job.model
            ]
            if price["currency"] != "USD":
                raise ValueError(price["currency"])
            cost = units * Decimal(str(price["unit_price"]))
        except (
            NotSent,
            NoAnswer,
            InvalidOperation,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:
            return self._no_cost(job, units, type(exc).__name__)
        return cost if cost.is_finite() and cost >= 0 else None

    @staticmethod
    def _no_cost(job: MediaJob, units: Decimal | None, problem: str) -> None:
        """The units are logged, to compare with fal's dashboard."""
        logger.warning(
            "couldn't work out fal's cost for %s (%s billable units): price lookup: %s",
            job.model,
            "unreadable" if units is None else units,
            problem,
        )
