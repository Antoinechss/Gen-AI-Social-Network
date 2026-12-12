"""Moderation of a spawn form, with the "spawn" kind (ADR 0030, 0038): it fails closed.

Only a `publish` verdict goes on. A block, a queue, a judge that is off, over its cap or
failing, or an answer of another kind, all stop here. Nothing the person wrote is kept
by a refusal, and what they read is a fixed sentence, never the model's words.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from genai_social.moderation.schema import (
    DEFAULT_REASON,
    SPAWN_REASONS,
    Kind,
    SpawnVerdict,
    Verdict,
)
from genai_social.spawn.config import FormLimits
from genai_social.spawn.form import FormProblem, SpawnForm, check_form, text_for_judge


class Judge(Protocol):
    """The moderation judge (moderation/judge.py), which this module doesn't import:
    that would load the LLM gateway even for a run with fakes."""

    async def judge(self, text: str, kind: Kind) -> Verdict | SpawnVerdict: ...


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
        verdict = await judge.judge(text_for_judge(form), "spawn")
    except Exception:  # noqa: BLE001 - whatever it is, nothing unjudged goes on
        failed = True
    if failed or not isinstance(verdict, SpawnVerdict):
        raise Refused(UNAVAILABLE)
    if verdict.tier == "publish":
        return Moderation(tier="publish")
    first = next(iter(verdict.categories), "")
    sentence = SPAWN_REASONS.get(first, DEFAULT_REASON)
    if verdict.tier == "queue":
        sentence = f"This needs a moderator's look first. {sentence}"
    raise Refused(sentence, categories=tuple(verdict.categories))
