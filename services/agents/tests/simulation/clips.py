"""python -m tests.simulation.clips [--max-usd USD] [--make N] [--voice ID]

The clips lab (ADR 0078): three big moments of Elias, written by the real posting steps
from a plan to the generation spec (DraftText to IdentityInjection, the frontier and mid
models), then the exact Kling 4.0 request each one sends: its shots, what each says, and
each shot's prompt.

- Without --max-usd: the canned model writes the specs. Free; it checks the tool only.
- With --max-usd and no --make: the real text models write the specs (cents). No media.
- With --make N: then the first N are made with Kling (about USD 3.93 each), frame
  checked (ADR 0078: one more video if a body is broken) and saved as
  .lab/clips/<name>.mp4. No music: the worker mixes it on what is kept.

Elias's files (persona.json, his reference images and voice.mp3) are read from
.lab/joint/elias_builds/ and copied to .lab/clips/. His Kling voice id is passed with
--voice (agent.media_voices on the server). Every paid call goes through PaidCalls and a
spend gate (the cap); each job is saved in .lab/clips/ before it is sent and a second run
continues it."""

import argparse
import asyncio
import hashlib
import shutil
import sys
from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.agents.reasoning.context import PipelineContext, StepFailed
from genai_social.agents.reasoning.frame_check import checked_video
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.schemas.loop import GenerationSpec, PostPlan
from genai_social.agents.schemas.persona import Persona
from genai_social.llm.prices import Units, load_price_book
from genai_social.media.client import WORK_KEY, Asset
from genai_social.media.config import load_media_config
from genai_social.spawn.cartoon_media import styled_video
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.style import load_style
from tests.fakes import FakeDeps, FakeLLM, FakeMedia, FakeMemory
from tests.helpers import OBSERVATION

LAB = SERVICE_ROOT / ".lab"
SOURCE = LAB / "joint" / "elias_builds"
OUT = LAB / "clips"
HANDLE = "elias_builds"
SECONDS = 25
STYLE_URL = "https://weights.invalid/lora.safetensors"
"""Only images use the LoRA's weights: a video sends none, so none is needed here."""

BASE: dict[str, Any] = {
    "format": "video",
    "caption_draft": "",
    "hashtags": (),
    "rationale": "A big moment of his story.",
    "looking_back": "His last posts were his evening walks and long days at work.",
    "kind": "difficult",
    "ending": "open",
}
EXAMPLES: tuple[tuple[str, dict[str, Any]], ...] = (
    (
        "rooftop",
        {
            "topic": "the envelope on the rooftop",
            "angle": "Theo, the rival who got his promotion, hands him a rival company's offer",
            "hook": "The man who took my job just handed me a way out.",
            "mood": "tense",
            "place": "a rooftop party in Brooklyn at night, the skyline behind",
            "people": ("Theo",),
            "event": "conflict",
            "change": "Elias holds an offer from the company he swore he'd beat.",
            "open_question": "Does he open it in front of Theo?",
        },
    ),
    (
        "night-ride",
        {
            "topic": "the prototype that went missing",
            "angle": "the night before the demo his prototype is gone, and a message says where",
            "hook": "My prototype vanished twelve hours before the demo.",
            "mood": "urgent",
            "place": "a yellow cab over the Manhattan Bridge, then a lit warehouse door",
            "people": ("Mara",),
            "event": "surprise",
            "change": "He finds out who took it.",
            "open_question": "Why would Mara take it?",
        },
    ),
    (
        "lisbon",
        {
            "topic": "the investor in Lisbon",
            "angle": "an investor wants to meet tomorrow; he flies overnight, and it's Clara",
            "hook": "I flew all night to meet an investor. It was my ex.",
            "mood": "charged",
            "place": "JFK at night, a taxi into Lisbon at dawn, a cafe terrace",
            "people": ("Clara",),
            "event": "romance",
            "change": "The investor who can save his project is the woman who left him.",
            "open_question": "Does he take her money?",
        },
    ),
)


def plans() -> list[tuple[str, PostPlan]]:
    return [(name, PostPlan.model_validate(BASE | fields)) for name, fields in EXAMPLES]


