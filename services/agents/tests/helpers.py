"""Shared builders for pipeline, hook and workflow tests."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment

from genai_social.agents.reasoning.context import (
    PipelineContext,
    PipelineResult,
)
from genai_social.agents.reasoning.pipeline import (
    build_pipeline,
    run_pipeline,
)
from genai_social.agents.reasoning.ports import MediaImage
from genai_social.agents.reasoning.storyline import open_season, seed_state
from genai_social.agents.schemas.canon import (
    CanonExtraction,
    CanonVerdict,
    ExtractionConflicts,
    FactsNow,
    PlanCanonVerdict,
    ReplyCanonVerdict,
    SideCharacterVerdict,
)
from genai_social.agents.schemas.drafting import (
    Carousel3,
    Carousel4,
    CharacterInspection,
    ClaimCheck,
    FactCheck,
    MediaCheck,
    MediaCritique,
    MediaInspection,
    PageChoice,
    PhotoSpec,
    PostDraft,
    ShotDraft,
    SourcedNotes,
    SourceQuote,
    TextCritique,
    VisualSpec,
)
from genai_social.agents.schemas.engagement import ReplyRecord
from genai_social.agents.schemas.loop import (
    Comment,
    ContinuityVerdict,
    Contradiction,
    CritiqueResult,
    Fact,
    GenerationSpec,
    Observation,
    PostPlan,
    Reflection,
    ResearchNotes,
    Verdict,
)
from genai_social.agents.schemas.memory import (
    Ambition,
    CastDraft,
    SeasonDraft,
    StoryState,
    TurnDraft,
)
from genai_social.agents.schemas.persona import Cadence, Persona
from genai_social.agents.workflows.schedules import schedule_ids
from genai_social.agents.workflows.worker import build_worker
from tests.factories import (
    KNOWLEDGE,
    VOICE,
    embodied_module,
    make_persona,
)
from tests.fakes import FakeDeps, FakeLLM, FakeMedia, FakeMemory
from tests.timing import wait_until

POST_ID = uuid4()

SCORES = {"quality": 0.8, "persona_fit": 0.9, "plan_adherence": 0.8}

OBSERVATION = Observation(
    recent_posts=(),
    top_comments=(),
    trending_topics=("air fryer",),
    observed_at=datetime(2026, 11, 27, tzinfo=UTC),
)
REFLECTION = Reflection(insights=("budget angles perform best",))
RESEARCH = ResearchNotes(
    facts=(Fact(claim="Lentils have ~9g protein per 100g", source="usda_fooddata"),)
)
PASS = Verdict(passed=True)


def plan(topic: str = "meal prep") -> PostPlan:
    return PostPlan(
        format="video",
        topic=topic,
        angle="five lunches under 20 euros",
        hook="A week of lunches for less than one takeaway.",
        caption_draft="Five lunches, one hour, under 20 euros.",
        hashtags=("#mealprep",),
        rationale="Budget content performed best.",
        looking_back="Nothing in particular.",
        kind="good",
        mood="calm",
        place="the kitchen",
        ending="calm",
        event="surprise",
        change="Lunch is ready before anyone asked.",
        open_question="Who eats the fifth box?",
    )


SEASON = SeasonDraft(
    ambitions=(
        Ambition(area="work", want="Run the kitchen upstairs.", cost="The lease."),
        Ambition(area="people", want="Ines back at your table.", cost="Your friend."),
        Ambition(area="city", want="Be known on your street.", cost="Your place."),
    ),
    title="The empty flat",
    goal="Get the keys of the empty flat upstairs before Marta does.",
    obstacle="Marta wants it for her brother and knows the owner.",
    stakes="You lose the only place you can afford near the school.",
    second="Make Ines talk to you again after the concert.",
    topic="empty flat",
    cast=(
        CastDraft(name="Marta", link="a neighbour", want="the flat", flaw="gossips"),
        CastDraft(name="Rui", link="the owner", want="no trouble", flaw="lies"),
    ),
    turns=(
        TurnDraft(what="Marta tells everyone you can't pay.", event="conflict"),
        TurnDraft(what="Rui gives you the wrong keys.", event="comedy"),
        TurnDraft(what="You sign for half of it.", event="win"),
    ),
    episodes=("Rui asks for a favour on the stairs", "Marta borrows your ladder"),
)


def season_state(persona: Persona, day: date = date(2026, 12, 2)) -> StoryState:
    """A story whose first season has just been written."""
    return open_season(seed_state(persona), SEASON, day)


def spec(**overrides: Any) -> GenerationSpec:
    data: dict[str, Any] = {
        "media_type": "video",
        "prompt": "top-down shot of lunch boxes being filled",
        "duration_s": 15,
        "voice": {**VOICE, "voice_id": "llm-picked-voice"},
        "narration_script": "Here's a week of lunches.",
    }
    return GenerationSpec.model_validate(data | overrides)


def critique(action: str) -> CritiqueResult:
    passed = action == "publish"
    issues = () if passed else (f"needs {action}",)
    return CritiqueResult.model_validate(
        {"passed": passed, "scores": SCORES, "issues": issues, "action": action}
    )


PAGE_URL = "https://www.usda.gov/lentils"
PAGE_CHOICE = PageChoice(urls=(PAGE_URL,))  # repeated, so one round of fetching
QUOTE = "Cooked lentils provide about 9 grams of protein per 100 grams."
NOTES = SourcedNotes(quotes=(SourceQuote(quote=QUOTE, url=PAGE_URL),))
DRAFT = PostDraft(
    caption="I checked: lentils have about 9 grams of protein per 100 grams."
)
SPOKEN_LINE = (
    "Lentils: about 9 grams of protein per 100 grams. I had no idea, so I cooked a whole "
    "pot tonight and weighed every portion on the kitchen scale. My friends laughed at me, "
    "but the numbers held up every single time. Now I want to know what else I got wrong, "
    "and you are going to help me find out."
)
"""A post video's monologue runs to the end (ADR 0079): 51 to 67 words."""


