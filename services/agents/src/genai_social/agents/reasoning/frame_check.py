"""The check of a post video once it is made (ADRs 0078 and 0079). Its frames are looked
at for broken hands, faces and bodies, merged people and scene logic that doesn't hold (who
drives, an object that jumps, a look that changes, a place that doesn't fit the line), and
its sound for speech that stops: a gap over `max_speech_gap_s`, or quiet at the end. Each
problem is in a shot. Only that shot is made again, on its own and with the fix in its
prompt, then spliced into the clip, at most MAX_RETAKES shots, once: the owner approved this
retry, not a whole new clip. The new clip is kept if it has fewer problems, and the review
card says what was seen. A check that can't be made never stops a post."""

import logging
import math
from dataclasses import dataclass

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
"""The media part of shot n made again is RETRY_PART + n, apart from the first video (part 0)
and from a photo post's second tries (MediaCritique's REGENERATED_PART)."""
MAX_RETAKES = 2
"""Shots made again in one clip, at most: each is a short paid video (about USD 0.47)."""
RETAKE_MIN_S = 3
"""Kling's shortest video: a 2 s shot is made in 3 and its start is spliced in."""
QUIET_MIN_S = 0.5
"""The shortest quiet stretch looked for."""
END_GAP_S = 0.8
"""A quiet stretch that runs to the end and is longer than this is silence at the end: the
last line must be said over the final shot (ADR 0079)."""
GAP_FIX = "The line is said through the whole shot, with no pause before or after it."

SYSTEM = (
    "You check the frames of a generated video before a person reviews it: broken bodies, "
    "and a scene whose logic doesn't hold. Judge only what you can see, never what you "
    "expect."
)
RULES = (
    "First say in `frames`, for each frame on its own, who is in it, where, and what they "
    "do. Then list in `problems` each of these that you can see, with its frame (counting "
    "from 1), the evidence, and in `fix` one sentence saying what that shot must show "
    "instead; leave `problems` empty if there is none. "
    "deformed_hands: a hand with more or fewer than five fingers, fused or melted fingers, "
    "or a hand growing into an object. deformed_face: a face melted, smeared or doubled, or "
    "its features in the wrong place. deformed_body: a limb missing, extra or bending where "
    "it can't, or a body twisted in a way no body can. merged_people: two people fused into "
    "one body, or a person melting into another or into a thing. "
    "wrong_seat: someone sits where the shot says they don't, most of all a passenger "
    "behind the wheel or a driver in the back. object_jumps: an object the story carries "
    "is in someone's hands in one frame and gone, or another one, in the next frame of the "
    "same place and moment. look_changes: the main character's clothes or hair differ "
    "from one frame to another: they wear the same all through the clip. wrong_place: a "
    "frame shows another place or action than its shot and its line say. "
    "The video has cuts, so other places and people from one shot to the next are normal. "
    "Motion blur, a small or far figure, a hand out of frame and the cartoon style are no "
    "problems: list only what a viewer would see is wrong."
)


@dataclass(frozen=True)
class ShotFix:
    """A problem of one shot (counting from 0), for the notes and for its retake."""

    shot: int
    why: str
    fix: str


def bounds(spec: GenerationSpec) -> list[tuple[float, float]]:
    """Where each shot starts and ends, in seconds."""
    found, start = [], 0.0
    for shot in spec.shots:
        found.append((start, start + shot.duration_s))
        start += shot.duration_s
    return found


def shot_at(spec: GenerationSpec, at_s: float) -> int:
    """The shot playing at this second (the last one past the end)."""
    for number, (_, end) in enumerate(bounds(spec)):
        if at_s < end:
            return number
    return len(spec.shots) - 1


def frame_times(duration_s: float, count: int) -> list[float]:
    """When the frames of `MediaClient.preview` are taken: in the middle of equal parts
    (media/frames.py)."""
    return [(n + 0.5) * duration_s / count for n in range(count)]


def _frame_lines(spec: GenerationSpec, count: int) -> str:
    lines = []
    for number, at_s in enumerate(frame_times(spec.duration_s or 0, count), start=1):
        index = shot_at(spec, at_s)
        shot = spec.shots[index]
        line = f'; the line said: "{shot.says}"' if shot.says.strip() else ""
        lines.append(
            f"Frame {number}, at {at_s:.0f} s, is in shot {index + 1} of "
            f"{len(spec.shots)}, which shows: {shot.prompt}{line}"
        )
    return "\n".join(lines)


