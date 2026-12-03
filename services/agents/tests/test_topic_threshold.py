"""The pairs behind the topic-dedup threshold (tests/topic_threshold/). The scores need
the local model: `uv run python -m tests.topic_threshold.measure`."""

from collections import Counter

from genai_social.agents.reasoning.ports import DEFAULT_TOPIC_SIMILARITY_THRESHOLD
from tests.topic_threshold.measure import CLASSES, Pair, errors, load_pairs


def test_there_are_enough_pairs_of_each_class_over_enough_personas() -> None:
    pairs = load_pairs()
    counts = Counter(p.kind for p in pairs)
    assert all(counts[kind] >= 20 for kind in CLASSES), counts
    for kind in CLASSES:
        assert len({p.persona for p in pairs if p.kind == kind}) >= 4
    assert len({frozenset((p.first, p.second)) for p in pairs}) == len(pairs)
    assert all(p.first != p.second for p in pairs)


def test_a_score_at_the_threshold_blocks() -> None:
    same = Pair("p", "idea", "distinct", "a", "b")
    reworded = Pair("p", "idea", "reworded", "a", "c")
    assert errors([(same, 0.82), (reworded, 0.82)], 0.82) == (1, 0)
    assert errors([(same, 0.81), (reworded, 0.81)], 0.82) == (0, 1)


def test_the_default_is_the_measured_threshold() -> None:
    """Changing it needs a new measurement and a new ADR (0026)."""
    assert DEFAULT_TOPIC_SIMILARITY_THRESHOLD == 0.82
