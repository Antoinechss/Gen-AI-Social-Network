"""Import the golden video (docs/reference/video-day-golden.md) as Livia's first video
post, once: `python -m genai_social.ops.golden_video FILE [--apply]`.

Without --apply nothing is written, uploaded or paid for: it only says what it found and
what it would do. With it, the file goes to the private bucket and an
ImportedPostWorkflow drafts the caption, checks it, critiques the video and sends the
post to the admin review. No media is generated. See docs/runbooks/golden-video.md.
"""

import argparse
import asyncio
import hashlib
import shutil
import sys
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from temporalio.client import (
    Client,
    WorkflowExecutionStatus,
    WorkflowFailureError,
    WorkflowHandle,
)
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.reasoning.storyline import MAIN_ARC, seed_state
from genai_social.agents.schemas.drafting import PostDraft
from genai_social.agents.schemas.loop import GenerationSpec, PostPlan
from genai_social.agents.schemas.memory import StoryState
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.common import TASK_QUEUE
from genai_social.agents.workflows.imported_post_workflow import ImportedPostWorkflow
from genai_social.agents.workflows.models import PostStatus
from genai_social.container import build_storage, open_deps
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.pauses import paused_personas
from genai_social.db.platform_tables import PostRow
from genai_social.media.storage import SCHEME, MediaStorage, extension_of
from genai_social.settings import BackendNotReady, Settings, get_settings
from genai_social.temporal_client import connect

GOLDEN_PATH = Path(__file__).resolve().parents[3] / "config" / "golden_video.json"
WORDS_ARE_FINAL = (
    "The video is already made and the words spoken in it can't change: keep the "
    "narration word for word, and write the best caption for it."
)
PAID_CALLS = (
    "the caption (DraftText, mid)",
    "the canon checks, if there is canon or a side character is named (frontier)",
    "the text critique (mid)",
    "the media critique of the video's frames (frontier)",
    (
        "after approval: canon extraction (mid) and, with older canon, a conflict "
        "check (frontier)"
    ),
    "again for any step a failed check sends back, twice at most",
)
SUBMIT_TIMEOUT_S = 15 * 60
POLL_S = 2.0
EXIT_FAILED = 1
EXIT_USAGE = 2


class Golden(BaseModel):
    """config/golden_video.json: which file, whose, and what it shows and says."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    handle: str
    sha256: str
    media_name: str
    plan: PostPlan
    spec: dict[str, str | float]
    """The generation spec it was made from, without the persona's files and voice."""

    @property
    def media_uri(self) -> str:
        return f"{SCHEME}{self.media_name}"


def load_golden(path: Path = GOLDEN_PATH) -> Golden:
    return Golden.model_validate_json(path.read_bytes())


@dataclass(frozen=True)
class ExistingPost:
    status: str
    format: str
    media_uri: str


PostsOf = Callable[[UUID], Awaitable[Sequence[ExistingPost]]]
PausedPersonas = Callable[[], Awaitable[frozenset[UUID]]]


def posts_in(sessions: Sessions) -> PostsOf:
    async def posts_of(persona_id: UUID) -> Sequence[ExistingPost]:
        query = select(PostRow.status, PostRow.format, PostRow.media_uri).where(
            PostRow.persona_id == persona_id
        )
        async with sessions() as session:
            rows = (await session.execute(query)).all()
        return [ExistingPost(*row) for row in rows]

    return posts_of


def backend_problems(settings: Settings) -> list[str]:
    """What --apply needs: a real caption and critique, and the server's storage."""
    problems = []
    if settings.llm_backend == "fake":
        problems.append("GENAI_LLM_BACKEND is fake: the caption would be canned")
    if settings.media_backend == "fake":
        problems.append("GENAI_MEDIA_BACKEND is fake: the video couldn't be critiqued")
    if settings.media_storage == "local":
        problems.append("media storage is a local folder, not the buckets")
    return problems


def file_problem(file: Path, golden: Golden) -> str | None:
    if not file.is_file():
        return f"no file at {file}"
    try:
        with file.open("rb") as content:
            found = hashlib.file_digest(content, "sha256").hexdigest()
    except OSError as exc:
        return f"can't read {file}: {exc.strerror}"
    if found != golden.sha256:
        return f"not the golden video: its SHA-256 is {found}"
    if extension_of(file) != "mp4":
        return "not an mp4"
    return None


