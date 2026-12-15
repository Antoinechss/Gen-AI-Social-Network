"""Alerts from a terminal (free: the only thing sent is a short test message).

    python -m genai_social.alerts test      # sends ONE test alert to GENAI_NTFY_TOPIC
    python -m genai_social.alerts status    # whether alerts are set up (never prints the topic)

On the server: `./compose.sh run --rm tools python -m genai_social.alerts test`."""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence

from genai_social.alerts.ntfy import Notifier, NtfyNotifier
from genai_social.settings import Settings, get_settings


async def run(
    settings: Settings,
    argv: Sequence[str],
    out: Callable[[str], None] = print,
    notifier: Notifier | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="alerts", description=__doc__)
    parser.add_argument("action", choices=("test", "status"))
    args = parser.parse_args(argv)
    topic = settings.ntfy_topic
    configured = topic is not None and bool(topic.get_secret_value().strip())
    if args.action == "status":
        out(f"ntfy topic: {'set' if configured else 'NOT set'} (GENAI_NTFY_TOPIC)")
        out(f"server: {settings.ntfy_server}")
        out(
            f"admin link: {settings.admin_url or 'not set (GENAI_ADMIN_URL): alerts name the page only'}"
        )
        out(f"daily digest: {settings.alerts_digest}")
        return 0 if configured else 1
    if not configured or topic is None:
        out("GENAI_NTFY_TOPIC is not set: nothing was sent")
        return 1
    sender = notifier or NtfyNotifier(topic, server=settings.ntfy_server)
    admin = (settings.admin_url or "").rstrip("/")
    delivered = await sender.send(
        "Genials: test alert",
        "If you read this on your phone, alerts work. Nothing is wrong.",
        link=f"{admin}/generation" if admin else None,
        priority="low",
        tags=("white_check_mark",),
    )
    out(
        "sent: check your phone"
        if delivered
        else "could not be delivered (see the log)"
    )
    return 0 if delivered else 1


async def main() -> int:
    return await run(get_settings(), sys.argv[1:])


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
