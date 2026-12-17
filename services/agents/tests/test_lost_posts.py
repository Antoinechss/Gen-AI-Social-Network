"""A post is not lost to a cover without people or a provider's bad minute (ADR 0053).
Offline."""

from datetime import timedelta

from genai_social.agents.reasoning.drafting_steps import _cover_rule
from genai_social.agents.workflows.post_workflow import PATIENT_RETRY
from tests.helpers import spec


def test_the_critique_is_told_a_cover_without_people_is_fine() -> None:
    assert "nobody in them on purpose" in _cover_rule(
        spec(media_type="image", duration_s=None, narration_script=None, voice=None)
    )
    assert _cover_rule(spec()) == ""


def test_a_model_step_is_tried_again_over_many_minutes() -> None:
    policy, waited = PATIENT_RETRY, timedelta()
    wait = policy.initial_interval
    assert policy.maximum_interval is not None
    for _ in range(policy.maximum_attempts - 1):
        waited += min(wait, policy.maximum_interval)
        wait *= policy.backoff_coefficient
    assert waited > timedelta(minutes=20)
