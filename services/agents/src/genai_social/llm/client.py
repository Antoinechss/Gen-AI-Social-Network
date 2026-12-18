"""LiteLLMClient: the LLMClient port on LiteLLM, with native structured outputs."""

import asyncio
import json
from base64 import b64encode
from collections.abc import Mapping, Sequence
from decimal import Decimal
from math import ceil
from typing import Any
from uuid import UUID

import litellm
from pydantic import BaseModel, SecretStr

from genai_social.agents.llm_models import LLMModelMap
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.llm_output import validate_with_retries
from genai_social.agents.reasoning.ports import LLMTier, MediaImage, TransientError
from genai_social.agents.schemas.persona import Persona
from genai_social.llm.gateway import max_tokens_in, price_usd
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units
from genai_social.llm.tracing import CONTENT_STEPS, Usage

DEADLINE_S = 110.0
"""For one generate(), validation retries included. Below the activities' 2 minute
timeout, so a slow call isn't still running (and billed) when Temporal retries."""
PROMPT_OVERHEAD_TOKENS = 2000
"""Margin for what the provider adds to a prompt (structured output instructions)."""
MAX_IMAGE_TOKENS = 5000
"""More than an image can cost: Claude uses at most 4,784 tokens for one."""
IMAGE_PATCH = 28
"""Claude uses one token per 28x28 pixel patch, and counts partial patches as whole:
https://platform.claude.com/docs/en/build-with-claude/vision (checked 2026-12-01)"""


def max_image_tokens(image: MediaImage) -> int:
    if image.max_side is None:
        return MAX_IMAGE_TOKENS
    return min(MAX_IMAGE_TOKENS, ceil(image.max_side / IMAGE_PATCH) ** 2)


def _user_content(prompt: str, images: Sequence[MediaImage]) -> Any:
    if not images:
        return prompt
    parts: list[dict[str, Any]] = []
    for image in images:
        data = b64encode(image.data).decode()
        url = f"data:{image.media_type};base64,{data}"
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return [*parts, {"type": "text", "text": prompt}]


def output_schema(output_type: type[BaseModel]) -> dict[str, Any]:
    """The type's JSON Schema without `pattern`: Anthropic rejects some regexes, and
    Pydantic checks every answer anyway. LiteLLM removes the other unsupported
    keywords and adds `additionalProperties: false`.

    Every field is required in what is sent, defaults included: in strict mode each
    optional field multiplies the grammar Anthropic compiles, and a plan with 14 of
    them was refused ("Schema is too complex"). The model writes the empty value
    instead; the type itself, and its defaults for recorded payloads, don't change."""

    def clean(node: Any) -> Any:
        if isinstance(node, dict):
            kept = {
                key: clean(value)
                for key, value in node.items()
                if not (key == "pattern" and isinstance(value, str))
            }
            if isinstance(kept.get("properties"), dict):
                kept["required"] = list(kept["properties"])
            return kept
        return [clean(item) for item in node] if isinstance(node, list) else node

    schema: dict[str, Any] = clean(output_type.model_json_schema())
    return schema


