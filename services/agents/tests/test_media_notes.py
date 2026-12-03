"""The media critique only leaves notes for the admin's review (ADR 0028)."""

import asyncio

import pytest

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.drafting_steps import MediaCritique
from genai_social.agents.schemas.drafting import CharacterInspection, PostCritique
from tests.helpers import (
    IMAGE,
    OTHER_CHARACTER,
    character_inspection,
    setup,
    spec,
)
from tests.test_admin_app import card


@pytest.mark.parametrize(
    "failed", [(), ("no_nudity",), ("no_gore", "matches_references")]
)
def test_the_critique_runs_once_and_never_regenerates_or_drops(
    failed: tuple[str, ...],
) -> None:
    fakes = setup(OTHER_CHARACTER, character_inspection(failed=failed))
    fakes.media.previews = (IMAGE,)
    ctx = PipelineContext(
        persona=OTHER_CHARACTER, spec=spec(), media_uri="fake://media/a.png"
    )

    done = asyncio.run(MediaCritique(fakes.deps).run(ctx))

    assert done.media_critique is not None
    assert len(done.media_critique.issues) == len(failed)
    assert fakes.llm.count(CharacterInspection) == 1  # one critique, one paid call


def test_the_card_shows_blocking_and_minor_notes_from_the_critiques() -> None:
    blocked = character_inspection(failed=["no_gore"]).critique
    critique = PostCritique.model_validate(
        {
            "text": _text_critique("caption is long"),
            "media": blocked.model_dump(),
        }
    )
    html = " ".join(card(critique=critique).split())
    assert '<div class="notes"' in html
    assert "<strong>blocking</strong> media: no_gore: seen" in html
    assert "<strong>minor</strong> text: caption is long" in html
    # A media critique that accepted leaves its issues as minor notes only.
    accepted = character_inspection().critique.model_copy(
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
    html = " ".join(card(format="video", spec=silent).split())
    assert "<strong>blocking</strong> voice not approved or unusable" in html
    assert "voice not approved" not in card(format="image", spec=image)
