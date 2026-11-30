"""OpenAIEmbedder: the Embedder port on OpenAI's text-embedding-3-small (LiteLLM)."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

import litellm
from pydantic import SecretStr

from genai_social.agents.reasoning.ports import EMBEDDING_DIMENSIONS, Vector
from genai_social.llm.gateway import max_tokens_in, price_usd
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units
from genai_social.llm.tracing import Usage

EMBEDDING_MODEL = "openai/text-embedding-3-small"
TIMEOUT_S = 30.0


def _price(tokens: int) -> Decimal:
    return price_usd(EMBEDDING_MODEL, tokens, call_type="aembedding")


class OpenAIEmbedder:
    def __init__(
        self, *, api_key: SecretStr, calls: PaidCalls, http_client: Any | None = None
    ) -> None:
        """`http_client` replaces the OpenAI client in tests."""
        # Budgets need prices: fail at startup.
        calls.check_price(EMBEDDING_MODEL, Units(tokens_in=1))
        _price(1)
        self._api_key = api_key
        self._calls = calls
        self._http_client = http_client

    async def embed(self, texts: Sequence[str], *, persona_id: UUID) -> list[Vector]:
        if not texts:
            return []

        async def send() -> Any:
            return await litellm.aembedding(
                model=EMBEDDING_MODEL,
                input=list(texts),
                dimensions=EMBEDDING_DIMENSIONS,
                encoding_format="float",
                timeout=TIMEOUT_S,
                num_retries=0,
                max_retries=0,
                api_key=self._api_key.get_secret_value(),
                client=self._http_client,
            )

        def usage(response: Any) -> Usage:
            tokens = response.usage.prompt_tokens
            return Usage(Units(tokens), _price(tokens) if tokens else None)

        max_tokens = max(1, max_tokens_in(*texts))
        response = await self._calls.run(
            category="embedding",
            persona_id=persona_id,
            tier="embedding",
            step="Embed",
            model=EMBEDDING_MODEL,
            worst_case=Units(max_tokens),
            worst_case_usd=_price(max_tokens),
            send=send,
            usage_of=usage,
            secrets=(self._api_key,),
        )
        rows = sorted(response.data, key=lambda row: row["index"])
        return [list(row["embedding"]) for row in rows]
