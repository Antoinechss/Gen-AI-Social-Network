"""The local embedder: the Embedder port on a small CPU model (no download in tests)."""

import asyncio
from uuid import uuid4

import pytest

from genai_social.agents.reasoning.ports import EMBEDDING_DIMENSIONS
from genai_social.llm.local_embedder import LocalEmbedder


class StubModel:
    def __init__(self, size: int = EMBEDDING_DIMENSIONS) -> None:
        self.size = size
        self.seen: list[list[str]] = []

    def embed(self, texts: list[str]):  # type: ignore[no-untyped-def]
        self.seen.append(texts)
        return ([float(len(t))] * self.size for t in texts)


def test_it_embeds_in_order_loads_once_and_is_free() -> None:
    model, loads = StubModel(), []

    def make() -> StubModel:
        loads.append(1)
        return model

    embedder = LocalEmbedder(model=make)
    pid = uuid4()

    async def main() -> None:
        assert await embedder.embed([], persona_id=pid) == []
        assert not loads  # nothing to embed: the model isn't even loaded
        first = await embedder.embed(["ab", "abcd"], persona_id=pid)
        await embedder.embed(["x"], persona_id=pid)
        assert [v[0] for v in first] == [2.0, 4.0]
        assert all(len(v) == EMBEDDING_DIMENSIONS == 384 for v in first)

    asyncio.run(main())
    assert len(loads) == 1 and model.seen == [["ab", "abcd"], ["x"]]


def test_a_model_of_the_wrong_size_is_refused() -> None:
    embedder = LocalEmbedder(model=lambda: StubModel(size=1536))
    with pytest.raises(RuntimeError, match="1536 dimensions, expected 384"):
        asyncio.run(embedder.embed(["hi"], persona_id=uuid4()))