@dataclass(frozen=True)
class Preflight:
    persona: Persona | None
    problems: tuple[str, ...]
    notes: tuple[str, ...]


async def preflight(
    file: Path,
    golden: Golden,
    deps: PipelineDeps,
    posts_of: PostsOf,
    paused: PausedPersonas,
    *,
    even_with_videos: bool = False,
) -> Preflight:
    """Reads only."""
    problems = [p for p in (file_problem(file, golden),) if p]
    notes: list[str] = []
    personas = await deps.personas.all()
    persona = next((p for p in personas if p.core.handle == golden.handle), None)
    if persona is None:
        problems.append(f"there is no persona @{golden.handle}")
        return Preflight(None, tuple(problems), ())
    if persona.module.voice is None:
        problems.append(f"@{golden.handle} has no voice")
    if persona.core.id not in await paused():
        problems.append(
            f"@{golden.handle} isn't paused: pause it in the admin until the review "
            "is decided, or a scheduled post could tell the same episode, paid"
        )
    posts = await posts_of(persona.core.id)
    imported = [p for p in posts if p.media_uri == golden.media_uri]
    if imported:
        problems.append(f"already imported: that post is {imported[0].status}")
    videos = [
        p
        for p in posts
        if p.format == "video"
        and p.status in ("pending_review", "published")
        and p.media_uri != golden.media_uri
    ]
    if videos:
        found = f"@{golden.handle} already has {len(videos)} video post(s)"
        if even_with_videos:
            notes.append(found)
        else:
            problems.append(f"{found}: pass --even-with-videos to import anyway")
    notes.append(f"posts so far, whatever their state: {len(posts)}")
    if deps.story is not None:
        version = await deps.story.story_state(persona.core.id)
        if version is None:
            notes.append("no story yet: its first state would be made from the persona")
        elif _story_link(version.state, persona) is None:
            notes.append(
                "her story's next idea isn't the first starter idea: publishing this "
                "post won't move the outline"
            )
    return Preflight(persona, tuple(problems), tuple(notes))


def _story_link(state: StoryState, persona: Persona) -> str | None:
    """The video is the first starter idea (packing to leave). Only if that's still next
    does publishing it take it off the outline."""
    ideas = persona.core.starter_post_ideas
    if not state.outline or not ideas:
        return None
    return MAIN_ARC if state.outline[0].idea == str(ideas[0]) else None


def build_context(
    golden: Golden, persona: Persona, story_link: str | None
) -> PipelineContext:
    voice = persona.module.voice
    if voice is None:
        raise ValueError(f"@{persona.core.handle} has no voice")
    spec = GenerationSpec.model_validate(
        golden.spec
        | {
            "reference_images": persona.module.reference_images[:5],
            "voice": voice.model_dump(),
        }
    )
    ideas = persona.core.starter_post_ideas
    idea = str(ideas[0]) if story_link and ideas else ""
    plan = golden.plan.model_copy(
        update={"story_link": story_link, "outline_idea": idea}
    )
    return PipelineContext(
        persona=persona,
        plan=plan,
        spec=spec,
        draft=PostDraft(
            caption=plan.caption_draft,
            narration=spec.narration_script,
            duration_s=spec.duration_s,
        ),
        media_uri=golden.media_uri,
        feedback=(WORDS_ARE_FINAL,),
    )


def upload(file: Path, golden: Golden, storage: MediaStorage) -> str:
    """Into the private bucket only: publishing it is what approval does. Safe to
    repeat."""
    with storage.incoming() as incoming:
        shutil.copyfile(file, incoming)
        problem = file_problem(incoming, golden)  # what was copied, not what was there
        if problem:
            raise ValueError(problem)
        return storage.save(incoming, golden.media_name)


