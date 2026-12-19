"""What the model writes, and what is answered."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_AUDIO_BYTES = 2 * 1024 * 1024
AUDIO_TYPES = ("audio/mp4", "audio/aac")


class VisionFields(BaseModel):
    """The spawn form as the model fills it from what was said. An empty value (0 for the
    age) means the note didn't say it. No length limits here: code cuts and checks, so that
    a long answer doesn't cost another call."""

    name: str = Field(default="", description="The character's name.")
    age: int = Field(default=0, description="Their age in years; 0 if not said.")
    gender: Literal["woman", "man", ""] = ""
    look: str = Field(default="", description="What they look like.")
    personality: str = Field(default="", description="Who they are.")
    voice: str = Field(default="", description="How they talk, in one line.")
    story: str = Field(default="", description="How their story starts.")
    home_city: str = Field(default="", description='Their city, as "City, Country".')


class Suggestions(BaseModel):
    """Checked values for the form's fields; None where there is none."""

    model_config = ConfigDict(frozen=True)

    name: str | None
    age: int | None
    gender: Literal["woman", "man"] | None
    look: str | None
    personality: str | None
    voice: str | None
    story: str | None
    home_city: str | None


class VisionAnswer(BaseModel):
    """The moderation server's answer to `POST /v1/vision`. Kept nowhere."""

    model_config = ConfigDict(frozen=True)

    transcript: str
    suggestions: Suggestions
