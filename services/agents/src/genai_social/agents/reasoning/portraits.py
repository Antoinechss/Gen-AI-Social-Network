"""Portraits of the people who come back (ADR 0078): the second time someone of the story is
in a post, their look is written once and a portrait is made of it in the house style (about
USD 0.04). Every later file with them sends it: an element of a Kling video, a reference of a
photo-style image, and for a cartoon still, which sends no reference images, the look in
its prompt. The look is also kept as the side character's, for the text checks. Never fails
the post: without a portrait, a file is made as before."""

import logging
import re

from pydantic import BaseModel, ConfigDict, Field

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.loop import MAX_CAST_LOOKS, CastLook, GenerationSpec
from genai_social.agents.schemas.memory import NewRelationship, StoryState
from genai_social.agents.schemas.persona import Persona

logger = logging.getLogger(__name__)

STEP = "Portrait"
PART = 30
"""The media parts of a post's portraits: 30, 31 and 32."""
LOOK_CHARS = 160
"""What a look keeps: a longer answer is cut at a word, not refused (models write about 200)."""
LOOK_WORDS = 20
FRAMING = "head and shoulders, facing the viewer, a calm face, a plain light background"


class PortraitLook(BaseModel):
    """How someone of the story looks, written once."""

    model_config = ConfigDict(frozen=True)

    look: str = Field(
        min_length=1,
        max_length=4 * LOOK_CHARS,
        description=f"Age, build, hair, face and clothes, at most {LOOK_WORDS} words; no name.",
    )


def named(name: str, text: str) -> bool:
    return re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) is not None


def came_back(state: StoryState, people: tuple[str, ...], genial: str) -> list[str]:
    """The people of this post who were in an earlier one: this is at least their second."""
    before = {p.casefold() for note in state.recent_posts for p in note.people}
    seen = {c.name.casefold() for c in state.portraits}
    return [
        p
        for p in dict.fromkeys(people)
        if p.casefold() in before
        and p.casefold() not in seen
        and p.casefold() != genial.casefold()
    ]


def portrait_spec(look: str) -> GenerationSpec:
    return GenerationSpec(
        media_type="image",
        prompt=f"A portrait of {look}, {FICTIONAL_PERSON}: {FRAMING}",
        aspect_ratio="4:5",
        shows_person=False,
        portrait_of=look,
    )


async def _look(
    deps: PipelineDeps, persona: Persona, name: str, state: StoryState
) -> str:
    who = (
        next((p.who for p in state.brief.people if p.name == name), "")
        if state.brief
        else ""
    )
    known = ""
    if deps.story is not None:
        people = await deps.story.relationships_among(persona.core.id, (name,))
        known = next((p.look or "" for p in people if p.kind == "side_character"), "")
    if known:
        return known[:LOOK_CHARS]
    answer = await deps.llm.generate(
        persona=persona,
        step=STEP,
        tier="mid",
        system="You describe how a recurring person of an invented story looks.",
        prompt=(
            f"{name} is in the story of @{persona.core.handle}"
            + (f": {who}" if who else "")
            + ". Say how they look, so that every later picture shows the same person: "
            "an adult's age, build, hair, face and usual clothes, in one line of at most "
            f"{LOOK_WORDS} words, with no name."
        ),
        output_type=PortraitLook,
    )
    return cut(answer.look)


def cut(look: str) -> str:
    """The look, at most LOOK_CHARS long, cut after a whole word."""
    look = look.strip()
    if len(look) <= LOOK_CHARS:
        return look
    return look[: LOOK_CHARS + 1].rsplit(" ", 1)[0].rstrip(",;:- ")


async def _keep_look(
    deps: PipelineDeps, persona: Persona, name: str, look: str
) -> None:
    """The side character's look, for the text checks, if they have none yet."""
    story = deps.story
    assert story is not None
    for person in await story.relationships_among(persona.core.id, (name,)):
        if person.kind == "side_character" and not person.look:
            await story.save_relationship(
                persona.core.id,
                NewRelationship.model_validate(
                    person.model_dump(include=set(NewRelationship.model_fields))
                    | {"look": look}
                ),
                by=STEP,
            )


async def portraits_for(
    deps: PipelineDeps, ctx: PipelineContext
) -> tuple[CastLook, ...]:
    """The portraits of the people of this post, made now for whoever came back without one."""
    story, plan, persona = deps.story, ctx.plan, ctx.persona
    if story is None or plan is None or not plan.people:
        return ()
    try:
        version = await story.story_state(persona.core.id)
    except Exception:
        logger.warning("@%s: no portraits", persona.core.handle, exc_info=True)
        return ()
    if version is None:
        return ()
    state = version.state
    made: list[CastLook] = []
    try:
        for n, name in enumerate(
            came_back(state, plan.people, persona.core.display_name)[:MAX_CAST_LOOKS]
        ):
            look = await _look(deps, persona, name, state)
            uri = await deps.media.generate(
                portrait_spec(look), persona=persona, step=STEP, part=PART + n
            )
            made.append(CastLook(name=name, look=look, uri=uri))
            await _keep_look(deps, persona, name, look)
    except Exception:
        logger.warning("@%s: no new portrait", persona.core.handle, exc_info=True)
    if made:
        state = state.model_copy(update={"portraits": (*state.portraits, *made)})
        try:
            await story.save_story_state(
                persona.core.id,
                state,
                STEP,
                "portraits of " + ", ".join(c.name for c in made),
                version.sources,
            )
        except Exception:
            logger.warning(
                "@%s: portraits not saved", persona.core.handle, exc_info=True
            )
    wanted = {p.casefold() for p in plan.people}
    return tuple(c for c in state.portraits if c.name.casefold() in wanted)[
        :MAX_CAST_LOOKS
    ]


def with_cast(spec: GenerationSpec, shown: str) -> GenerationSpec:
    """The spec of one file, with the portraits of only the people its prompt names."""
    cast = tuple(c for c in spec.cast if named(c.name, shown))
    return spec if cast == spec.cast else spec.model_copy(update={"cast": cast})
