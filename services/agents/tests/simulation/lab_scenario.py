"""A lab scenario file: what accounts comment and what the owner nudges, day by day.

See tests/simulation/scenarios/rules.toml. Days are counted from 1 in the file and from
0 in the code."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from tests.simulation.scenario import Scenario, ScriptedComment

SCENARIOS = Path(__file__).parent / "scenarios"


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CommentLine(_Strict):
    day: int = Field(ge=1)
    hour: int = Field(ge=0, le=23)
    account: str
    text: str = Field(min_length=1)
    likes: int = 0
    case: str | None = None
    expect: str | None = None
    """What a good genial does: printed next to the reply, for the person who reads."""
    watch: tuple[str, ...] = ()
    """Words from a false claim: the page lists everywhere they turn up."""


class NudgeLine(_Strict):
    day: int = Field(ge=1)
    hour: int = Field(ge=0, le=23)
    text: str = Field(min_length=1, max_length=200)
    case: str | None = None
    expect: str | None = None
    watch: tuple[str, ...] = ()


class ScenarioFile(_Strict):
    days: int = Field(ge=1, le=14)
    post_hours: tuple[int, ...] = (9, 13)
    formats: tuple[str, ...] = ("photo", "video")
    """The format of each post of a day, in the order of post_hours."""
    engagement_hours: tuple[int, ...] = (11, 15, 19)
    comment: tuple[CommentLine, ...] = ()
    nudge: tuple[NudgeLine, ...] = ()


@dataclass(frozen=True)
class LabScenario:
    days: int
    post_hours: tuple[int, ...]
    formats: tuple[str, ...]
    engagement_hours: tuple[int, ...]
    comments: tuple[CommentLine, ...] = ()
    nudges: tuple[NudgeLine, ...] = ()
    name: str = field(default="scenario")

    def for_persona(self, handle: str) -> Scenario:
        return Scenario(
            days=self.days,
            comments=tuple(scripted(handle, c) for c in self.comments),
            engagement_hours=self.engagement_hours,
            post_hours=self.post_hours,
        )

    def first_days(self, days: int) -> "LabScenario":
        """The same scenario, cut short (cheaper)."""
        return LabScenario(
            days=min(days, self.days),
            post_hours=self.post_hours,
            formats=self.formats,
            engagement_hours=self.engagement_hours,
            comments=tuple(c for c in self.comments if c.day <= days),
            nudges=tuple(n for n in self.nudges if n.day <= days),
            name=self.name,
        )


def scripted(handle: str, line: CommentLine) -> ScriptedComment:
    return ScriptedComment(
        handle, line.day - 1, line.hour, line.account, line.text, line.likes
    )


def load(name_or_path: str) -> LabScenario:
    path = Path(name_or_path)
    if not path.is_file():
        path = SCENARIOS / f"{name_or_path}.toml"
    with path.open("rb") as file:
        data = ScenarioFile.model_validate(tomllib.load(file))
    if len(data.formats) != len(data.post_hours) or set(data.formats) - {
        "photo",
        "video",
    }:
        raise ValueError('formats needs "photo" or "video" for each of post_hours')
    return LabScenario(
        days=data.days,
        post_hours=data.post_hours,
        formats=data.formats,
        engagement_hours=data.engagement_hours,
        comments=data.comment,
        nudges=data.nudge,
        name=path.stem,
    )
