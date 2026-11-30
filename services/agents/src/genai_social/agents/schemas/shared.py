"""Building blocks shared by several persona archetypes."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class VoiceProfile(BaseModel):
    """Synthetic voice used for narration and spoken content."""

    model_config = ConfigDict(frozen=True)

    voice_id: str = Field(
        description="Identifier of the synthetic voice in the TTS provider."
    )
    voice_description: str = Field(
        description="How the voice sounds, e.g. 'bright, friendly, slight rasp'."
    )
    speaking_pace: Literal["slow", "medium", "fast"] = Field(
        description="Default speaking speed."
    )


class KnowledgeConfig(BaseModel):
    """Grounding for personas whose content_mode is "knowledge"."""

    model_config = ConfigDict(frozen=True)

    knowledge_sources: tuple[str, ...] = Field(
        min_length=1,
        description="Domains the persona can research, e.g. 'nasa.gov'; at least one.",
    )
    """Checked when fetching, not here: recorded runs have personas whose sources are
    only names, and must still decode. Those can't be fetched."""
    fact_check: bool = Field(
        default=True,
        description="Fact-check claims against sources before posting; must be true.",
    )