class LiteLLMClient:
    def __init__(
        self,
        *,
        models: LLMModelMap,
        api_key: SecretStr,
        calls: PaidCalls,
        deadline_s: float = DEADLINE_S,
        http_client: Any | None = None,
        trace_content: bool = False,
    ) -> None:
        """`http_client` replaces LiteLLM's HTTP client in tests."""
        for spec in models.models.values():
            # Budgets need prices: fail at startup.
            calls.check_price(spec.model, Units(tokens_in=1, tokens_out=1))
            price_usd(spec.model, 1, 1)
        self._models = models
        self._api_key = api_key
        self._calls = calls
        self._deadline_s = deadline_s
        self._trace_content = trace_content
        self._http_client = http_client

    async def generate[T: BaseModel](
        self,
        *,
        persona: Persona,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T:
        return await self.generate_for(
            persona_id=persona.core.id,
            profile=persona.core.llm_profile,
            step=step,
            tier=tier,
            system=system,
            prompt=prompt,
            output_type=output_type,
            validation_context=validation_context,
            images=images,
        )

    async def generate_for[T: BaseModel](
        self,
        *,
        persona_id: UUID | None,
        profile: str,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T:
        """The same call for a model profile, and for an agent or, with no persona_id,
        for a caller that isn't one (moderation): only the global limits apply."""
        spec = self._models.spec_for(profile, tier, step)
        schema = output_schema(output_type)
        # An agent's own calls only (a call with no persona is about people), and only
        # for steps that are never given comments.
        traced = (
            self._trace_content and persona_id is not None and step in CONTENT_STEPS
        )

        async def complete(attempt_prompt: str) -> Any:
            async def send() -> Any:
                return await litellm.acompletion(
                    model=spec.model,
                    messages=[
                        {"role": "system", "content": _cached(system)},
                        {
                            "role": "user",
                            "content": _user_content(attempt_prompt, images),
                        },
                    ],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {
                            "name": output_type.__name__,
                            "schema": schema,
                            "strict": True,
                        },
                    },
                    reasoning_effort=spec.effort,
                    max_tokens=spec.max_output_tokens,
                    timeout=self._deadline_s,
                    # Temporal retries, so that every attempt passes the budget.
                    num_retries=0,
                    max_retries=0,
                    api_key=self._api_key.get_secret_value(),
                    client=self._http_client,
                )

            input_tokens = PROMPT_OVERHEAD_TOKENS + max_tokens_in(
                system, attempt_prompt, json.dumps(schema)
            )
            input_tokens += sum(map(max_image_tokens, images))
            response = await self._calls.run(
                category="llm",
                persona_id=persona_id,
                tier=tier,
                step=step,
                model=spec.model,
                worst_case=Units(input_tokens, spec.max_output_tokens),
                worst_case_usd=price_usd(
                    spec.model, input_tokens, spec.max_output_tokens
                ),
                send=send,
                usage_of=lambda r: _usage(r, spec.model),
                secrets=(self._api_key,),
                trace_input=(
                    _traced_input(system, attempt_prompt, images) if traced else None
                ),
                trace_output_of=(
                    (lambda r: r.choices[0].message.content) if traced else None
                ),
            )
            return _answer(response, spec.model)

        try:
            async with asyncio.timeout(self._deadline_s):
                return await validate_with_retries(
                    complete, prompt, output_type, validation_context
                )
        except TimeoutError:
            pass
        # Outside the except block, so the cancelled call isn't attached (see PaidCalls).
        raise TransientError(
            f"{spec.model}: no valid {output_type.__name__} within {self._deadline_s:g}s"
        )


CACHE = {"type": "ephemeral"}
"""Anthropic's prompt cache, 5 minutes (ADR 0059): the system prompt is the genial's
fixed identity, the same for every step of a run. A prefix under the model's minimum is
simply not cached, and a read or a write is priced by LiteLLM's completion cost."""


def _cached(system: str) -> list[dict[str, Any]]:
    return [{"type": "text", "text": system, "cache_control": CACHE}]


def _usage(response: Any, model: str) -> Usage:
    try:
        cost = litellm.completion_cost(completion_response=response, model=model)
    except Exception:  # noqa: BLE001 - an unpriced answer keeps its worst case as spent
        cost = 0.0
    usage = response.usage
    # LiteLLM counts the prompt cache in prompt_tokens; it is priced apart.
    read = getattr(usage, "cache_read_input_tokens", 0) or 0
    written = getattr(usage, "cache_creation_input_tokens", 0) or 0
    return Usage(
        Units(
            max(0, usage.prompt_tokens - read - written),
            usage.completion_tokens,
            cache_read=read,
            cache_write=written,
        ),
        cost_usd=Decimal(str(cost)) if cost else None,
    )


def _traced_input(
    system: str, prompt: str, images: Sequence[MediaImage]
) -> list[dict[str, str]]:
    """The prompts as Langfuse shows them (images only counted)."""
    user = prompt + (f"\n[{len(images)} image(s)]" if images else "")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _answer(response: Any, model: str) -> Any:
    """The answer's JSON, or its raw text if it isn't JSON (validation then rejects
    it and tells the model why)."""
    choice = response.choices[0]
    if choice.finish_reason == "content_filter":
        raise StepFailed(f"{model} refused the request")
    if choice.finish_reason == "length":
        raise StepFailed(f"{model} reached max_output_tokens before finishing")
    content = choice.message.content or ""
    try:
        return json.loads(content)
    except ValueError:
        return content
