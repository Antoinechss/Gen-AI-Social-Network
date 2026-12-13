"""A spawner with fakes around it, for the spawn tests."""

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from genai_social.media.storage import LocalMediaStorage
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.fakes import (
    Costs,
    FakeSpawnLLM,
    FakeSpawnMedia,
    PublishingJudge,
)
from genai_social.spawn.form import SpawnForm
from genai_social.spawn.pipeline import Spawner
from genai_social.spawn.run import RunStore
from genai_social.spawn.style import load_style

FORM: dict[str, Any] = {
    "name": "Livia",
    "look": "24, wavy chestnut hair, freckles, olive jacket, red backpack with stickers",
    "personality": "Curious and clumsy, and always sure the next wrong turn is the right one.",
    "age": 24,
    "gender": "woman",
    "voice": "bright, quick, laughs at herself, slightly breathless",
    "story": "A beginner backpacker on her first solo trip who keeps getting lost.",
    "city": "Lisbon",
    "confirmed": True,
}


LORA_URL = "https://example.invalid/test-style.safetensors"
"""A stand-in: the real weights' URL is never in the repository."""


def form(**changes: Any) -> SpawnForm:
    return SpawnForm.model_validate(FORM | changes)


def run[T](coroutine: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coroutine)


class Lab:
    def __init__(self, folder: Path) -> None:
        self.config = load_spawn_config()
        self.storage = LocalMediaStorage(folder / "media")
        self.judge = PublishingJudge()
        self.llm = FakeSpawnLLM()
        self.media = FakeSpawnMedia(self.storage)
        self.costs = Costs()
        self.store = RunStore(folder / "runs")
        self.spawner = Spawner(
            config=self.config,
            style=load_style(self.config, LORA_URL),
            llm=self.llm,
            judge=self.judge,
            media_for=lambda run_id: self.media,
            storage=self.storage,
            store=self.store,
            costs=self.costs,
        )
