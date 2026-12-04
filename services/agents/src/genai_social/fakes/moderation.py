"""An offline judge: a word in the text decides, so tests and development need no model."""

from collections.abc import Mapping

from genai_social.moderation.schema import Kind, SuggestionVerdict, Verdict


class FakeJudge:
    def __init__(
        self, verdicts: Mapping[str, Verdict | SuggestionVerdict] | None = None
    ) -> None:
        self.verdicts = dict(verdicts or {})
        self.calls: list[tuple[str, str]] = []
        self.down = False

    async def judge(self, text: str, kind: Kind) -> Verdict | SuggestionVerdict:
        self.calls.append((text, kind))
        if self.down:
            raise RuntimeError("down")
        for marker, verdict in self.verdicts.items():
            if marker in text:
                return verdict
        if kind == "suggestion":  # nothing unjudged is ever listed
            return SuggestionVerdict(tier="queue")
        return Verdict(tier="publish")
