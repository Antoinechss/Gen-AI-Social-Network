"""Dependency container: builds the worker's PipelineDeps from Settings.

Each port picks its backend from Settings (GENAI_LLM_BACKEND / GENAI_MEDIA_BACKEND /
GENAI_EMBEDDER_BACKEND): offline fakes for the LLM and media by default, or LiteLLM, fal
or Replicate, whose calls all go through the same budgets and tracing (genai_social.llm);
the embedder is local (free) by default, fake in tests. Personas, memory and
the platform are always Postgres (GENAI_DATABASE_URL).
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from pydantic import SecretStr

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.ports import (
    Embedder,
    IdeaRules,
    LLMClient,
    MediaClient,
    PersonaRepository,
    PipelineDeps,
    PublicMedia,
)
from genai_social.agents.tools.fetch import PageFetcher
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.entitlements import PostgresEntitlements
from genai_social.db.media import PostgresMediaJobs
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.nudges import PostgresNudges
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.places import PostgresAgentPlaces
from genai_social.db.platform import PostgresPlatformClient
from genai_social.db.post_stops import PostgresPostStops
from genai_social.db.public_media import PostgresPublicMediaIndex
from genai_social.db.story import PostgresStoryStore
from genai_social.db.video_days import PostgresVideoDays
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.fakes.llm import CannedLLM
from genai_social.fakes.media import PlaceholderMedia
from genai_social.fakes.web import CannedPages
from genai_social.media.cdn import CdnPurger, CloudflarePurger, NoCdn
from genai_social.media.jobs import MediaJobs
from genai_social.media.publishing import BucketPublicMedia, NoPublicMedia
from genai_social.media.s3 import PublicBucket, S3MediaStorage, s3_client
from genai_social.media.storage import LocalMediaStorage, MediaStorage
from genai_social.settings import (
    BackendNotReady,
    MissingCredentials,
    Settings,
    get_settings,
)

if TYPE_CHECKING:  # real backends (LiteLLM, Langfuse) are imported only when enabled
    from mypy_boto3_s3 import S3Client

    from genai_social.admin.takedown import PostgresTakedowns
    from genai_social.llm.metering import PaidCalls
    from genai_social.llm.tracing import Tracer
    from genai_social.media.config import LoraWeight
    from genai_social.media.frames import Frames
    from genai_social.media.lighten import VideoLighter
    from genai_social.moderation.judge import Judge
    from genai_social.music.service import MusicService
    from genai_social.spawn.cartoon_media import CartoonKit
    from genai_social.vision.assistant import VisionAssistant

logger = logging.getLogger(__name__)

TRACE_FLUSH_TIMEOUT_S = 10.0


def _key(value: SecretStr | None, name: str) -> SecretStr:
    if value is None:
        raise MissingCredentials(f"missing {name}")
    return value


def build_tracer(settings: Settings) -> "Tracer":
    from genai_social.llm.tracing import langfuse_tracer

    return langfuse_tracer(
        public_key=_key(settings.langfuse_public_key, "LANGFUSE_PUBLIC_KEY"),
        secret_key=_key(settings.langfuse_secret_key, "LANGFUSE_SECRET_KEY"),
        host=settings.langfuse_host,
    )


def build_paid_calls(
    settings: Settings,
    sessions: Sessions,
    personas: PersonaRepository,
    tracer: "Tracer",
) -> "PaidCalls":
    from genai_social.llm.metering import PaidCalls
    from genai_social.llm.prices import load_price_book

    return PaidCalls(
        ledger=PostgresCostLedger(sessions),
        prices=load_price_book(),
        personas=personas,
        tracer=tracer,
        daily_budget_eur=settings.daily_budget_eur,
        weekly_media_budget_eur=settings.weekly_media_budget_eur,
        usd_to_eur=settings.usd_to_eur,
        persona_daily_budget_eur=settings.persona_daily_budget_eur,
        spawn_daily_usd=settings.spawn_daily_usd,
        spawn_cap_usd=settings.spawn_cap_usd,
        spawned_monthly_eur=settings.spawned_monthly_eur,
    )


def build_llm(settings: Settings, calls: "PaidCalls | None") -> LLMClient:
    if settings.llm_backend == "fake" or calls is None:
        return CannedLLM()
    from genai_social.llm.client import LiteLLMClient

    return LiteLLMClient(
        models=load_llm_model_map(),
        api_key=_key(settings.anthropic_api_key, "ANTHROPIC_API_KEY"),
        calls=calls,
        trace_content=settings.langfuse_log_content,
    )


def _s3(settings: Settings) -> "S3Client":
    settings.check_s3_endpoint()  # a clear message, naming the setting
    return s3_client(
        endpoint=settings.s3_endpoint,
        region=settings.s3_region,
        access_key_id=settings.s3_access_key_id,
        secret_access_key=settings.s3_secret_access_key,
    )


def build_storage(settings: Settings) -> MediaStorage:
    """Where our copies of generated media are. Nothing connects until it's used."""
    if settings.media_storage == "local":
        return LocalMediaStorage(settings.media_dir)
    return S3MediaStorage(
        _s3(settings), settings.s3_private_bucket, settings.media_cache_dir
    )


