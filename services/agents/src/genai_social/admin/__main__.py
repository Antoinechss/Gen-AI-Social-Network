"""Run the admin review tool: `uv run python -m genai_social.admin [--port 8400]`.

Refuses to start without GENAI_ADMIN_TOKEN. Binds to 127.0.0.1 by default: local
use only. Reads Postgres (GENAI_DATABASE_URL) and signals Temporal
(TEMPORAL_ADDRESS / TEMPORAL_NAMESPACE, as the worker does).
"""

import argparse
import sys
from collections.abc import Sequence
from urllib.parse import quote

import uvicorn
from fastapi import FastAPI

from genai_social.admin.agents import PostgresAgentStore
from genai_social.admin.app import create_app
from genai_social.admin.costs import Caps, PostgresCostStore
from genai_social.admin.engine import PostgresEngineStore
from genai_social.admin.graph import PostgresGraphStore
from genai_social.admin.moderation import PostgresModerationStore
from genai_social.admin.places import PostgresPlaceReview
from genai_social.admin.signals import TemporalReviewSignaller, TemporalScheduleSwitch
from genai_social.admin.spawner_codes import PostgresSpawnerStore
from genai_social.admin.spawns import PostgresSpawnAdmin
from genai_social.admin.stats import PostgresStatsStore
from genai_social.admin.store import PostgresReviewStore
from genai_social.admin.today import PostgresTodayStore
from genai_social.admin.upcoming import PostgresUpcomingStore, TemporalPostSchedules
from genai_social.admin.usage import PostgresUsageStore
from genai_social.admin.users import PostgresUserStore
from genai_social.container import build_embedder, build_storage, build_takedowns
from genai_social.db.engine import create_engine, create_sessions
from genai_social.db.story import PostgresStoryStore
from genai_social.generation.jobs import PostgresGenerationStore
from genai_social.settings import InvalidSetting, Settings
from genai_social.temporal_client import connect

EXIT_NO_TOKEN = 2
EXIT_BAD_SETTING = 3


class MissingAdminToken(ValueError):
    """GENAI_ADMIN_TOKEN is empty: the one thing that message is about."""


def build_app(settings: Settings) -> FastAPI:
    token = settings.admin_token.get_secret_value() if settings.admin_token else ""
    if not token.strip():
        raise MissingAdminToken("GENAI_ADMIN_TOKEN is not set")
    sessions = create_sessions(create_engine(settings.database_url))
    caps = Caps(
        daily_eur=settings.daily_budget_eur,
        weekly_media_eur=settings.weekly_media_budget_eur,
        usd_to_eur=settings.usd_to_eur,
        persona_daily_eur=settings.persona_daily_budget_eur,
        spawn_daily_usd=settings.spawn_daily_usd,
        spawned_monthly_eur=settings.spawned_monthly_eur,
    )
    storage = build_storage(settings)
    return create_app(
        token=token,
        store=PostgresReviewStore(sessions),
        signaller=TemporalReviewSignaller(connect),
        costs=PostgresCostStore(sessions, caps),
        caps=caps,
        today=PostgresTodayStore(sessions),
        places=PostgresPlaceReview(sessions),
        upcoming=PostgresUpcomingStore(sessions),
        post_schedules=TemporalPostSchedules(connect),
        spawner_codes=PostgresSpawnerStore(sessions),
        spawns=PostgresSpawnAdmin(sessions),
        generation=PostgresGenerationStore(sessions),
        stats=PostgresStatsStore(sessions, settings.usd_to_eur),
        users=PostgresUserStore(sessions),
        usage=PostgresUsageStore(sessions),
        engine=PostgresEngineStore(sessions),
        moderation=PostgresModerationStore(sessions),
        graphs=PostgresGraphStore(sessions),
        agents=PostgresAgentStore(
            sessions, PostgresStoryStore(sessions, build_embedder(settings))
        ),
        schedules=TemporalScheduleSwitch(connect, settings.schedules_enabled),
        admin_name=settings.admin_name.strip() or "admin",
        inactivity_days=settings.inactivity_days,
        langfuse_project_url=langfuse_project_url(settings),
        takedowns=build_takedowns(settings, sessions, storage),
        media=storage,
    )


def langfuse_project_url(settings: Settings) -> str | None:
    host = settings.langfuse_host.rstrip("/")
    if not settings.langfuse_project_id or not host.startswith(("http://", "https://")):
        return None
    return f"{host}/project/{quote(settings.langfuse_project_id, safe='')}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="genai_social.admin", description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8400)
    args = parser.parse_args(argv)
    try:
        app = build_app(Settings())
    except InvalidSetting as exc:
        print(f"refusing to start: {exc}", file=sys.stderr)
        return EXIT_BAD_SETTING
    except MissingAdminToken as exc:
        print(
            f"refusing to start: {exc}. Set it to a long random value, e.g.\n"
            '  export GENAI_ADMIN_TOKEN="$(python -c '
            "'import secrets; print(secrets.token_urlsafe(32))')\"",
            file=sys.stderr,
        )
        return EXIT_NO_TOKEN
    except ValueError as exc:
        # Anything else is not about the token. Its message can quote a setting's value
        # (a library says "Invalid endpoint: <it>"), so only its type is printed.
        print(
            f"refusing to start: a setting has an invalid value ({type(exc).__name__}). "
            "Check GENAI_DATABASE_URL, GENAI_S3_* and the other GENAI_ settings.",
            file=sys.stderr,
        )
        return EXIT_BAD_SETTING
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
