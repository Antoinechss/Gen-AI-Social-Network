"""The code part of the fact check: numbers, units and qualifiers."""

from decimal import Decimal

import pytest

from genai_social.agents.reasoning.claims import check_claims
from genai_social.agents.reasoning.quantities import quantities
from genai_social.agents.schemas.drafting import PostDraft, SourcedNotes, SourceQuote


def problems(post: str, *quotes: str, narration: str | None = None) -> tuple[str, ...]:
    sources = SourcedNotes(
        quotes=tuple(
            # Short quotes are fine here: only models must quote 20 characters.
            SourceQuote.model_construct(quote=quote, url="https://nasa.gov/x")
            for quote in quotes
        )
    )
    return check_claims(PostDraft(caption=post, narration=narration), sources)


# --- Reading numbers and units ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("243 Earth days", [("243", "day")]),
        ("a 243-day trip", [("243", "day")]),
        ("1,234.50 km and 5km", [("1234.5", "kilometre"), ("5", "kilometre")]),
        ("13.5 billion years", [("13500000000", "year")]),
        ("4 light-years away", [("4", "light-year")]),
        ("two hundred and forty-three days", [("243", "day")]),
        ("One hundred people", [("100", None)]),
        ("a million miles", [("1000000", "mile")]),
        ("minus 173 degrees Celsius, or -173 °C", [("-173", "celsius")] * 2),
        ("464°C is 737 K", [("464", "celsius"), ("737", "kelvin")]),
        ("almost 180 degrees", [("180", "degree")]),
        ("3-15 km", [("3", "kilometre"), ("15", "kilometre")]),
        ("3 to 15 km", [("3", "kilometre"), ("15", "kilometre")]),
        ("30 km per second", [("30", "kilometre/second")]),
        ("30 km/s", [("30", "kilometre/second")]),
        (
            "10 square miles, 10 km2",
            [("10", "square mile"), ("10", "square kilometre")],
        ),
        ("twice as far, half as big", [("2", "times"), ("0.5", None)]),
        ("$5 million", [("5000000", "dollar")]),
        ("9% of it", [("9", "percent")]),
        ("Length of day (hrs) 2802.0", [("2802", "hour")]),
        ("Period (hrs) -5832.6", [("-5832.6", "hour")]),
        (
            "Apollo 11 landed on July 20, 1969",
            [("11", None), ("20", None), ("1969", None)],
        ),
        ("one second, but one of them", [("1", "second")]),
        ("WASP-39 b has CO2", []),
    ],
)
def test_reads_numbers_and_units(
    text: str, expected: list[tuple[str, str | None]]
) -> None:
    found = [(q.value, q.unit) for q in quantities(text)]
    assert found == [(Decimal(value), unit) for value, unit in expected]


# --- Numbers and units ---


@pytest.mark.parametrize(
    ("post", "quote"),
    [
        ("It is 2,802 hours.", "Length of day (hrs) 2802.0"),
        ("It took nine days.", "The trip took 9 days."),
        ("It's about 225 days.", "It takes only 225 days."),
        ("It weighs 5 kg. #Top10 @user99 nasa.gov/2024/x", "It weighs 5 kilograms."),
        ("See https://nasa.gov/v2.html for more.", "Nothing about numbers here."),
    ],
)
def test_the_same_number_and_unit_pass(post: str, quote: str) -> None:
    assert problems(post, quote) == ()


@pytest.mark.parametrize(
    ("post", "quote", "reason"),
    [
        ("It is 117 days.", "It is 2808 hours.", "no quote has this number with"),
        ("It is 225 days.", "It is 224.701 days.", "no quote has this number with"),
        ("It is 9 miles.", "It is 9 km.", "quote 1 has it with kilometre"),
        ("It is 9 km/h.", "It is 9 km/s.", "quote 1 has it with kilometre/second"),
        ("It is 173 °C.", "It is -173 °C.", "no quote has this number with"),
        ("It has 12 moons.", "It has 2 moons.", "no quote has this number without"),
        ("Did you know it's 12 km?", "It is 2 km.", "no quote has this number with"),
        ("It took long—12 days.", "It took 2 days.", "no quote has this number with"),
    ],
)
def test_another_number_or_unit_fails(post: str, quote: str, reason: str) -> None:
    [problem] = problems(post, quote)
    assert reason in problem


def test_the_narration_is_checked_too() -> None:
    [problem] = problems("A fact.", "It is 9 km.", narration="It is ten kilometers.")
    assert problem.startswith("'ten kilometers' in 'It is ten kilometers.'")


# --- Qualifiers ---