def build_public_media(
    settings: Settings, sessions: Sessions, storage: MediaStorage
) -> PublicMedia:
    if settings.media_storage == "local":
        return NoPublicMedia()
    cdn: CdnPurger = NoCdn()
    if settings.cloudflare_zone_id and settings.cloudflare_api_token:
        cdn = CloudflarePurger(
            settings.cloudflare_zone_id, settings.cloudflare_api_token
        )

    def frames() -> "Frames":
        from genai_social.media.frames import FfmpegFrames

        return FfmpegFrames()

    return BucketPublicMedia(
        storage=storage,
        bucket=PublicBucket(
            _s3(settings), settings.s3_public_bucket, settings.s3_private_bucket
        ),
        index=PostgresPublicMediaIndex(sessions),
        frames=frames,
        cdn=cdn,
        public_url=settings.media_public_url,
    )


def build_media(
    settings: Settings,
    calls: "PaidCalls | None",
    jobs: MediaJobs,
    storage: MediaStorage,
) -> MediaClient:
    """Raises BackendNotReady if a model has no price, or without ffmpeg."""
    if settings.media_backend == "fake" or calls is None:
        return PlaceholderMedia()
    from genai_social.llm.prices import UnknownPrice
    from genai_social.media.client import PaidMediaClient
    from genai_social.media.config import load_media_config
    from genai_social.media.fal import FalMediaClient
    from genai_social.media.frames import FfmpegFrames, MissingTool
    from genai_social.media.http import HttpsClient
    from genai_social.media.replicate import ReplicateMediaClient

    client: type[PaidMediaClient]
    if settings.media_backend == "fal":
        client, key = FalMediaClient, _key(settings.fal_key, "FAL_KEY")
    else:
        client = ReplicateMediaClient
        key = _key(settings.replicate_api_token, "REPLICATE_API_TOKEN")
    try:
        plain = client(
            api_key=key,
            config=load_media_config(settings.media_backend),
            calls=calls,
            jobs=jobs,
            storage=storage,
            frames=FfmpegFrames(),
            http=HttpsClient(),
            assets=settings.assets_dir,
        )
    except (UnknownPrice, MissingTool) as exc:
        raise BackendNotReady(
            f"GENAI_MEDIA_BACKEND={settings.media_backend}: {exc}"
        ) from None
    if settings.media_backend != "fal":
        return plain
    # A cartoon genial's files are made in its style, with no raw look (ADR 0034, 0042);
    # everyone else's go to `plain` as before. The kit is made when the first one is asked.
    from genai_social.spawn.cartoon_media import CartoonMedia

    return CartoonMedia(
        plain, lambda: _cartoon_kit(settings, key, calls, jobs, storage)
    )


