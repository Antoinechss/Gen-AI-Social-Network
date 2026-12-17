"""A spawn form in the lab (ADR 0054): the character file is written from it as a spawn
writes it, then lives the scenario. See lab_forms/brutus.toml."""

import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from genai_social.agents.schemas.persona import Persona
from genai_social.spawn.expand import SpawnLLM, build_persona, draft_persona
from genai_social.spawn.form import SpawnForm

FORMS = Path(__file__).parent / "lab_forms"


@dataclass(frozen=True)
class LabForm:
    form: SpawnForm
    watch: tuple[str, ...]
    """What the form pushes (a tic, an object): the page counts where it turns up."""


def load_form(name_or_path: str) -> LabForm:
    """A form file, or the name of one in lab_forms/."""
    path = Path(name_or_path)
    if not path.is_file():
        path = FORMS / f"{name_or_path}.toml"
    data = tomllib.loads(path.read_text())
    watch = tuple(data.pop("watch", ()))
    return LabForm(SpawnForm(confirmed=True, **data), watch)


async def written(lab_form: LabForm, llm: SpawnLLM) -> Persona:
    """The genial a spawn would make of the form, awake and with no media."""
    draft = await draft_persona(llm, lab_form.form)
    persona = build_persona(
        lab_form.form,
        draft,
        style_key="lab",
        angle_names=("side", "front_full"),
        now=datetime(2026, 12, 1, tzinfo=UTC),
    )
    voice = persona.module.voice.model_copy(update={"voice_id": "lab"})
    return persona.model_copy(
        update={
            "core": persona.core.model_copy(update={"status": "active"}),
            "module": persona.module.model_copy(update={"voice": voice}),
        }
    )
