"""LocalEmbedder: the Embedder port on BAAI/bge-small-en-v1.5, on the CPU (fastembed).

Free and offline once the model is on disk (the image bundles it), so it has no ledger
entries and no budget. The model loads on first use, off the event loop.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

from genai_social.agents.reasoning.ports import EMBEDDING_DIMENSIONS, Vector

logger = logging.getLogger(__name__)

MODEL = "BAAI/bge-small-en-v1.5"
"""384 dimensions, 512 tokens (longer texts are cut), English."""

ModelFactory = Callable[[], Any]


def _fastembed(cache_dir: Path | None) -> ModelFactory:
    def make() -> Any:
        from fastembed import TextEmbedding

        return TextEmbedding(
            MODEL, cache_dir=str(cache_dir) if cache_dir is not None else None
        )

    return make


class LocalEmbedder:
    def __init__(
        self, *, cache_dir: Path | None = None, model: ModelFactory | None = None
    ) -> None:
        """`model` replaces fastembed in tests: a function that returns an object with
        `embed(texts)`."""
        self._make = model or _fastembed(cache_dir)
        self._model: Any | None = None
        self._lock = asyncio.Lock()

    async def embed(self, texts: Sequence[str], *, persona_id: UUID) -> list[Vector]:
        if not texts:
            return []
        async with self._lock:  # one batch at a time: it is CPU work in a thread
            if self._model is None:
                logger.info("loading the local embedding model %s", MODEL)
                self._model = await asyncio.to_thread(self._make)
            model: Any = self._model
            vectors = await asyncio.to_thread(
                lambda: [[float(x) for x in v] for v in model.embed(list(texts))]
            )
        for vector in vectors:
            if len(vector) != EMBEDDING_DIMENSIONS:
                raise RuntimeError(
                    f"the embedding model returned {len(vector)} dimensions, "
                    f"expected {EMBEDDING_DIMENSIONS}"
                )
        return vectors
