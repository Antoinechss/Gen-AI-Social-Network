"""Alpha review mode: the media critique runs once and only leaves notes."""

import asyncio
from dataclasses import replace

import pytest

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.drafting_steps import MediaCritique
from genai_social.agents.reasoning.pipeline import Drop, Rewind
from genai_social.agents.schemas.drafting import PostCritique
from tests.helpers import OTHER_CHARACTER, character_inspection, setup, spec
from tests.test_admin_app import card


def run_step(alpha: bool, action: str):  # type: ignore[no-untyped-def]
    from genai_social.agents.reasoning.ports import MediaImage

    fakes = setup(OTHER_CHARACTER, character_inspection(action))
    fakes.media.previews = (MediaImage("image/png", b"x"),)
    deps = replace(fakes.deps, alpha_review=alpha)
    ctx = PipelineContext(
        persona=OTHER_CHARACTER, spec=spec(), media_uri="fake://media/a.png"
    )
    return fakes, asyncio.run(MediaCritique(deps).run(ctx))


@pytest.mark.parametrize("action", ["regenerate", "drop"])
def test_without_alpha_mode_a_bad_critique_regenerates_or_drops(action: str) -> None:
    with pytest.raises((Rewind, Drop)):
        run_step(False, action)


@pytest.mark.parametrize("action", ["accept", "regenerate", "drop"])
def test_in_alpha_mode_the_critique_runs_once_and_never_regenerates_or_drops(
    action: str,
) -> None:
    fakes, ctx = run_step(True, action)
    assert ctx.media_critique is not None and ctx.media_critique.action == action
    assert (
        fakes.llm.count(type(character_inspection())) == 1
    )  # one critique, one paid call


def test_the_card_shows_blocking_and_minor_notes_from_the_critiques() -> None:
    blocked = character_inspection("regenerate").critique
    critique = PostCritique.model_validate(
        {
            "text": _text_critique("caption is long"),
            "media": blocked.model_dump(),
        }
    )
    html = " ".join(card(critique=critique).split())
    assert '<div class="notes"' in html
    assert "<strong>blocking</strong> media: needs regenerate" in html
    assert "<strong>minor</strong> text: caption is long" in html
    # A media critique that accepted leaves its issues as minor notes only.
    accepted = character_inspection("accept").critique.model_copy(
        update={"issues": ("a little dark",)}
    )
    ok = PostCritique(text=critique.text, media=accepted)
    html = " ".join(card(critique=ok).split())
    assert "<strong>minor</strong> media: a little dark" in html
    assert "<strong>blocking</strong>" not in html


def _text_critique(issue: str):  # type: ignore[no-untyped-def]
    from tests.helpers import text_critique

    return text_critique().model_copy(update={"issues": (issue,)}).model_dump()


def test_a_characters_silent_video_is_flagged_as_voice_not_approved() -> None:
    from tests.helpers import spec as make_spec
    from tests.test_admin_app import card

    silent = make_spec(narration_script=None, voice=None, audio="ambient")
    image = make_spec(
        media_type="image", duration_s=None, narration_script=None, voice=None
    )
    html = " ".join(card(archetype="embodied", format="video", spec=silent).split())
    assert "<strong>blocking</strong> voice not approved or unusable" in html
    for other in (
        {"archetype": "faceless", "format": "video", "spec": silent},
        {"archetype": "embodied", "format": "image", "spec": image},
    ):
        assert "voice not approved" not in card(**other)
