"""The genial's first post: its intro video, as a post waiting for its owner's review
(docs/plans/spawn-wiring.md, PR 5). The owner approves it in the admin's review queue like
any post; that approval is what makes the genial public."""

from uuid import uuid4

from genai_social.agents.schemas.loop import (
    MAX_CAPTION_LENGTH,
    GenerationSpec,
    PostPlan,
    PublishRequest,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.spawn.run import IntroRecord


def caption_of(persona: Persona) -> str:
    """Who they are, in the words of their own profile: nothing the person typed that
    the persona file hasn't been written from and checked."""
    text = f"Hi, I'm {persona.core.display_name}. {persona.core.bio}".strip()
    return text[:MAX_CAPTION_LENGTH]


def request_of(persona: Persona, intro: IntroRecord) -> PublishRequest:
    """The post to review. The request id is made here, in an activity, never in
    workflow code."""
    caption = caption_of(persona)
    plan = PostPlan(
        format="video",
        topic=f"Meet {persona.core.display_name}",
        angle="Who I am, in my own words.",
        hook=caption[:120],
        caption_draft=caption,
        hashtags=(),
        rationale="The first video of a spawned genial, made from its own plan.",
        beat="reveal",
    )
    return PublishRequest(
        request_id=uuid4(),
        persona_id=persona.core.id,
        plan=plan,
        media_uri=intro.media_uri,
        caption=caption,
        status="pending_review",
    )


def spec_of(persona: Persona, intro: IntroRecord) -> GenerationSpec:
    """What the video was made from, for the review card."""
    narration = " ".join(s.says.strip() for s in intro.shots if s.says.strip())
    return GenerationSpec(
        media_type="video",
        prompt=intro.prompt,
        duration_s=intro.seconds,
        aspect_ratio="9:16",
        shots=intro.shots,
        voice=persona.module.voice if narration and persona.module.voice else None,
        narration_script=narration or None,
    )
