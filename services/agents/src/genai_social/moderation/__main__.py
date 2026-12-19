"""Run the moderation server: `uv run python -m genai_social.moderation`."""

import logging
import os

import uvicorn


def main() -> None:
    # Without it a warning is printed bare, with no level or module to find it by.
    logging.basicConfig(
        level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s"
    )
    # Voice notes also log how long each model took.
    logging.getLogger("genai_social.vision").setLevel(logging.INFO)
    uvicorn.run(
        "genai_social.moderation.server:create_configured_app",
        factory=True,
        host=os.environ.get("GENAI_MODERATION_HOST", "127.0.0.1"),
        port=int(os.environ.get("GENAI_MODERATION_PORT", "8001")),
    )


if __name__ == "__main__":
    main()
