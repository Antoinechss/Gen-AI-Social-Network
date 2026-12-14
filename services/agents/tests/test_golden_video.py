"""The one-off import of the golden video (ops/golden_video.py), with fake ports and
Temporal's time-skipping test server."""

import asyncio
import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path
from uuid import UUID

import pytest
from temporalio.client import Client, WorkflowFailureError
from temporalio.exceptions import WorkflowAlreadyStartedError

from genai_social.admin.signals import TemporalReviewSignaller
from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.ports import MediaImage, WorkflowRef
from genai_social.agents.reasoning.storyline import MAIN_ARC, seed_state
from genai_social.agents.schemas.canon import Contradiction, SideCharacterVerdict
from genai_social.agents.schemas.drafting import PostDraft, TextCritique
from genai_social.agents.schemas.memory import NewRelationship
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.models import ReviewDecision
from genai_social.fakes.story import InMemoryStoryStore
from genai_social.fakes.video_days import InMemoryVideoDays
from genai_social.media.storage import LocalMediaStorage
from genai_social.ops.golden_video import (
    ExistingPost,
    Golden,
    PausedPersonas,
    PostsOf,
    backend_problems,
    load_golden,
    preflight,
    prepare,
    start,
    upload,
    wait_until_submitted,
)
from genai_social.settings import Settings
from tests.fakes import FakeDeps
from tests.helpers import in_temporal, setup, text_critique

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 4)
VIDEO = b"\x00\x00\x00\x18ftypmp42 not really a video"
CAPTION = "Two in the morning is a great time to buy a train ticket."
LIVIA = Persona.model_validate_json(
    (ROOT / "tests" / "fixtures" / "personas" / "livia_explores.json").read_bytes()
)


def golden() -> Golden:
    return load_golden().model_copy(
        update={"sha256": hashlib.sha256(VIDEO).hexdigest()}
    )


def video_file(folder: Path, content: bytes = VIDEO) -> Path:
    file = folder / "golden.mp4"
    file.write_bytes(content)
    return file


def posts(*found: ExistingPost) -> PostsOf:
    async def posts_of(persona_id: UUID) -> Sequence[ExistingPost]:
        return found

    return posts_of


def paused(*personas: UUID) -> PausedPersonas:
    async def paused_ids() -> frozenset[UUID]:
        return frozenset(personas)

    return paused_ids


def livia(*responses: object) -> FakeDeps:
    fakes = setup(
        LIVIA,
        PostDraft(caption=CAPTION, narration="Words the model made up."),
        *responses,
    )
    fakes.media.previews = (MediaImage("image/jpeg", b"a frame"),)
    fakes.deps = replace(
        fakes.deps, story=InMemoryStoryStore(), video_days=InMemoryVideoDays()
    )
    return fakes


def import_and(fakes: FakeDeps, tmp_path: Path, decision: ReviewDecision) -> str:
    """Import the video, send the admin's decision, and return the run's outcome."""
    storage = LocalMediaStorage(tmp_path / "media")

    async def scenario(client: Client, task_queue: str) -> str:
        ctx, _ = await prepare(
            video_file(tmp_path), golden(), LIVIA, fakes.deps, storage, TODAY
        )
        handle = await start(client, ctx, task_queue)
        await wait_until_submitted(handle)
        run_id = (await handle.describe()).run_id

        async def connected() -> Client:
            return client

        # Exactly what the admin tool does with its Approve and Reject buttons.
        await TemporalReviewSignaller(connected).send(
            WorkflowRef(handle.id, run_id), decision
        )
        status = await handle.result()
        with pytest.raises(WorkflowAlreadyStartedError):  # it can't be imported twice
            await start(client, ctx, task_queue)
        return status.outcome

    return in_temporal(fakes, scenario)


def test_the_data_file_is_the_golden_reference() -> None:
    doc = (ROOT.parents[1] / "docs/reference/video-day-golden.md").read_text()
    reference = json.loads(re.findall(r"```json\n(.*?)\n```", doc, re.DOTALL)[1])
    data = load_golden()
    assert data.sha256 in doc and data.media_name in doc
    for name, value in data.spec.items():
        assert value == reference[name], name
    assert data.handle == LIVIA.core.handle
    limits = load_video_limits()
    assert len(str(data.spec["narration_script"]).split()) <= limits.max_words(30)


def test_the_import_reaches_review_and_approval_makes_it_her_first_episode(
    tmp_path: Path,
) -> None:
    fakes = livia()
    assert (
        import_and(fakes, tmp_path, ReviewDecision(decision="approved")) == "approved"
    )

    assert fakes.media.specs == []  # no media was generated
    (request,) = fakes.platform.submitted
    assert request.media_uri == golden().media_uri
    assert (tmp_path / "media" / golden().media_name).read_bytes() == VIDEO
    assert request.caption == CAPTION
    context = fakes.platform.contexts[0]
    assert context is not None and context.spec is not None
    assert context.spec.narration_script == golden().spec["narration_script"]
    # The checks read the words of the video, not what the caption's model wrote.
    critique_prompt = fakes.llm.prompts(TextCritique)[0]
    assert "nobody tells my mum" in critique_prompt
    assert "Words the model made up" not in critique_prompt
    assert fakes.platform.published_posts == [request.request_id]
    assert request.plan.story_link == MAIN_ARC

    story = fakes.deps.story
    assert story is not None
    version = asyncio.run(story.story_state(LIVIA.core.id))
    assert version is not None
    first = seed_state(LIVIA, TODAY)
    assert version.state.outline == first.outline[1:]  # episode 1 is told
    # Claiming today would make her next post of the day a new, paid video.
    assert fakes.deps.video_days is not None
    assert asyncio.run(fakes.deps.video_days.this_week(LIVIA.core.id, TODAY)) == ()


