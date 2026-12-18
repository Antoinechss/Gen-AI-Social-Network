"""The bench's genials: the owner's forms, written once into character files by the real
spawn text step (no picture, voice or video), then saved and reused by every run.

The written files are model output: they are kept in .lab/bench/characters/ (never in
Git: the repository is public). A genial from the server (Elias) is copied there by hand
(docs/runbooks/engine-bench.md). `--fake` writes canned files instead, free, to try the
bench."""

import re
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.agents.schemas.persona import Persona
from genai_social.spawn.expand import SpawnLLM, build_persona, draft_persona
from genai_social.spawn.form import SpawnForm
from tests.simulation.lab import load_persona
from tests.simulation.lab_form import load_form

FORMS = Path(__file__).parent / "forms"
CHARACTERS = SERVICE_ROOT / ".lab" / "bench" / "characters"
FAKE_CHARACTERS = SERVICE_ROOT / ".lab" / "bench" / "fake-characters"
WRITTEN_ON = datetime(2026, 12, 1, tzinfo=UTC)


def form_names() -> list[str]:
    return sorted(path.stem for path in FORMS.glob("*.toml"))


def bench_id(name: str) -> UUID:
    """The same id for the same genial in every run, so runs compare."""
    return uuid5(NAMESPACE_URL, f"genials-bench/{name}")


def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


async def write_character(name: str, form: SpawnForm, llm: SpawnLLM) -> Persona:
    """The genial a spawn would make of the form, awake, with no media. Its handle is the
    form's name, so that every run and page names it the same way."""
    draft = await draft_persona(llm, form)
    draft = draft.model_copy(update={"handle": slug(name)})
    persona = build_persona(
        form,
        draft,
        style_key="bench",
        angle_names=("side", "front_full"),
        persona_id=bench_id(name),
        now=WRITTEN_ON,
    )
    voice = persona.module.voice.model_copy(update={"voice_id": "bench"})
    return persona.model_copy(
        update={
            "core": persona.core.model_copy(update={"status": "active"}),
            "module": persona.module.model_copy(update={"voice": voice}),
        }
    )


async def write_all(names: Sequence[str], llm: SpawnLLM, folder: Path) -> list[Path]:
    """Write each form's character file into `folder`, one paid call each with a real
    model. A file already there is kept: delete it to write it again."""
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for name in names:
        path = folder / f"{name}.json"
        if path.exists():
            continue
        form = load_form(str(FORMS / f"{name}.toml")).form
        persona = await write_character(name, form, llm)
        path.write_text(persona.model_dump_json(indent=2) + "\n")
        written.append(path)
    return written


def missing(names: Sequence[str], folder: Path) -> list[str]:
    return [n for n in names if not (folder / f"{n}.json").exists()]


def load_character(name: str, folder: Path) -> Persona:
    """A saved character file (or a persona row's `data` copied from the server)."""
    path = folder / f"{name}.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"no character file for {name!r} in {folder}: write it first "
            "(python -m tests.simulation.bench characters)"
        )
    persona = load_persona(str(path))
    if persona.core.status != "active":
        persona = persona.model_copy(
            update={"core": persona.core.model_copy(update={"status": "active"})}
        )
    return persona


def saved_names(folder: Path) -> list[str]:
    return sorted(p.stem for p in folder.glob("*.json"))
