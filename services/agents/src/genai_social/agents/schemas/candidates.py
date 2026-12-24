"""Three next posts from the brief, and the reader who picks one (ADR 0077)."""

from pydantic import BaseModel, ConfigDict, Field

CANDIDATES = 3


class PostCandidate(BaseModel):
    """One possible next post, before it is planned in full."""

    model_config = ConfigDict(frozen=True)

    happens: str = Field(
        min_length=1, description="What happens, in one sentence: who does what, where."
    )
    people: tuple[str, ...] = Field(
        default=(), description="Who is in it besides you, first names."
    )
    hook: str = Field(min_length=1, description="The first words a scroller sees.")
    next: str = Field(
        min_length=1, description="What a viewer will want to see in the next post."
    )


class PostCandidates(BaseModel):
    model_config = ConfigDict(frozen=True)

    candidates: tuple[PostCandidate, ...] = Field(
        min_length=CANDIDATES,
        max_length=CANDIDATES,
        description=f"{CANDIDATES} next posts, each a different event.",
    )


class CandidateMark(BaseModel):
    model_config = ConfigDict(frozen=True)

    number: int = Field(ge=1, le=CANDIDATES, description="The candidate's number.")
    want_next: int = Field(
        ge=1, le=5, description="How much a viewer wants the next post, 1 to 5."
    )
    stranger: int = Field(
        ge=1, le=5, description="How well a stranger gets it in 3 seconds, 1 to 5."
    )
    retells: bool = Field(
        default=False,
        description="Whether it shows again a moment the posts before showed.",
    )
    small: bool = Field(
        default=False,
        description="Whether it is a bet or test at a table, little at stake.",
    )
    why: str = Field(default="", description="One line on the marks.")


class CandidatesRead(BaseModel):
    model_config = ConfigDict(frozen=True)

    marks: tuple[CandidateMark, ...] = Field(
        min_length=CANDIDATES,
        max_length=CANDIDATES,
        description="One mark per candidate.",
    )