def test_a_rejected_import_does_not_move_the_story(tmp_path: Path) -> None:
    fakes = livia()
    decision = ReviewDecision(decision="rejected", reason="not yet")
    assert import_and(fakes, tmp_path, decision) == "rejected"

    assert fakes.platform.published_posts == []
    assert fakes.public_media.published == []
    story = fakes.deps.story
    assert story is not None
    version = asyncio.run(story.story_state(LIVIA.core.id))
    assert version is not None
    assert version.state.outline == seed_state(LIVIA, TODAY).outline


def test_a_critique_that_asks_for_another_idea_leaves_it_to_the_admin(
    tmp_path: Path,
) -> None:
    fakes = livia(text_critique("replan"))
    assert (
        import_and(fakes, tmp_path, ReviewDecision(decision="approved")) == "approved"
    )
    context = fakes.platform.contexts[0]
    assert context is not None and context.critique is not None
    assert "needs replan" in context.critique.model_dump_json()


def test_a_second_ask_for_a_rewrite_leaves_it_to_the_admin(tmp_path: Path) -> None:
    """The spoken words can't be rewritten: asking again must not lose the import."""
    fakes = livia(text_critique("rewrite"))
    assert (
        import_and(fakes, tmp_path, ReviewDecision(decision="approved")) == "approved"
    )
    assert len(fakes.llm.prompts(TextCritique)) == 2  # one new caption, no more
    context = fakes.platform.contexts[0]
    assert context is not None and context.critique is not None
    assert "needs rewrite" in context.critique.model_dump_json()


def test_a_side_character_difference_in_the_visuals_reaches_the_review(
    tmp_path: Path,
) -> None:
    changed = Contradiction(fact="red hair", claim="dark hair", where="visuals")
    fakes = livia(SideCharacterVerdict(contradictions=(changed,)))
    story = fakes.deps.story
    assert story is not None
    mum = NewRelationship(kind="side_character", key="mum", look="red hair")
    asyncio.run(story.save_relationship(LIVIA.core.id, mum, "test"))

    assert (
        import_and(fakes, tmp_path, ReviewDecision(decision="approved")) == "approved"
    )
    context = fakes.platform.contexts[0]
    assert context is not None and context.critique is not None
    assert "dark hair" in context.critique.model_dump_json()


def test_the_caption_is_written_for_a_video_that_speaks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fakes = livia()

    async def unknown_voice(persona: Persona) -> bool:
        return False  # this database never saw the voice the video was made with

    monkeypatch.setattr(fakes.media, "can_narrate", unknown_voice)
    import_and(fakes, tmp_path, ReviewDecision(decision="approved"))
    assert "This persona has no voice" not in fakes.llm.prompts(PostDraft)[0]


@pytest.mark.parametrize("problem", ["unviewable", "dropped"])
def test_nothing_is_submitted_without_its_checks(tmp_path: Path, problem: str) -> None:
    fakes = livia(*([text_critique("drop")] if problem == "dropped" else []))
    if problem == "unviewable":
        fakes.media.previews = ()
    storage = LocalMediaStorage(tmp_path / "media")

    async def scenario(client: Client, task_queue: str) -> None:
        ctx, _ = await prepare(
            video_file(tmp_path), golden(), LIVIA, fakes.deps, storage, TODAY
        )
        for _attempt in range(2):  # a failed import can be run again
            handle = await start(client, ctx, task_queue)
            with pytest.raises(WorkflowFailureError):
                await wait_until_submitted(handle)

    in_temporal(fakes, scenario)
    assert fakes.platform.submitted == []


def test_preflight_finds_what_is_in_the_way_and_writes_nothing(tmp_path: Path) -> None:
    fakes = livia()
    video = ExistingPost("published", "video", "media://another.mp4")
    mine = ExistingPost("rejected", "video", golden().media_uri)

    def check(
        file: Path,
        *found: ExistingPost,
        anyway: bool = False,
        pauses: PausedPersonas | None = None,
    ) -> str:
        result = asyncio.run(
            preflight(
                file,
                golden(),
                fakes.deps,
                posts(*found),
                pauses or paused(LIVIA.core.id),
                even_with_videos=anyway,
            )
        )
        return " | ".join(result.problems)

    good = video_file(tmp_path)
    assert check(good) == ""
    assert "isn't paused" in check(good, pauses=paused())
    assert "no file" in check(tmp_path / "missing.mp4")
    assert "already has 1 video post" in check(good, video)
    assert check(good, video, anyway=True) == ""
    assert "already imported: that post is rejected" in check(good, mine, anyway=True)
    assert "SHA-256" in check(video_file(tmp_path, VIDEO + b"!"))
    story = fakes.deps.story
    assert story is not None
    assert asyncio.run(story.story_state(LIVIA.core.id)) is None
    assert fakes.llm.calls == []


def test_only_the_golden_bytes_are_uploaded(tmp_path: Path) -> None:
    storage = LocalMediaStorage(tmp_path / "media")
    with pytest.raises(ValueError, match="not the golden video"):
        upload(video_file(tmp_path, VIDEO + b"!"), golden(), storage)
    assert list((tmp_path / "media").iterdir()) == []


def test_apply_needs_real_text_calls_and_the_buckets() -> None:
    found = " ".join(backend_problems(Settings()))
    assert "GENAI_LLM_BACKEND" in found and "GENAI_MEDIA_BACKEND" in found
