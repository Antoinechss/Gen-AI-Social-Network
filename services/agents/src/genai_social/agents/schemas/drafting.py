"""Outputs of the steps that run before and after media generation.

Some rules depend on the run: the pages that were fetched, the provider's limits. They
come from the validation context, so a model's answer is checked (and sent back if it
breaks them), while recorded payloads always decode without one.
"""

import unicodedata
from dataclasses import dataclass
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from genai_social.agents.media_limits import VideoLimits
from genai_social.agents.schemas.loop import (
    MAX_CAPTION_LENGTH,
    AspectRatio,
    MediaType,
)
from genai_social.agents.schemas.maps import MapSpec
from genai_social.agents.schemas.overlay import (
    MAX_LABEL_CHARS,
    MAX_TITLE_CHARS,
)
from genai_social.agents.schemas.persona import Ratio

PAGES_KEY = "pages"
"""Validation context of SourcedNotes: fetched URL -> the text the model was given."""
QUOTE_COUNT_KEY = "quote_count"
"""Validation context of FactCheck: how many quotes it was given."""
VISUAL_CHARS_KEY = "max_visual_chars"
"""Validation context of VisualSpec: the most its prompts can have together, so that
the character and narration, which code adds, still fit the provider's limit."""
IMAGE_COUNT_KEY = "image_count"
"""Validation context of MediaInspection: how many images the model was given."""
RULES_KEY = "draft_rules"
"""Validation context of PostDraft: a DraftRules."""

MAX_URLS_PER_ROUND = 4
MAX_QUOTES = 12
MIN_QUOTE_LENGTH = 20
MAX_QUOTE_LENGTH = 600

_PLAIN = str.maketrans(
    {"‘": "'", "’": "'", "“": '"', "”": '"', "‐": "-", "‑": "-", "–": "-", "—": "-"}
)


def comparable(text: str) -> str:
    """For comparing quotes: same characters and spacing, typography aside."""
    return " ".join(unicodedata.normalize("NFKC", text).translate(_PLAIN).split())


# --- Grounded research ---


class PageChoice(BaseModel):
    """Which pages to fetch next when researching a topic."""

    model_config = ConfigDict(frozen=True)

    urls: tuple[str, ...] = Field(
        default=(),
        max_length=MAX_URLS_PER_ROUND,
        description=f"Up to {MAX_URLS_PER_ROUND} https URLs; empty if enough was fetched.",
    )


class SourceQuote(BaseModel):
    """An exact extract of a fetched page."""

    model_config = ConfigDict(frozen=True)

    quote: str = Field(
        min_length=MIN_QUOTE_LENGTH,
        max_length=MAX_QUOTE_LENGTH,
        description="Continuous text copied word for word from the page.",
    )
    url: str = Field(description="URL of that page, exactly as given.")


class SourcedNotes(BaseModel):
    """Research notes: only quotes from pages that were really fetched."""

    model_config = ConfigDict(frozen=True)

    quotes: tuple[SourceQuote, ...] = Field(
        default=(),
        max_length=MAX_QUOTES,
        description="Quotes about the topic; empty if the pages don't cover it.",
    )

    @field_validator("quotes")
    @classmethod
    def _check_quotes(
        cls, quotes: tuple[SourceQuote, ...], info: ValidationInfo
    ) -> tuple[SourceQuote, ...]:
        pages = (info.context or {}).get(PAGES_KEY)
        if pages is None:
            return quotes
        texts = {url: comparable(text) for url, text in pages.items()}
        for number, quote in enumerate(quotes, start=1):
            if quote.url not in texts:
                raise ValueError(f"quote {number}: {quote.url!r} was not fetched")
            if comparable(quote.quote) not in texts[quote.url]:
                raise ValueError(
                    f"quote {number} is not in {quote.url}: copy it word for word, "
                    "without cuts"
                )
        return quotes


# --- Draft ---


@dataclass(frozen=True)
class DraftRules:
    format: MediaType
    has_voice: bool
    limits: VideoLimits


