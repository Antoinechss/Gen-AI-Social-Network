"""An offline classifier for tests and development: scores come from a table, by text
(or by a word the text contains), and it can be made to fail."""

import asyncio
import threading
from collections.abc import Mapping

from platform_api.moderation.classifier import ClassifierDown


class FakeClassifier:
    def __init__(self, scores: Mapping[str, Mapping[str, float]] | None = None) -> None:
        self.table = dict(scores or {})
        self.down = False
        self.calls: list[str] = []
        self.gate: threading.Event | None = None
        """If set, a call waits until it is set (to test a slow classifier)."""
        self.entered = threading.Event()
        """Set when a call has started."""

    async def score(self, text: str) -> Mapping[str, float]:
        self.calls.append(text)
        self.entered.set()
        while self.gate is not None and not self.gate.is_set():
            await asyncio.sleep(0.01)
        if self.down:
            raise ClassifierDown
        for marker, scores in self.table.items():
            if marker in text:
                return scores
        return {}
