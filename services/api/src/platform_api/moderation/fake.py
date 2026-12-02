"""An offline judge for tests and development: a word in the text decides, and it can be
made to fail or to wait."""

import asyncio
import threading
from collections.abc import Mapping
from typing import Literal
from uuid import UUID

from platform_api.moderation.classifier import ClassifierDown
from platform_api.moderation.verdict import Verdict


class FakeClassifier:
    def __init__(self, verdicts: Mapping[str, Verdict] | None = None) -> None:
        self.table = dict(verdicts or {})
        self.down = False
        self.calls: list[tuple[str, str, UUID | None]] = []
        self.gate: threading.Event | None = None
        """If set, a call waits until it is set (to test a slow judge)."""
        self.entered = threading.Event()
        """Set when a call has started."""

    async def judge(
        self, text: str, kind: Literal["comment", "username"], persona_id: UUID | None
    ) -> Verdict:
        self.calls.append((text, kind, persona_id))
        self.entered.set()
        while self.gate is not None and not self.gate.is_set():
            await asyncio.sleep(0.01)
        if self.down:
            raise ClassifierDown
        for marker, verdict in self.table.items():
            if marker in text:
                return verdict
        return Verdict("publish")
