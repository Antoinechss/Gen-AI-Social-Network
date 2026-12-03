"""How the topic-dedup threshold does on the pairs in pairs.toml, with the local model.

    uv run python -m tests.topic_threshold.measure

Free: the embedder runs on this machine (the first run downloads the pinned model).
"""

import asyncio
import math
import os
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from uuid import uuid4

from genai_social.agents.reasoning.ports import DEFAULT_TOPIC_SIMILARITY_THRESHOLD
from genai_social.llm.local_embedder import LocalEmbedder

PAIRS = Path(__file__).with_name("pairs.toml")
CLASSES = ("distinct", "reworded")


@dataclass(frozen=True)
class Pair:
    persona: str
    style: str
    kind: str
    first: str
    second: str


def load_pairs() -> list[Pair]:
    data = tomllib.loads(PAIRS.read_text())
    return [
        Pair(p["handle"], p["style"], kind, first, second)
        for p in data["persona"]
        for kind in CLASSES
        for first, second in p[kind]
    ]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.hypot(*a) * math.hypot(*b))


def errors(scored: Sequence[tuple[Pair, float]], threshold: float) -> tuple[int, int]:
    """Distinct pairs wrongly blocked, and rewordings missed. Blocked means a score of
    at least the threshold, as in MemoryStore.similar_topics."""
    blocked = sum(p.kind == "distinct" and s >= threshold for p, s in scored)
    missed = sum(p.kind == "reworded" and s < threshold for p, s in scored)
    return blocked, missed


async def score(pairs: Sequence[Pair]) -> list[tuple[Pair, float]]:
    cache = os.environ.get("GENAI_EMBEDDER_CACHE_DIR")
    default = Path.home() / ".cache" / "genial" / "fastembed"
    embedder = LocalEmbedder(cache_dir=Path(cache) if cache else default)
    texts = sorted({t for p in pairs for t in (p.first, p.second)})
    vectors = dict(
        zip(texts, await embedder.embed(texts, persona_id=uuid4()), strict=True)
    )
    return [(p, cosine(vectors[p.first], vectors[p.second])) for p in pairs]


def report(scored: Sequence[tuple[Pair, float]]) -> str:
    lines = ["| Pairs | Count | Lowest | Median | Highest |", "|---|---|---|---|---|"]
    for style in (None, "idea", "label"):
        for kind in CLASSES:
            values = [
                s for p, s in scored if p.kind == kind and style in (None, p.style)
            ]
            lines.append(
                f"| {kind}, {style or 'all'} | {len(values)} | {min(values):.3f} "
                f"| {median(values):.3f} | {max(values):.3f} |"
            )
    total = {k: sum(p.kind == k for p, _ in scored) for k in CLASSES}
    lines += [
        "",
        "| Threshold | Distinct wrongly blocked | Rewordings missed |",
        "|---|---|---|",
    ]
    thresholds = sorted(
        {x / 100 for x in range(70, 96)} | {DEFAULT_TOPIC_SIMILARITY_THRESHOLD}
    )
    for threshold in thresholds:
        blocked, missed = errors(scored, threshold)
        lines.append(
            f"| {threshold:.2f} | {blocked}/{total['distinct']} "
            f"| {missed}/{total['reworded']} |"
        )
    lines += ["", "| Kind | Persona | Score | Topics |", "|---|---|---|---|"]
    lines += [
        f"| {p.kind} | {p.persona} | {s:.3f} | {p.first} / {p.second} |"
        for p, s in sorted(scored, key=lambda item: (item[0].kind, -item[1]))
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print(report(asyncio.run(score(load_pairs()))))