async def prepare(
    file: Path,
    golden: Golden,
    persona: Persona,
    deps: PipelineDeps,
    storage: MediaStorage,
    today: date,
) -> tuple[PipelineContext, tuple[str, ...]]:
    """Upload the video and make sure there is a story for it to be the first episode
    of. Each part is safe to repeat.

    The video calendar is left alone: a day claimed there makes the persona's next
    post of that day a new, paid video."""
    await asyncio.to_thread(upload, file, golden, storage)
    notes = [f"uploaded to the private bucket as {golden.media_name}"]
    link = None
    if deps.story is not None:
        version = await deps.story.story_state(persona.core.id)
        if version is None:
            version = await deps.story.save_story_state(
                persona.core.id,
                seed_state(persona),
                "import",
                "the first state, for the first video episode",
                (),
            )
            notes.append("made the first story state")
        link = _story_link(version.state, persona)
    return build_context(golden, persona, link), tuple(notes)


async def start(
    client: Client, ctx: PipelineContext, task_queue: str = TASK_QUEUE
) -> WorkflowHandle[ImportedPostWorkflow, PostStatus]:
    """Refused while a run is open, and after one that submitted the post."""
    return await client.start_workflow(
        ImportedPostWorkflow.run,
        ctx,
        id=f"golden-video-{ctx.persona.core.id}",
        task_queue=task_queue,
        id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE_FAILED_ONLY,
    )


async def wait_until_submitted(
    handle: WorkflowHandle[ImportedPostWorkflow, PostStatus],
) -> None:
    """Raises if the run ends first, or after SUBMIT_TIMEOUT_S."""
    async with asyncio.timeout(SUBMIT_TIMEOUT_S):
        while True:
            if (await handle.describe()).status != WorkflowExecutionStatus.RUNNING:
                await handle.result()  # raises why it failed
                return
            if (await handle.query(ImportedPostWorkflow.status)).outcome == (
                "awaiting_review"
            ):
                return
            await asyncio.sleep(POLL_S)


def _root_cause(exc: BaseException) -> str:
    while exc.__cause__ is not None:
        exc = exc.__cause__
    return str(exc)


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="genai_social.ops.golden_video",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("file", type=Path, help="the golden mp4")
    parser.add_argument(
        "--apply", action="store_true", help="upload it and start the run (paid calls)"
    )
    parser.add_argument("--even-with-videos", action="store_true")
    return parser.parse_args(argv)


def _say(title: str, lines: Sequence[str]) -> None:
    if lines:
        print(title)
        for line in lines:
            print(f"  - {line}")


async def run(args: argparse.Namespace, settings: Settings) -> int:
    golden = load_golden()
    engine = create_engine(settings.database_url)
    try:
        async with open_deps(settings) as deps:
            sessions = create_sessions(engine)
            found = await preflight(
                args.file,
                golden,
                deps,
                posts_in(sessions),
                lambda: paused_personas(sessions),
                even_with_videos=args.even_with_videos,
            )
            problems = [*found.problems, *backend_problems(settings)]
            _say("Found:", found.notes)
            _say("In the way of --apply:", problems)
            _say(
                "Paid text calls --apply leads to (no media is generated):", PAID_CALLS
            )
            if not args.apply:
                print("Dry run: nothing was written, uploaded or paid for.")
                return EXIT_FAILED if problems else 0
            if problems or found.persona is None:
                print("Nothing done.", file=sys.stderr)
                return EXIT_FAILED
            client = await connect(settings)  # first: no upload if Temporal is down
            ctx, notes = await prepare(
                args.file,
                golden,
                found.persona,
                deps,
                build_storage(settings),
                datetime.now(UTC).date(),
            )
            _say("Done:", notes)
            try:
                handle = await start(client, ctx)
            except WorkflowAlreadyStartedError:
                print("An import run already exists for this video.", file=sys.stderr)
                return EXIT_FAILED
            print(f"Started {handle.id}; waiting for the post to reach review...")
            try:
                await wait_until_submitted(handle)
            except WorkflowFailureError as exc:
                print(f"Not submitted: {_root_cause(exc)}", file=sys.stderr)
                return EXIT_FAILED
            except TimeoutError:
                print(
                    f"Still running: look at {handle.id} in Temporal.", file=sys.stderr
                )
                return EXIT_FAILED
            print("In the review queue. Approve or reject it in the admin within 72 h.")
            return 0
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        code = asyncio.run(run(args, get_settings()))
    except BackendNotReady as exc:
        print(f"not ready: {exc}", file=sys.stderr)
        code = EXIT_USAGE
    raise SystemExit(code)


if __name__ == "__main__":
    main()
