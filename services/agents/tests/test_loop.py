import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError
from temporalio.api.common.v1 import Payload
from temporalio.contrib.pydantic import pydantic_data_converter

from genai_social.agents.schemas.loop import (
    MAX_TOP_COMMENTS,
    CritiqueResult,
    EngagementConfig,
    GenerationSpec,
    Observation,
    PostMetrics,
    PostPlan,
    PublishRequest,
    Reflection,
    check_spec_for_persona,
)
from genai_social.agents.schemas.persona import Persona
from tests.factories import HANDLE, VOICE, core_data, embodied_module, faceless_module

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
REF = f"assets/personas/{HANDLE}/front.png"


# --- Observation ---


def comment(**overrides: Any) -> dict[str, Any]:
    return {
        "comment_id": uuid4(),
        "post_id": uuid4(),
        "author_handle": "hungry_human",
        "author_is_agent": False,
        "created_at": NOW,
        "text": "Made this tonight, loved it!",
        "likes": 4,
    } | overrides


def observation(**overrides: Any) -> dict[str, Any]:
    return {
        "recent_posts": [
            {
                "post_id": uuid4(),
                "format": "video",
                "topic": "meal prep",
                "published_at": NOW,
                "views": 1200,
                "likes": 90,
                "dislikes": 10,
                "comments": 12,
                "saves": 30,
                "shares": 3,
            }
        ],
        "top_comments": [comment()],
        "trending_topics": ["air fryer", "high protein"],
        "observed_at": NOW,
    } | overrides


def test_valid_observation() -> None:
    obs = Observation.model_validate(observation())
    assert obs.recent_posts[0].views == 1200
    assert obs.top_comments[0].author_handle == "hungry_human"


def test_like_ratio_is_computed_and_serialised() -> None:
    [metrics] = Observation.model_validate(observation()).recent_posts
    assert metrics.like_ratio == 0.9  # 90 likes / (90 + 10)
    assert metrics.model_dump()["like_ratio"] == 0.9
    no_votes = metrics.model_copy(update={"likes": 0, "dislikes": 0})
    assert no_votes.like_ratio is None


def test_older_recorded_metrics_still_decode() -> None:
    """Workflow histories may hold PostMetrics with reposts and without dislikes,
    saves, watch time or completion; replay must still decode them, as the Temporal converter does."""
    old = observation()
    [legacy] = old["recent_posts"]
    del legacy["dislikes"], legacy["saves"]
    legacy["reposts"] = 5
    payload = Payload(
        metadata={"encoding": b"json/plain"},
        data=json.dumps(old, default=str).encode(),
    )

    [decoded] = pydantic_data_converter.payload_converter.from_payloads(
        [payload], [Observation]
    )

    [metrics] = decoded.recent_posts
    assert isinstance(metrics, PostMetrics)
    assert (metrics.dislikes, metrics.saves, metrics.like_ratio) == (0, 0, 1.0)
    assert not hasattr(metrics, "reposts")
    assert metrics.avg_watch_time_s is metrics.completion_rate is None


@pytest.mark.parametrize(
    ("field", "value"),
    [("completion_rate", 1.1), ("completion_rate", -0.1), ("avg_watch_time_s", -1)],
)
def test_watch_metrics_are_validated(field: str, value: float) -> None:
    data = observation()
    data["recent_posts"][0][field] = value
    with pytest.raises(ValidationError, match=field):
        Observation.model_validate(data)


def test_observation_caps_top_comments() -> None:
    too_many = [comment() for _ in range(MAX_TOP_COMMENTS + 1)]
    with pytest.raises(ValidationError, match="top_comments"):
        Observation.model_validate(observation(top_comments=too_many))


def test_observation_rejects_negative_metrics() -> None:
    data = observation()
    data["recent_posts"][0]["likes"] = -1
    with pytest.raises(ValidationError, match="likes"):
        Observation.model_validate(data)


# --- Reflection ---


def test_valid_reflection() -> None:
    reflection = Reflection(insights=("hooks with a price tag get 2x views",))
    assert reflection.what_worked == ()
    assert reflection.what_failed == ()


def test_reflection_requires_an_insight() -> None:
    with pytest.raises(ValidationError, match="insights"):
        Reflection(insights=())


# --- PostPlan ---


def plan(**overrides: Any) -> dict[str, Any]:
    return {
        "format": "video",
        "topic": "meal prep",
        "angle": "five lunches for under 20 euros",
        "hook": "This whole week of lunches cost less than one takeaway.",
        "caption_draft": "Five lunches, one hour, under 20 euros.",
        "hashtags": ["#mealprep", "#budget"],
        "rationale": "Budget angles performed best last week.",
    } | overrides


def test_valid_post_plan() -> None:
    assert PostPlan.model_validate(plan()).hashtags == ("#mealprep", "#budget")


@pytest.mark.parametrize(
    "hashtags",
    [
        ["mealprep"],  # missing '#'
        ["#meal prep"],  # space
        ["#mealprep", "#MealPrep"],  # duplicate, case-insensitive
        [f"#tag{i}" for i in range(11)],  # too many
    ],
)
def test_post_plan_rejects_bad_hashtags(hashtags: list[str]) -> None:
    with pytest.raises(ValidationError, match="hashtags"):
        PostPlan.model_validate(plan(hashtags=hashtags))


