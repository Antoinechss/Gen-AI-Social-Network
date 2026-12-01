"""What code adds to a persona's generation prompts, and whether it leaves enough room."""

from genai_social.agents.media_limits import VideoLimits
from genai_social.agents.schemas.archetypes import (
    FICTIONAL_PERSON,
    EmbodiedModule,
    PartialModule,
)
from genai_social.agents.schemas.persona import Persona


def identity_prompt(module: EmbodiedModule) -> str:
    """Added to every prompt that generates an embodied persona."""
    adult = "adult, " if module.art_style == "photoreal" else ""
    return (
        f"Character ({adult}{FICTIONAL_PERSON}): {module.character_description}. "
        f"Signature elements: {', '.join(module.signature_elements)}."
    )


def signature_prompt(module: PartialModule) -> str:
    return f"Visual signature: {module.visual_signature}."


def added_prompt(persona: Persona) -> str:
    """Empty for faceless personas."""
    match persona.module:
        case EmbodiedModule() as module:
            return identity_prompt(module)
        case PartialModule() as module:
            return signature_prompt(module)
        case _:
            return ""


def added_prompt_problem(persona: Persona, limits: VideoLimits) -> str | None:
    """Why the persona can't post, if its text leaves too little room for the rest."""
    length, most = len(added_prompt(persona)), limits.max_added_chars
    if length <= most:
        return None
    return (
        f"@{persona.core.handle}'s look adds {length} characters to each generation "
        f"prompt, but at most {most} fit: shorten it by {length - most}"
    )
