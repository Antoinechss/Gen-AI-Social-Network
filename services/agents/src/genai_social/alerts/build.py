"""The alert sweep of a worker, or nothing when no topic is set (nothing is sent without one)."""

from genai_social.alerts.ntfy import NtfyNotifier
from genai_social.alerts.sweep import AlertSweep
from genai_social.db.engine import Sessions
from genai_social.generation.jobs import PostgresGenerationStore
from genai_social.settings import Settings


def build_sweep(sessions: Sessions, settings: Settings) -> AlertSweep | None:
    if (
        settings.ntfy_topic is None
        or not settings.ntfy_topic.get_secret_value().strip()
    ):
        return None
    return AlertSweep(
        sessions=sessions,
        notifier=NtfyNotifier(settings.ntfy_topic, server=settings.ntfy_server),
        generation=PostgresGenerationStore(sessions),
        admin_url=settings.admin_url,
        digest=settings.alerts_digest == "daily",
        review=settings.alerts_review,
        review_url=settings.alerts_review_url,
    )
