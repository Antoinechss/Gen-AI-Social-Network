"""The frame check of a post video (ADR 0078): its frames are looked at for broken hands,
faces and bodies and for merged people, and a video that has one is made once more. The
owner approved this one paid retry; the second video is kept only if it has fewer problems,
and the review card says what was seen. A check that can't be made never stops a post."""

import logging

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded, PipelineDeps
from genai_social.agents.schemas.drafting import (
    IMAGE_COUNT_KEY,
    FrameCheck,
    FrameProblem,
)
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona

logger = logging.getLogger(__name__)

STEP = "FrameCheck"
RETRY_PART = 20
"""The media part of the video made again, apart from the first (part 0) and from a photo
post's second tries (MediaCritique's REGENERATED_PART)."""

SYSTEM = (
    "You check the frames of a generated video for broken bodies, before a person reviews "
    "it. Judge only what you can see, never what you expect."
)
RULES = (
    "First say in `frames`, for each frame on its own, who is in it and what they do. Then "
    "list in `problems` each of these that you can see, with its frame (counting from 1) "
    "and the evidence; leave it empty if there is none. deformed_hands: a hand with more "
    "or fewer than five fingers, fused or melted fingers, or a hand growing into an object. "
    "deformed_face: a face melted, smeared or doubled, or its features in the wrong place. "
    "deformed_body: a limb missing, extra or bending where it can't, or a body twisted in a "
    "way no body can. merged_people: two people fused into one body, or a person melting "
    "into another or into a thing. The video has cuts, so other places and people from one "
    "frame to the next are normal. Motion blur, a small or far figure, a hand out of frame "
    "and the cartoon style are no problems: list only what a viewer would see is wrong."
)


async def problems_in(
    deps: PipelineDeps, persona: Persona, uri: str
) -> tuple[FrameProblem, ...] | None:
    """The broken bodies seen in a video, or None if it can't be looked at."""
    frames = await deps.media.preview(uri)
    if not frames:
        return None
    try:
        check = await deps.llm.generate(
            persona=persona,
            step=STEP,
            tier="frontier",
            system=SYSTEM,
            prompt=f"These {len(frames)} images are frames of one video, in order. {RULES}",
            output_type=FrameCheck,
            validation_context={IMAGE_COUNT_KEY: len(frames)},
            images=frames,
        )
    except BudgetExceeded:
        raise
    except Exception:
        logger.warning(
            "@%s: the frame check failed", persona.core.handle, exc_info=True
        )
        return None
    return check.problems


def said(problems: tuple[FrameProblem, ...]) -> str:
    return "; ".join(f"frame {p.frame}, {p.kind}: {p.evidence}" for p in problems)


async def checked_video(
    deps: PipelineDeps, persona: Persona, spec: GenerationSpec, uri: str, step: str
) -> tuple[str, tuple[str, ...]]:
    """The video to keep, and notes for the review card."""
    first = await problems_in(deps, persona, uri)
    if not first:
        return uri, ()
    seen = f"frame check: {said(first)}."
    try:
        again = await deps.media.generate(
            spec, persona=persona, step=step, part=RETRY_PART
        )
    except (StepFailed, BudgetExceeded) as exc:
        logger.warning(
            "@%s: the video wasn't made again (%s)", persona.core.handle, exc
        )
        why = type(exc).__name__
        return uri, (f"{seen} It couldn't be made again ({why}): the first is kept.",)
    second = await problems_in(deps, persona, again)
    if second is None:
        return again, (f"{seen} Made again once; the second couldn't be checked.",)
    if not second:
        return again, (f"{seen} Made again once, and it passes.",)
    keep = again if len(second) < len(first) else uri
    which = "second" if keep == again else "first"
    note = f"{seen} Made again once, still {said(second)}: the {which}, with fewer, is kept."
    return keep, (note,)
