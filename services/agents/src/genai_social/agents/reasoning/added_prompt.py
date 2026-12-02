"""What code adds to a persona's generation prompts, and whether it leaves enough room."""

from genai_social.agents.media_limits import VideoLimits
from genai_social.agents.schemas.archetypes import (
    FICTIONAL_CHARACTER,
    FICTIONAL_PERSON,
    EmbodiedModule,
    FacelessModule,
    PartialModule,
)
from genai_social.agents.schemas.overlay import NO_TEXT
from genai_social.agents.schemas.persona import Persona


def safeguard(module: EmbodiedModule | PartialModule) -> str | None:
    """The words every prompt that generates this character must contain, and that
    paid media clients insist on: a fictional person, or a fictional character that
    resembles no real person or animal. None where there is no character (hands, a
    point of view, a voice)."""
    if isinstance(module, EmbodiedModule):
        return (
            FICTIONAL_PERSON
            if module.character_kind == "human"
            else FICTIONAL_CHARACTER
        )
    return FICTIONAL_CHARACTER if module.presence_type == "mascot" else None


def identity_prompt(module: EmbodiedModule) -> str:
    """Added to every prompt that generates an embodied persona."""
    # Every photoreal character, of any kind: ADR 0014 allows only fictional adults.
    adult = "adult, " if module.art_style == "photoreal" else ""
    return (
        f"Character ({adult}{safeguard(module)}): {module.character_description}. "
        f"Signature elements: {', '.join(module.signature_elements)}."
    )


def signature_prompt(module: PartialModule) -> str:
    if (words := safeguard(module)) is not None:
        return f"Mascot ({words}): {module.visual_signature}."
    return f"Visual signature: {module.visual_signature}."


def faceless_prompt() -> str:
    """The text is drawn by code afterwards, from the persona's overlay template."""
    return f"{NO_TEXT[0].upper()}{NO_TEXT[1:]}."


def added_prompt(persona: Persona) -> str:
    match persona.module:
        case EmbodiedModule() as module:
            return identity_prompt(module)
        case PartialModule() as module:
            return signature_prompt(module)
        case FacelessModule():
            return faceless_prompt()


def added_prompt_problem(persona: Persona, limits: VideoLimits) -> str | None:
    """Why the persona can't post, if its text leaves too little room for the rest."""
    length, most = len(added_prompt(persona)), limits.max_added_chars
    if length <= most:
        return None
    return (
        f"@{persona.core.handle}'s look adds {length} characters to each generation "
        f"prompt, but at most {most} fit: shorten it by {length - most}"
    )