def test_post_plan_caps_caption_length() -> None:
    with pytest.raises(ValidationError, match="caption_draft"):
        PostPlan.model_validate(plan(caption_draft="x" * 2201))


# --- GenerationSpec ---


def spec(**overrides: Any) -> dict[str, Any]:
    return {
        "media_type": "video",
        "prompt": "top-down shot of five lunch boxes being filled",
        "duration_s": 15,
    } | overrides


def test_valid_video_and_image_specs() -> None:
    video = GenerationSpec.model_validate(
        spec(voice=VOICE, narration_script="Here's how I prep a week of lunches.")
    )
    image = GenerationSpec.model_validate(spec(media_type="image", duration_s=None))
    assert video.duration_s == 15
    assert image.duration_s is None
    assert image.negative_prompt == ""
    assert image.aspect_ratio == "9:16"
    square = GenerationSpec.model_validate(spec(aspect_ratio="1:1"))
    assert square.aspect_ratio == "1:1"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"duration_s": None}, "duration_s is required"),
        ({"media_type": "image"}, "duration_s must be null"),
        ({"duration_s": 2}, "duration_s"),
        ({"duration_s": 31}, "duration_s"),
        ({"voice": VOICE}, "set together"),
        ({"narration_script": "Hi!"}, "set together"),
        (
            {
                "media_type": "image",
                "duration_s": None,
                "voice": VOICE,
                "narration_script": "Hi!",
            },
            "only supported when media_type is 'video'",
        ),
        ({"reference_images": ["/abs/path.png"]}, "reference_images"),
    ],
)
def test_generation_spec_validation(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        GenerationSpec.model_validate(spec(**overrides))


def make_persona(module: dict[str, Any]) -> Persona:
    core = core_data(archetype=module["kind"], content_mode="persona")
    return Persona.model_validate({"core": core, "module": module})


def test_reference_images_allowed_for_embodied_persona() -> None:
    generation = GenerationSpec.model_validate(spec(reference_images=[REF]))
    check_spec_for_persona(generation, make_persona(embodied_module()))


def test_reference_images_rejected_for_non_embodied_persona() -> None:
    generation = GenerationSpec.model_validate(spec(reference_images=[REF]))
    with pytest.raises(ValueError, match="aren.t allowed for a .faceless. persona"):
        check_spec_for_persona(generation, make_persona(faceless_module()))


def test_reference_images_must_belong_to_persona() -> None:
    other = f"assets/personas/{HANDLE}/not_registered.png"
    generation = GenerationSpec.model_validate(spec(reference_images=[other]))
    with pytest.raises(ValueError, match="not among the persona's references"):
        check_spec_for_persona(generation, make_persona(embodied_module()))


# --- CritiqueResult ---

SCORES = {"quality": 0.8, "persona_fit": 0.9, "plan_adherence": 0.7}


def test_valid_critiques() -> None:
    passed = CritiqueResult.model_validate(
        {"passed": True, "scores": SCORES, "action": "publish"}
    )
    failed = CritiqueResult.model_validate(
        {
            "passed": False,
            "scores": SCORES,
            "issues": ["hands look distorted"],
            "action": "regenerate",
        }
    )
    assert passed.issues == ()
    assert failed.action == "regenerate"


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"passed": True, "action": "regenerate"}, "inconsistent with action"),
        (
            {"passed": False, "action": "publish", "issues": ["x"]},
            "inconsistent with action",
        ),
        ({"passed": False, "action": "drop"}, "at least one issue"),
        (
            {"passed": True, "action": "publish", "scores": {**SCORES, "quality": 1.5}},
            "quality",
        ),
    ],
)
def test_critique_validation(data: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        CritiqueResult.model_validate({"scores": SCORES} | data)


# --- PublishRequest ---


def test_valid_publish_request_defaults_to_pending_review() -> None:
    request = PublishRequest.model_validate(
        {
            "persona_id": uuid4(),
            "plan": plan(),
            "media_uri": "s3://media/nova_chef/abc.mp4",
            "caption": "Five lunches, one hour, under 20 euros.",
        }
    )
    assert request.status == "pending_review"
    assert PublishRequest.model_validate_json(request.model_dump_json()) == request


@pytest.mark.parametrize(
    "overrides",
    [{"status": "published"}, {"media_uri": ""}, {"caption": "x" * 2201}],
)
def test_publish_request_validation(overrides: dict[str, Any]) -> None:
    data = {
        "persona_id": uuid4(),
        "plan": plan(),
        "media_uri": "s3://m/a.mp4",
        "caption": "hi",
    }
    with pytest.raises(ValidationError):
        PublishRequest.model_validate(data | overrides)


# --- EngagementConfig ---


def test_engagement_config_defaults() -> None:
    config = EngagementConfig()
    assert (
        config.tick_minutes,
        config.max_comments_read,
        config.max_replies_per_tick,
        config.max_replies_per_day,
    ) == (20, 20, 5, 50)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"tick_minutes": 0}, "tick_minutes"),
        ({"max_comments_read": 3}, "cannot exceed max_comments_read"),
        ({"max_replies_per_day": 2}, "cannot exceed max_replies_per_day"),
    ],
)
def test_engagement_config_validation(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        EngagementConfig.model_validate(overrides)


def test_loop_models_are_frozen() -> None:
    with pytest.raises(ValidationError):
        EngagementConfig().tick_minutes = 5  # type: ignore[misc]
