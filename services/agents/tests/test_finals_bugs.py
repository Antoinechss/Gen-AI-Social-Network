"""The bugs the owner found reading the storyline finals (#576)."""

import asyncio
from datetime import timedelta
from uuid import uuid4

from genai_social.agents.reasoning.drafting_steps import INVENTED_PEOPLE
from genai_social.agents.reasoning.names import clashes, handle_names
from genai_social.agents.reasoning.reply_checks import looped_line, variety_problem
from genai_social.agents.schemas.drafting import TextCritique
from genai_social.agents.schemas.loop import Comment, PostMetrics, PostPlan
from genai_social.agents.workflows.engagement_activities import EngagementActivities
from tests.helpers import EMBODIED, OBSERVATION, plan, run, setup
from tests.test_improvised import NOW, improvised, run_post


def test_the_text_critique_knows_the_people_of_a_story_are_invented() -> None:
    fakes = setup(EMBODIED)
    assert run(EMBODIED, fakes).status == "submitted"
    [prompt] = fakes.llm.prompts(TextCritique)
    assert INVENTED_PEOPLE in prompt and "never a privacy problem" in prompt


def metrics(format: str) -> PostMetrics:
    return PostMetrics(
        post_id=uuid4(),
        format=format,  # type: ignore[arg-type]
        topic="the diner",
        published_at=NOW,
        views=10,
        likes=1,
        comments=1,
        shares=0,
    )


def test_a_reply_knows_whether_its_post_is_a_video() -> None:
    video, photo = metrics("video"), metrics("image")
    fakes = setup(EMBODIED)
    fakes.platform.observation = OBSERVATION.model_copy(
        update={"recent_posts": (video, photo)}
    )
    acts = EngagementActivities(fakes.deps)
    pid = EMBODIED.core.id
    said = asyncio.run(acts._kind_of(pid, video.post_id))
    assert said.startswith("Your post is a video")
    assert "no video" in asyncio.run(acts._kind_of(pid, photo.post_id))
    assert asyncio.run(acts._kind_of(pid, uuid4())) == ""


def test_a_line_said_again_and_again_in_replies_is_refused() -> None:
    recent = [
        "Still across the street, Marc. Nothing yet.",
        "Lou, still across the street, so who knows.",
    ]
    assert looped_line("Still across the street, sadly.", recent) == (
        "still across the street"
    )
    problem = variety_problem("Ha, still across the street!", recent)
    assert problem and "keep saying 'still across the street'" in problem
    assert looped_line("Still across the street.", recent[:1]) is None  # said once
    assert (
        looped_line("I am not sure yet", ["I am not sure yet"] * 3) is None
    )  # no real words


def test_a_new_person_never_has_a_commenters_or_a_genials_name() -> None:
    assert handle_names("lou.loves") == {"lou", "loves"}
    assert handle_names("xx_dunno_xx") == {"dunno"}
    taken = frozenset({"lou", "ray", "malo"})
    assert clashes(("Lou", "Ray the super", "Ines"), taken, ()) == ["Lou", "Ray"]
    assert clashes(("Lou",), taken, ("Lou Martin",)) == []  # known: keeps the name


def test_a_plan_with_a_commenters_name_is_made_again() -> None:
    lou = plan("the fishing line").model_copy(update={"people": ("Lou",)})
    fakes, _ = improvised(lou, plan("the fishing rod"))
    fakes.platform.comments.append(
        Comment(
            comment_id=uuid4(),
            post_id=uuid4(),
            author_handle="lou.loves",
            author_is_agent=False,
            text="So good!",
            likes=0,
            created_at=NOW - timedelta(days=1),
        )
    )
    run_post(fakes)
    prompts = fakes.llm.prompts(PostPlan)
    assert len(prompts) == 2
    assert (
        "Lou is already the name of a genial, of someone in another genial"
        in prompts[1]
    )
