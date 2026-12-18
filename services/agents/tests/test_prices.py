"""prices.toml: cost per version, unit and prompt length, and what is refused."""

import tomllib
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import litellm
import pytest
from pydantic import ValidationError

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.llm.gateway import price_usd
from genai_social.llm.prices import (
    DEFAULT_PRICES_PATH,
    PriceBook,
    Units,
    UnknownPrice,
    is_mismatch,
    load_price_book,
    split_model,
)

TOML = """
[[prices]]  # deliberately not in date order
provider = "acme"
model = "text"
effective_from = 2026-12-01
tokens_in = 4
tokens_out = 8

[[prices]]
provider = "acme"
model = "text"
effective_from = 2026-11-01
tokens_in = 0.1
tokens_out = 0.5
long_prompt = { over = 1000, tokens_in = 1, tokens_out = 5 }

[[prices]]
provider = "acme"
model = "media"
effective_from = 2026-11-01
seconds = 0.07
images = 0.04
"""
NOVEMBER = datetime(2026, 11, 15, tzinfo=UTC)


@pytest.fixture
def book(tmp_path: Path) -> PriceBook:
    path = tmp_path / "prices.toml"
    path.write_text(TOML)
    return load_price_book(path)


@pytest.mark.parametrize(
    ("at", "cost", "version"),
    [
        (datetime(2026, 11, 1, tzinfo=UTC), "0.6", date(2026, 11, 1)),
        (datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC), "0.6", date(2026, 11, 1)),
        (datetime(2026, 12, 1, tzinfo=UTC), "12", date(2026, 12, 1)),
        (datetime(2030, 1, 1, tzinfo=UTC), "12", date(2026, 12, 1)),
        # Already December here, but still November in UTC.
        (
            datetime(2026, 12, 1, 1, tzinfo=timezone(timedelta(hours=2))),
            "0.6",
            date(2026, 11, 1),
        ),
    ],
)
def test_each_call_uses_the_price_in_effect_on_its_day(
    book: PriceBook, at: datetime, cost: str, version: date
) -> None:
    # 1000 tokens isn't over November's long-prompt threshold.
    units = Units(tokens_in=1000, tokens_out=1000)
    computed = book.cost("acme/text", units, at)
    assert computed.usd == Decimal(cost) / 1000
    assert computed.price_date == version


def test_there_is_no_price_before_the_first_version_or_for_unknown_models(
    book: PriceBook,
) -> None:
    units = Units(tokens_in=1)
    with pytest.raises(UnknownPrice, match="no price for acme/text on 2026-10-31"):
        book.cost("acme/text", units, datetime(2026, 10, 31, 23, tzinfo=UTC))
    with pytest.raises(UnknownPrice, match="no price for acme/other"):
        book.cost("acme/other", units, NOVEMBER)


def test_a_long_prompt_changes_the_price_of_the_whole_request(book: PriceBook) -> None:
    def cost(tokens_in: int) -> Decimal:
        return book.cost("acme/text", Units(tokens_in, 100), NOVEMBER).usd

    assert cost(1000) == Decimal("0.00015")  # exactly the threshold: not over it
    assert cost(1001) == Decimal("0.001501")  # all 1001 in and 100 out at the new rate


def test_media_is_priced_per_second_and_per_image(book: PriceBook) -> None:
    units = Units(seconds=Decimal("5.5"), images=2)
    cost = book.cost("acme/media", units, NOVEMBER).usd
    assert cost == Decimal("0.385") + Decimal("0.08")
    assert units.as_json() == {"seconds": 5.5, "images": 2}


def test_a_unit_without_a_price_is_never_free(book: PriceBook) -> None:
    with pytest.raises(UnknownPrice, match="no images price for acme/text"):
        book.cost("acme/text", Units(tokens_in=1, images=1), NOVEMBER)
    assert book.cost("acme/text", Units(), NOVEMBER).usd == 0


