"""Loads the fact check cases: see fact_check_cases/README.md."""

import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from genai_social.agents.schemas.drafting import PostDraft, SourcedNotes, SourceQuote

CASES_DIR = Path(__file__).parent / "fact_check_cases"


class FactCheckCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    about: str
    caption: str
    narration: str | None = None
    quotes: tuple[SourceQuote, ...]
    code_issues: tuple[str, ...]
    model_passes: bool
    model_rejects: str | None = None

    @property
    def draft(self) -> PostDraft:
        return PostDraft(caption=self.caption, narration=self.narration)

    @property
    def sources(self) -> SourcedNotes:
        return SourcedNotes(quotes=self.quotes)


def load_cases() -> dict[str, FactCheckCase]:
    return {
        path.stem: FactCheckCase.model_validate(tomllib.loads(path.read_text("utf-8")))
        for path in sorted(CASES_DIR.glob("*.toml"))
    }
