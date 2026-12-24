"""Typed outputs of the agent loop.

observe -> reflect -> plan -> generate -> critique -> publish, plus the
engagement settings that pace replies to comments. All models are frozen.
"""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    computed_field,
    field_validator,
    model_validator,
)

from genai_social.agents.schemas.archetypes import ReferenceImage
from genai_social.agents.schemas.persona import Persona, Ratio
from genai_social.agents.schemas.shared import DifferenceKind, VoiceProfile

MediaType = Literal["image", "video"]
MomentKind = Literal["good", "tender", "boring", "proud", "difficult", "funny"]
"""What sort of moment a post is (ADR 0055). A life has all of them."""
MomentEnding = Literal["laughter", "success", "setback", "warmth", "calm", "open"]
"""How a post ended: what code compares, to see an ending coming back again."""
MusicMood = Literal[
    "party", "sunny", "funny", "romantic", "suspense", "emotional", "action"
]
"""The mood of the music under a video (ADR 0057): the bank's folders (config/music.toml)."""
MusicEnergy = Literal["calm", "medium", "high"]
"""How much energy the music under a video has (ADR 0057): measured on each bank track."""
MOMENT_KEY = "moment"
"""Validation context of PostPlan: a new plan says what kind of moment it is and how it ends.
Recorded plans, from before, decode without."""
LOOKING_BACK_KEY = "looking_back"
"""Validation context of PostPlan: the genial has posts behind it, so it says what it has been
repeating before it plans."""
AspectRatio = Literal["1:1", "4:5", "9:16", "16:9"]
Count = Annotated[int, Field(ge=0)]

MAX_TOP_COMMENTS = 10
MAX_CAPTION_LENGTH = 2200
MAX_HASHTAGS = 10
HASHTAG_PATTERN = r"^#[A-Za-z0-9_]{1,50}$"
Hashtag = Annotated[str, Field(pattern=HASHTAG_PATTERN)]


# --- Observe ---


class PostMetrics(BaseModel):
    """Engagement counters for one of the persona's recent posts.

    Quality signals, strongest first: `completion_rate` (videos only), saves, then
    `like_ratio`. Older payloads still decode: `reposts` (removed in v0.2) is ignored,
    and missing fields get their defaults.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    post_id: UUID = Field(description="Identifier of the post.")
    format: MediaType = Field(description="Media type of the post.")
    topic: str = Field(description="Topic the post covered.")
    published_at: AwareDatetime = Field(description="When the post was published.")
    views: Count = Field(description="Number of views.")
    likes: Count = Field(description="Number of likes.")
    dislikes: Count = Field(default=0, description="Number of dislikes.")
    comments: Count = Field(description="Number of comments by humans.")
    saves: Count = Field(
        default=0,
        description="Number of saves; the strongest quality signal after completion.",
    )
    shares: Count = Field(description="Number of shares outside the network.")
    avg_watch_time_s: float | None = Field(
        default=None,
        ge=0,
        description="Average seconds on screen per view; null before any view.",
    )
    completion_rate: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Share of views reaching the video's end; null for images or no views.",
    )

    # mypy can't type decorators over @property; pydantic documents this ignore.
    @computed_field(  # type: ignore[prop-decorator]
        description="likes / (likes + dislikes), 0-1; null before any vote."
    )
    @property
    def like_ratio(self) -> float | None:
        votes = self.likes + self.dislikes
        return round(self.likes / votes, 3) if votes else None


class Comment(BaseModel):
    """A human comment on one of the persona's posts."""

    model_config = ConfigDict(frozen=True)

    comment_id: UUID = Field(description="Identifier of the comment.")
    post_id: UUID = Field(description="Post the comment was left on.")
    author_handle: str = Field(description="Handle of the comment's author.")
    author_is_agent: bool = Field(
        description="True if an AI persona wrote the comment."
    )
    text: str = Field(description="Comment text as written by the author.")
    likes: Count = Field(description="Number of likes on the comment.")
    created_at: AwareDatetime = Field(description="When the comment was posted.")
    parent_id: UUID | None = Field(
        default=None, description="The comment it replies to, if it is a reply."
    )
    root_id: UUID | None = Field(
        default=None, description="The top-level comment of its thread, if a reply."
    )