def build_music(
    settings: Settings,
    calls: "PaidCalls | None",
    jobs: MediaJobs,
    storage: MediaStorage,
    sessions: Sessions,
) -> "MusicService | None":
    """Music under every video, or None while GENAI_MUSIC_ENABLED is off or the media is fake.
    GENAI_MUSIC_SOURCE=bank (ADR 0057): the owner's tracks, and the generated ones (ADR 0046)
    only while the bank is empty; a generated pool that can't be built is then no fallback,
    not an error. `generated`: only the music model's."""
    if not settings.music_enabled or settings.media_backend != "fal":
        return None
    if settings.music_source == "generated":
        return build_generated_music(settings, calls, jobs, storage, sessions)
    try:
        pool = build_generated_music(settings, calls, jobs, storage, sessions)
    except BackendNotReady:
        pool = None
    return build_bank_music(storage, sessions, pool)


def build_lighter(
    settings: Settings, storage: MediaStorage, sessions: Sessions
) -> "VideoLighter | None":
    """The encode of every video for phones (ADR 0057), or None with fake media or when off."""
    if not settings.video_encode_enabled or settings.media_backend != "fal":
        return None
    from genai_social.db.video_encodes import PostgresEncodes
    from genai_social.media.lighten import VideoLighter

    return VideoLighter(storage, PostgresEncodes(sessions))


def build_bank_music(
    storage: MediaStorage, sessions: Sessions, fallback: "MusicService | None"
) -> "MusicService":
    """The bank's music (ADR 0057), with the generated music for as long as the bank is empty."""
    from genai_social.db.music_bank import PostgresBankStore
    from genai_social.music.bank_service import BankFirstMusic, BankMusicService
    from genai_social.music.config import music_config

    return BankFirstMusic(
        BankMusicService(
            config=music_config(), store=PostgresBankStore(sessions), storage=storage
        ),
        fallback,
    )


def build_generated_music(
    settings: Settings,
    calls: "PaidCalls | None",
    jobs: MediaJobs,
    storage: MediaStorage,
    sessions: Sessions,
) -> "MusicService | None":
    """The generated music (ADR 0046), or None while GENAI_MUSIC_ENABLED is off or the media is
    fake. Raises BackendNotReady if the music model has no price, or without ffmpeg."""
    if not settings.music_enabled or settings.media_backend != "fal" or calls is None:
        return None
    from genai_social.db.music import PostgresMusicStore
    from genai_social.llm.prices import UnknownPrice
    from genai_social.media.config import load_media_config
    from genai_social.media.fal import FalMediaClient
    from genai_social.media.frames import FfmpegFrames, MissingTool
    from genai_social.media.http import HttpsClient
    from genai_social.music.config import music_config
    from genai_social.music.generator import MediaMusicGenerator
    from genai_social.music.service import PoolMusicService

    config = load_media_config("fal")
    if config.provider.music is None:
        raise BackendNotReady("GENAI_MUSIC_ENABLED needs `music` in config/media.toml")
    try:
        client = FalMediaClient(
            api_key=_key(settings.fal_key, "FAL_KEY"),
            config=config,
            calls=calls,
            jobs=jobs,
            storage=storage,
            frames=FfmpegFrames(),
            http=HttpsClient(),
            assets=settings.assets_dir,
        )
    except (UnknownPrice, MissingTool) as exc:
        raise BackendNotReady(f"GENAI_MUSIC_ENABLED: {exc}") from None
    return PoolMusicService(
        config=music_config(),
        store=PostgresMusicStore(sessions),
        generator=MediaMusicGenerator(client),
        storage=storage,
    )