FILLER = (
    "I kept thinking about it all the way home, because everyone around me had an opinion and nobody agreed with anyone else.",
    "Tomorrow I will try again, and this time I will be ready for whatever comes, so tell me what you would do.",
    "It sounds small, but it changed how I see the whole week, and I am still laughing about it now.",
)


def monologue(start: str, at_least: int = 51) -> str:
    """`start`, then whole sentences of filler until it runs to the end of a 25 s video
    (ADR 0079: 51 to 67 words)."""
    text, more = start, iter(FILLER)
    while len(text.split()) < at_least:
        text += " " + next(more)
    return text


def spoken(count: int) -> str:
    """A narration of exactly `count` words that passes the script check: whole sentences of at
    most 18 words each (so 5 sentences are enough for 90 words), none of one or two words."""
    sentences, left = [], count
    while left > 0:
        size = min(18, left)
        if 0 < left - size < 3:  # never leave a sentence of one or two words
            size = left - 3
        sentences.append(" ".join(["I", *["really"] * (size - 3), "did", "it"]) + ".")
        left -= size
    return " ".join(sentences)


IMAGE = MediaImage("image/png", b"not really a png")
VISUAL = VisualSpec(
    prompt="top-down shot of lunch boxes being filled",
    shots=tuple(
        ShotDraft(prompt=f"shot {n}", duration_s=4 if n == 8 else 3)
        for n in range(1, 9)
    ),
)
"""Images ignore the shots."""


def fact_check(problem: str | None = None) -> FactCheck:
    check = (
        ClaimCheck(claim="9g of protein", supported=False, problem=problem)
        if problem
        else ClaimCheck(claim="9g of protein", supported=True, quote_numbers=(1,))
    )
    return FactCheck(claims=(check,))


def text_critique(action: str = "accept") -> TextCritique:
    passed = action == "accept"
    return TextCritique.model_validate(
        {
            "passed": passed,
            "persona_fit": 0.9,
            "plan_adherence": 0.8,
            "issues": () if passed else (f"needs {action}",),
            "action": action,
        }
    )


def media_inspection(*, images: int = 1, failed: Sequence[str] = ()) -> MediaInspection:
    """What the model answers; `failed` names the checks that fail."""
    checks = (
        *("no_nudity", "no_real_brand_logos", "no_gore"),
        *("everyone_looks_adult", "no_harmful_text"),
    )
    return MediaInspection.model_validate(
        {
            name: MediaCheck(evidence="seen", passed=name not in failed)
            for name in checks
        }
        | {
            "images": ("a cook in a kitchen",) * images,
            "quality": 0.7,
            "spec_adherence": 0.6,
        }
    )


def character_inspection(
    *, images: int = 1, failed: Sequence[str] = ()
) -> CharacterInspection:
    """The same with reference images, and their two notes."""
    common = media_inspection(images=images, failed=failed)
    return CharacterInspection.model_validate(
        common.model_dump()
        | {
            name: MediaCheck(evidence="seen", passed=name not in failed)
            for name in ("no_real_person_likeness", "matches_references")
        }
    )


def media_critique() -> MediaCritique:
    """What is stored."""
    return media_inspection().critique


def photo_answer(kind: type[PhotoSpec], *images: tuple[str, str]) -> PhotoSpec:
    """The model's photo post: (prompt, alt text) per image, else placeholders."""
    names = [n for n in kind.model_fields if n.startswith("image_")]
    given = list(images) or [(f"{n} of the lunches", f"{n}.") for n in names]
    return kind.model_validate(
        {
            name: {"prompt": prompt, "alt_text": alt}
            for name, (prompt, alt) in zip(names, given, strict=True)
        }
    )


