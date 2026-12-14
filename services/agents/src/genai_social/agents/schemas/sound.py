"""A genial's sound card (ADR 0046): the instrument family is its signature, and a key and a tempo
that follow from its handle. Only names from config/music.toml: no free text."""

from pydantic import BaseModel, ConfigDict, Field


class SoundCard(BaseModel):
    """What a genial sounds like. Static, like the rest of the persona."""

    model_config = ConfigDict(frozen=True)

    family: str = Field(description="The instrument family, from config/music.toml.")
    key: str = Field(description="The musical key, from config/music.toml.")
    bpm: int = Field(ge=60, le=200, description="The tempo, inside the genre's band.")
