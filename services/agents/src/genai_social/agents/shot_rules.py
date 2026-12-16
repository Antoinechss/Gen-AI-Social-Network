"""How the shots of a video are written, for the intro and for post videos alike (prompt text and
one cheap check): every shot a different activity, a prop or a place in at most one shot unless the
story needs it again, and every shot says where the body is and what it rests on.

Elias's intro had coffee in almost every shot and, in the last, him sitting on the floor in front of
his sofa: the plan prompt's own example was 'ordering at a cafe', and a shot that says only
'looking relaxed' leaves the model to guess the pose. The prompt now has no list of activities, and
the examples of a pose are different from each other and said to show the form only. Plain Python,
no I/O."""

import re

SHOT_VARIETY = (
    "Every shot is a DIFFERENT activity, taken from the character's own story, in a different "
    "place or with a different prop: a prop or a place appears in at most ONE shot of the video, "
    "unless the story needs it again. Never the same drink, object or room in every shot."
)
SHOT_BODY = (
    "Each shot says clearly where the character's body is and what it rests on, as a short "
    "phrase: for example 'sitting on the sofa, feet on the floor', 'standing at a window, one "
    "hand on the sill', 'walking along a pavement', 'leaning against a wall'. These show the "
    "form only: use the character's own places and things. Never leave the pose to be guessed "
    "(not 'relaxing at home')."
)
SHOT_RULES = f"{SHOT_VARIETY} {SHOT_BODY}"
"""For the prompt of a plan that always shows the character (the intro)."""
SHOT_RULES_POST = (
    f"{SHOT_VARIETY} When the character is in a shot, it says clearly where their body is and "
    "what it rests on, as a short phrase: for example 'sitting on the sofa, feet on the floor', "
    "'walking along a pavement', 'leaning against a wall' (the form only: use the character's "
    "own places and things); never leave the pose to be guessed."
)

POSTURES = re.compile(
    r"\b(?:sit|sits|sitting|sat|seated|stand|stands|standing|stood|walk|walks|walking|"
    r"stroll|strolling|lean|leans|leaning|lie|lies|lying|lay|kneel|kneels|kneeling|"
    r"crouch|crouching|squat|squatting|run|runs|running|jog|jogging|cycle|cycling|ride|"
    r"riding|climb|climbing|perch|perched|balance|balancing|stretch|stretching|hang|"
    r"hanging|dance|dancing|pace|pacing|slouch|slouching|lounge|lounging|recline|"
    r"reclining|crossing|waiting)\b",
    re.IGNORECASE,
)
"""A word that gives the body a position or a movement."""


def posture_missing(prompt: str) -> bool:
    """True if a shot's prompt says nothing about where the body is (a heuristic: a missed
    one costs nothing, a refused one only sends the plan back to the model)."""
    return POSTURES.search(prompt) is None


IMAGE_VARIETY = (
    "Each image shows a different activity, place or thing: a prop or a place appears in at "
    "most one image unless the story needs it again."
)
"""The same rule for a photo post's images."""
PLAN_VARIETY = (
    "Don't build the post around the same kind of place or prop as your latest posts (the same "
    "drink, room or object again) unless your story needs it."
)
"""For the plan of any new post."""