async def frame_problems(
    deps: PipelineDeps, persona: Persona, spec: GenerationSpec, uri: str
) -> tuple[ShotFix, ...] | None:
    """What the frames show is wrong, by shot, or None if the video can't be looked at."""
    frames = await deps.media.preview(uri)
    if not frames or not spec.shots:
        return None
    try:
        check = await deps.llm.generate(
            persona=persona,
            step=STEP,
            tier="frontier",
            system=SYSTEM,
            prompt=(
                f"These {len(frames)} images are frames of one video, in order.\n"
                f"{_frame_lines(spec, len(frames))}\n{RULES}"
            ),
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
    times = frame_times(spec.duration_s or 0, len(frames))
    return tuple(_fix_of(spec, times, p) for p in check.problems)


def _fix_of(spec: GenerationSpec, times: list[float], problem: FrameProblem) -> ShotFix:
    shot = shot_at(spec, times[problem.frame - 1])
    return ShotFix(
        shot=shot,
        why=f"shot {shot + 1} (frame {problem.frame}), {problem.kind}: {problem.evidence}",
        fix=problem.fix.strip() or f"Not this: {problem.evidence}",
    )


async def speech_gaps(
    deps: PipelineDeps, spec: GenerationSpec, uri: str
) -> tuple[ShotFix, ...] | None:
    """Where a spoken video's speech stops too long, by shot, or None if it can't be
    heard. A video with no narration has music only, and no gaps to look for."""
    if not spec.narration_script or not spec.shots or spec.duration_s is None:
        return ()
    limits = deps.video_limits
    quiet = await deps.media.silences(
        uri, noise_db=limits.silence_noise_db, min_s=QUIET_MIN_S
    )
    if quiet is None:
        return None
    found = []
    for start, end in quiet:
        length = end - start
        at_end = end >= spec.duration_s - 0.1 and length > END_GAP_S
        if length <= limits.max_speech_gap_s and not at_end:
            continue
        shot = shot_at(spec, end - 0.01 if at_end else (start + end) / 2)
        where = "at the end" if at_end else f"from {start:.1f} s"
        found.append(
            ShotFix(
                shot=shot,
                why=f"shot {shot + 1}: {length:.1f} s with no speech {where}",
                fix=GAP_FIX,
            )
        )
    return tuple(found)


async def problems_in(
    deps: PipelineDeps, persona: Persona, spec: GenerationSpec, uri: str
) -> tuple[ShotFix, ...] | None:
    """Everything wrong with a video, or None if neither its frames nor its sound could
    be checked."""
    seen = await frame_problems(deps, persona, spec, uri)
    heard = await speech_gaps(deps, spec, uri)
    if seen is None and heard is None:
        return None
    return (*(seen or ()), *(heard or ()))


def said(problems: tuple[ShotFix, ...]) -> str:
    return "; ".join(p.why for p in problems)


def retake_spec(
    spec: GenerationSpec, shot: int, fixes: tuple[str, ...]
) -> GenerationSpec:
    """One shot of the clip as a video of its own: its picture, the fix, and its line."""
    made = spec.shots[shot]
    says = made.says.strip()
    fix = " ".join(dict.fromkeys(fixes))
    return spec.model_copy(
        update={
            "shots": (),
            "duration_s": float(max(RETAKE_MIN_S, math.ceil(made.duration_s))),
            "prompt": f"{spec.prompt}\n{made.prompt}. {fix}",
            "narration_script": says or None,
            "voice": spec.voice if says else None,
            "audio": "narration" if says else "ambient",
            "retake": True,
        }
    )


def _worst(problems: tuple[ShotFix, ...]) -> list[tuple[int, tuple[str, ...]]]:
    """The shots to make again, with their fixes: those with the most problems first."""
    by_shot: dict[int, list[str]] = {}
    for problem in problems:
        by_shot.setdefault(problem.shot, []).append(problem.fix)
    ranked = sorted(by_shot.items(), key=lambda item: (-len(item[1]), item[0]))
    return [(shot, tuple(fixes)) for shot, fixes in ranked[:MAX_RETAKES]]


async def checked_video(
    deps: PipelineDeps, persona: Persona, spec: GenerationSpec, uri: str, step: str
) -> tuple[str, tuple[str, ...]]:
    """The video to keep, and notes for the review card."""
    first = await problems_in(deps, persona, spec, uri)
    if not first:
        return uri, ()
    seen = f"video check: {said(first)}."
    current, remade = uri, []
    for shot, fixes in _worst(first):
        start, end = bounds(spec)[shot]
        try:
            part = await deps.media.generate(
                retake_spec(spec, shot, fixes),
                persona=persona,
                step=step,
                part=RETRY_PART + shot,
            )
            current = await deps.media.splice(current, part, start, end)
        except (StepFailed, BudgetExceeded) as exc:
            logger.warning(
                "@%s: shot %d wasn't made again (%s)",
                persona.core.handle,
                shot + 1,
                exc,
            )
            seen += f" Shot {shot + 1} couldn't be made again ({type(exc).__name__})."
            break
        remade.append(shot + 1)
    if not remade:
        return uri, (f"{seen} The first video is kept.",)
    which = f"shot{'s' if len(remade) > 1 else ''} {' and '.join(map(str, remade))}"
    second = await problems_in(deps, persona, spec, current)
    if second is None:
        return current, (
            f"{seen} Made {which} again; the new clip couldn't be checked.",
        )
    if not second:
        return current, (f"{seen} Made {which} again, and it passes.",)
    if len(second) < len(first):
        note = (
            f"{seen} Made {which} again, still {said(second)}: the new clip, with "
            "fewer, is kept."
        )
        return current, (note,)
    note = f"{seen} Made {which} again, still {said(second)}: the first video is kept."
    return uri, (note,)
