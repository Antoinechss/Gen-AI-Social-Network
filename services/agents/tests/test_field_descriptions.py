import pytest
from pydantic import BaseModel

from genai_social.agents.schemas.archetypes import (
    EmbodiedModule,
    FacelessModule,
    PartialModule,
)
from genai_social.agents.schemas.drafting import (
    CharacterInspection,
    ClaimCheck,
    FactCheck,
    MediaCheck,
    MediaCritique,
    MediaInspection,
    PageChoice,
    PostCritique,
    PostDraft,
    SourcedNotes,
    SourceQuote,
    TextCritique,
    VisualSpec,
)
from genai_social.agents.schemas.engagement import (
    DailyReflection,
    ReplyBatch,
    ReplyDraft,
    ReplyRecord,
)
from genai_social.agents.schemas.loop import (
    Comment,
    CritiqueResult,
    CritiqueScores,
    EngagementConfig,
    Fact,
    GenerationSpec,
    Observation,
    PostMetrics,
    PostPlan,
    PublishRequest,
    Reflection,
    ResearchNotes,
    Verdict,
)
from genai_social.agents.schemas.persona import (
    Cadence,
    FormatMix,
    Persona,
    PersonaCore,
    Stance,
)
from genai_social.agents.schemas.shared import KnowledgeConfig, VoiceProfile

MODELS: list[type[BaseModel]] = [
    Persona,
    PersonaCore,
    Cadence,
    Stance,
    FormatMix,
    EmbodiedModule,
    PartialModule,
    FacelessModule,
    VoiceProfile,
    KnowledgeConfig,
    PostMetrics,
    Comment,
    Observation,
    Reflection,
    PostPlan,
    GenerationSpec,
    CritiqueScores,
    CritiqueResult,
    PublishRequest,
    EngagementConfig,
    Fact,
    ResearchNotes,
    Verdict,
    ReplyDraft,
    ReplyBatch,
    ReplyRecord,
    DailyReflection,
    PageChoice,
    SourceQuote,
    SourcedNotes,
    PostDraft,
    ClaimCheck,
    FactCheck,
    VisualSpec,
    TextCritique,
    MediaCheck,
    MediaInspection,
    CharacterInspection,
    MediaCritique,
    PostCritique,
]


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m.__name__)
def test_every_field_has_a_short_description(model: type[BaseModel]) -> None:
    for name, field in model.model_fields.items():
        assert field.description, f"{model.__name__}.{name} has no description"
        words = len(field.description.split())
        assert words < 15, f"{model.__name__}.{name} description has {words} words"
