"""Moderation of a spawn form, with the "suggestion" kind (ADR 0030): it fails closed.

Only a `publish` verdict goes on. A block, a queue, a judge that is off, over its cap or
failing, or an answer of another kind, all stop here. Nothing the person wrote is kept
by a refusal, and what they read is a fixed sentence, never the model's words.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from genai_social.moderation.schema import (
    DEFAULT_REASON,
    SUGGESTION_REASONS,
    Kind,
    SuggestionVerdict,
    Verdict,
)
from genai_social.spawn.config import FormLimits
from genai_social.spawn.form import FormProblem, SpawnForm, check_form, text_for_judge


class Judge(Protocol):
    """The moderation judge (moderation/judge.py), which this module doesn't import:
    that would load the LLM gateway even for a run with fakes."""

    async def judge(self, text: str, kind: Kind) -> Verdict | SuggestionVerdict: ...


UNAVAILABLE = "The check couldn't be done now, so nothing was made. Try again later."


class Refused(Exception):
    """Nothing was made. The message is a fixed sentence."""

    def __init__(self, message: str, *, categories: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.categories = categories


@dataclass(frozen=True)
class Moderation:
    tier: Literal["publish"]
    judged: bool = True


async def moderate(form: SpawnForm, limits: FormLimits, judge: Judge) -> Moderation:
    """Raises Refused for anything but a clear `publish`."""
    try:
        check_form(form, limits)
    except FormProblem as problem:
        raise Refused(str(problem)) from None
    failed = False
    verdict: object = None
    try:
        verdict = await judge.judge(text_for_judge(form), "suggestion")
    except Exception:  # noqa: BLE001 - whatever it is, nothing unjudged goes on
        failed = True
    if failed or not isinstance(verdict, SuggestionVerdict):
        raise Refused(UNAVAILABLE)
    if verdict.tier == "publish":
        return Moderation(tier="publish")
    first = next(iter(verdict.categories), "")
    sentence = SUGGESTION_REASONS.get(first, DEFAULT_REASON)
    if verdict.tier == "queue":
        sentence = f"This needs a moderator's look first. {sentence}"
    raise Refused(sentence, categories=tuple(verdict.categories))