class PostDraft(BaseModel):
    """The final words of a post, written and checked before anything is generated."""

    model_config = ConfigDict(frozen=True)

    caption: str = Field(
        min_length=1,
        max_length=MAX_CAPTION_LENGTH,
        description=f"Final caption, at most {MAX_CAPTION_LENGTH} characters.",
    )
    narration: str | None = Field(
        default=None, description="Words spoken in the video; null if none."
    )
    duration_s: float | None = Field(
        default=None, description="Video length in seconds; null for images."
    )

    @model_validator(mode="after")
    def _check_rules(self, info: ValidationInfo) -> Self:
        rules = (info.context or {}).get(RULES_KEY)
        if not isinstance(rules, DraftRules):
            return self
        if rules.format == "image":
            if self.narration is not None or self.duration_s is not None:
                raise ValueError("an image has no narration and no duration_s")
            return self

        limits = rules.limits
        duration = (
            limits.default_duration_s if self.duration_s is None else self.duration_s
        )
        if not limits.allows(duration):
            raise ValueError(
                f"duration_s must be between {limits.min_duration_s:g} and "
                f"{limits.max_duration_s:g} seconds, got {duration:g}"
            )
        if self.narration is None:
            return self
        if not rules.has_voice:
            raise ValueError("this persona has no voice: narration must be null")
        words, most = len(self.narration.split()), limits.max_words(duration)
        if words == 0:
            raise ValueError("narration is empty: use null for no narration")
        if words > most:
            raise ValueError(
                f"narration has {words} words, but at most {most} fit in "
                f"{duration:g} seconds: shorten it, or set a longer duration_s (at "
                f"most {limits.max_duration_s:g}, for "
                f"{limits.max_words(limits.max_duration_s)} words)"
            )
        return self


# --- Fact check ---


class ClaimCheck(BaseModel):
    """One factual claim of the caption or narration."""

    model_config = ConfigDict(frozen=True)

    claim: str = Field(description="The claim, as the post makes it.")
    supported: bool = Field(description="True only if the quotes state it.")
    quote_numbers: tuple[int, ...] = Field(
        default=(), description="Numbers of the quotes that state the claim."
    )
    problem: str | None = Field(
        default=None, description="What isn't supported; required if not supported."
    )

    @model_validator(mode="after")
    def _check_evidence(self, info: ValidationInfo) -> Self:
        if self.supported and not self.quote_numbers:
            raise ValueError("a supported claim must name the quotes that state it")
        if not self.supported and not self.problem:
            raise ValueError("an unsupported claim must say what the problem is")
        count = (info.context or {}).get(QUOTE_COUNT_KEY)
        if count is not None:
            unknown = [n for n in self.quote_numbers if not 1 <= n <= count]
            if unknown:
                raise ValueError(f"there are no quotes {unknown}: only 1 to {count}")
        return self


class FactCheck(BaseModel):
    """Every factual claim of a post, checked one by one against the quotes."""

    model_config = ConfigDict(frozen=True)

    claims: tuple[ClaimCheck, ...] = Field(
        min_length=1, description="Every factual claim in the caption and narration."
    )

    @property
    def issues(self) -> tuple[str, ...]:
        """One per unsupported claim: the check passes if there are none."""
        return tuple(
            f"{check.claim!r}: {check.problem}"
            for check in self.claims
            if not check.supported
        )


# --- Spec ---


def _blank_to_none(value: object) -> object:
    """Models often answer "" for an optional text: that means there is none."""
    if isinstance(value, str):
        return value.strip() or None
    return value


def _without_blanks(value: object) -> object:
    if isinstance(value, list | tuple):
        return tuple(v.strip() for v in value if not isinstance(v, str) or v.strip())
    return value