def _cartoon_kit(
    settings: Settings,
    key: SecretStr,
    calls: "PaidCalls",
    jobs: MediaJobs,
    storage: MediaStorage,
) -> "CartoonKit":
    """What a cartoon genial's files are made with: the spawn style (ADR 0034), the LoRA's
    image client and Kling, both without the raw look. Raises StyleNotReady without the
    weights' URL."""
    from genai_social.media.config import load_media_config
    from genai_social.media.fal import FalMediaClient
    from genai_social.media.frames import FfmpegFrames
    from genai_social.media.http import HttpsClient
    from genai_social.spawn.cartoon_media import CartoonKit
    from genai_social.spawn.config import load_spawn_config
    from genai_social.spawn.frames import CartoonFrames
    from genai_social.spawn.style import Subject, load_style

    config = load_spawn_config()
    style = load_style(
        config,
        settings.style_lora_url.get_secret_value() if settings.style_lora_url else "",
    )
    probe = style.image(Subject("", "", "", ""))
    media = load_media_config("fal")

    def make(loras: tuple["LoraWeight", ...]) -> FalMediaClient:
        return FalMediaClient(
            api_key=key,
            loras=loras,
            config=media,
            calls=calls,
            jobs=jobs,
            storage=storage,
            frames=CartoonFrames(FfmpegFrames()),
            http=HttpsClient(),
            assets=settings.assets_dir,
        )

    return CartoonKit(
        style=style,
        images=make((probe.lora,) if probe.lora else ()),
        videos=make(()),
    )


def build_pages(settings: Settings) -> PageFetcher:
    """Real pages whenever the model is real: it must never be grounded on fake ones."""
    if settings.llm_backend == "fake":
        return CannedPages()
    from genai_social.web.fetcher import HttpPageFetcher

    return HttpPageFetcher()


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedder_backend == "fake":
        return FakeEmbedder()
    from genai_social.llm.local_embedder import LocalEmbedder

    return LocalEmbedder(cache_dir=settings.embedder_cache_dir)


def build_takedowns(
    settings: Settings, sessions: Sessions, storage: MediaStorage
) -> "PostgresTakedowns":
    """Taking published posts down (admin/takedown.py). The memory of a removal is
    embedded with the configured embedder, which is local or fake: nothing paid."""
    from genai_social.admin.takedown import PostgresTakedowns

    embedder = build_embedder(settings)
    return PostgresTakedowns(
        sessions,
        build_public_media(settings, sessions, storage),
        PostgresMemoryStore(sessions, embedder),
        PostgresStoryStore(sessions, embedder),
    )


@asynccontextmanager
async def open_judge(settings: Settings | None = None) -> AsyncIterator["Judge"]:
    """The moderation judge (ADR 0024): Claude Haiku with our policy, every call through
    PaidCalls (the cost ledger and the global budget). With the fake LLM backend, a fake
    judge that publishes comments and usernames, and queues every spawn form."""
    from genai_social.fakes.moderation import FakeJudge
    from genai_social.moderation.judge import HaikuJudge

    settings = settings or get_settings()
    # Not check_credentials(): that would ask for the media and embedding keys, which
    # this service never gets. build_llm and build_tracer name the keys it needs.
    if settings.llm_backend == "fake":
        yield FakeJudge()
        return
    engine = create_engine(settings.database_url)
    sessions = create_sessions(engine)
    tracer = build_tracer(settings)
    try:
        calls = build_paid_calls(
            settings, sessions, PostgresPersonaRepository(sessions), tracer
        )
        llm = build_llm(settings, calls)
        from genai_social.llm.client import LiteLLMClient

        assert isinstance(llm, LiteLLMClient)  # the fake backend returned above
        yield HaikuJudge(
            llm, PostgresCostLedger(sessions), settings.moderation_daily_calls
        )
    finally:
        await _flush(tracer)
        await engine.dispose()


