"""An offline judge: a word in the text decides, so tests and development need no model."""

from collections.abc import Mapping
from typing import Literal

from genai_social.moderation.schema import Verdict


class FakeJudge:
    def __init__(self, verdicts: Mapping[str, Verdict] | None = None) -> None:
        self.verdicts = dict(verdicts or {})
        self.calls: list[tuple[str, str]] = []
        self.down = False

    async def judge(self, text: str, kind: Literal["comment", "username"]) -> Verdict:
        self.calls.append((text, kind))
        if self.down:
            raise RuntimeError("down")
        for marker, verdict in self.verdicts.items():
            if marker in text:
                return verdict
        return Verdict(tier="publish")
