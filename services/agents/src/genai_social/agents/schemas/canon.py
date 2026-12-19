"""What the canon checks and the canon extraction answer (issue #56, ADR 0019)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from genai_social.agents.schemas.memory import MAX_FACT_CHARS, CanonKind

MAX_EXTRACTED_FACTS = 5
"""Per published post: canon is what matters later, not every detail."""


DifferenceKind = Literal["identity", "past", "change", "habit", "new", "none"]
"""How a text differs from a fact. Only the first two are contradictions (ADR 0066): a life
where things happen changes, and people do what they never did."""


class Contradiction(BaseModel):
    model_config = ConfigDict(frozen=True)

    fact: str = Field(min_length=1, description="The fact that is contradicted.")
    claim: str = Field(min_length=1, description="What contradicts it.")
    where: Literal["words", "visuals"] = Field(
        default="words", description="In the caption or narration, or in the visuals."
    )
    kind: DifferenceKind = Field(
        default="identity", description="Which sort of difference it is."
    )


class CanonVerdict(BaseModel):
    """What a draft contradicts. Nothing listed: it's consistent."""

    model_config = ConfigDict(frozen=True)

    contradictions: tuple[Contradiction, ...] = Field(
        default=(), description="Only real contradictions; empty if there are none."
    )

    @property
    def real(self) -> tuple[Contradiction, ...]:
        """The differences that can't both be true, whatever else was listed."""
        return tuple(c for c in self.contradictions if c.kind in ("identity", "past"))


class PlanCanonVerdict(CanonVerdict):
    """What a planned post's idea contradicts, before anything is drafted."""


class SideCharacterVerdict(CanonVerdict):
    """What a draft changes about a side character: name, look or traits."""


class ReplyContradiction(BaseModel):
    model_config = ConfigDict(frozen=True)

    reply_number: int = Field(ge=1, description="The reply's number in the list.")
    fact: str = Field(min_length=1, description="The fact it contradicts.")


class ReplyCanonVerdict(BaseModel):
    model_config = ConfigDict(frozen=True)

    contradictions: tuple[ReplyContradiction, ...] = Field(
        default=(), description="Replies that contradict a fact; empty if none do."
    )
    accepted_claims: tuple[int, ...] = Field(
        default=(),
        description="The numbers of the replies that agree with something their comment "
        "claims about the character, which no fact says; empty if none do.",
    )
    invented: tuple[int, ...] = Field(
        default=(), description="Replies that state something new as if it happened."
    )


class ExtractedFact(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: CanonKind = Field(description="What sort of fact it is.")
    text: str = Field(
        min_length=1,
        max_length=MAX_FACT_CHARS,
        description=f"The fact, in one sentence, at most {MAX_FACT_CHARS} characters.",
    )
    entities: tuple[str, ...] = Field(
        default=(), description="Names of the people and places it's about."
    )


class CanonExtraction(BaseModel):
    """The lasting facts a published post established about the persona's life."""

    model_config = ConfigDict(frozen=True)

    facts: tuple[ExtractedFact, ...] = Field(
        default=(),
        max_length=MAX_EXTRACTED_FACTS,
        description=f"At most {MAX_EXTRACTED_FACTS}; empty if the post set none.",
    )


class FactConflict(BaseModel):
    model_config = ConfigDict(frozen=True)

    new_number: int = Field(ge=1, description="The new fact's number.")
    old_number: int = Field(ge=1, description="The old fact it conflicts with.")
    reason: str = Field(min_length=1, description="Why both can't be true.")


class ExtractionConflicts(BaseModel):
    model_config = ConfigDict(frozen=True)

    conflicts: tuple[FactConflict, ...] = Field(
        default=(), description="Only facts that can't both be true; empty if none."
    )


class FactNow(BaseModel):
    model_config = ConfigDict(frozen=True)

    number: int = Field(ge=1, description="The old fact's number.")
    now: str = Field(
        min_length=1,
        max_length=MAX_FACT_CHARS,
        description="The fact as it is now, in one sentence.",
    )


class FactsNow(BaseModel):
    """The facts a change of situation made untrue (ADR 0063)."""

    model_config = ConfigDict(frozen=True)

    changed: tuple[FactNow, ...] = Field(
        default=(), description="Only facts no longer true; empty if all still are."
    )