def elias(voice: str | None, source: Path = SOURCE) -> Persona:
    """Elias as on the server, his files copied under .lab/clips/assets/personas/."""
    persona = Persona.model_validate_json((source / "persona.json").read_text())
    folder = OUT / "assets" / "personas" / HANDLE
    folder.mkdir(parents=True, exist_ok=True)
    for name in (*persona.module.reference_images, "voice.mp3"):
        file = source / Path(name).name
        if not file.is_file():
            sys.exit(f"{file} is missing")
        shutil.copyfile(file, folder / file.name)
    voice_profile = persona.module.voice
    assert voice_profile is not None
    update: dict[str, Any] = {"clip": f"assets/personas/{HANDLE}/voice.mp3"}
    if voice:
        update["voice_id"] = voice
    module = persona.module.model_copy(
        update={"voice": voice_profile.model_copy(update=update)}
    )
    return persona.model_copy(update={"module": module})


async def specs(
    persona: Persona, llm: Any, names: Sequence[str] = ()
) -> list[tuple[str, GenerationSpec | None, str]]:
    """Each example's spec, written by the real steps between the plan and the media."""
    fakes = FakeDeps(llm, OBSERVATION, FakeMemory(), persona, FakeMedia())
    deps = replace(fakes.deps, llm=llm)
    steps = build_pipeline(persona, deps)
    names_of = [s.name for s in steps]
    writing = steps[names_of.index("DraftText") : names_of.index("Generate")]
    found = []
    for name, plan in plans():
        if names and name not in names:
            continue
        ctx = PipelineContext(persona=persona, observation=OBSERVATION, plan=plan)
        result = await run_pipeline(writing, ctx)
        why = result.reason or result.status
        found.append((name, result.context.spec, why))
    return found


def kling_request(
    client: Any, spec: GenerationSpec, persona: Persona
) -> dict[str, Any]:
    folder = OUT / "assets" / "personas" / HANDLE
    references = [
        Asset(folder / Path(n).name, (folder / Path(n).name).read_bytes())
        for n in persona.module.reference_images
    ]
    request = client._build(spec, references, "(Elias's voice)")
    try:
        client._check(request)  # what fal would refuse, said before anything is paid
    except StepFailed as error:
        return dict(request.body) | {"refused": str(error)}
    return dict(request.body)


def shown(
    name: str, spec: GenerationSpec | None, why: str, body: dict[str, Any]
) -> str:
    if spec is None:
        return f"## {name}\n\nNo spec: {why}\n"
    lines = [
        f"## {name}",
        "",
        f"Shared: {spec.prompt}",
        f"Narration: {spec.narration_script}",
        "",
    ]
    lines += ["| # | s | says | shows |", "|---|---|---|---|"]
    for n, shot in enumerate(spec.shots, start=1):
        lines.append(
            f"| {n} | {shot.duration_s} | {shot.says or '(music)'} | {shot.prompt} |"
        )
    lines += [
        "",
        f"Kling: {body.get('duration')} s, {len(body.get('elements', []))} element(s), "
        f"{sum(len(s['prompt']) for s in body.get('multi_prompt', []))} characters"
        + (f" (refused: {body['refused']})" if "refused" in body else ""),
        "",
    ]
    for n, shot in enumerate(body.get("multi_prompt", []), start=1):
        text = shot["prompt"].replace("\n", " / ")
        lines.append(f"{n}. ({shot['duration']} s) {text}")
    return "\n".join(lines) + "\n"


def video_usd() -> Decimal:
    model = load_media_config("fal").provider.video_with_references
    from datetime import UTC, datetime

    units = Units(audio_seconds=Decimal(SECONDS))
    return load_price_book().cost(f"fal/{model}", units, datetime.now(UTC)).usd


def client_for(calls: Any, key: Any) -> Any:
    from genai_social.media.fal import FalMediaClient
    from genai_social.media.frames import FfmpegFrames
    from genai_social.media.http import HttpsClient
    from genai_social.media.storage import LocalMediaStorage
    from genai_social.spawn.frames import CartoonFrames
    from genai_social.spawn.jobs import FileMediaJobs

    return FalMediaClient(
        api_key=key,
        video_seconds=SECONDS,
        config=load_media_config("fal"),
        calls=calls,
        jobs=FileMediaJobs(OUT),
        storage=LocalMediaStorage(OUT / "media"),
        frames=CartoonFrames(FfmpegFrames()),
        http=HttpsClient(),
        assets=OUT,
    )


