"""Replies vary, invent nothing and know what was said before (ADR 0053). Offline."""

from genai_social.agents.reasoning.reply_checks import (
    QUESTIONS,
    new_detail,
    variety_problem,
    without_opening,
)


def test_a_reply_that_opens_like_the_latest_ones_is_caught() -> None:
    recent = ["Ha, come up then.", "Ha! Not a chance.", "Oh, bring a chair."]
    assert variety_problem("Ha, you again?", recent)
    assert variety_problem("Oh, you again.", recent) is None


def test_not_every_reply_ends_with_a_question() -> None:
    recent = [f"word{n} are you in? 🍲" for n in range(QUESTIONS)]
    assert variety_problem("Coming up for soup?", recent)
    assert variety_problem("Come up for soup.", recent) is None
    assert variety_problem("Coming up for soup?", recent[1:]) is None


def test_only_a_tired_opening_that_stands_alone_is_cut() -> None:
    recent = ["Ha, yes.", "Ha, no."]
    assert without_opening("Ha, come up then.", recent) == "Come up then."
    assert without_opening("Ha come up then.", recent) == "Ha come up then."
    assert without_opening("Oh, come up.", recent) == "Oh, come up."


def test_a_time_or_a_titled_name_from_nowhere_is_invented() -> None:
    sources = "Senhor Abílio shouts from his window at 9 am."
    assert new_detail("Three soups at 7am!", sources)
    assert new_detail("Mrs Tavares still isn't speaking to me.", sources)
    assert not new_detail("Senhor Abílio again, 9am sharp. 100% him.", sources)
