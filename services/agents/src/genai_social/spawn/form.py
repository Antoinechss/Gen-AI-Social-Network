"""What a person gives to spawn a genial, and the free checks on it."""

import json
import re
from collections.abc import Mapping
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from genai_social.spawn.config import FormLimits

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

URL = re.compile(
    r"https?://|www\.|\b[a-z0-9-]+\.(?:com|net|org|io|app|me|co)\b", re.IGNORECASE
)
EMAIL = re.compile(r"\S+@\S+\.\S+")
PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
HANDLE_AT = re.compile(r"(?:^|\s)@\w{2,}")


MIN_AGE = 18
MAX_AGE = 99


class SpawnForm(BaseModel):
    """The owner's form: every field is required. The limits are in config/spawn.toml
    and are checked by `check_form`, so that the config is the one place for them.

    `age` and `gender` are required for a new form (`check_form`), and optional here only
    so that runs made before they existed still decode."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: Text = Field(description="The genial's name.")
    look: Text = Field(description="What the character looks like.")
    personality: Text = Field(description="Who the character is, in free text.")
    age: int | None = Field(
        default=None,
        ge=MIN_AGE,
        le=MAX_AGE,
        description="How old the character is: an adult.",
    )
    gender: Text | None = Field(
        default=None,
        description="Woman, man, non-binary, or the person's own words.",
    )
    voice: Text = Field(description="One line on how the character sounds.")
    story: Text = Field(description="The start of the character's story.")
    city: Text = Field(description="Home city.")
    confirmed: bool = Field(
        description="The person confirms an original adult character, not a real person "
        "or an existing character."
    )

    @model_validator(mode="after")
    def _confirmed(self) -> Self:
        if not self.confirmed:
            raise ValueError("the confirmation is required")
        return self


class FormProblem(ValueError):
    """The form can't be used. The message is for the person, and never quotes the text."""


def check_form(form: SpawnForm, limits: FormLimits) -> None:
    """Free checks, before any paid call. Raises FormProblem."""
    if len(form.name) < limits.name_min:
        raise FormProblem(f"the name has fewer than {limits.name_min} characters")
    for label, value, most in (
        ("name", form.name, limits.name_max),
        ("look", form.look, limits.look_max),
        ("voice", form.voice, limits.voice_max),
        ("story", form.story, limits.story_max),
        ("city", form.city, limits.city_max),
        ("gender", form.gender or "", limits.gender_max),
        ("personality", form.personality, limits.personality_max),
    ):
        if len(value) > most:
            raise FormProblem(f"the {label} has more than {most} characters")
    if form.age is None or form.gender is None:
        raise FormProblem("the age and the gender are required")
    if "\n" in form.voice or "\n" in form.name or "\n" in form.gender:
        raise FormProblem("the name and the voice are one line each")
    for label, value in fields_of(form):
        if URL.search(value) or EMAIL.search(value) or HANDLE_AT.search(value):
            raise FormProblem(f"the {label} has a link, an address or a handle")
        if PHONE.search(value):
            raise FormProblem(f"the {label} has a phone number")


def fields_of(form: SpawnForm) -> list[tuple[str, str]]:
    return [
        ("name", form.name),
        ("age", str(form.age or "")),
        ("gender", form.gender or ""),
        ("look", form.look),
        ("personality", form.personality),
        ("voice", form.voice),
        ("story", form.story),
        ("city", form.city),
    ]


def text_for_judge(form: SpawnForm) -> str:
    """Everything the form says, as the judge reads a spawn form."""
    return json.dumps(dict(fields_of(form)), ensure_ascii=False)


def who(form: SpawnForm) -> str:
    """ "A 24-year-old woman": the age and gender the person gave, for the prompts that
    describe the character (the look, the voice). Empty for a run made before they
    existed."""
    if form.age is None or not form.gender:
        return ""
    gender = form.gender.strip()
    if gender.lower().replace(" ", "-") in ("non-binary", "nonbinary", "enby"):
        gender = "non-binary person"
    return f"A {form.age}-year-old {gender}"


REQUEST_FIELDS = {
    "name": "name",
    "age": "age",
    "gender": "gender",
    "look": "look",
    "personality": "personality",
    "voice": "voice",
    "story": "story",
    "home_city": "city",
    "confirmed_original": "confirmed",
}
"""The public spawn request (`CreateSpawnRequest`, contract 0.15.0) -> the form. Every
field of the request but `show_credit` (a setting of the owner's, not of the genial's
form): a field the request gains must be mapped here, or the request is refused."""


def form_from_stored(stored: Mapping[str, Any]) -> SpawnForm:
    """The form of a spawn as services/api keeps it in `platform.spawns.form`: already the
    `SpawnForm` (its `clean_form`: `city`, `confirmed`), not the public request. Raises
    ValueError (a pydantic ValidationError is one) for a field it doesn't know or a missing
    one."""
    return SpawnForm.model_validate(dict(stored))


def form_from_request(request: Mapping[str, Any]) -> SpawnForm:
    """The form of a spawn request as services/api stores it. Raises ValueError (a
    pydantic ValidationError is one) for a field it doesn't know, a missing one, or an
    age under 18: no run is made from it (`check_form` and the judge come next)."""
    unknown = set(request) - REQUEST_FIELDS.keys() - {"show_credit"}
    if unknown:
        raise ValueError(
            f"the request has fields the form doesn't know: {sorted(unknown)}"
        )
    missing = REQUEST_FIELDS.keys() - request.keys()
    if missing:
        raise ValueError(f"the request lacks: {sorted(missing)}")
    return SpawnForm.model_validate(
        {form_name: request[name] for name, form_name in REQUEST_FIELDS.items()}
    )
