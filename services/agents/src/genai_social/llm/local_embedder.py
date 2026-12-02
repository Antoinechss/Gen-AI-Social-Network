"""LocalEmbedder: the Embedder port on BAAI/bge-small-en-v1.5, on the CPU (fastembed).

Free and offline once the model is on disk (the image bundles it), so it has no ledger
entries and no budget. The model loads on first use, off the event loop.
"""

import asyncio
import hashlib
import logging
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

from genai_social.agents.reasoning.ports import EMBEDDING_DIMENSIONS, Vector

logger = logging.getLogger(__name__)

MODEL = "BAAI/bge-small-en-v1.5"
"""384 dimensions, 512 tokens (longer texts are cut), English."""

REPO = "Qdrant/bge-small-en-v1.5-onnx-Q"
"""Where fastembed keeps the quantised ONNX export of it."""
REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
"""The exact commit of that repo. Pinned, with the hash of every file below: a model that
changes silently would make the stored vectors incomparable (ADR 0023). Moving to
another revision is a migration like 0022, not a rebuild."""
FILES = {
    "config.json": "13582bcf2effc85b7bf3d3f5532e686bc1c9ce86bb009d10f0ec33cbe92299dd",
    "model_optimized.onnx": "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431",
    "special_tokens_map.json": "5d5b662e421ea9fac075174bb0688ee0d9431699900b90662acd44b2a350503a",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "tokenizer_config.json": "0b29c7bfc889e53b36d9dd3e686dd4300f6525110eaa98c76a5dafceb2029f53",
}
"""SHA-256 of each file of the pinned revision."""

ModelFactory = Callable[[], Any]


class ModelChanged(RuntimeError):
    """A model file isn't the one pinned: the vectors would differ from the stored ones."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify(folder: Path) -> None:
    for name, expected in FILES.items():
        path = folder / name
        if not path.is_file() or _sha256(path) != expected:
            raise ModelChanged(f"{name} of the embedding model isn't the pinned one")


def ensure_model(cache_dir: Path | None) -> Path:
    """The folder of the pinned model, with every file checked. It is used from the cache
    as it is when it is there (no network), and downloaded at the pinned revision if not."""
    if cache_dir is not None:
        cached = (
            cache_dir / f"models--{REPO.replace('/', '--')}" / "snapshots" / REVISION
        )
        if cached.is_dir():
            _verify(cached)
            return cached
    from huggingface_hub import snapshot_download

    folder = Path(
        snapshot_download(
            repo_id=REPO,
            revision=REVISION,
            allow_patterns=list(FILES),
            cache_dir=str(cache_dir) if cache_dir is not None else None,
        )
    )
    _verify(folder)
    return folder


def _fastembed(cache_dir: Path | None) -> ModelFactory:
    def make() -> Any:
        from fastembed import TextEmbedding

        return TextEmbedding(MODEL, specific_model_path=str(ensure_model(cache_dir)))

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


if __name__ == "__main__":  # the image build: fetch and check the model once
    folder = ensure_model(Path(os.environ["GENAI_EMBEDDER_CACHE_DIR"]))
    print(f"embedding model {REPO}@{REVISION[:8]} ready in {folder}")
