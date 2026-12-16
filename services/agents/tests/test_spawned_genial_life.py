"""A spawned genial's daily life: active once approved, its hours in its own city, and a
continuity check that only stops real contradictions (Elias's first post was dropped)."""

import logging
from datetime import UTC, datetime

import pytest

from genai_social.agents.reasoning.drafting_steps import WriteSpec
from genai_social.agents.reasoning.steps import PLAN_RULES, persona_system_prompt
from genai_social.agents.schemas.loop import ContinuityVerdict, Contradiction, PostPlan
from genai_social.agents.schemas.persona import HomeLocation, Persona
from genai_social.agents.shot_rules import IMAGE_VARIETY, PLAN_VARIETY
from genai_social.agents.workflows.schedules import build_schedules
from genai_social.entitlements import Standing, due
from genai_social.places.gazetteer import gazetteer
from genai_social.places.timezones import home_zone, zone_of
from tests.helpers import EMBODIED, plan, run, setup


def living_in(city: str, country: str, **core: object) -> Persona:
    updated = EMBODIED.core.model_copy(
        update={"location": HomeLocation(city=city, country=country), **core}
    )
    return EMBODIED.model_copy(update={"core": updated})


# --- active hours in the genial's local time ---


@pytest.mark.parametrize(
    ("city", "country", "zone"),
    [
        ("New York City", "US", "America/New_York"),
        ("Los Angeles", "US", "America/Los_Angeles"),
        ("Chicago", "US", "America/Chicago"),
        ("Paris", "FR", "Europe/Paris"),
        ("Lisbon", "PT", "Europe/Lisbon"),
        ("Tokyo", "JP", "Asia/Tokyo"),
        ("Sydney", "AU", "Australia/Sydney"),
        ("São Paulo", "BR", "America/Sao_Paulo"),
    ],
)
def test_the_time_zone_comes_from_the_home_city(
    city: str, country: str, zone: str
) -> None:
    assert home_zone(living_in(city, country)).key == zone


def test_a_country_without_a_city_takes_a_zone_of_that_country_and_no_home_is_utc() -> (
    None
):
    centre = gazetteer().resolve("United States", "US")
    assert centre is not None and (zone_of(centre) or "").startswith("America/")
    homeless = EMBODIED.model_copy(
        update={"core": EMBODIED.core.model_copy(update={"location": None})}
    )
    assert home_zone(homeless).key == "UTC"


def test_12_to_18_is_midday_in_new_york_not_its_morning() -> None:
    persona = living_in("New York City", "US")
    zone = home_zone(persona)
    standing = Standing(left=1, credits=0, per_week=1, last_try=None)

    def starts(month: int, hour: int) -> bool:
        now = datetime(2026, month, 15, hour, tzinfo=UTC)
        return due(standing, now.astimezone(zone), (12, 18))

    assert not starts(1, 13)  # 8:00 in New York: what "12-18 UTC" allowed
    assert starts(1, 18)  # 13:00 in New York
    assert starts(1, 22)  # 17:00
    assert not starts(1, 23)  # 18:00
    assert not starts(1, 16) and starts(
        7, 16
    )  # daylight saving is followed (11:00, 12:00)


def test_a_spawned_genials_reply_and_reflection_schedules_run_in_its_own_time() -> None:
    persona = living_in("New York City", "US", status="active")
    spawned = build_schedules(persona, entitled=True)
    assert len(spawned) == 2  # no post schedule: its entitlements start posts
    for schedule in spawned.values():
        assert schedule.spec.time_zone_name == "America/New_York"
        assert schedule.state.paused is False  # replies are not blocked
    house = build_schedules(persona)
    assert all(s.spec.time_zone_name is None for s in house.values())


def test_a_persona_file_that_says_paused_pauses_the_reply_schedules() -> None:
    """Why the approval must write the file too: the schedules read it."""
    persona = living_in("New York City", "US", status="paused")
    assert all(s.state.paused for s in build_schedules(persona, entitled=True).values())


# --- the model does not see how the service runs the genial ---


def test_the_persona_definition_has_no_status_and_no_posting_hours() -> None:
    text = persona_system_prompt(living_in("New York City", "US", status="paused"))
    assert '"status"' not in text and "active_hours_utc" not in text
    assert "paused" not in text and "posts_per_day" not in text


# --- the continuity check ---


def plan_about_last_night() -> PostPlan:
    return plan().model_copy(
        update={
            "topic": "the last train home last night",
            "hook": "Last night I missed every stop.",
            "rationale": "Posting at 14:00 UTC, which is morning, with no question to the reader.",
        }
    )


def checked(*verdicts: ContinuityVerdict) -> tuple[str, int, str]:
    fakes = setup(EMBODIED, plan_about_last_night(), *verdicts)
    result = run(EMBODIED, fakes)
    return (
        result.status,
        result.context.retries,
        fakes.llm.prompts(ContinuityVerdict)[0],
    )


def test_elias_case_time_of_day_style_and_missing_question_are_only_warnings(
    caplog: pytest.LogCaptureFixture,
) -> None:
    noisy = ContinuityVerdict(
        warnings=(
            "posted in the morning but about last night",
            "no question to the reader",
            "the rationale is worded like a marketer",
        )
    )
    with caplog.at_level(logging.INFO):
        status, retries, prompt = checked(noisy)
    assert (status, retries) == ("submitted", 0)
    assert "continuity warnings" in caplog.text
    assert (
        "morning" not in prompt.split("Plan (JSON):")[1]
    )  # the rationale isn't judged
    assert "it may be about last night" in prompt and "never contradictions" in prompt


def test_a_real_contradiction_is_still_refused_and_the_plan_dropped_after_the_retries() -> (
    None
):
    real = ContinuityVerdict(
        contradictions=(
            Contradiction(
                claim="they drove home",
                conflicts_with="Backstory: never learned to drive",
            ),
        )
    )
    status, retries, _ = checked(real)
    assert status == "dropped" and retries == 2


def test_a_claim_that_names_no_canon_fact_is_not_a_contradiction() -> None:
    vague = ContinuityVerdict(
        contradictions=(Contradiction(claim="the tone feels off", conflicts_with=" "),)
    )
    assert vague.blocking == ()
    assert checked(vague)[0] == "submitted"


def test_the_check_reads_the_earlier_posts() -> None:
    fakes = setup(EMBODIED, plan_about_last_night(), ContinuityVerdict())
    run(EMBODIED, fakes)
    prompt = fakes.llm.prompts(ContinuityVerdict)[0]
    assert "Your earlier posts: [" in prompt and "Past life events:" in prompt


# --- photo posts and plans vary their places and props ---


def test_a_new_plan_and_a_photo_posts_images_do_not_repeat_a_place_or_prop() -> None:
    assert PLAN_VARIETY in PLAN_RULES
    prompt = WriteSpec._photo_prompt(
        plan().model_copy(update={"format": "image"}), EMBODIED
    )
    assert IMAGE_VARIETY in prompt
    assert "food or a drink" not in prompt
