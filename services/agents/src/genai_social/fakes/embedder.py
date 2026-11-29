"""Deterministic offline Embedder."""

import hashlib
import math
import re
from collections.abc import Sequence
from uuid import UUID

from genai_social.agents.reasoning.ports import EMBEDDING_DIMENSIONS


class FakeEmbedder:
    """Deterministic bag-of-words embedding: each distinct lowercase word maps to one
    dimension (via sha256), and the vector is L2-normalised. So texts with the same
    words have similarity 1, disjoint words 0, and e.g. "meal prep" vs
    "weekly meal prep" = 2/sqrt(6) = 0.816."""

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self.dimensions = dimensions
        self.calls: list[list[str]] = []

    def vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in set(re.findall(r"\w+", text.casefold())):
            index = (
                int.from_bytes(hashlib.sha256(word.encode()).digest()[:8])
                % self.dimensions
            )
            vector[index] = 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    async def embed(
        self, texts: Sequence[str], *, persona_id: UUID
    ) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self.vector(text) for text in texts]
