"""Which personas a simulation runs: the imported ones by default."""

from genai_social.agents.schemas.persona import Persona
from genai_social.dev.seed import PERSONAS
from genai_social.personas.manifest import MANIFEST_NAME, REPO_FOLDER


def imported() -> list[Persona]:
    """The personas in services/agents/personas/, as committed (no database)."""
    return [
        Persona.model_validate_json(path.read_bytes())
        for path in sorted(REPO_FOLDER.glob("*.json"))
        if path.name != MANIFEST_NAME
    ]


def seeded() -> list[Persona]:
    return list(PERSONAS)


def available() -> dict[str, Persona]:
    return {p.core.handle: p for p in [*seeded(), *imported()]}


def default_personas() -> list[Persona]:
    """The imported personas, or the seed ones if there are none."""
    return imported() or seeded()
