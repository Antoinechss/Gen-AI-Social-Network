"""Pipeline state, the Step protocol and the control-flow signals steps can raise."""

from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from genai_social.agents.schemas.drafting import (
    MediaCritique,
    PostDraft,
    SourcedNotes,
    TextCritique,
)
from genai_social.agents.schemas.loop import (
    CritiqueResult,
    GenerationSpec,
    Observation,
    PostPlan,
    PublishRequest,
    Reflection,
    ResearchNotes,
)
from genai_social.agents.schemas.persona import Persona

MAX_RETRIES = 2
MEDIA_ROUND_PARTS = 100
"""A round of media (`PipelineContext.media_round`) numbers its jobs' parts from round * this."""
"""The most times a run goes back and tries again (see pipeline.run_pipeline)."""

NudgeMode = Literal["always", "soft"]
"""`always` (ADR 0050): the next post is about the owner's nudge. `soft`: an idea the plan
may use or ignore."""


class NudgeHint(BaseModel):
    """A nudge an owner paid for, as the plan saw it."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    text: str
    at: datetime | None = None
    """When the owner sent it: a post published since then didn't play it (ADR 0081)."""


class IdeaHint(BaseModel):
    """An idea from the comments the plan took up (ADR 0050): an audience signal."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    theme: str
    text: str
    people: int = 1
    """How many people raised it."""


class PipelineContext(BaseModel):
    """Immutable state passed from step to step; each step returns an updated copy."""

    model_config = ConfigDict(frozen=True)

    persona: Persona
    observation: Observation | None = None
    reflection: Reflection | None = None
    plan: PostPlan | None = None
    research: ResearchNotes | None = None
    spec: GenerationSpec | None = None
    media_uri: str | None = None
    more_media_uris: tuple[str, ...] = ()
    """A photo post's images after the cover."""
    critique: CritiqueResult | None = None
    sources: SourcedNotes | None = None
    draft: PostDraft | None = None
    text_critique: TextCritique | None = None
    media_critique: MediaCritique | None = None
    frame_notes: tuple[str, ...] = ()
    """What the frame check of a video saw and did (ADR 0078), for the review card."""
    publish_request: PublishRequest | None = None
    canon_redrafted: bool = False
    """The words of this plan were already written again for contradicting canon."""
    retries: int = 0
    feedback: tuple[str, ...] = ()
    """Issues from rejected attempts, fed back into planning."""
    media_round: int = 0
    """How many times this run's media was made and given up (a photo post with no image of
    the genial left): each round's media jobs have keys of their own, never the last's."""
    nudges: tuple[NudgeHint, ...] = ()
    """The owners' nudges the plan took into account. They are marked used only when the
    post is published: a run that is dropped or fails, and a post that is rejected, leave
    them for the next one. A plan made again in the same run keeps them."""
    idea: IdeaHint | None = None
    """The idea from the comments the plan took up, kept like a nudge."""


StepName = Literal[
    "Observe",
    "Reflect",
    "Plan",
    "ContinuityCheck",
    "TopicDedup",
    "KnowledgeResearch",
    "BuildSpec",
    "IdentityInjection",
    "Generate",
    "Critique",
    "FactCheckGate",
    "SubmitForReview",
    "GroundedResearch",
    "DraftText",
    "FactCheck",
    "WriteSpec",
    "TextCritique",
    "MediaCritique",
    "CanonCheck",
    "SideCharacterCheck",
]
"""Steps the posting pipeline can contain; also the targets a Rewind can name."""


class Step(Protocol):
    @property
    def name(self) -> str: ...

    async def run(self, ctx: PipelineContext) -> PipelineContext: ...


class PipelineResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Literal["submitted", "dropped"]
    context: PipelineContext
    reason: str | None = None


class StepFailed(Exception):
    """A step hit an error that retrying cannot fix; aborts the pipeline."""


class Rewind(Exception):
    """Restart the pipeline from the step named `to` (counts as a retry)."""

    def __init__(self, to: StepName, reason: str, ctx: PipelineContext) -> None:
        super().__init__(reason)
        self.to = to
        self.reason = reason
        self.ctx = ctx


class Drop(Exception):
    """Abandon this post without publishing."""

    def __init__(self, reason: str, ctx: PipelineContext) -> None:
        super().__init__(reason)
        self.reason = reason
        self.ctx = ctx


def need[T](value: T | None, name: str) -> T:
    """Return a context value a step depends on, or fail if an earlier step didn't set it."""
    if value is None:
        raise StepFailed(f"pipeline context is missing {name!r}; check step order")
    return value
