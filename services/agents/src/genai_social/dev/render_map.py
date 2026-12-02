"""Make a finished map post to look at it: free, with silent narration.

    uv run python -m genai_social.dev.render_map OUT.mp4 SAMPLE.json

SAMPLE.json: {"map": <a MapSpec>, "title": "...", "narration": "...", "seconds": 8}.
It goes through the same code as a real post: the map, the overlay from a sample
persona's template (title, labels, source line, signature), and the narration (silent
here). Data for zoomed maps and towns is fetched once into GENAI_MAP_CACHE_DIR.

    {"map": {"regions": ["France", "Brazil"], "focus": "border"}, "title": "A border"}
"""

import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.maps import MapSpec
from genai_social.agents.schemas.overlay import OverlayText
from genai_social.agents.schemas.persona import Persona
from genai_social.fakes.speech import SilentSpeech
from genai_social.media.code_media import CodeMapsMedia
from genai_social.media.geo import NaturalEarth
from genai_social.media.geo_fetch import CachedDetail, HttpFetch
from genai_social.media.maps import MapRenderer
from genai_social.media.storage import LocalMediaStorage
from genai_social.settings import get_settings

HANDLE = "sample_maps"


def sample_persona() -> Persona:
    from datetime import UTC, datetime

    return Persona.model_validate(
        {
            "core": {
                "id": uuid4(),
                "handle": HANDLE,
                "display_name": "Sample Maps",
                "bio": "Maps drawn in code.",
                "created_at": datetime(2026, 1, 1, tzinfo=UTC),
                "archetype": "faceless",
                "content_mode": "knowledge",
                "niche": "geography",
                "sub_topics": ["borders"],
                "tone": "clear",
                "personality_traits": ["curious"],
                "goals": ["explain the world"],
                "formats": {"image": 0.2, "video": 0.8},
                "posting_cadence": {"posts_per_day": 1, "active_hours_utc": (8, 20)},
                "engagement_style": "answers questions",
                "llm_profile": "default",
                "daily_budget_eur": 1,
            },
            "module": {
                "kind": "faceless",
                "visual_style": "dark blue maps",
                "format_templates": ["map reel"],
                "render_mode": "code_maps",
                "overlay_template": {"signature_text": "@sample_maps"},
                "voice": {
                    "voice_id": "sample",
                    "voice_description": "clear",
                    "speaking_pace": "medium",
                    "clip": f"assets/personas/{HANDLE}/voice.mp3",
                },
            },
            "knowledge": {"knowledge_sources": ["naturalearthdata.com"]},
        }
    )


async def main(target: Path, sample: dict[str, Any]) -> None:
    settings = get_settings()
    detail = CachedDetail(settings.map_cache_dir, HttpFetch(settings.maps_user_agent))
    with tempfile.TemporaryDirectory(prefix="sample-") as folder:
        storage = LocalMediaStorage(Path(folder) / "media")
        media = CodeMapsMedia(
            _Nothing(),  # type: ignore[arg-type]
            renderer=MapRenderer(NaturalEarth(), detail),
            storage=storage,
            speech=SilentSpeech(),
            assets=Path(folder),
        )
        narration = sample.get("narration")
        data: dict[str, Any] = {
            "media_type": "video",
            "prompt": "Map, drawn by code: a sample",
            "duration_s": sample.get("seconds", 8),
            "map": MapSpec.model_validate(sample["map"]),
            "overlay": OverlayText(
                title=sample.get("title"), source_line=sample.get("source")
            ),
        }
        persona = sample_persona()
        if narration:
            assert persona.module.voice is not None
            data |= {
                "audio": "narration",
                "narration_script": narration,
                "voice": persona.module.voice.model_dump(),
            }
        uri = await media.generate(
            GenerationSpec.model_validate(data), persona=persona, step="Generate"
        )
        shutil.copyfile(storage.path(uri), target)
    print(f"wrote {target}")


class _Nothing:
    """No other persona is asked for: this only draws maps."""


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())))
