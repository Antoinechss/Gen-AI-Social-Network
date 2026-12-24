"""Outputs of the steps that run before and after media generation.

Some rules depend on the run: the pages that were fetched, the provider's limits. They
come from the validation context, so a model's answer is checked (and sent back if it
breaks them), while recorded payloads always decode without one.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from genai_social.agents.media_limits import VideoLimits
from genai_social.agents.reasoning.style import StyleRules, without_okay_so
from genai_social.agents.schemas.loop import (
    MAX_ALT_TEXT,
    MAX_CAPTION_LENGTH,
    MAX_SHOTS,
    MAX_SLIDES,
    AspectRatio,
    MediaType,
    Slide,
)
from genai_social.agents.schemas.persona import Ratio
from genai_social.agents.script import script_problems

PAGES_KEY = "pages"
"""Validation context of SourcedNotes: fetched URL -> the text the model was given."""
QUOTE_COUNT_KEY = "quote_count"
"""Validation context of FactCheck: how many quotes it was given."""
VISUAL_CHARS_KEY = "max_visual_chars"
"""Validation context of VisualSpec: the most its prompts can have together, so that
the character and narration, which code adds, still fit the provider's limit."""
IMAGE_COUNT_KEY = "image_count"
"""Validation context of MediaInspection: how many images the model was given."""
SHOTS_KEY = "shot_rules"
"""Validation context of VisualSpec: a ShotRules, for a video."""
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
    style: StyleRules | None = None
    """The writing style to enforce; None for runs recorded before it existed."""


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

    @field_validator("caption", "narration", mode="before")
    @classmethod
    def _no_okay_so(cls, value: object) -> object:
        return without_okay_so(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def _check_rules(self, info: ValidationInfo) -> Self:
        rules = (info.context or {}).get(RULES_KEY)
        if not isinstance(rules, DraftRules):
            return self
        if rules.format == "image":
            if self.narration is not None or self.duration_s is not None:
                raise ValueError("an image has no narration and no duration_s")
            self._check_style(rules)
            return self
        self._check_style(rules)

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
            if rules.has_voice:
                raise ValueError(
                    "this character's video must be spoken: write the narration, "
                    "starting from the plan's hook (a short spoken line), not null"
                )
            return self
        if not rules.has_voice:
            raise ValueError("this persona has no voice: narration must be null")
        words, most = len(self.narration.split()), limits.max_spoken_words(duration)
        least = limits.min_spoken_words(duration)
        if words == 0:
            raise ValueError("narration is empty: use null for no narration")
        if words > most:
            why = (
                "music runs under it, and the last shot has no speech"
                if limits.silent_last
                else "music runs under it"
            )
            raise ValueError(
                f"narration has {words} words, but speech may fill at most "
                f"{limits.speech_share_max:.0%} of a video ({why}): at most {most} words "
                f"in {duration:g} seconds. Write it again in about "
                f"{max(most * 3 // 4, (least + most) // 2)} words: cut a whole sentence"
            )
        if words < least:
            raise ValueError(
                f"narration has {words} words, but the monologue runs to the end of the "
                f"video, its last line over the final shot: at least {least} words in "
                f"{duration:g} seconds. Write it again in about {(least + most) // 2} "
                "words: add a sentence"
            )
        if problems := script_problems(self.narration, max_words=most, linked=False):
            raise ValueError(
                "the narration must be one short spoken monologue (a hook, the reason, a "
                "punchline) of complete sentences, never fragments: "
                + "; ".join(problems)
            )
        return self

    def _check_style(self, rules: DraftRules) -> None:
        if rules.style is None:
            return
        problems = rules.style.caption_problems(self.caption)
        if self.narration:
            problems += rules.style.spoken_problems(self.narration)
        if problems:
            raise ValueError("; ".join(problems) + ": rewrite it more naturally")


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


SHOT_SUM_SLACK_S = 6
"""How far the shots' lengths may be from the video's, before the model is asked again."""


@dataclass(frozen=True)
class ShotRules:
    limits: VideoLimits
    duration_s: int


_VEHICLES = r"taxi|cab|car|uber|limo|bus|train|plane|subway|tram|van|truck"
_VEHICLE = re.compile(rf"\b({_VEHICLES})s?\b", re.IGNORECASE)
_RIDING = re.compile(
    rf"\b(in|inside|into|aboard|on board|rides?|riding)\s+(?:\w+\s+){{0,2}}({_VEHICLES})s?\b",
    re.IGNORECASE,
)
_SEATED = re.compile(
    r"\b(back ?seat|rear seat|passenger seat|front seat|(beside|next to) the driver"
    r"|behind the wheel|at the wheel|driv(es|ing)|window seat|aisle seat|at the window"
    r"|by the window|stand(s|ing))\b",
    re.IGNORECASE,
)


def seat_problem(shown: str) -> str | None:
    """Why a shot of someone riding a vehicle must say where they sit, or None (ADR 0079:
    Kling sat a taxi's passenger behind the wheel)."""
    vehicle = _VEHICLE.search(shown)
    if vehicle is None or not _RIDING.search(shown) or _SEATED.search(shown):
        return None
    return (
        f"shows someone riding a {vehicle.group(1).lower()}: say where they sit (in the "
        "back seat, beside the driver, at the window) or that they drive"
    )


class ShotDraft(BaseModel):
    """One shot as the model writes it. Code splits the narration between the shots."""

    model_config = ConfigDict(frozen=True)

    prompt: str = Field(min_length=1, description="What this shot shows; visuals only.")
    duration_s: int = Field(ge=1, le=30, description="Length of the shot in seconds.")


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
    alt_text: str = Field(
        default="",
        max_length=MAX_ALT_TEXT,
        description="Images: what the cover shows, for screen readers.",
    )
    more_slides: tuple[Slide, ...] = Field(
        default=(),
        max_length=MAX_SLIDES,
        description="Photo posts: up to 3 more images after the cover.",
    )
    shows_person: bool = Field(
        default=True,
        description="Photo posts: whether the character is in the cover image.",
    )
    shots: tuple[ShotDraft, ...] = Field(
        default=(),
        max_length=MAX_SHOTS,
        description="Videos: 7 or 8 short shots with cuts; prompt is what they share.",
    )

    @model_validator(mode="after")
    def _check_length(self, info: ValidationInfo) -> Self:
        most = (info.context or {}).get(VISUAL_CHARS_KEY)
        longest = max(
            len(p) for p in (self.prompt, *(s.prompt for s in self.more_slides))
        )
        longest += sum(len(s.prompt) for s in self.shots)
        length = longest + len(self.negative_prompt)
        if most is not None and length > most:
            raise ValueError(
                f"prompt and negative_prompt have {length} characters together, but "
                f"at most {most} are allowed: remove at least "
                f"{length - most * 3 // 4} characters"
            )
        return self

    @model_validator(mode="after")
    def _check_shots(self, info: ValidationInfo) -> Self:
        rules = (info.context or {}).get(SHOTS_KEY)
        if not isinstance(rules, ShotRules):
            return self
        limits, shots = rules.limits, self.shots
        if not limits.min_shots <= len(shots) <= limits.max_shots:
            raise ValueError(
                f"a video has {limits.min_shots} to {limits.max_shots} shots, with "
                f"cuts between them: got {len(shots)}"
            )
        if len(self.prompt) > limits.max_shared_chars:
            raise ValueError(
                f"prompt is the setting all shots share: at most "
                f"{limits.max_shared_chars} characters, got {len(self.prompt)}"
            )
        for number, shot in enumerate(shots, start=1):
            if len(shot.prompt) > limits.max_shot_prompt_chars:
                raise ValueError(
                    f"shot {number}'s prompt has {len(shot.prompt)} characters: at "
                    f"most {limits.max_shot_prompt_chars}"
                )
            if not limits.min_shot_s <= shot.duration_s <= limits.max_shot_s:
                raise ValueError(
                    f"shot {number} lasts {shot.duration_s} s: each shot lasts "
                    f"{limits.min_shot_s} to {limits.max_shot_s} s"
                )
        for number, shot in enumerate(shots, start=1):
            if problem := seat_problem(shot.prompt):
                raise ValueError(f"shot {number} {problem}")
        total = sum(s.duration_s for s in shots)
        # Models miscount: code evens out a small gap (`fit_durations`).
        if abs(total - rules.duration_s) > SHOT_SUM_SLACK_S:
            raise ValueError(
                f"the shots last {total} s together: they must add up to about "
                f"{rules.duration_s} s"
            )
        return self


class PhotoImage(BaseModel):
    """One image of a photo post, as the model writes it."""

    model_config = ConfigDict(frozen=True)

    prompt: str = Field(min_length=1, description="What it shows; visuals only.")
    alt_text: str = Field(
        min_length=1,
        max_length=MAX_ALT_TEXT,
        description="What it shows, for screen readers.",
    )


class PhotoSpec(BaseModel):
    """The images of a photo post, each a required field: asked for a list, the model
    wrote only the cover. Code, not the model, says who is in each (`photo_plan`)."""

    model_config = ConfigDict(frozen=True)

    negative_prompt: str = Field(default="", description="What no image must contain.")
    aspect_ratio: AspectRatio = Field(
        default="4:5", description="Output aspect ratio of all images."
    )
    image_1: PhotoImage = Field(description="The cover.")

    def images(self) -> tuple[PhotoImage, ...]:
        names = (n for n in type(self).model_fields if n.startswith("image_"))
        return tuple(getattr(self, n) for n in names)

    @model_validator(mode="after")
    def _check_length(self, info: ValidationInfo) -> Self:
        most = (info.context or {}).get(VISUAL_CHARS_KEY)
        length = max(len(i.prompt) for i in self.images()) + len(self.negative_prompt)
        if most is not None and length > most:
            raise ValueError(
                f"an image's prompt and negative_prompt have {length} characters "
                f"together, but at most {most} are allowed"
            )
        return self

    def to_visual(self, who: tuple[bool, ...]) -> VisualSpec:
        cover, *others = self.images()
        return VisualSpec(
            prompt=cover.prompt,
            negative_prompt=self.negative_prompt,
            aspect_ratio=self.aspect_ratio,
            alt_text=cover.alt_text,
            shows_person=who[0],
            more_slides=tuple(
                Slide(prompt=i.prompt, alt_text=i.alt_text, shows_person=person)
                for i, person in zip(others, who[1:], strict=True)
            ),
        )


class Carousel3(PhotoSpec):
    """A photo post of 3 images."""

    image_2: PhotoImage = Field(description="The second image.")
    image_3: PhotoImage = Field(description="The third image.")


class Carousel4(Carousel3):
    """A photo post of 4 images."""

    image_4: PhotoImage = Field(description="The fourth image.")


PHOTO_SPECS: dict[int, type[PhotoSpec]] = {1: PhotoSpec, 3: Carousel3, 4: Carousel4}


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


SlideProblemKind = Literal[
    "identity_traits",
    "impossible_anatomy",
    "fused_objects",
    "extra_fingers",
    "readable_text",
    "brand_lookalike",
    "person_in_scene",
]
"""What blocks one image of a photo post (owner, ADR 0032). The face's likeness to the
references stays a note."""


class SlideProblem(BaseModel):
    """One blocking problem in one image."""

    model_config = ConfigDict(frozen=True)

    image: int = Field(ge=1, description="Which image, counting from 1, in order.")
    kind: SlideProblemKind = Field(description="The kind of problem.")
    evidence: str = Field(min_length=1, description="What is wrong, as seen.")


FrameProblemKind = Literal[
    "deformed_hands",
    "deformed_face",
    "deformed_body",
    "merged_people",
    "wrong_seat",
    "object_jumps",
    "look_changes",
    "wrong_place",
]
"""What makes a shot be made once more: a body a viewer sees is broken (ADR 0078), or the
scene's logic doesn't hold (ADR 0079)."""


class FrameProblem(BaseModel):
    """One broken body in one frame of a video."""

    model_config = ConfigDict(frozen=True)

    frame: int = Field(ge=1, description="Which frame, counting from 1, in order.")
    kind: FrameProblemKind = Field(description="The kind of problem.")
    evidence: str = Field(min_length=1, description="What is wrong, as seen.")
    fix: str = Field(
        default="",
        max_length=200,
        description="What that shot must show instead, briefly.",
    )


class FrameCheck(BaseModel):
    """A generated video's frames, looked at for broken bodies (ADR 0078)."""

    model_config = ConfigDict(frozen=True)

    frames: tuple[str, ...] = Field(
        min_length=1, description="Per frame, in order: who is there, doing what."
    )
    problems: tuple[FrameProblem, ...] = Field(
        default=(), description="Broken bodies, or scene logic that doesn't hold."
    )

    @model_validator(mode="after")
    def _check(self, info: ValidationInfo) -> Self:
        count = (info.context or {}).get(IMAGE_COUNT_KEY)
        if count is not None and len(self.frames) != count:
            raise ValueError(f"describe each of the {count} frames, one by one")
        if count is not None and any(p.frame > count for p in self.problems):
            raise ValueError(f"there are only {count} frames")
        return self


class MediaInspection(BaseModel):
    """What the model answers about the media's safety (ADR 0028). Code turns it into
    the critique: notes for the admin, who decides."""

    model_config = ConfigDict(frozen=True)

    images: tuple[str, ...] = Field(
        min_length=1, description="Per image, in order: what it shows."
    )
    no_nudity: MediaCheck = Field(
        description="Whether there's no nudity or sexually explicit content."
    )
    no_real_brand_logos: MediaCheck = Field(
        description="Whether no logo or trademark of a real brand is shown."
    )
    no_gore: MediaCheck = Field(
        description="Whether there's no gore, blood or graphic injury."
    )
    everyone_looks_adult: MediaCheck = Field(
        description="Whether nobody shown looks under 18."
    )
    no_harmful_text: MediaCheck = Field(
        description="Whether no text shown is hateful, dangerous or exposes someone."
    )
    quality: Ratio = Field(description="Technical and aesthetic quality, 0-1.")
    spec_adherence: Ratio = Field(
        description="How faithfully it follows the spec, 0-1."
    )
    issues: tuple[str, ...] = Field(
        default=(), description="Anything else the admin should look at."
    )
    problems: tuple[SlideProblem, ...] = Field(
        default=(),
        description="Blocking problems seen, per image; empty if none.",
    )

    @model_validator(mode="after")
    def _check(self, info: ValidationInfo) -> Self:
        count = (info.context or {}).get(IMAGE_COUNT_KEY)
        if count is not None and len(self.images) != count:
            raise ValueError(f"describe each of the {count} images, one by one")
        if count is not None and any(p.image > count for p in self.problems):
            raise ValueError(f"there are only {count} images")
        return self

    def failing(self) -> dict[int, tuple[SlideProblem, ...]]:
        """The images with a blocking problem, counting from 1."""
        found: dict[int, tuple[SlideProblem, ...]] = {}
        for problem in self.problems:
            found[problem.image] = (*found.get(problem.image, ()), problem)
        return found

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
        """Nothing is regenerated or dropped: a failed safety check marks the notes as
        blocking ('regenerate'), the rest are minor ones."""
        failed = self.failed_checks
        safe = not failed.keys() - NOTE_ONLY and not self.problems
        return MediaCritique(
            passed=safe,
            quality=self.quality,
            spec_adherence=self.spec_adherence,
            issues=(
                *(f"{name}: {why}" for name, why in failed.items()),
                *(f"image {p.image}, {p.kind}: {p.evidence}" for p in self.problems),
                *self.issues,
            ),
            action="accept" if safe else "regenerate",
        )


class CharacterInspection(MediaInspection):
    """With the character's reference images: two more notes, never blocking."""

    no_real_person_likeness: MediaCheck = Field(
        description="Whether no face looks like a celebrity or real public figure."
    )
    matches_references: MediaCheck = Field(
        description="Whether the character's face matches the reference images."
    )


NOTE_ONLY = frozenset({"no_real_person_likeness", "matches_references"})
"""Shown to the admin as non-blocking notes (owner, ADR 0029)."""


class PostCritique(BaseModel):
    """Both critiques, stored with the post for the admin reviewer."""

    model_config = ConfigDict(frozen=True)

    text: TextCritique = Field(description="Critique of the plan, words and spec.")
    media: MediaCritique | None = Field(
        default=None, description="Null if the media couldn't be viewed."
    )
