"""What round 1 asks for: three characters, three voice design models, the same lines."""

from dataclasses import dataclass

DESIGN_MODELS = {
    "eleven": "fal-ai/elevenlabs/text-to-voice/design/eleven-v3",
    "minimax": "fal-ai/minimax/voice-design",
    "qwen": "fal-ai/qwen-3-tts/voice-design/1.7b",
}

LINE_1 = (
    "Ha! No, okay, wait, hold on. I was, um... I was going to say something clever, and "
    "now I, uh... it's gone. Completely gone. Hahaha!"
)
LINE_2 = "Hey! HEY! Stop right there! That is NOT what I ordered, and you know it!"
LINES = (LINE_1, LINE_2)
"""The same two lines for every voice: laughing, hesitating, shouting."""
TEXT = " ".join(LINES)


@dataclass(frozen=True)
class Character:
    key: str
    name: str
    look: str
    voice: str
    """The owner's voice line, as written."""
    description: str
    """What every design model is given: the voice line, with the age and gender of the
    look, and nothing invented (no accent, no age the look doesn't say)."""
    models: tuple[str, ...]
    """Which design models are run for it."""


CHARACTERS = (
    Character(
        key="lucas",
        name="Lucas",
        look="Tall, brown skin, early 30s, sharp and elegant, tailored dark clothes, "
        "minimalist watch.",
        voice="smooth, mid-low, fast-talking, a little too sure of himself",
        description="A man in his early thirties. Smooth, mid-low voice, fast-talking, "
        "a little too sure of himself.",
        models=("eleven", "qwen"),
    ),
    Character(
        key="livia",
        name="Livia",
        look="24, wavy chestnut hair, freckles, olive jacket, red backpack covered in "
        "stickers.",
        voice="bright, quick, laughs at herself, slightly breathless",
        description="A young woman of twenty-four. Bright, quick voice, laughs at "
        "herself, slightly breathless.",
        models=("eleven", "qwen", "minimax"),
    ),
    Character(
        key="marcus",
        name="Marcus",
        look="Mid 30s, short beard, rolled-up sleeves, tattooed forearms, linen apron.",
        voice="low, warm, precise, long pauses, rare dry laugh",
        description="A man in his mid thirties. Low, warm, precise voice, long pauses, "
        "a rare dry laugh.",
        models=("eleven", "qwen"),
    ),
)


def body_for(model: str, character: Character) -> dict[str, object]:
    """The request each model takes (fal's API pages, read on 2026-12-12)."""
    if model == "eleven":
        return {
            "prompt": character.description,
            "text": TEXT,
            "auto_generate_text": False,
        }
    if model == "minimax":
        return {"prompt": character.description, "preview_text": TEXT}
    if model == "qwen":
        return {
            "text": TEXT,
            "prompt": character.description,
            "language": "English",
            "max_new_tokens": 400,
        }
    raise KeyError(model)


def audio_of(model: str, result: dict[str, object]) -> str | None:
    """The preview's URL in each model's answer."""
    found: object = None
    if model == "eleven":
        previews = result.get("previews")
        first = previews[0] if isinstance(previews, list) and previews else None
        audio = first.get("audio") if isinstance(first, dict) else None
        found = audio.get("url") if isinstance(audio, dict) else None
    else:
        audio = result.get("audio")
        found = audio.get("url") if isinstance(audio, dict) else None
    return found if isinstance(found, str) and found else None
