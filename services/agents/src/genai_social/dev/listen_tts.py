"""The text-to-speech listening test (docs/runbooks/media.md): paid, so it refuses to start
without the most you accept to spend.

    uv run python -m genai_social.dev.listen_tts VOICE.mp3 OUT_DIR --approve-cost 0.03

Says three short texts with every model fal can be asked for (SPEECH_MODELS), in the voice
cloned from VOICE.mp3, and writes OUT_DIR/<model>-<n>.<ext> to listen to. It costs what
prices.toml says for the characters: it refuses if that is over the limit, and stops if the
cost fal reports passes it. It uses the same request builders as a real post, but no
database: nothing is saved but the files.
"""

import argparse
import asyncio
import sys
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from genai_social.llm.prices import Units, load_price_book
from genai_social.media.client import Asset, JobFailed
from genai_social.media.config import load_media_config
from genai_social.media.fal import SPEECH_MODELS, FalMediaClient
from genai_social.media.http import HttpsClient
from genai_social.media.jobs import MediaJob
from genai_social.media.speech import audio_extension
from genai_social.settings import get_settings

TEXTS = (
    "France's longest land border is not in Europe. It is with Brazil.",
    "Greenland covers about 2.2 million square kilometres. Africa covers about 30 million.",
    (
        "On this map, Greenland looks as big as Africa. Slide it to the equator, "
        "and Africa is about fourteen times bigger."
    ),
)
POLL_EVERY_S = 3
GIVE_UP_S = 240


class _Unused:
    """Stands in for the database, storage and frames: this tool never uses them."""

    def check_price(self, model: str, units: Units) -> None:
        return None


def estimate(models: list[str]) -> Decimal:
    book = load_price_book()
    characters = sum(len(text) for text in TEXTS)
    now = datetime.now(UTC)
    return sum(
        (
            book.cost(f"fal/{model}", Units(characters=characters), now).usd
            for model in models
        ),
        Decimal(0),
    )


async def run(voice: Path, out: Path, limit: Decimal) -> int:
    models = list(SPEECH_MODELS)
    expected = estimate(models)
    print(f"models: {', '.join(models)}")
    print(f"expected cost: ${expected:.4f} (limit ${limit})")
    if expected > limit:
        print("refused: the expected cost is over the limit", file=sys.stderr)
        return 2
    settings = get_settings()
    if settings.fal_key is None:
        print("refused: FAL_KEY isn't set", file=sys.stderr)
        return 2
    unused: Any = _Unused()
    config = load_media_config("fal")
    http = HttpsClient()
    spent = Decimal(0)
    out.mkdir(parents=True, exist_ok=True)
    clip = Asset(voice, voice.read_bytes())
    for model in models:
        client = FalMediaClient(
            api_key=settings.fal_key,
            config=replace(
                config, provider=config.provider.model_copy(update={"tts": model})
            ),
            calls=unused,
            jobs=unused,
            storage=unused,
            frames=unused,
            http=http,
            assets=voice.parent,
        )
        for number, text in enumerate(TEXTS, 1):
            if spent > limit:
                print("stopped: fal's reported cost passed the limit", file=sys.stderr)
                return 3
            request = client._build_speech(text, clip)
            try:
                ref = await client._submit(request)
                job = MediaJob(
                    call_id=uuid4(),
                    key="listening-test",
                    persona_id=uuid4(),
                    provider="fal",
                    model=model,
                    kind="speech",
                    started_at=datetime.now(UTC),
                    status="sent",
                    ref=ref,
                )
                done = None
                for _ in range(GIVE_UP_S // POLL_EVERY_S):
                    done = await client._poll(job)
                    if done:
                        break
                    await asyncio.sleep(POLL_EVERY_S)
                if done is None:
                    print(
                        f"{model} #{number}: no answer in {GIVE_UP_S}s", file=sys.stderr
                    )
                    return 4
            except JobFailed as exc:
                spent += exc.cost_usd or Decimal(0)
                print(f"{model} #{number} failed: {exc}", file=sys.stderr)
                return 4
            name = model.replace("/", "_")
            target = out / f"{name}-{number}.audio"
            await http.download(
                done.output,
                target,
                hosts=config.provider.output_hosts,
                max_bytes=20_000_000,
            )
            target = target.rename(target.with_suffix(f".{audio_extension(target)}"))
            reported = done.reported_usd
            spent += reported if reported is not None else Decimal(0)
            print(f"{model} #{number}: {target.name} (fal reports ${reported})")
    print(f"fal reported ${spent} in all; expected ${expected:.4f}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("voice", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--approve-cost", type=Decimal, required=True, metavar="USD")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args.voice, args.out, args.approve_cost)))


if __name__ == "__main__":
    main()