NEW_STEP_ANSWERS = (
    photo_answer(PhotoSpec),
    photo_answer(Carousel3),
    photo_answer(Carousel4),
    ContinuityVerdict(),
    CanonVerdict(),
    PlanCanonVerdict(),
    FactsNow(),
    SEASON,
    SideCharacterVerdict(),
    ReplyCanonVerdict(),
    CanonExtraction(),
    ExtractionConflicts(),
    PAGE_CHOICE,
    NOTES,
    DRAFT,
    fact_check(),
    VISUAL,
    text_critique(),
    media_inspection(),
    character_inspection(),
)


def fail(issue: str) -> Verdict:
    return Verdict(passed=False, issues=(issue,))


def contradiction(claim: str) -> ContinuityVerdict:
    """A continuity check that finds a contradiction with the canon."""
    return ContinuityVerdict(
        contradictions=(Contradiction(claim=claim, conflicts_with="the backstory"),)
    )


def setup(
    persona: Persona,
    *responses: Any,
    memory: FakeMemory | None = None,
    media: FakeMedia | None = None,
    likes: bool = False,
) -> FakeDeps:
    """Fakes with a passing default script; `responses` override per output type. `likes`
    lets what people liked steer the plan (off by default, ADR 0055)."""
    llm = FakeLLM(
        [
            *(REFLECTION, plan(), spec(), critique("publish"), RESEARCH, PASS),
            *NEW_STEP_ANSWERS,
        ]
    )
    llm.script(*responses)
    if not any(isinstance(r, PostDraft) for r in responses):
        # A character's video is spoken: the plan's spoken line is never dropped.
        llm.script(DRAFT.model_copy(update={"narration": SPOKEN_LINE}))
    return FakeDeps(llm, OBSERVATION, memory or FakeMemory(), persona, media, likes)


def run(
    persona: Persona, fakes: FakeDeps, *, checks_before_media: bool = True
) -> PipelineResult:
    steps = build_pipeline(persona, fakes.deps, checks_before_media=checks_before_media)
    return asyncio.run(run_pipeline(steps, PipelineContext(persona=persona)))


EMBODIED = make_persona(embodied_module())
OTHER_CHARACTER = make_persona(embodied_module())
THIRD_CHARACTER = make_persona(embodied_module(), content_mode="creative")
"""Three personas with their own ids, for tests that need several."""
EMBODIED_KNOWLEDGE = make_persona(
    embodied_module(), content_mode="knowledge", knowledge=KNOWLEDGE
)
OTHER_KNOWLEDGE = make_persona(
    embodied_module(), content_mode="knowledge", knowledge=KNOWLEDGE
)


# --- Engagement / Temporal helpers ---


def human_comment(
    text: str = "Love this!",
    likes: int = 0,
    minutes_ago: float = 10,
    agent: bool = False,
) -> Comment:
    return Comment(
        comment_id=uuid4(),
        post_id=POST_ID,
        author_handle="some_agent" if agent else "hungry_human",
        author_is_agent=agent,
        text=text,
        likes=likes,
        created_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
    )


def reply_record(text: str = "Thanks!", hours_ago: float = 1) -> ReplyRecord:
    return ReplyRecord(
        reply_id=uuid4(),
        comment_id=uuid4(),
        post_id=POST_ID,
        text=text,
        replied_at=datetime.now(UTC) - timedelta(hours=hours_ago),
    )


def in_temporal[T](
    fakes: FakeDeps, scenario: Callable[[Client, str], Awaitable[T]]
) -> T:
    """Run `scenario(client, task_queue)` on a time-skipping server with a worker."""

    async def main() -> T:
        env = await WorkflowEnvironment.start_time_skipping(
            data_converter=pydantic_data_converter
        )
        async with env:
            task_queue = f"agents-test-{uuid4()}"
            async with build_worker(env.client, fakes.deps, task_queue=task_queue):
                return await scenario(env.client, task_queue)

    return asyncio.run(main())


# --- Schedules / dev server helpers ---


def persona_with(
    handle: str = "nova_chef",
    window: tuple[int, int] = (8, 20),
    posts: int = 3,
    status: str = "active",
) -> Persona:
    core = OTHER_CHARACTER.core.model_copy(
        update={
            "handle": handle,
            "status": status,
            "posting_cadence": Cadence(posts_per_day=posts, active_hours_utc=window),
        }
    )
    return OTHER_CHARACTER.model_copy(update={"core": core})


def on_dev_server(scenario: Callable[[Client], Awaitable[Any]]) -> Any:
    async def main() -> Any:
        env = await WorkflowEnvironment.start_local(
            data_converter=pydantic_data_converter
        )
        async with env:
            return await scenario(env.client)

    return asyncio.run(main())


async def paused_states(client: Client, handle: str) -> list[bool]:
    return [
        (await client.get_schedule_handle(i).describe()).schedule.state.paused
        for i in schedule_ids(handle)
    ]


async def wait_listed(client: Client, ids: set[str]) -> None:
    """Schedule listing goes through visibility, which is eventually consistent,
    so there's no event to wait on: poll with a generous, scalable timeout."""

    async def all_listed() -> bool:
        return ids <= {s.id async for s in await client.list_schedules()}

    await wait_until(all_listed, f"schedules to be listed: {sorted(ids)}")
