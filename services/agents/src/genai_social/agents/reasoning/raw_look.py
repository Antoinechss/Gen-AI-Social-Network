"""What code adds to a generation's negative prompt (ADR 0032), only where it fits."""

from genai_social.agents.media_limits import PROVIDER_CHARS, VideoLimits
from genai_social.agents.schemas.loop import GenerationSpec

NO_PERSON = "any person, face, hands or body parts"
"""For an image that is a place, object, food or view."""
RAW_LOOK_AVOID = (
    "cinematic lighting, glossy, HDR, smooth skin, beauty filter, CGI, 3D render, "
    "studio light, posed portrait"
)
"""A phone snap, not a polished shot."""


def negative_with_additions(
    negative: str, *, prompt: str, person: bool, limits: VideoLimits
) -> str:
    """The negative prompt with what code adds, each only if the whole prompt still fits
    the provider's limit (the room the clients keep for their own text is left)."""
    room = limits.max_prompt_chars - PROVIDER_CHARS - len(prompt)
    result = negative.strip()
    for addition in () if person else (NO_PERSON,), (RAW_LOOK_AVOID,):
        for term in addition:
            joined = f"{result}, {term}" if result else term
            if term not in result and len(joined) <= room:
                result = joined
    return result


FIX_AVOID = {
    "identity_traits": "wrong hair colour, wrong accessories, changed outfit details",
    "impossible_anatomy": "deformed anatomy, impossible pose, extra limbs",
    "fused_objects": "objects merged with hands or body, fused items",
    "extra_fingers": "extra fingers, fused fingers, malformed hands",
    "readable_text": "any readable text, signs, lettering, numbers",
    "brand_lookalike": "brand logos, brand stripes, brand lettering, branded products",
    "person_in_scene": NO_PERSON,
}
"""What a second try of an image is told to avoid, by what was wrong with the first."""

FIX_SAY = {
    "identity_traits": "Their hair, accessories and outfit exactly as in their photos.",
    "impossible_anatomy": "A natural body in a natural, possible pose.",
    "fused_objects": "Hands and objects clearly apart, nothing merged.",
    "extra_fingers": "Natural hands, five fingers each.",
    "readable_text": "No readable text anywhere: a screen is seen from behind or switched "
    "off, a laptop has a plain lid, and no paper, note or sign has writing.",
    "brand_lookalike": "Plain, unbranded clothes and things: no logo, stripes or lettering.",
    "person_in_scene": "Nobody in it: only the place or the things.",
}
"""What a second try of an image says it must be, by what was wrong with the first (the same
problems as FIX_AVOID, said in the prompt too)."""


def image_spec(
    spec: GenerationSpec,
    prompt: str,
    alt: str,
    person: bool,
    limits: VideoLimits,
    fix: tuple[str, ...] = (),
) -> GenerationSpec:
    """One image of a photo post. Only one with the character in it gets their
    reference images: the others are made from the prompt alone (ADR 0032). A second try
    (`fix`: what was wrong with the first) says what to avoid in its negative prompt, and
    what it must be in its prompt, each where it still fits."""
    negative = spec.negative_prompt
    for kind in fix:
        if (term := FIX_AVOID.get(kind)) and term not in negative:
            negative = f"{negative}, {term}" if negative else term
    room = limits.max_prompt_chars - PROVIDER_CHARS - len(negative)
    for kind in dict.fromkeys(fix):
        said = FIX_SAY.get(kind)
        longer = f"{prompt.rstrip(' .')}. {said}"
        if said and said not in prompt and len(longer) <= room:
            prompt = longer
    return spec.model_copy(
        update={
            "prompt": prompt,
            "alt_text": alt,
            "more_slides": (),
            "shows_person": person,
            "reference_images": spec.reference_images if person else (),
            "negative_prompt": negative_with_additions(
                negative, prompt=prompt, person=person, limits=limits
            ),
        }
    )