@asynccontextmanager
async def open_vision(
    settings: Settings | None = None,
) -> AsyncIterator["VisionAssistant | None"]:
    """ "Express your vision" (ADR 0065): fal's Whisper, then Claude Haiku, every call through
    PaidCalls. With the fake LLM backend, a fake answer; without a fal key, None."""
    from genai_social.fakes.vision import FakeVisionAssistant

    settings = settings or get_settings()
    if settings.llm_backend == "fake":
        yield FakeVisionAssistant()
        return
    if settings.fal_key is None:
        logger.warning("voice notes are off: FAL_KEY is not set")
        yield None
        return
    from genai_social.llm.client import LiteLLMClient
    from genai_social.media.http import HttpsClient
    from genai_social.spawn.config import load_spawn_config
    from genai_social.vision.assistant import HaikuVisionAssistant
    from genai_social.vision.config import load_vision_config
    from genai_social.vision.transcribe import FalWhisper

    engine = create_engine(settings.database_url)
    sessions = create_sessions(engine)
    tracer = build_tracer(settings)
    try:
        calls = build_paid_calls(
            settings, sessions, PostgresPersonaRepository(sessions), tracer
        )
        llm = build_llm(settings, calls)
        assert isinstance(llm, LiteLLMClient)  # the fake backend returned above
        transcriber = FalWhisper(
            calls,
            HttpsClient(),
            settings.fal_key,
            load_vision_config().transcription.model,
        )
        yield HaikuVisionAssistant(
            transcriber,
            llm,
            PostgresCostLedger(sessions),
            settings.vision_daily_calls,
            load_spawn_config().form,
        )
    finally:
        await _flush(tracer)
        await engine.dispose()


async def _flush(tracer: "Tracer") -> None:
    """Send the last traces without letting Langfuse hold up (or break) shutdown."""
    try:
        async with asyncio.timeout(TRACE_FLUSH_TIMEOUT_S):
            await asyncio.to_thread(tracer.shutdown)
    except TimeoutError:
        logger.warning("Langfuse didn't flush in time; the last traces may be lost")


@asynccontextmanager
async def open_deps(settings: Settings | None = None) -> AsyncIterator[PipelineDeps]:
    """Yield PipelineDeps for `settings` (default: the environment); on exit, traces
    are flushed and the database engine is disposed. Raises MissingCredentials before
    anything else. Connections are opened lazily, on first use."""
    settings = settings or get_settings()
    settings.check_credentials()
    engine = create_engine(settings.database_url)
    sessions = create_sessions(engine)
    personas = PostgresPersonaRepository(sessions)
    tracer = build_tracer(settings) if settings.has_paid_backend else None
    try:
        calls = (
            build_paid_calls(settings, sessions, personas, tracer) if tracer else None
        )
        storage = build_storage(settings)
        embedder = build_embedder(settings)
        yield PipelineDeps(
            llm=build_llm(settings, calls),
            media=build_media(settings, calls, PostgresMediaJobs(sessions), storage),
            public_media=build_public_media(settings, sessions, storage),
            memory=PostgresMemoryStore(sessions, embedder),
            story=PostgresStoryStore(sessions, embedder),
            video_days=PostgresVideoDays(sessions),
            entitlements=PostgresEntitlements(sessions),
            post_stops=PostgresPostStops(sessions),
            nudges=PostgresNudges(sessions),
            nudge_mode=settings.nudge_mode,
            story_mode=settings.story_mode,
            likes_choose_topics=settings.likes_choose_topics,
            ideas=IdeaRules(
                small_audience=settings.idea_small_audience,
                crowd_people=settings.idea_crowd_people,
                every=settings.idea_every,
            ),
            music=build_music(
                settings, calls, PostgresMediaJobs(sessions), storage, sessions
            ),
            lighten=build_lighter(settings, storage, sessions),
            places=PostgresAgentPlaces(sessions),
            platform=PostgresPlatformClient(sessions),
            personas=personas,
            costs=PostgresCostLedger(sessions),
            pages=build_pages(settings),
            video_limits=load_video_limits(),
            topic_similarity_threshold=settings.topic_similarity_threshold,
        )
    finally:
        if tracer:
            await _flush(tracer)
        await engine.dispose()
