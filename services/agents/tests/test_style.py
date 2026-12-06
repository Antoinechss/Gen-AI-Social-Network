import pytest

from genai_social.agents.reasoning.style import load_style_rules, style_rules

RULES = style_rules()


@pytest.mark.parametrize(
    "text",
    [
        "Taking it one step at a time, one pin at a time.",
        "Soo... I did a thing today",
        "No plan, no map, just me and a bag",
        "my list is socks, camera and boots",
        "Here's the thing about trains",
        "I missed it — again",
        "It's not a trip, it's a mission",
        "Okay so my legs are cooked",
        "legs are \u5b8c\u5168 cooked",
    ],
)
def test_ai_sounding_patterns_are_refused(text: str) -> None:
    assert RULES.patterns_in(text), text


@pytest.mark.parametrize(
    "text",
    [
        "I literally booked a train at 2am and now my bag won't close lol",
        "haha thanks! the camera stays, the socks are negotiable",
        "Packing for Lyon, which is a lot of jackets for one weekend",
    ],
)
def test_natural_text_passes(text: str) -> None:
    assert not RULES.patterns_in(text), text


def test_caption_limits() -> None:
    assert RULES.caption_problems("a\nb\nc\nd")
    assert RULES.caption_problems("x" * 300)
    assert not RULES.caption_problems("I booked it.\nno going back now")


def test_reply_problem() -> None:
    assert RULES.reply_problem("x" * 300)
    assert RULES.reply_problem("Here's the thing, yes")
    assert RULES.reply_problem("haha yes, thanks!") is None


def test_config_is_extensible(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "style.toml"
    path.write_text(
        "[limits]\ncaption_max_chars = 10\ncaption_max_lines = 1\nreply_max_chars = 5\n"
        '[[banned]]\nname = "x"\npattern = "banana"\n'
    )
    assert load_style_rules(path).patterns_in("a Banana") == ["x"]


def test_places_in_a_list_are_fine() -> None:
    assert not RULES.patterns_in("Paris, Lyon and Nice this week")


def test_a_draft_that_breaks_the_style_goes_back_to_the_model() -> None:
    import pytest as _pytest
    from pydantic import ValidationError

    from genai_social.agents.media_limits import load_video_limits
    from genai_social.agents.schemas.drafting import RULES_KEY, DraftRules, PostDraft

    rules = DraftRules(
        format="image", has_voice=False, limits=load_video_limits(), style=RULES
    )
    ctx = {RULES_KEY: rules}
    with _pytest.raises(ValidationError, match="avoid"):
        PostDraft.model_validate(
            {"caption": "Here's the thing about trains"}, context=ctx
        )
    PostDraft.model_validate({"caption": "missed my train lol"}, context=ctx)
    # Recorded drafts decode without the rules.
    PostDraft.model_validate({"caption": "Here's the thing about trains"})


def test_replies_and_comments_that_sound_like_an_ai_are_dropped() -> None:
    from uuid import uuid4

    from genai_social.agents.schemas.engagement import ReplyBatch, ReplyDraft
    from genai_social.agents.workflows.engagement_activities import EngagementActivities

    good, bad = (
        ReplyDraft(comment_id=uuid4(), text=t) for t in ("haha thanks!", "Soo... yes")
    )
    kept = EngagementActivities._in_style(ReplyBatch(replies=(good, bad)), "x")
    assert kept.replies == (good,)


def test_the_narration_is_split_between_the_shots_at_sentence_ends() -> None:
    from genai_social.agents.reasoning.drafting_steps import (
        framings,
        split_narration,
    )
    from genai_social.agents.schemas.drafting import ShotDraft

    shots = tuple(ShotDraft(prompt="p", duration_s=d) for d in (10, 10, 10))
    narration = " ".join(["one two three four."] * 9)  # 36 words
    parts = [str(s["says"]) for s in split_narration(shots, narration)]
    assert " ".join(parts) == narration
    assert all(p.endswith(".") for p in parts) and len(parts) == 3
    assert [s["says"] for s in split_narration(shots, None)] == ["", "", ""]
    # Four images of a photo post never share a framing; other topics start elsewhere.
    assert len(set(framings("a", 4))) == 4
    assert len({framings(t, 1)[0] for t in "abcdefgh"}) > 1