async def run(args: argparse.Namespace) -> None:
    from pydantic import SecretStr

    from genai_social.fakes.llm import CannedLLM

    style = load_style(load_spawn_config(), STYLE_URL)
    persona = elias(args.voice, args.elias)
    paid = args.max_usd is not None
    usd = video_usd()
    print(
        f"Text: the frontier and mid models, about 6 calls a post, under USD 0.10 each. "
        f"Media: fal/kling 4.0, {args.make or 0} video(s) of {SECONDS} s at about "
        f"USD {usd:.2f} each, one more each if the frame check sees a broken body."
    )
    from genai_social.llm.metering import PaidCalls
    from tests.fakes import FakePersonas, FakeTracer
    from tests.simulation.lab_llm import LabGate, LabLedger, real_llm

    gate = LabGate(args.max_usd or Decimal(0), out=print)
    ledger = LabLedger(gate)
    unlimited = Decimal(1_000_000)
    calls = PaidCalls(
        ledger=ledger,
        prices=load_price_book(),
        personas=FakePersonas(persona),
        tracer=FakeTracer(),
        daily_budget_eur=unlimited,
        weekly_media_budget_eur=unlimited,
        persona_daily_budget_eur=unlimited,
        usd_to_eur=Decimal(1),
        gate=gate,
    )
    if not paid:
        written = await specs(persona, CannedLLM(), args.only)
        client = client_for(calls, SecretStr("dry"))
        for name, spec, why in written:
            body = (
                kling_request(client, styled_video(spec, style), persona)
                if spec
                else {}
            )
            print(shown(name, spec, why, body))
        print(
            "Canned model: nothing was paid. Pass --max-usd to have the real models write."
        )
        return
    from genai_social.settings import get_settings

    settings = get_settings()
    if settings.anthropic_api_key is None:
        sys.exit("set ANTHROPIC_API_KEY (the environment or .env)")
    llm = real_llm([persona], settings.anthropic_api_key, ledger)
    written = await specs(persona, llm, args.only)
    key = settings.fal_key if args.make else SecretStr("dry")
    client = client_for(calls, key)
    report, refused = [], set()
    for name, spec, why in written:
        body = kling_request(client, styled_video(spec, style), persona) if spec else {}
        report.append(shown(name, spec, why, body))
        if "refused" in body:
            refused.add(name)
    (OUT / f"dry-run{args.suffix}.md").write_text(
        "# Clips lab: shot lists and prompts\n\n" + "\n".join(report)
    )
    print("\n".join(report))
    print(
        f"written: {OUT / f'dry-run{args.suffix}.md'}; "
        f"text spent about USD {ledger.total:.3f}"
    )
    if not args.make:
        return
    if key is None:
        sys.exit("FAL_KEY is not set (the environment or .env)")
    voice = persona.module.voice
    assert voice is not None and voice.clip is not None
    clip = (OUT / voice.clip).read_bytes()
    await client._jobs.save_voice("fal", hashlib.sha256(clip).hexdigest(), args.voice)
    deps = replace(
        FakeDeps(FakeLLM([]), OBSERVATION, FakeMemory(), persona).deps,
        llm=llm,
        media=client,
    )
    made = [(n, s) for n, s, _ in written if s is not None and n not in refused][
        : args.make
    ]
    for name, spec in made:
        token = WORK_KEY.set(f"clips/{name}{args.suffix}")
        try:
            styled = styled_video(spec, style)
            uri = await client.generate(styled, persona=persona, step="Generate")
            kept, notes = await checked_video(deps, persona, styled, uri, "Generate")
        except Exception as error:  # noqa: BLE001  (stop: the next would fail the same way)
            print(f"{name}: failed ({type(error).__name__}: {str(error)[:300]})")
            break
        finally:
            WORK_KEY.reset(token)
        target = OUT / f"{name}{args.suffix}.mp4"
        shutil.copyfile(client._storage.path(kept), target)
        print(f"{name}: {target} {' '.join(notes)}")
    print(f"spent about USD {ledger.total:.3f} of the cap of USD {args.max_usd}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="tests.simulation.clips")
    parser.add_argument(
        "--max-usd", type=Decimal, help="real models, at most this much"
    )
    parser.add_argument("--make", type=int, default=0, help="make the first N videos")
    parser.add_argument("--voice", help="Elias's Kling voice id")
    parser.add_argument("--elias", type=Path, default=SOURCE, help="Elias's folder")
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        choices=[name for name, _ in EXAMPLES],
        help="only this example (again for more)",
    )
    parser.add_argument(
        "--suffix", default="", help="added to the files' names, to keep the old ones"
    )
    args = parser.parse_args()
    if args.make and (args.max_usd is None or not args.voice):
        sys.exit("--make needs --max-usd and --voice")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
