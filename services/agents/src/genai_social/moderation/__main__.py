"""Run the moderation server: `uv run python -m genai_social.moderation`."""

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "genai_social.moderation.server:create_configured_app",
        factory=True,
        host=os.environ.get("GENAI_MODERATION_HOST", "127.0.0.1"),
        port=int(os.environ.get("GENAI_MODERATION_PORT", "8001")),
    )


if __name__ == "__main__":
    main()