@pytest.mark.parametrize(
    "extra",
    ["tokens_in = -1", "tokens_inn = 1", "long_prompt = { over = 5 }"],
)
def test_invalid_prices_are_rejected(tmp_path: Path, extra: str) -> None:
    path = tmp_path / "prices.toml"
    path.write_text(
        '[[prices]]\nprovider = "a"\nmodel = "b"\neffective_from = 2026-11-01\n' + extra
    )
    with pytest.raises(ValidationError):
        load_price_book(path)


def test_two_prices_from_the_same_day_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "prices.toml"
    path.write_text(TOML.replace("2026-12-01", "2026-11-01"))
    with pytest.raises(ValueError, match="two prices for acme/text"):
        load_price_book(path)


@pytest.mark.parametrize("model", ["no-provider", "/model", "provider/"])
def test_models_need_a_provider(model: str) -> None:
    with pytest.raises(ValueError, match="expected provider/model"):
        split_model(model)


def test_only_the_first_slash_splits_the_provider() -> None:
    assert split_model("fal/kling/v3") == ("fal", "kling/v3")


@pytest.mark.parametrize(
    ("computed", "reported", "expected"),
    [
        ("1", "1.05", False),  # exactly 5% isn't more than 5%
        ("1", "1.0501", True),
        ("1", "0.95", False),
        ("1", "0.9499", True),
        ("0", "0", False),
        ("0", "0.000001", True),
    ],
)
def test_mismatches_are_more_than_5_percent_either_way(
    computed: str, reported: str, expected: bool
) -> None:
    assert is_mismatch(Decimal(computed), Decimal(reported)) is expected


# --- The real file ---


def test_prices_are_read_exactly() -> None:
    data = tomllib.loads(DEFAULT_PRICES_PATH.read_text(), parse_float=Decimal)
    assert all("effective_from" in entry for entry in data["prices"])
    haiku = load_price_book().cost(
        "anthropic/claude-haiku-5-5", Units(1_000, 1_000), NOVEMBER
    )
    assert haiku.usd == Decimal("0.0006")


@pytest.mark.parametrize("tokens_in", [1_000, 150_000])
def test_our_prices_match_litellms_for_every_model_we_use(tokens_in: int) -> None:
    """Below and above Haiku's long-prompt threshold. If this fails after upgrading
    LiteLLM, check the provider's price: prices.toml may need a new version."""
    book = load_price_book()
    for spec in load_llm_model_map().models.values():
        ours = book.cost(spec.model, Units(tokens_in, 2_000), NOVEMBER).usd
        assert not is_mismatch(ours, price_usd(spec.model, tokens_in, 2_000)), spec
    assert litellm.model_cost  # the price list shipped with LiteLLM, not downloaded


CACHING = datetime(2026, 12, 18, tzinfo=UTC)


@pytest.mark.parametrize("cached", [1_000, 150_000])
def test_cache_reads_and_writes_match_litellms_prices(cached: int) -> None:
    """ADR 0059, below and above Haiku's long-prompt threshold (cache tokens count in
    a prompt's length)."""
    book = load_price_book()
    for spec in load_llm_model_map().models.values():
        for units, usage in (
            (Units(500, 2_000, cache_read=cached), {"cache_read_input_tokens": cached}),
            (
                Units(500, 2_000, cache_write=cached),
                {"cache_creation_input_tokens": cached},
            ),
        ):
            ours = book.cost(spec.model, units, CACHING).usd
            theirs = sum(
                litellm.cost_per_token(
                    model=spec.model,
                    prompt_tokens=500 + cached,
                    completion_tokens=2_000,
                    cache_read_input_tokens=usage.get("cache_read_input_tokens", 0),
                    cache_creation_input_tokens=usage.get(
                        "cache_creation_input_tokens", 0
                    ),
                )
            )
            assert not is_mismatch(ours, Decimal(str(theirs))), (spec, units)


def test_a_cache_without_a_price_is_never_free() -> None:
    with pytest.raises(UnknownPrice):
        load_price_book().cost(
            "anthropic/claude-sonnet-5-5", Units(10, 10, cache_read=10), NOVEMBER
        )