@pytest.mark.parametrize(
    ("post", "quote", "reason"),
    [
        (
            "Its average temperature is 464 °C.",
            "Its maximum temperature is 464 °C.",
            "the post says 'average', but quote 1 says 'maximum'",
        ),
        (
            "Its temperature is 464 °C.",
            "Its mean temperature is 464 °C.",
            "the post leaves out 'average', which quote 1 says",
        ),
        (
            "Its diameter is 6051 km.",
            "Its radius is 6051 km.",
            "the post says 'diameter', but quote 1 says 'radius'",
        ),
        (
            "It lasts more than 9 days.",
            "It lasts up to 9 days.",
            "the post says 'more than', but quote 1 says 'up to'",
        ),
        ("It lasts over 9 days.", "It lasts 9 days.", "doesn't say 'more than'"),
        ("It lasts 9 days.", "It lasts almost 9 days.", "leaves out 'almost'"),
        ("It lasts 9 days.", "It lasts about 9 days.", "leaves out 'about'"),
        (
            "The solar day, at 243 days, is long.",
            "The sidereal day is 243 days. A solar day is shorter.",
            "the post says 'solar', but quote 1 says 'sidereal'",
        ),
        (
            "243 days is its solar day.",
            "Its sidereal day is 243 days.",
            "the post says 'solar', but quote 1 says 'sidereal'",
        ),
        (
            "The first landing was in 1969.",
            "A landing was in 1969.",
            "quote 1 doesn't say 'first'",
        ),
    ],
)
def test_a_number_needs_the_same_qualifiers(post: str, quote: str, reason: str) -> None:
    [problem] = problems(post, quote)
    assert reason in problem


def test_each_number_gets_its_own_qualifier() -> None:
    quotes = ("A sidereal day is 243 days.", "A solar day is 117 days.")
    post = "A solar day lasts 117 days, but a sidereal day lasts 243 days."
    swapped = "A solar day lasts 243 days, but a sidereal day lasts 117 days."
    assert problems(post, *quotes) == ()
    assert len(problems(swapped, *quotes)) == 2


def test_brackets_after_a_number_are_about_that_number() -> None:
    quotes = ("A sidereal day is 243 days.", "A year is 225 days.")
    assert problems("243 days (sidereal day), 225 days (year).", *quotes) == ()
    assert problems("243 days (sidereal day) vs. 225 days (year).", *quotes) == ()
    [problem] = problems("243 days (solar day) vs. 225 days (year).", *quotes)
    assert problem.startswith("'243 days' in ") and "'sidereal'" in problem


def test_a_qualifier_applies_to_every_number_after_it_in_its_clause() -> None:
    quotes = ("A solar day is 117 days.", "Its day is 243 days.")
    [problem] = problems("A solar day is 117 days or 243 days.", *quotes)
    assert problem.startswith("'243 days' in ") and "doesn't say 'solar'" in problem


def test_a_qualifier_after_a_number_is_only_about_that_number() -> None:
    quotes = ("A sidereal day is 243 days.", "A year is 225 days.")
    assert problems("243 days is the sidereal day, 225 days the year.", *quotes) == ()


def test_list_numbers_are_ignored_but_not_other_numbers() -> None:
    quote = "It takes 225 days."
    assert problems("1. It takes 225 days.\n2) It spins.", quote) == ()
    [problem] = problems("How long? 24.", quote)
    assert problem.startswith("'24' in '24.'")


def test_the_same_amount_in_another_unit_only_explains_a_failure() -> None:
    [problem] = problems("A solar day is 10 days.", "Sidereal day (hrs) 240.0")
    assert problem.endswith(
        "no quote has this number with the unit 'day'; quote 1 gives that amount "
        "(240.0 hour) as 'sidereal', not 'solar'"
    )


@pytest.mark.parametrize(
    ("post", "quote", "missing"),
    [
        ("It's the only one.", "It takes only 225 days.", "only"),
        ("It's the only one.", "It isn't alone, not only here.", "only"),
        ("It was the first.", "At first, it was one of many.", "first"),
        ("It's the hottest planet.", "It's a hot planet.", "hottest"),
        ("Its solar day is short.", "Our solar system has short days.", "solar"),
    ],
)
def test_a_qualifier_without_a_number_must_be_quoted(
    post: str, quote: str, missing: str
) -> None:
    [problem] = problems(post, quote)
    assert problem == f"{missing!r} in {post!r}: no quote says {missing!r}"


@pytest.mark.parametrize(
    ("post", "quote"),
    [
        ("It's the biggest planet.", "It is the largest planet."),
        ("It's in our solar system. What does that mean to you?", "It's a planet."),
        ("It takes 225 days.", "It is the first to take only 225 days."),
    ],
)
def test_synonyms_and_other_meanings_pass(post: str, quote: str) -> None:
    assert problems(post, quote) == ()
