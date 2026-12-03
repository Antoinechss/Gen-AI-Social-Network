"""The total budget of the live tests. No call is made here."""

from decimal import Decimal
from pathlib import Path

import pytest

from tests import test_live


def test_the_session_budget_limits_every_test(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_live, "SPENT_EUR", [])
    monkeypatch.delenv("GENAI_LIVE_BUDGET_EUR", raising=False)
    assert test_live.live_budget(Decimal("0.2")) == Decimal("0.2")

    monkeypatch.setenv("GENAI_LIVE_BUDGET_EUR", "0.25")
    assert test_live.live_budget(Decimal("0.2")) == Decimal("0.2")
    test_live.SPENT_EUR.append(Decimal("0.15"))
    assert test_live.live_budget(Decimal("0.2")) == Decimal("0.10")
    test_live.SPENT_EUR.append(Decimal("0.10"))
    with pytest.raises(pytest.fail.Exception, match="used up"):
        test_live.live_budget(Decimal("0.2"))


@pytest.mark.parametrize("budget", ["0", "-1", "NaN"])
def test_a_budget_that_allows_nothing_stops_the_tests(
    budget: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(test_live, "SPENT_EUR", [])
    monkeypatch.setenv("GENAI_LIVE_BUDGET_EUR", budget)
    with pytest.raises((pytest.fail.Exception, ArithmeticError)):
        test_live.live_budget(Decimal("0.2"))


def test_the_live_media_specs_pass_the_free_checks(tmp_path: Path) -> None:
    """Free: so that the paid media test isn't found refused only when it's run."""
    from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
    from tests.helpers import EMBODIED
    from tests.media_fakes import MediaLab, fal_provider
    from tests.test_live import MEDIA_SPECS

    client = MediaLab(tmp_path, EMBODIED, fal_provider()).client
    for spec in MEDIA_SPECS:
        assert FICTIONAL_PERSON in spec.prompt
        request = client._build(spec, [], None)
        client._check(request)
        assert request.kind == "image"