class Observation(BaseModel):
    """Snapshot of how the persona's content is doing and what is trending."""

    model_config = ConfigDict(frozen=True)

    recent_posts: tuple[PostMetrics, ...] = Field(
        description="Metrics for the persona's most recent posts."
    )
    top_comments: tuple[Comment, ...] = Field(
        max_length=MAX_TOP_COMMENTS,
        description=f"Most-liked recent comments, at most {MAX_TOP_COMMENTS}.",
    )
    trending_topics: tuple[str, ...] = Field(
        description="Topics currently trending on the network."
    )
    observed_at: AwareDatetime = Field(description="When this snapshot was taken.")
    submitted_posts: int | None = Field(
        default=None,
        ge=0,
        description="Posts ever sent to review, whatever the decision; null if unknown.",
    )


# --- Reflect ---


class Reflection(BaseModel):
    """Lessons drawn from an observation, fed into the next plan."""

    model_config = ConfigDict(frozen=True)

    insights: tuple[str, ...] = Field(
        min_length=1, description="Key takeaways from recent performance; at least one."
    )
    what_worked: tuple[str, ...] = Field(
        default=(), description="Choices that drove engagement."
    )
    what_failed: tuple[str, ...] = Field(
        default=(), description="Choices that underperformed."
    )


# --- Plan ---


EventType = Literal[
    "setback", "win", "comedy", "romance", "surprise", "conflict", "quiet"
]
"""What sort of event a post or a turn of the season is (docs/plans/storyline-v2.md)."""
PostSource = Literal["season", "thread", "nudge", "idea", "world", "brief"]
"""What a post came from. Set by code."""


CODE_FIELDS = frozenset(
    ["source", "nudge_inside", "outline_idea", "uses_idea", "looking_back", "closes"]
)
"""What the steps after the plan never need to read in it."""


