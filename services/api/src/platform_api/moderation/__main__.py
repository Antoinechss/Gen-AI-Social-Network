"""Score what was published while the classifier was down (ADR 0023).

    uv run python -m platform_api.moderation rescore

Prints how many it judged. Each one is a paid Haiku call (a fraction of a cent), up to
100 a run, and it stops at the first failure. Safe to run any time.
"""

import asyncio
import sys
from datetime import timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from platform_api.moderation.classifier import RemoteClassifier
from platform_api.moderation.service import Moderator, rescore_pending
from platform_api.settings import get_settings


async def rescore() -> int:
    settings = get_settings()
    settings.check()
    classifier = None
    if (
        settings.moderation_backend == "remote"
        and settings.moderation_url
        and settings.moderation_token
    ):
        classifier = RemoteClassifier(
            settings.moderation_url,
            settings.moderation_token,
            settings.moderation_timeout_s,
        )
    moderator = Moderator(
        classifier, timedelta(minutes=settings.moderation_retry_minutes)
    )
    engine = create_async_engine(settings.database_url)
    try:
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        return await rescore_pending(sessions, moderator)
    finally:
        await engine.dispose()


def main() -> None:
    if sys.argv[1:] != ["rescore"]:
        raise SystemExit(__doc__)
    print(f"scored {asyncio.run(rescore())}")


if __name__ == "__main__":
    main()
