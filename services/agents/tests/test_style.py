import pytest

from genai_social.agents.reasoning.style import load_style_rules, style_rules

RULES = style_rules()


@pytest.mark.parametrize(
    "text",
    [
        "Taking it one step at a time, one pin at a time.",
        "Soo... I did a thing today",
        "No plan, no map, just me and a bag",
        "Socks, camera and boots. That is the list.",
        "Here's the thing about trains",
        "I missed it — again",
        "It's not a trip, it's a mission",
    ],
)
def test_ai_sounding_patterns_are_refused(text: str) -> None:
    assert RULES.patterns_in(text), text


@pytest.mark.parametrize(
    "text",
    [
        "ok so I literally booked a train at 2am and now my bag won't close lol",
        "haha thanks! the camera stays, the socks are negotiable",
        "Packing for Lyon, which is a lot of jackets for one weekend",
    ],
)
def test_natural_text_passes(text: str) -> None:
    assert not RULES.patterns_in(text), text


def test_caption_limits() -> None:
    assert RULES.caption_problems("a\nb\nc\nd")
    assert RULES.caption_problems("x" * 300)
    assert not RULES.caption_problems("ok so I booked it.\nno going back now")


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
