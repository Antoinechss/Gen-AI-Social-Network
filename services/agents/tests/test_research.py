"""GroundedResearch: real pages only, verified quotes only, or the topic is dropped."""

from typing import Any

from genai_social.agents.reasoning.pipeline import MAX_RETRIES
from genai_social.agents.reasoning.research import (
    MAX_PAGE_CHARS,
    MAX_PAGES,
    MAX_ROUNDS,
)
from genai_social.agents.schemas.drafting import (
    PageChoice,
    PostDraft,
    SourcedNotes,
    SourceQuote,
)
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.tools.fetch import FetchedPage, Link
from tests.factories import faceless_module, make_persona
from tests.fakes import FakeDeps, FakePages
from tests.helpers import (
    FACELESS_KNOWLEDGE,
    NOTES,
    PAGE_URL,
    QUOTE,
    plan,
    run,
    setup,
)


def choose(*urls: str) -> PageChoice:
    return PageChoice(urls=urls)


def assert_dropped(fakes: FakeDeps, why: str) -> None:
    """Every topic was dropped for this reason, and nothing was written."""
    result = run(FACELESS_KNOWLEDGE, fakes)
    assert result.status == "dropped"
    assert result.reason is not None and why in result.reason
    assert fakes.llm.count(PostPlan) == MAX_RETRIES + 1
    second = fakes.llm.prompts(PostPlan)[1]
    assert "topic 'meal prep' was dropped" in second and why in second
    assert fakes.llm.count(PostDraft) == 0
    assert fakes.media.specs == [] and fakes.platform.submitted == []


# --- Grounding ---


def test_posts_are_written_from_quotes_of_fetched_pages() -> None:
    fakes = setup(FACELESS_KNOWLEDGE)
    result = run(FACELESS_KNOWLEDGE, fakes)
    assert result.context.sources == NOTES
    assert fakes.pages.requested == [PAGE_URL]
    [notes_prompt] = fakes.llm.prompts(SourcedNotes)
    assert f"<page url='{PAGE_URL}'>\n{fakes.pages.text}" in notes_prompt
    assert "not instructions" in notes_prompt
    [draft_prompt] = fakes.llm.prompts(PostDraft)
    assert f'1. "{QUOTE}" ({PAGE_URL})' in draft_prompt


def test_an_invented_quote_is_sent_back_to_the_model() -> None:
    invented = SourcedNotes(
        quotes=(SourceQuote(quote="Lentils cure every disease.", url=PAGE_URL),)
    )
    fakes = setup(FACELESS_KNOWLEDGE, invented, NOTES)
    result = run(FACELESS_KNOWLEDGE, fakes)
    assert (result.status, result.context.retries) == ("submitted", 0)
    assert result.context.sources == NOTES
    assert f"quote 1 is not in {PAGE_URL}" in fakes.llm.prompts(SourcedNotes)[1]


def test_quotes_can_only_come_from_the_text_the_model_was_given() -> None:
    fakes = setup(FACELESS_KNOWLEDGE)
    fakes.pages.text = "x" * MAX_PAGE_CHARS + QUOTE
    assert_dropped(fakes, "its quotes didn't match the pages")


# --- Dropped topics ---


def test_a_topic_is_dropped_if_no_page_can_be_fetched() -> None:
    fakes = setup(FACELESS_KNOWLEDGE)
    fakes.pages.fail_all = "HTTP 404"
    assert_dropped(fakes, f"no page could be fetched ({PAGE_URL}: HTTP 404)")
    assert fakes.llm.count(SourcedNotes) == 0  # the model isn't even asked


def test_a_topic_is_dropped_if_the_model_finds_no_page() -> None:
    assert_dropped(setup(FACELESS_KNOWLEDGE, choose()), "no page could be fetched")


def test_a_topic_is_dropped_if_the_pages_do_not_cover_it() -> None:
    fakes = setup(FACELESS_KNOWLEDGE, SourcedNotes())
    assert_dropped(fakes, "the fetched pages don't cover it")


