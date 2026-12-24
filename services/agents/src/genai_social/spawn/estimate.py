"""What a spawn command would cost, before it runs: the model, the number of calls and the
estimated USD of each, from the same prices and worst cases the spend gate checks.

A command that pays prints this and stops unless the person gives `--max-usd`."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.llm.prices import PriceBook, Units, load_price_book
from genai_social.media.config import ProviderConfig, load_media_config
from genai_social.settings import Settings
from genai_social.spawn.config import SpawnConfig
from genai_social.spawn.run import SpawnRun
from genai_social.spawn.voice_line import clip_line_fits

PAYING = ("new", "looks", "angles", "voices", "intro")
LLM_INPUT_TOKENS = 8000
"""More than any spawn prompt: the estimate is a worst case, like the gate's."""
VOICE_CREATE = Units(requests=1)


@dataclass(frozen=True)
class Line:
    what: str
    model: str
    count: int
    each_usd: Decimal

    @property
    def total_usd(self) -> Decimal:
        return self.each_usd * self.count


def _llm(step: str, tier: str, what: str) -> Line:
    from genai_social.llm.gateway import price_usd

    spec = load_llm_model_map().spec_for("default", tier, step)  # type: ignore[arg-type]
    each = price_usd(spec.model, LLM_INPUT_TOKENS, spec.max_output_tokens)
    return Line(what, spec.model, 1, each)


def _fal(prices: PriceBook, model: str, units: Units, what: str, count: int) -> Line:
    each = prices.cost(f"fal/{model}", units, datetime.now(UTC)).usd
    return Line(what, f"fal/{model}", count, each)


def _checked(
    models: Callable[[str, str, str], Line],
    prices: PriceBook,
    image_model: str,
    count: int,
    checked: bool,
    what: str,
) -> list[Line]:
    """The look check of each picture, and what a failed check would cost (ADR 0040): the
    picture drawn once more and checked again."""
    if not checked or count <= 0:
        return []
    check = models("SpawnLookCheck", "frontier", f"check each {what}")
    redraw = _fal(
        prices,
        image_model,
        Units(images=1),
        f"only if a {what} fails: drawn once more",
        count,
    )
    return [
        replace(check, count=count),
        redraw,
        replace(check, count=count, what=f"only if a {what} fails: checked again"),
    ]


def _clip(run: SpawnRun | None, settings: Settings) -> bool:
    """A run keeps its kind of voice; a new one takes the setting's."""
    if run is not None:
        return run.voice_kind == "clip"
    return settings.spawn_voice == "kling"


def image_models(media: ProviderConfig, config: SpawnConfig) -> tuple[str, str]:
    """(new images, images from a reference): the LoRA's when the style is the LoRA."""
    if (
        config.style.kind == "lora"
        and media.image_lora
        and media.image_lora_with_references
    ):
        return media.image_lora, media.image_lora_with_references
    return media.image or "", media.image_with_references or ""


def estimate(
    command: str,
    run: SpawnRun | None,
    config: SpawnConfig,
    settings: Settings,
    *,
    redo: bool = False,
    silent: bool = False,
    plan_given: bool = False,
    angle_count: int | None = None,
    prices: PriceBook | None = None,
    models: Callable[[str, str, str], Line] = _llm,
) -> list[Line]:
    """The paid calls the command would make with this settings' backends (the worst case:
    lines that say "only if" are calls that may not happen); empty for a command that pays
    nothing, or when its backends are fake."""
    prices = prices or load_price_book()
    media = load_media_config("fal").provider
    real_llm = settings.llm_backend == "litellm"
    real_media = settings.media_backend != "fake"
    new_image, from_reference = image_models(media, config)
    lines: list[Line] = []
    if command == "new" and real_llm:
        lines += [
            models("Moderation", "cheap", "judge the form (spawn, fails closed)"),
            models("SpawnExpand", "mid", "write the persona file"),
        ]
    elif command == "looks" and real_media and run is not None:
        count = len(config.looks) if redo else len(config.looks) - len(run.looks)
        lines.append(_fal(prices, new_image, Units(images=1), "look options", count))
        lines += _checked(models, prices, new_image, count, real_llm, "look")
    elif command == "angles" and real_media and run is not None:
        count = (
            angle_count
            if angle_count is not None
            else len(config.angles) - len(run.angles)
        )
        lines.append(
            _fal(prices, from_reference, Units(images=1), "reference angles", count)
        )
        lines += _checked(models, prices, from_reference, count, real_llm, "angle")
    elif command == "voices" and _clip(run, settings):
        if real_llm and (
            run is None
            or not run.voice_text
            or not clip_line_fits(run.voice_text, config.voice)
        ):
            lines.append(
                models("SpawnVoiceLine", "cheap", "write the line the clip says")
            )
        if real_media:
            length = Units(audio_seconds=Decimal(config.voice.clip.seconds))
            video = media.video_with_references
            lines.append(_fal(prices, video, length, "one voice clip", 1))
    elif command == "voices" and real_media and media.voice_design:
        units = Units(
            characters=config.voice.line_max_chars
        )  # the line is at most this
        if real_llm and (run is None or not run.voice_text):
            lines.append(
                models("SpawnVoiceLine", "cheap", "write the line the samples say")
            )
        lines.append(
            _fal(prices, media.voice_design, units, "design the voice samples", 1)
        )
        lines.append(
            _fal(
                prices,
                media.voice_design,
                units,
                "only if fewer than 3 samples come back: one top-up call",
                1,
            )
        )
        if media.voice_design_fallback:
            lines.append(
                _fal(
                    prices,
                    media.voice_design_fallback,
                    units,
                    "only if the first fails: its fallback and one top-up",
                    2,
                )
            )
    elif command == "intro" and run is not None:
        if real_llm and not plan_given and run.intro_plan is None:
            if not silent and not run.intro_script:
                lines.append(
                    models("SpawnIntroScript", "frontier", "write the intro's script")
                )
            lines.append(models("SpawnIntroPlan", "mid", "plan the intro's shots"))
        if real_media:
            seconds = Decimal(config.intro.seconds)
            video = media.video_with_references
            lines.append(
                _fal(prices, video, Units(audio_seconds=seconds), "the intro video", 1)
            )
            if not silent and media.voice:
                lines.append(
                    _fal(prices, media.voice, VOICE_CREATE, "create the voice", 1)
                )
    return [line for line in lines if line.count > 0]


def total(lines: list[Line]) -> Decimal:
    return sum((line.total_usd for line in lines), Decimal(0))


def render(lines: list[Line], out: Callable[[str], None]) -> None:
    out("This would make paid calls (nothing was sent):")
    for line in lines:
        out(
            f"  {line.model}: {line.count} call(s) x USD {line.each_usd:.4f} = "
            f"USD {line.total_usd:.4f}  ({line.what})"
        )
    out(f"  estimated total: USD {total(lines):.4f}")
    out(
        "Run it again with --max-usd AMOUNT (at least the total) to go ahead: every "
        "call is logged, and refused above the cap."
    )
