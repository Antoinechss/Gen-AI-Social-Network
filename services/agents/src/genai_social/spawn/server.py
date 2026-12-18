"""What the agents' worker needs to run spawn phases: the queue, the ledger, and a way to
build a spawner for one spawn (docs/plans/spawn-wiring.md).

A spawner is made for each phase run: its paid calls have their own cost lines (a spawn's
phase never takes another's), its jobs are in `platform.spawn_jobs`, and its run is in
`platform.spawns.state`. The fake backends are the default ($0): the real ones need
GENAI_LLM_BACKEND and GENAI_MEDIA_BACKEND, as everywhere."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from genai_social.container import _flush, build_llm, build_storage, build_tracer
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.llm.budget import BudgetLimits
from genai_social.llm.gate import SpendGate
from genai_social.llm.tracing import Tracer
from genai_social.settings import BackendNotReady, Settings
from genai_social.spawn.config import SpawnConfig, load_spawn_config
from genai_social.spawn.fakes import (
    Costs,
    FakeSpawnLLM,
    FakeSpawnMedia,
    FakeVoiceDesigner,
    fake_speech,
)
from genai_social.spawn.importer import Importer, UnbuiltImporter
from genai_social.spawn.importing import SpawnImporter
from genai_social.spawn.pg_store import PostgresSpawnStore
from genai_social.spawn.phases import SpawnPhases
from genai_social.spawn.pipeline import Spawner
from genai_social.spawn.speech import extract_speech
from genai_social.spawn.style import Subject, load_style
from genai_social.spawn.sweep import SpawnSweeper


def _voice_kind(settings: Settings) -> Literal["samples", "clip"]:
    return "clip" if settings.spawn_voice == "kling" else "samples"


class NeverJudge:
    """The workers never judge a form: the API did, and recorded `publish`."""

    async def judge(self, text: str, kind: str) -> object:
        raise RuntimeError("a spawn worker never judges a form")


class _NoPersonas:
    """A spawn has no persona in the database until it is imported."""

    async def get(self, persona_id: object) -> None:
        raise LookupError("a spawn has no persona in the database yet")

    async def all(self) -> tuple[()]:
        return ()


@dataclass
class SpawnRuntime:
    settings: Settings
    sessions: Sessions
    queue: SpawnQueue
    ledger: PostgresCostLedger
    config: SpawnConfig
    importer: Importer = field(default_factory=UnbuiltImporter)
    spawner_factory: Callable[[UUID], Spawner] | None = None
    """Instead of `build_spawner`: for tests, with their own fakes."""
    gate: SpendGate | None = None
    """A command's spend gate (the owner's tools): every call is logged and refused above its cap."""
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    _tracer: object = field(default=None, init=False, repr=False)

    def tracer(self) -> Tracer:
        """One tracer for the whole worker, made when the first real call needs it (it
        needs Langfuse's keys only then), and flushed when the worker stops."""
        if self._tracer is None:
            self._tracer = build_tracer(self.settings)
        return self._tracer  # type: ignore[return-value]

    async def close(self) -> None:
        if self._tracer is not None:
            await _flush(self._tracer)  # type: ignore[arg-type]

    def limits(self) -> BudgetLimits:
        s = self.settings
        return BudgetLimits(
            global_daily_eur=s.daily_budget_eur,
            persona_daily_eur=s.persona_daily_budget_eur,
            media_weekly_eur=s.weekly_media_budget_eur,
            usd_to_eur=s.usd_to_eur,
            spawn_daily_usd=s.spawn_daily_usd,
            spawn_cap_usd=s.spawn_cap_usd,
        )

    def sweeper(self) -> SpawnSweeper:
        return SpawnSweeper(
            self.sessions, self.settings.spawn_dir, build_storage(self.settings)
        )

    def phases(self) -> SpawnPhases:
        return SpawnPhases(
            queue=self.queue,
            ledger=self.ledger,
            spawner_for=self.spawner_factory or self.build_spawner,
            importer=self.importer,
            limits=self.limits(),
            hold_usd=self.settings.spawn_hold_usd,
            remake_usd=self.settings.spawn_remake_usd,
            clock=self.clock,
        )

    def build_spawner(self, spawn_id: UUID) -> Spawner:
        settings = self.settings
        config = self.config
        style = load_style(
            config,
            settings.style_lora_url.get_secret_value()
            if settings.style_lora_url
            else "",
        )
        store = PostgresSpawnStore(self.sessions, settings.spawn_dir)
        storage = build_storage(settings)
        real_llm = settings.llm_backend == "litellm"
        real_media = settings.media_backend != "fake"
        if settings.media_backend == "replicate":
            raise BackendNotReady("replicate can't make a spawned genial")
        if not (real_llm or real_media):
            media = FakeSpawnMedia(storage)
            return Spawner(
                config=config,
                style=style,
                llm=FakeSpawnLLM(),
                judge=NeverJudge(),  # type: ignore[arg-type]
                media_for=lambda run_id: media,
                storage=storage,
                store=store,
                costs=Costs(),
                voice_kind=_voice_kind(settings),
                speech=fake_speech(),
                designer=lambda run_id: FakeVoiceDesigner(store.folder(run_id)),
            )
        return self._real(spawn_id, config, style, store, storage, real_llm, real_media)

    def _real(
        self,
        spawn_id: UUID,
        config: SpawnConfig,
        style,  # type: ignore[no-untyped-def]
        store: PostgresSpawnStore,
        storage,  # type: ignore[no-untyped-def]
        real_llm: bool,
        real_media: bool,
    ) -> Spawner:
        from genai_social.bakeoff.run import to_mp3
        from genai_social.llm.prices import load_price_book
        from genai_social.media.config import load_media_config
        from genai_social.media.fal import FalMediaClient
        from genai_social.media.frames import FfmpegFrames
        from genai_social.media.http import HttpsClient
        from genai_social.spawn.calls import SpawnCalls
        from genai_social.spawn.check import LlmLookCheck
        from genai_social.spawn.frames import CartoonFrames
        from genai_social.spawn.pg_jobs import PostgresSpawnJobs
        from genai_social.spawn.voices import FalVoiceDesigner

        settings = self.settings
        settings.check_credentials()
        queue = self.queue

        async def paused() -> bool:
            return not await queue.enabled()

        calls = SpawnCalls(
            ledger=self.ledger,
            prices=load_price_book(),
            personas=_NoPersonas(),  # type: ignore[arg-type]
            tracer=self.tracer(),
            daily_budget_eur=settings.daily_budget_eur,
            weekly_media_budget_eur=settings.weekly_media_budget_eur,
            usd_to_eur=settings.usd_to_eur,
            persona_daily_budget_eur=settings.persona_daily_budget_eur,
            spawn_daily_usd=settings.spawn_daily_usd,
            spawn_cap_usd=settings.spawn_cap_usd,
            paused=paused,
            gate=self.gate,
        )
        llm = build_llm(settings, calls)
        media_config = load_media_config("fal")
        probe = style.image(Subject("", "", "", ""))
        loras = (probe.lora,) if probe.lora else ()

        def media_for(run_id: str) -> object:
            folder = store.folder(run_id)
            return FalMediaClient(
                api_key=settings.fal_key,  # type: ignore[arg-type]
                video_seconds=config.intro.seconds,
                loras=loras,
                config=media_config,
                calls=calls,
                jobs=PostgresSpawnJobs(self.sessions, UUID(run_id)),
                storage=storage,
                frames=CartoonFrames(FfmpegFrames()),
                http=HttpsClient(),
                assets=folder,
                personal_assets=settings.assets_dir,
            )

        models = tuple(
            m
            for m in (
                media_config.provider.voice_design,
                media_config.provider.voice_design_fallback,
            )
            if m
        )

        def designer_for(run_id: str) -> object:
            if not (real_media and models):
                return FakeVoiceDesigner(store.folder(run_id))
            return FalVoiceDesigner(
                store.folder(run_id),
                HttpsClient(),
                settings.fal_key,  # type: ignore[arg-type]
                calls,
                load_price_book(),
                models=models,
                convert=to_mp3,
            )

        def music_for(run_id: str) -> object:
            from genai_social.container import build_bank_music
            from genai_social.db.music import PostgresMusicStore
            from genai_social.music.config import music_config
            from genai_social.music.generator import MediaMusicGenerator
            from genai_social.music.service import PoolMusicService

            pool = PoolMusicService(
                config=music_config(),
                store=PostgresMusicStore(self.sessions),
                generator=MediaMusicGenerator(media_for(run_id)),  # type: ignore[arg-type]
                storage=storage,
            )
            if settings.music_source == "generated":
                return pool
            return build_bank_music(storage, self.sessions, pool)

        return Spawner(
            config=config,
            style=style,
            music_for=music_for if settings.music_enabled and real_media else None,  # type: ignore[arg-type]
            lighten=_lighten_for(settings, storage, self.sessions)
            if real_media
            else None,  # type: ignore[arg-type]
            llm=llm if real_llm else FakeSpawnLLM(),  # type: ignore[arg-type]
            judge=NeverJudge(),  # type: ignore[arg-type]
            media_for=media_for,  # type: ignore[arg-type]
            storage=storage,
            store=store,
            costs=calls,
            persona_assets=settings.assets_dir,
            voice_kind=_voice_kind(settings),
            speech=extract_speech if real_media else fake_speech(),
            designer=designer_for,  # type: ignore[arg-type]
            look_check=(
                (lambda run_id: LlmLookCheck(llm, media_for(run_id)))  # type: ignore[arg-type]
                if real_llm and real_media
                else None
            ),
        )


@asynccontextmanager
async def open_spawn_runtime(
    settings: Settings,
    importer: Importer | None = None,
    gate: SpendGate | None = None,
) -> AsyncIterator[SpawnRuntime]:
    engine = create_engine(settings.database_url)
    sessions = create_sessions(engine)
    store = PostgresSpawnStore(sessions, settings.spawn_dir)
    runtime = SpawnRuntime(
        settings=settings,
        sessions=sessions,
        queue=SpawnQueue(sessions),
        ledger=PostgresCostLedger(sessions),
        config=load_spawn_config(),
        gate=gate,
        importer=importer
        or SpawnImporter(
            sessions, settings.assets_dir, build_storage(settings), store.folder
        ),
    )
    try:
        yield runtime
    finally:
        await runtime.close()
        await engine.dispose()


def _lighten_for(settings: Settings, storage: object, sessions: object) -> object:
    """The intro's encode for phones (ADR 0057), or None when GENAI_VIDEO_ENCODE is off."""
    from genai_social.container import build_lighter

    lighter = build_lighter(settings, storage, sessions)  # type: ignore[arg-type]
    return None if lighter is None else lighter.lighten