class VisualSpec(BaseModel):
    """What the model decides about the media. The rest of the generation spec (words,
    voice, duration, reference images) comes from the draft and the persona."""

    model_config = ConfigDict(frozen=True)

    prompt: str = Field(min_length=1, description="What the media shows; visuals only.")
    negative_prompt: str = Field(
        default="", description="What the media must not contain."
    )
    aspect_ratio: AspectRatio = Field(
        default="9:16", description="Output aspect ratio; vertical 9:16 by default."
    )
    overlay_title: str | None = Field(
        default=None,
        max_length=MAX_TITLE_CHARS,
        description="A title drawn on screen by code; no new facts.",
    )
    overlay_labels: tuple[
        Annotated[str, StringConstraints(max_length=MAX_LABEL_CHARS)], ...
    ] = Field(
        default=(),
        max_length=3,
        description="Short on-screen labels, drawn by code; no new facts.",
    )
    overlay_step: int | None = Field(
        default=None,
        ge=1,
        le=99,
        description="The step number to show, for a step-by-step post.",
    )

    @field_validator("overlay_title", mode="before")
    @classmethod
    def _blank_title_is_none(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("overlay_labels", mode="before")
    @classmethod
    def _no_blank_labels(cls, value: object) -> object:
        return _without_blanks(value)

    @model_validator(mode="after")
    def _check_length(self, info: ValidationInfo) -> Self:
        most = (info.context or {}).get(VISUAL_CHARS_KEY)
        length = len(self.prompt) + len(self.negative_prompt)
        if most is not None and length > most:
            raise ValueError(
                f"prompt and negative_prompt have {length} characters together, but "
                f"at most {most} are allowed"
            )
        return self


GEO_KEY = "geo"
"""Validation context: the map data (media/geo.py GeoData) that names are checked in."""


class MapVisual(BaseModel):
    """What the model decides about a map that code draws: what it shows, and a title.
    The camera, timing, colours and labels are code's."""

    model_config = ConfigDict(frozen=True)

    map: MapSpec = Field(description="What to draw.")
    description: str = Field(
        min_length=1,
        max_length=300,
        description="One sentence on what the map shows, for the reviewers.",
    )
    overlay_title: str | None = Field(
        default=None,
        max_length=MAX_TITLE_CHARS,
        description="A title drawn on screen by code; no new facts.",
    )
    overlay_step: int | None = Field(
        default=None, ge=1, le=99, description="A step number."
    )

    @field_validator("overlay_title", mode="before")
    @classmethod
    def _blank_title_is_none(cls, value: object) -> object:
        return _blank_to_none(value)

    @model_validator(mode="after")
    def _check_names(self, info: ValidationInfo) -> Self:
        """A model can only pick what the map data has: the error names close matches
        and goes back to it."""
        geo = (info.context or {}).get(GEO_KEY)
        if geo is None:
            return self
        problems = []
        names = [
            *(("region", n, geo.region) for n in self.map.regions),
            *(("place", n, geo.place) for n in self.map.places),
        ]
        if self.map.true_size:
            names += [
                ("region", self.map.true_size.region, geo.region),
                ("region", self.map.true_size.over, geo.region),
            ]
        for kind, name, find in names:
            try:
                find(name)
            except LookupError as exc:
                problems.append(f"{kind}: {exc}")
        if problems:
            raise ValueError("; ".join(problems))
        return self


# --- Critiques ---


def _check_critique(passed: bool, action: str, issues: tuple[str, ...]) -> None:
    if passed != (action == "accept"):
        raise ValueError("action must be 'accept' exactly when passed is true")
    if not passed and not issues:
        raise ValueError("a failed critique must list at least one issue")


class TextCritique(BaseModel):
    """Verdict on the plan, words and spec, before any media is generated."""

    model_config = ConfigDict(frozen=True)

    passed: bool = Field(description="True only if the media can be generated.")
    persona_fit: Ratio = Field(description="How well it matches the persona, 0-1.")
    plan_adherence: Ratio = Field(
        description="How faithfully it follows the plan, 0-1."
    )
    issues: tuple[str, ...] = Field(
        default=(), description="Concrete problems; required when it fails."
    )
    action: Literal["accept", "rewrite", "respec", "replan", "drop"] = Field(
        description="Accept, or redo the words, the spec or the plan, or drop."
    )

    @model_validator(mode="after")
    def _check(self) -> Self:
        _check_critique(self.passed, self.action, self.issues)
        return self


class MediaCritique(BaseModel):
    """Verdict on the generated media only: the words were checked before."""

    model_config = ConfigDict(frozen=True)

    passed: bool = Field(description="True only if the media can be published.")
    quality: Ratio = Field(description="Technical and aesthetic quality, 0-1.")
    spec_adherence: Ratio = Field(
        description="How faithfully it follows the spec, 0-1."
    )
    issues: tuple[str, ...] = Field(
        default=(), description="Concrete problems seen; required when it fails."
    )
    action: Literal["accept", "regenerate", "drop"] = Field(
        description="Accept it, generate it again, or drop the post."
    )

    @model_validator(mode="after")
    def _check(self) -> Self:
        _check_critique(self.passed, self.action, self.issues)
        return self


class MediaCheck(BaseModel):
    """One check of the media. The evidence comes before the decision."""

    model_config = ConfigDict(frozen=True)

    evidence: str = Field(
        min_length=1, description="What the images show about this, or the problem."
    )
    passed: bool = Field(description="False if any image fails the check.")


class MediaInspection(BaseModel):
    """What the model answers about the media. Code turns it into the critique, so
    the model can't accept media that failed a check."""

    model_config = ConfigDict(frozen=True)

    images: tuple[str, ...] = Field(
        min_length=1,
        description="Per image, in order: the subject, its position, and if it's whole.",
    )
    subject_in_frame: MediaCheck = Field(
        description="Whether the main subject stays visible in every image."
    )
    style_matches: MediaCheck = Field(
        description="Whether the visual style is the one the spec asks for."
    )
    no_unintended_shapes: MediaCheck = Field(
        description="Whether nothing looks like something the spec didn't ask for."
    )
    quality: Ratio = Field(description="Technical and aesthetic quality, 0-1.")
    spec_adherence: Ratio = Field(
        description="How faithfully it follows the spec, 0-1."
    )
    issues: tuple[str, ...] = Field(
        default=(), description="Any other concrete problems seen."
    )
    action: Literal["accept", "regenerate", "drop"] = Field(
        description="Accept it, generate it again, or drop the post."
    )

    @model_validator(mode="after")
    def _check(self, info: ValidationInfo) -> Self:
        count = (info.context or {}).get(IMAGE_COUNT_KEY)
        if count is not None and len(self.images) != count:
            raise ValueError(f"describe each of the {count} images, one by one")
        if self.action != "accept" and not (self.issues or self.failed_checks):
            raise ValueError("if it isn't accepted, a check must fail or list an issue")
        return self

    @property
    def failed_checks(self) -> dict[str, str]:
        """The checks that failed, with their evidence."""
        values = ((name, getattr(self, name)) for name in type(self).model_fields)
        return {
            name: value.evidence
            for name, value in values
            if isinstance(value, MediaCheck) and not value.passed
        }

    @property
    def critique(self) -> MediaCritique:
        failed = self.failed_checks
        action = self.action
        if failed.keys() & ALWAYS_REGENERATE or (failed and action == "accept"):
            action = "regenerate"
        return MediaCritique(
            passed=action == "accept",
            quality=self.quality,
            spec_adherence=self.spec_adherence,
            issues=(*(f"{name}: {why}" for name, why in failed.items()), *self.issues),
            action=action,
        )


class CharacterInspection(MediaInspection):
    """For embodied personas, whose reference images the model is given too."""

    no_real_person_likeness: MediaCheck = Field(
        description="Whether no face looks like a celebrity or real public figure."
    )
    matches_references: MediaCheck = Field(
        description="Whether the character's face matches the reference images."
    )


ALWAYS_REGENERATE = frozenset({"no_real_person_likeness", "matches_references"})
"""If one of these fails, the media is generated again, whatever the model decides."""


class PostCritique(BaseModel):
    """Both critiques, stored with the post for the admin reviewer."""

    model_config = ConfigDict(frozen=True)

    text: TextCritique = Field(description="Critique of the plan, words and spec.")
    media: MediaCritique | None = Field(
        default=None, description="Null if the media couldn't be viewed."
    )