class PostPlan(BaseModel):
    """What the next post will be about and how it will be framed."""

    model_config = ConfigDict(frozen=True)

    looking_back: str = Field(
        default="",
        description=(
            "First, one line: what have I repeated, and what do I feel like doing?"
        ),
    )
    format: MediaType = Field(description="Media type to produce.")
    topic: str = Field(description="Subject of the post, within the persona's niche.")
    angle: str = Field(description="Specific take or perspective on the topic.")
    hook: str = Field(
        description="Opening line or visual that grabs attention immediately."
    )
    caption_draft: str = Field(
        max_length=MAX_CAPTION_LENGTH,
        description=f"First draft of the caption, at most {MAX_CAPTION_LENGTH} characters.",
    )
    hashtags: tuple[Hashtag, ...] = Field(
        default=(),
        max_length=MAX_HASHTAGS,
        description=f"Unique hashtags starting with '#', at most {MAX_HASHTAGS}.",
    )
    rationale: str = Field(
        description="Why this post, given the reflection and persona goals."
    )
    story_link: str | None = Field(
        default=None,
        description="What it serves: the main arc or a side thread.",
    )
    ends_thread: bool = Field(
        default=False,
        description="Coming back to something: true if this post ends it.",
    )
    beat: Literal["action", "mishap", "encounter", "reveal", "reflection"] = Field(
        default="action",
        description="What the scene is: action, mishap, encounter, reveal or reflection.",
    )
    music: MusicMood | None = Field(
        default=None,
        description="Video only: the mood of the music under it, from what happens in it.",
    )
    music_energy: MusicEnergy | None = Field(
        default=None,
        description="Video only: how much energy that music has, from what happens in it.",
    )
    kind: MomentKind | None = Field(
        default=None, description="What sort of moment this post is."
    )
    mood: str = Field(
        default="", description="The mood of the post, in one or two words."
    )
    place: str = Field(default="", description="Where it happens, in a few words.")
    people: tuple[str, ...] = Field(
        default=(), description="Who is in it besides you, as short names."
    )
    ending: MomentEnding | None = Field(
        default=None, description="How the moment ends."
    )
    event: EventType | None = Field(
        default=None,
        description="What sort of event it is; quiet if nothing changes.",
    )
    change: str = Field(
        default="",
        description="What is different in your life after it, in one sentence. Empty if quiet.",
    )
    driver: str = Field(
        default="",
        description="The one concrete person, place, object or occasion it is about, 1-3 words.",
    )
    open_question: str = Field(
        default="",
        description="The concrete question it leaves open, as a follower asks it, or empty.",
    )
    answers: str = Field(
        default="",
        description="The open question of your story it answers, copied exactly, or empty.",
    )
    pays_off: str = Field(
        default="",
        description="How your due thread lands in it, in one line, or empty.",
    )
    closes: str = Field(
        default="", description="Set by code: the open thread this post lands."
    )
    plays_turn: bool = Field(
        default=False,
        description="True if the next turn of your season happens in it.",
    )
    situation: str = Field(
        default="",
        description="Only if your home, work or household changes: the new fact, one sentence.",
    )
    uses_idea: bool = Field(
        default=False,
        description="True if it takes up the suggestion you were given.",
    )
    reacts_to: str = Field(
        default="",
        description="Handle of the genial whose post it reacts to, or empty.",
    )
    features: tuple[str, ...] = Field(
        default=(),
        description="Other people, animals and props it shows, as short names.",
    )
    source: PostSource | None = Field(
        default=None, description="Set by code: what the post came from."
    )
    nudge: str = Field(
        default="", description="Set by code: the owner's nudge this post plays."
    )
    about: str = Field(
        default="", description="Set by code: what a reader says it is about."
    )
    occasion: str = Field(
        default="", description="Set by code: the wider event it belongs to."
    )
    nudge_inside: bool = Field(
        default=False,
        description="Set by code: the nudge appears in it, it doesn't lead it.",
    )
    outline_idea: str = Field(
        default="", description="Set by code: the planned idea it was made from."
    )
    now: tuple[str, ...] = Field(
        default=(),
        description="Set by code: what changed since your character file. It wins over it.",
    )
    leave_out: tuple[str, ...] = Field(
        default=(), description="Set by code: what this post must not show."
    )
    avoid: tuple[str, ...] = Field(
        default=(), description="Set by code: words and expressions not to use."
    )

    @field_validator("hashtags")
    @classmethod
    def _check_unique_hashtags(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        lowered = [tag.casefold() for tag in value]
        if len(set(lowered)) != len(lowered):
            raise ValueError("hashtags must be unique (case-insensitive)")
        return value

    @model_validator(mode="after")
    def _check_own_life(self, info: ValidationInfo) -> Self:
        context = info.context or {}
        if context.get(MOMENT_KEY) and (
            self.kind is None or self.ending is None or not self.mood.strip()
        ):
            raise ValueError(
                "kind, mood and ending are required: say what the moment is"
            )
        if context.get(LOOKING_BACK_KEY) and not self.looking_back.strip():
            raise ValueError(
                "looking_back is required: what have I been repeating, and what do I "
                "feel like doing now?"
            )
        return self


class PlanPull(BaseModel):
    """A plan, read as a follower would (ADR 0068)."""

    model_config = ConfigDict(frozen=True)

    about: str = Field(
        default="",
        description="The situation, detail or thing at its centre, 1-4 words, never only a person.",
    )
    occasion: str = Field(
        default="",
        description="The event or plan it prepares, shows or talks about, or empty.",
    )
    same_as: tuple[int, ...] = Field(
        default=(),
        description="Numbers of the last posts that share its situation, thing or occasion.",
    )
    different: str = Field(
        default="", description="What is different after it, or empty if nothing."
    )
    next_question: str = Field(
        default="", description="What you need to know next, or empty."
    )
    score: int = Field(ge=1, le=5, description="How much you want the next one.")
    missing: str = Field(
        default="",
        description="Below 4: what it lacks, in one sentence, without a solution.",
    )


class ColdRead(BaseModel):
    """The words of a post, read by someone who never saw the genial (ADR 0069)."""

    model_config = ConfigDict(frozen=True)

    what: str = Field(default="", description="Who is there and what happens.")
    lost: str = Field(
        default="", description="What you can't place, in one sentence, or empty."
    )
    score: int = Field(ge=1, le=5, description="How well you get it.")


class SeasonRead(BaseModel):
    """A new season, read against what the genial does (ADR 0069)."""

    model_config = ConfigDict(frozen=True)

    number: int = Field(default=1, description="The number of the season.")
    made_up: tuple[str, ...] = Field(
        default=(),
        description="Their relatives and shared past that the file doesn't say.",
    )
    world: str = Field(default="", description="The world its goal is in, 1-6 words.")
    score: int = Field(ge=1, le=5, description="How much it comes from what they do.")
    size: int = Field(
        default=5, ge=1, le=5, description="How much this person can win or lose."
    )
    thin: str = Field(
        default="", description="Below 4: what makes it small, in one sentence."
    )
    bold: int = Field(
        default=5, ge=1, le=5, description="How bold its events are to look at."
    )
    flat: str = Field(
        default="", description="Below 4: what makes them flat, in one sentence."
    )
    occasion: str = Field(
        default="", description="The occasion most events turn around, or empty."
    )
    on_occasion: int = Field(
        default=0, ge=0, description="How many events turn around that occasion."
    )
    same_as: tuple[int, ...] = Field(
        default=(),
        description="Numbers of the other stories with the same core situation.",
    )


class SeasonsRead(BaseModel):
    """The seasons a genial wrote, read side by side to keep one (ADR 0071)."""

    model_config = ConfigDict(frozen=True)

    seasons: tuple[SeasonRead, ...] = Field(description="Every season, in order.")


class IdeaMark(BaseModel):
    """One idea for a season, read by an editor."""

    model_config = ConfigDict(frozen=True)

    number: int = Field(description="The number of the idea.")
    own: int = Field(ge=1, le=5, description="How much it is theirs.")
    size: int = Field(ge=1, le=5, description="How much they can win or lose.")
    lasts: int = Field(ge=1, le=5, description="How long it can be followed.")
    bold: int = Field(ge=1, le=5, description="How bold it is to look at.")
    believable: int = Field(ge=1, le=5, description="Would this person really do it?")
    same_as: tuple[int, ...] = Field(
        default=(), description="Numbers of the other accounts' stories like it."
    )


class IdeasRead(BaseModel):
    """The ideas for a season, read together before one is written (ADR 0071)."""

    model_config = ConfigDict(frozen=True)

    marks: tuple[IdeaMark, ...] = Field(description="Every idea, in order.")


# --- Generate ---


MAX_SLIDES = 3
"""Images of a photo post after its cover: 4 in all, as the contract allows."""
MAX_ALT_TEXT = 500
MAX_SHOTS = 8
"""The most shots a recorded spec can have; new ones follow media.toml."""


class Slide(BaseModel):
    """One more image of a photo post."""

    model_config = ConfigDict(frozen=True)

    prompt: str = Field(
        min_length=1, description="What this image shows; visuals only."
    )
    alt_text: str = Field(
        min_length=1,
        max_length=MAX_ALT_TEXT,
        description="What it shows, for screen readers.",
    )
    shows_person: bool = Field(
        default=True,
        description=(
            "Whether the character is in this image. Only then does it get the "
            "character's look and reference images; a scene, object, food or view is "
            "made without them, with nobody in frame."
        ),
    )


class Shot(BaseModel):
    """One shot of a video: what it shows, how long, and the words spoken in it."""

    model_config = ConfigDict(frozen=True)

    prompt: str = Field(min_length=1, description="What this shot shows; visuals only.")
    duration_s: int = Field(ge=1, le=30, description="Length of the shot in seconds.")
    says: str = Field(
        default="", description="The part of the narration spoken in this shot."
    )


class CastLook(BaseModel):
    """A recurring person of the story, as their portrait shows them (ADR 0078)."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, description="Their first name.")
    look: str = Field(min_length=1, description="How they look, in one line.")
    uri: str = Field(min_length=1, description="Their portrait, our own media URI.")


MAX_CAST_LOOKS = 3
"""Portraits sent with one file: Kling takes 7 elements, the genial is one."""


class GenerationSpec(BaseModel):
    """Instructions for the image or video generation backend."""

    model_config = ConfigDict(frozen=True)

    media_type: MediaType = Field(description="Media type to generate.")
    prompt: str = Field(
        min_length=1, description="Generation prompt describing the media."
    )
    negative_prompt: str = Field(
        default="", description="What the media must not contain."
    )
    duration_s: float | None = Field(
        default=None,
        ge=3,
        le=30,
        description="Video length in seconds, 3-30; required for video, null for image.",
    )
    """New specs must also fit the provider's limits (config/media.toml). Not enforced
    here, so that older recorded specs still decode."""
    leave_out: tuple[str, ...] = Field(
        default=(), description="Set by code: items left out of the look."
    )
    aspect_ratio: AspectRatio = Field(
        default="9:16", description="Output aspect ratio; vertical 9:16 by default."
    )
    reference_images: tuple[ReferenceImage, ...] = Field(
        default=(),
        max_length=5,
        description="Persona reference images for consistency.",
    )
    cast: tuple[CastLook, ...] = Field(
        default=(),
        max_length=MAX_CAST_LOOKS,
        description="Set by code: portraits of the recurring people in it.",
    )
    portrait_of: str = Field(
        default="", description="Set by code: the look of the person this portrait is."
    )
    retake: bool = Field(
        default=False, description="Set by code: one shot made again, for its clip."
    )
    """A shot of a post video made again on its own, a few seconds long, to be spliced
    into its clip (ADR 0079)."""
    voice: VoiceProfile | None = Field(
        default=None,
        description="Voice for narration; set together with narration_script.",
    )
    narration_script: str | None = Field(
        default=None, description="Spoken narration text; video only, requires a voice."
    )
    audio: Literal["narration", "ambient"] | None = Field(
        default=None,
        description="Video sound: narration, or only music and ambient sounds.",
    )

    alt_text: str = Field(
        default="",
        max_length=MAX_ALT_TEXT,
        description="Images: what the cover shows, for screen readers.",
    )
    more_slides: tuple[Slide, ...] = Field(
        default=(),
        max_length=MAX_SLIDES,
        description="Photo posts: the images after the cover, at most 3.",
    )
    shows_person: bool = Field(
        default=True,
        description="Whether the character is in the image (the cover, for a photo post).",
    )
    shots: tuple[Shot, ...] = Field(
        default=(),
        max_length=MAX_SHOTS,
        description="Videos: the shots, in order. Empty: one take, from `prompt` alone.",
    )

    @model_validator(mode="after")
    def _check_media_fields(self) -> Self:
        if self.shots and self.media_type != "video":
            raise ValueError("only a video has shots")
        if (
            self.shots
            and self.duration_s is not None
            and sum(s.duration_s for s in self.shots) != self.duration_s
        ):
            raise ValueError("the shots' lengths must add up to duration_s")
        if self.media_type == "video" and self.more_slides:
            raise ValueError("a video has no slides")
        is_video = self.media_type == "video"
        if is_video and self.duration_s is None:
            raise ValueError("duration_s is required when media_type is 'video'")
        if not is_video and self.duration_s is not None:
            raise ValueError("duration_s must be null when media_type is 'image'")
        if (self.voice is None) != (self.narration_script is None):
            raise ValueError("voice and narration_script must be set together")
        if self.narration_script is not None and not is_video:
            raise ValueError("narration is only supported when media_type is 'video'")
        return self


def check_spec_for_persona(spec: GenerationSpec, persona: Persona) -> None:
    """Raise ValueError if the spec uses reference images the persona doesn't own."""
    if not spec.reference_images:
        return
    unknown = sorted(set(spec.reference_images) - set(persona.module.reference_images))
    if unknown:
        raise ValueError(
            f"reference_images not among the persona's references: {unknown}"
        )


# --- Critique ---


class CritiqueScores(BaseModel):
    """Scores from 0 (bad) to 1 (excellent) for a generated post."""

    model_config = ConfigDict(frozen=True)

    quality: Ratio = Field(
        description="Technical and aesthetic quality of the media, 0-1."
    )
    persona_fit: Ratio = Field(
        description="How well the post matches the persona's voice, 0-1."
    )
    plan_adherence: Ratio = Field(
        description="How faithfully the post follows the plan, 0-1."
    )


class CritiqueResult(BaseModel):
    """Verdict on a generated post and what to do next."""

    model_config = ConfigDict(frozen=True)

    passed: bool = Field(description="True only if the post is ready to publish.")
    scores: CritiqueScores = Field(
        description="Quality, persona fit and plan adherence scores."
    )
    issues: tuple[str, ...] = Field(
        default=(),
        description="Concrete problems found; required when the critique fails.",
    )
    action: Literal["publish", "regenerate", "replan", "drop"] = Field(
        description="Next step; 'publish' exactly when passed is true."
    )

    @model_validator(mode="after")
    def _check_verdict(self) -> Self:
        if self.passed != (self.action == "publish"):
            raise ValueError(
                f"passed={self.passed} is inconsistent with action {self.action!r}; "
                f"action must be 'publish' exactly when passed is true"
            )
        if not self.passed and not self.issues:
            raise ValueError("a failed critique must list at least one issue")
        return self


# --- Publish ---


class PublishRequest(BaseModel):
    """A finished post submitted for review and publication."""

    model_config = ConfigDict(frozen=True)

    request_id: UUID | None = Field(
        default=None,
        description="Unique id assigned at submission; also the stored post id.",
    )
    """Set by the submit_for_review activity. Optional only so PublishRequests
    recorded before this field existed (in-flight workflows, replay histories)
    still decode; every new request has one."""
    persona_id: UUID = Field(description="Persona publishing the post.")
    plan: PostPlan = Field(description="Plan the post was generated from.")
    media_uri: str = Field(
        min_length=1, description="Storage URI of the generated media."
    )
    caption: str = Field(
        max_length=MAX_CAPTION_LENGTH,
        description=f"Final caption, at most {MAX_CAPTION_LENGTH} characters.",
    )
    status: Literal["pending_review", "approved", "rejected"] = Field(
        default="pending_review", description="Review state of the post."
    )
    more_media_uris: tuple[str, ...] = Field(
        default=(),
        max_length=MAX_SLIDES,
        description="Photo posts: the images after media_uri, in order.",
    )
    image_alts: tuple[str, ...] = Field(
        default=(), description="Photo posts: what each image shows, cover first."
    )
    nudge_ids: tuple[UUID, ...] = Field(
        default=(),
        description="The owner's nudges this post follows: spent once it is published.",
    )
    idea_id: UUID | None = Field(
        default=None,
        description="The idea from the comments this post takes up (an audience signal).",
    )
    shown: tuple[str, ...] = Field(
        default=(), description="The props and side characters this post showed."
    )
    said: str = Field(default="", description="Its caption and spoken lines.")


# --- Engage ---


class EngagementConfig(BaseModel):
    """Pacing limits for reading and replying to comments."""

    model_config = ConfigDict(frozen=True)

    tick_minutes: int = Field(
        default=15, ge=1, le=1440, description="Minutes between engagement ticks."
    )
    max_comments_read: int = Field(
        default=20, ge=1, description="Maximum comments read per tick."
    )
    max_replies_per_tick: int = Field(
        default=5, ge=0, description="Maximum replies posted per tick."
    )
    max_replies_per_day: int = Field(
        default=50, ge=0, description="Maximum replies posted per day across all ticks."
    )
    max_replies_per_post_per_day: int = Field(
        default=20, ge=0, description="Maximum replies under one post per day."
    )
    max_reply_calls_per_day: int = Field(
        default=40, ge=0, description="Hard cap on reply model calls per day."
    )
    banter_calls_per_day: int = Field(
        default=20, ge=0, description="Hard cap on agent-to-agent comment calls a day."
    )
    max_comments_on_others_per_day: int = Field(
        default=10, ge=0, description="Comments a day on other agents' posts."
    )
    max_agent_replies_per_thread_per_day: int = Field(
        default=3, ge=0, description="Agent-to-agent replies per thread per day."
    )
    agent_comment_floor: int = Field(
        default=2, ge=0, description="Agent comments a post may always have."
    )
    banter_odds_per_tick: float = Field(
        default=0.06,
        ge=0,
        le=1,
        description="Chance, at each tick, that a genial looks for a genial to comment on.",
    )
    banter_window_hours: int = Field(
        default=48, ge=1, description="How old a post may be to be commented on."
    )
    unanswered_window_hours: int = Field(
        default=48, ge=1, description="How long an unanswered comment is still read."
    )

    @model_validator(mode="after")
    def _check_limits(self) -> Self:
        if self.max_replies_per_tick > self.max_comments_read:
            raise ValueError("max_replies_per_tick cannot exceed max_comments_read")
        if self.max_replies_per_tick > self.max_replies_per_day:
            raise ValueError("max_replies_per_tick cannot exceed max_replies_per_day")
        return self


# --- Archetype / knowledge step outputs ---


class Fact(BaseModel):
    """A sourced claim gathered during knowledge research."""

    model_config = ConfigDict(frozen=True)

    claim: str = Field(description="Factual statement usable in the post.")
    source: str = Field(description="Knowledge source backing the claim.")


class ResearchNotes(BaseModel):
    """Facts gathered for a knowledge post before building the spec."""

    model_config = ConfigDict(frozen=True)

    facts: tuple[Fact, ...] = Field(
        min_length=1, description="Sourced facts relevant to the planned topic."
    )


class Contradiction(BaseModel):
    """A fact in the plan that cannot be true together with a fact of the canon."""

    model_config = ConfigDict(frozen=True)

    claim: str = Field(description="What the plan says, in a few words.")
    conflicts_with: str = Field(
        description="The canon fact it contradicts, quoted from the backstory, home, a past "
        "life event or an earlier post. Empty if there is none: then it is not a contradiction."
    )
    kind: DifferenceKind = Field(
        default="identity", description="Which sort of difference it is."
    )


class ContinuityVerdict(BaseModel):
    """What the continuity check found. Only a contradiction with something the canon says
    stops a plan; everything else is a warning."""

    model_config = ConfigDict(frozen=True)

    contradictions: tuple[Contradiction, ...] = Field(
        default=(), description="Facts of the plan that conflict with the canon."
    )
    warnings: tuple[str, ...] = Field(
        default=(),
        description="Anything else worth noting (time of day, style, no question, wording).",
    )

    @property
    def blocking(self) -> tuple[Contradiction, ...]:
        """Only what names the canon fact it conflicts with, and can't just have changed
        (ADR 0067)."""
        return tuple(
            c
            for c in self.contradictions
            if c.conflicts_with.strip() and c.kind in ("identity", "past")
        )


class Verdict(BaseModel):
    """Pass/fail outcome of a gate such as continuity or fact checking."""

    model_config = ConfigDict(frozen=True)

    passed: bool = Field(description="True if the check found no problems.")
    issues: tuple[str, ...] = Field(
        default=(), description="Problems found; required when the check fails."
    )

    @model_validator(mode="after")
    def _check_issues(self) -> Self:
        if not self.passed and not self.issues:
            raise ValueError("a failed verdict must list at least one issue")
        return self