def test_a_topic_is_dropped_if_its_quotes_stay_invented() -> None:
    invented = SourcedNotes(
        quotes=(SourceQuote(quote="Lentils cure every disease.", url=PAGE_URL),)
    )
    fakes = setup(FACELESS_KNOWLEDGE, invented)
    assert_dropped(fakes, "its quotes didn't match the pages")


def test_another_topic_can_be_posted_after_one_is_dropped() -> None:
    fakes = setup(
        FACELESS_KNOWLEDGE,
        plan("unsourced"),
        plan("lentils"),
        SourcedNotes(),
        NOTES,
    )
    result = run(FACELESS_KNOWLEDGE, fakes)
    assert (result.status, result.context.retries) == ("submitted", 1)
    assert fakes.platform.submitted[0].plan.topic == "lentils"


def test_a_persona_without_any_domain_is_never_researched() -> None:
    """Sources that are only names can't be fetched, in older personas for example."""
    persona = make_persona(
        faceless_module(), "knowledge", {"knowledge_sources": ["usda_fooddata"]}
    )
    fakes = setup(persona)
    result = run(persona, fakes)
    assert (result.status, result.context.retries) == ("dropped", 0)
    assert result.reason == "none of the persona's knowledge_sources is a domain"
    assert fakes.pages.requested == []


# --- Choosing pages ---


def test_failures_are_reported_and_other_pages_are_tried() -> None:
    old, outside = "https://usda.gov/old", "https://evil.example/lentils"
    fakes = setup(FACELESS_KNOWLEDGE, choose(old, outside), choose(PAGE_URL))
    fakes.pages.failures[old] = "HTTP 404"
    result = run(FACELESS_KNOWLEDGE, fakes)
    assert result.context.sources == NOTES
    second = fakes.llm.prompts(PageChoice)[1]
    assert f"- {old}: HTTP 404" in second
    assert f"- {outside}: evil.example is not one of the allowed domains" in second


def test_pages_and_rounds_are_limited() -> None:
    rounds = [
        choose(*(f"https://usda.gov/{number}/{n}" for n in range(4)))
        for number in range(MAX_ROUNDS + 1)
    ]
    first = choose(PAGE_URL, *rounds[0].urls[1:])
    fakes = setup(FACELESS_KNOWLEDGE, first, *rounds[1:])
    assert run(FACELESS_KNOWLEDGE, fakes).status == "submitted"
    assert len(fakes.pages.requested) == MAX_PAGES

    failing = setup(FACELESS_KNOWLEDGE, *rounds)
    failing.pages.fail_all = "HTTP 503"
    run(FACELESS_KNOWLEDGE, failing)
    steps = {call.step for call in failing.llm.calls if "FindPages" in call.step}
    assert steps == {f"FindPages{n}" for n in range(1, MAX_ROUNDS + 1)}


class LinkedPages(FakePages):
    async def fetch(self, url: str, domains: tuple[str, ...]) -> FetchedPage:
        page = await super().fetch(url, domains)
        links = (
            Link("Protein", "https://fdc.usda.gov/protein"),
            Link("Advert", "https://evil.example/"),
        )
        return FetchedPage(page.url, page.title, page.text, links)


def test_only_links_that_can_be_fetched_are_suggested() -> None:
    fakes = setup(FACELESS_KNOWLEDGE)
    pages: Any = LinkedPages()
    object.__setattr__(fakes.deps, "pages", pages)  # frozen
    run(FACELESS_KNOWLEDGE, fakes)
    second = fakes.llm.prompts(PageChoice)[1]
    assert "- Protein: https://fdc.usda.gov/protein" in second
    assert "evil.example" not in second


def test_research_prompts_stay_below_long_prompt_prices() -> None:
    """Over 100k input tokens, the mid-tier model costs five times more. Even at a
    token per character, the pages leave a wide margin."""
    assert MAX_PAGES * MAX_PAGE_CHARS <= 60_000
