"""Wires a Spawner from the settings: fakes by default, the real backends when the
settings say so and the person ran the command with --paid (ADR 0034)."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

from genai_social.agents.reasoning.ports import MediaClient, PersonaRepository
from genai_social.container import _flush, build_llm, build_storage, build_tracer
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.llm.gate import SpendGate
from genai_social.settings import BackendNotReady, Settings
from genai_social.spawn.config import SpawnConfig, load_spawn_config
from genai_social.spawn.fakes import (
    Costs,
    FakeSpawnLLM,
    FakeSpawnMedia,
    PublishingJudge,
)
from genai_social.spawn.pipeline import CostSource, Spawner
from genai_social.spawn.run import RunStore
from genai_social.spawn.style import Subject, load_style


class NotAllowed(RuntimeError):
    """A paid backend is set, but the command didn't say --paid."""


class _NoPersonas:
    """Paid calls of a spawn run have no persona (calls.py): nothing asks for one."""

    async def get(self, persona_id: object) -> None:
        raise LookupError("a spawn run has no persona in the database")

    async def all(self) -> tuple[()]:
        return ()


@asynccontextmanager
async def open_spawner(
    settings: Settings,
    *,
    paid: bool,
    max_usd: Decimal | None = None,
    out: Callable[[str], None] = print,
    config: SpawnConfig | None = None,
) -> AsyncIterator[Spawner]:
    """Raises NotAllowed for a paid backend without `paid` or without `max_usd` (the
    spend gate's cap, llm/gate.py: every paid call is logged to `out` and refused above
    it), BackendNotReady for a media backend that can't do a spawn (Replicate has no
    voices)."""
    config = config or load_spawn_config()
    style = load_style(config)
    store = RunStore(settings.spawn_dir)
    storage = build_storage(settings)
    real_llm = settings.llm_backend == "litellm"
    real_media = settings.media_backend != "fake"
    if (real_llm or real_media) and not paid:
        raise NotAllowed(
            "the settings use a paid backend: add --paid to say you mean it "
            "(every call still passes the budgets and the cost ledger)"
        )
    if (real_llm or real_media) and max_usd is None:
        raise NotAllowed("a paid backend needs --max-usd: the most this run may spend")
    if settings.media_backend == "replicate":
        raise BackendNotReady(
            "GENAI_MEDIA_BACKEND=replicate can't make a spawned genial"
        )
    if not (real_llm or real_media):
        costs = Costs()
        yield Spawner(
            config=config,
            style=style,
            llm=FakeSpawnLLM(),
            judge=PublishingJudge(),
            media_for=lambda run_id: FakeSpawnMedia(storage),
            storage=storage,
            store=store,
            costs=costs,
        )
        return

    from genai_social.llm.prices import load_price_book
    from genai_social.media.config import load_media_config
    from genai_social.media.fal import FalMediaClient
    from genai_social.media.frames import FfmpegFrames
    from genai_social.media.http import HttpsClient
    from genai_social.moderation.judge import HaikuJudge
    from genai_social.spawn.calls import SpawnCalls
    from genai_social.spawn.frames import CartoonFrames
    from genai_social.spawn.jobs import FileMediaJobs

    settings.check_credentials()
    engine = create_engine(settings.database_url)
    sessions = create_sessions(engine)
    tracer = build_tracer(settings)
    try:
        persona_repo: PersonaRepository = _NoPersonas()  # type: ignore[assignment]
        calls = SpawnCalls(
            ledger=PostgresCostLedger(sessions),
            prices=load_price_book(),
            personas=persona_repo,
            tracer=tracer,
            gate=SpendGate(max_usd or 0, out=out),
            daily_budget_eur=settings.daily_budget_eur,
            weekly_media_budget_eur=settings.weekly_media_budget_eur,
            usd_to_eur=settings.usd_to_eur,
            persona_daily_budget_eur=settings.persona_daily_budget_eur,
        )
        llm = build_llm(settings, calls)
        judge = (
            HaikuJudge(
                llm,  # type: ignore[arg-type]  # a LiteLLMClient: the backend is litellm
                PostgresCostLedger(sessions),
                settings.moderation_daily_calls,
            )
            if real_llm
            else PublishingJudge()
        )
        media_config = load_media_config("fal")
        probe = style.image(Subject("", "", "", ""))
        loras = (probe.lora,) if probe.lora else ()
        if loras and not (
            media_config.provider.image_lora
            and media_config.provider.image_lora_with_references
        ):
            raise BackendNotReady("media.toml has no LoRA image models for fal")

        def media_for(run_id: str) -> MediaClient:
            if not real_media:
                return FakeSpawnMedia(storage)
            folder = store.folder(run_id)
            return FalMediaClient(
                api_key=settings.fal_key,  # type: ignore[arg-type]  # checked above
                video_seconds=config.intro.seconds,
                loras=loras,
                config=media_config,
                calls=calls,
                jobs=FileMediaJobs(folder),
                storage=storage,
                frames=CartoonFrames(FfmpegFrames()),
                http=HttpsClient(),
                assets=folder,
            )

        taken = tuple(
            p.core.handle for p in await PostgresPersonaRepository(sessions).all()
        )
        yield Spawner(
            config=config,
            style=style,
            llm=FakeSpawnLLM() if not real_llm else llm,  # type: ignore[arg-type]
            judge=judge,
            media_for=media_for,
            storage=storage,
            store=store,
            costs=_costs(calls),
            taken_handles=taken,
            clip_seconds=_clip_seconds,
        )
    finally:
        await _flush(tracer)
        await engine.dispose()


def _costs(calls: CostSource) -> CostSource:
    return calls


def _clip_seconds(path: Path) -> float | None:
    """With ffprobe; a clip that can't be read isn't a voice."""
    from genai_social.media.frames import file_info

    return file_info(path).duration_s
