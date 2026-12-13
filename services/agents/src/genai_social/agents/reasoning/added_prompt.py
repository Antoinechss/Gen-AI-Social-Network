"""What code adds to a persona's generation prompts, and whether it leaves enough room."""

from genai_social.agents.media_limits import VideoLimits
from genai_social.agents.schemas.archetypes import (
    FICTIONAL_PERSON,
    EmbodiedModule,
    clause,
)
from genai_social.agents.schemas.persona import Persona


def identity_prompt(module: EmbodiedModule) -> str:
    """Added to every prompt that generates a persona. Paid media clients refuse
    prompts without FICTIONAL_PERSON (ADR 0014)."""
    adult = "adult, " if module.art_style == "photoreal" else ""
    return (
        f"Character ({adult}{FICTIONAL_PERSON}): {clause(module.character_description)}. "
        f"Signature elements: {', '.join(module.signature_elements)}."
    )


IDENTITY_START = "\nCharacter ("
"""Where IdentityInjection starts adding `identity_prompt` to a prompt."""


def without_identity(prompt: str) -> str:
    """What a model wrote, before code added the character's look to it."""
    return prompt.partition(IDENTITY_START)[0].strip()


def added_prompt(persona: Persona) -> str:
    return identity_prompt(persona.module)


def added_prompt_problem(persona: Persona, limits: VideoLimits) -> str | None:
    """Why the persona can't post, if its text leaves too little room for the rest."""
    length, most = len(added_prompt(persona)), limits.max_added_chars
    if length <= most:
        return None
    return (
        f"@{persona.core.handle}'s look adds {length} characters to each generation "
        f"prompt, but at most {most} fit: shorten it by {length - most}"
    )
