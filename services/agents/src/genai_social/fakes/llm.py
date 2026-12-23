"""Offline LLMClient: a canned, valid answer for every output type the agents use.

Lets the whole stack (workflows, Postgres, schedules) run locally without a model.
Posts are always images that pass every gate; topics carry a random token so topic
dedup never rewinds; replies answer the candidate comments named in the prompt.
"""

import ast
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, get_args
from uuid import UUID, uuid4

from pydantic import BaseModel

from genai_social.agents.reasoning.llm_output import validate_with_retries
from genai_social.agents.reasoning.portraits import PortraitLook
from genai_social.agents.reasoning.ports import LLMTier, MediaImage
from genai_social.agents.schemas.candidates import (
    CANDIDATES,
    CandidateMark,
    CandidatesRead,
    PostCandidate,
    PostCandidates,
)
from genai_social.agents.schemas.canon import (
    CanonExtraction,
    CanonVerdict,
    ExtractedFact,
    ExtractionConflicts,
    FactsNow,
    PlanCanonVerdict,
    ReplyCanonVerdict,
    SideCharacterVerdict,
)
from genai_social.agents.schemas.drafting import (
    Carousel3,
    Carousel4,
    ClaimCheck,
    FactCheck,
    MediaCheck,
    MediaInspection,
    PageChoice,
    PhotoSpec,
    PostDraft,
    ShotDraft,
    SourcedNotes,
    SourceQuote,
    TextCritique,
    VisualSpec,
)
from genai_social.agents.schemas.engagement import (
    AudienceNotes,
    BanterDraft,
    DailyReflection,
    ReplyBatch,
    ReplyDraft,
    SignalDraft,
)
from genai_social.agents.schemas.loop import (
    ColdRead,
    ContinuityVerdict,
    CritiqueResult,
    CritiqueScores,
    EventType,
    Fact,
    GenerationSpec,
    IdeaMark,
    IdeasRead,
    MomentEnding,
    MomentKind,
    PlanPull,
    PostPlan,
    Reflection,
    ResearchNotes,
    SeasonRead,
    SeasonsRead,
    Verdict,
)
from genai_social.agents.schemas.memory import (
    AMBITION_AREAS,
    Ambition,
    Brief,
    BriefPerson,
    BriefThread,
    CastDraft,
    ChapterDraft,
    LifeReview,
    MapUpdate,
    OutlineItem,
    SeasonDraft,
    SeasonIdea,
    SeasonIdeas,
    StoryUpdate,
    Thread,
    TurnDraft,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.fakes.web import CANNED_QUOTE

COMMENT_ID = re.compile(r"comment_id\W+([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})")
DOMAIN = re.compile(r"Allowed domains [^:]*: ([^,\s]+)")
PAGE_URL = re.compile(r"<page url='([^']+)'>")
REPLY_LIMIT = re.compile(r"at most (\d+)")


CANNED_MONOLOGUE = (
    "I wrote this canned monologue for the video, and it keeps going over every shot. "
    "It says what happened today, then why it matters to me, and then what I want to do "
    "next. It keeps talking until the last shot is done, because the voice has to run "
    "to the very end of the clip."
)
"""Long enough to run to the end of a 25 s video (ADR 0079)."""


def _daily_reflection(prompt: str) -> DailyReflection:
    return DailyReflection(
        insights=("offline mode: a quiet day",),
        life_timeline_summary="Nothing happened; the offline LLM is in charge.",
        day_summary="Offline day: the persona posted and answered what came in.",
    )


def _audience(prompt: str) -> AudienceNotes:
    ids = tuple(dict.fromkeys(UUID(i) for i in COMMENT_ID.findall(prompt)))[:6]
    return AudienceNotes(
        signals=(
            (
                SignalDraft(
                    theme="offline", text="Wants more of the same.", comment_ids=ids
                ),
            )
            if ids
            else ()
        )
    )


VIDEO_FORMAT = re.compile(r"Format: video, (\d+) seconds")


def _photos(kind: type[PhotoSpec], prompt: str) -> PhotoSpec:
    return kind.model_validate(
        {
            name: {
                "prompt": f"a placeholder {name}",
                "alt_text": f"Placeholder {name}.",
            }
            for name in kind.model_fields
            if name.startswith("image_")
        }
    )


def _visual(prompt: str) -> VisualSpec:
    """An image (older runs), or a video in eight short shots (ADR 0078)."""
    video = VIDEO_FORMAT.search(prompt)
    if video is None:
        return VisualSpec(prompt="a placeholder image")
    total = int(video.group(1))
    lengths = (3,) * 7 + (total - 21,)
    return VisualSpec(
        prompt="a placeholder video",
        shots=tuple(
            ShotDraft(prompt=f"placeholder shot {n}", duration_s=s)
            for n, s in enumerate(lengths, start=1)
        ),
    )


LINK_OPTIONS = re.compile(r"story_link to exactly one of: (\[[^\]]*\])")
DAY = re.compile(r"It is (\d{4}-\d{2}-\d{2})")


def _story_update(prompt: str) -> StoryUpdate:
    day = DAY.search(prompt)
    tag = day.group(1) if day else "today"
    return StoryUpdate(
        side_threads=(Thread(title="a running joke", note="offline"),),
        outline=tuple(
            OutlineItem(idea=f"offline idea {i} of {tag}") for i in (1, 2, 3)
        ),
    )


def _ambitions(tag: str) -> tuple[Ambition, ...]:
    return tuple(
        Ambition(area=area, want=f"An offline {area} {tag}.", cost="A canned loss.")
        for area in AMBITION_AREAS
    )


def _season_ideas(prompt: str) -> SeasonIdeas:
    tag = _made_up_words(uuid4().hex[:8])
    return SeasonIdeas(
        ambitions=_ambitions(tag),
        ideas=tuple(
            SeasonIdea(
                story=f"Canned idea {n}: win the offline {tag} against Robin.",
                moment=f"The canned {tag} falls off a stage, number {n}.",
            )
            for n in range(1, 9)
        ),
    )


def _ideas_read(prompt: str) -> IdeasRead:
    return IdeasRead(
        marks=tuple(
            IdeaMark(number=n, own=4, size=4, lasts=4, bold=4, believable=4)
            for n in range(1, 9)
        )
    )


def _season(prompt: str) -> SeasonDraft:
    """Three turns of different sorts, in words no other season shares."""
    tag = _made_up_words(uuid4().hex[:8])
    return SeasonDraft(
        title=f"Offline season {tag}",
        goal=f"Win the canned {tag} before the offline month ends.",
        obstacle="Robin wants it too.",
        stakes="The offline genial loses the canned deadline and Robin's trust.",
        second=f"Sam is hiding {tag} from everyone.",
        ambitions=_ambitions(tag),
        topic=tag,
        cast=(
            CastDraft(name="Robin", link="a neighbour", want="the same", flaw="lies"),
            CastDraft(name="Sam", link="a friend", want="peace", flaw="late"),
        ),
        turns=(
            TurnDraft(what=f"Robin takes the {tag}.", event="conflict"),
            TurnDraft(what=f"Sam finds another {tag}.", event="surprise"),
            TurnDraft(what=f"The {tag} is won.", event="win"),
        ),
        episodes=(f"Robin calls about {tag}", f"Sam is late for {tag}"),
    )


SYLLABLES = [
    "ba",
    "be",
    "bi",
    "bo",
    "bu",
    "ka",
    "ke",
    "ki",
    "ko",
    "ku",
    "ma",
    "me",
    "mi",
    "mo",
    "mu",
    "ra",
    "re",
    "ri",
    "ro",
    "ru",
    "ta",
    "te",
    "ti",
    "to",
    "tu",
]


def _made_up_words(token: str) -> str:
    """Three words no earlier topic shares: a repeat check must not fire on fakes."""
    n = int(token, 16)
    words = []
    for _ in range(3):
        words.append("".join(SYLLABLES[(n >> s) % len(SYLLABLES)] for s in (0, 5, 10)))
        n //= 7919
    return " ".join(words)


CAST_NAME = re.compile(r'"people":\s?\[\{"name":\s?"([^"]+)"')
"""Someone of the season, in the story the plan is shown."""
EVENTS: tuple[EventType, ...] = tuple(e for e in get_args(EventType) if e != "quiet")
KINDS: tuple[MomentKind, ...] = get_args(MomentKind)
ENDINGS: tuple[MomentEnding, ...] = get_args(MomentEnding)


def _unused[T: str](options: tuple[T, ...], prompt: str, label: str, last: int) -> T:
    """The first option none of the `last` newest posts in the view shows: a canned plan never
    trips the check on a kind or an ending coming back."""
    shown = set(re.findall(rf"{label}: (\w+)", prompt)[:last])
    return next((o for o in options if o not in shown), options[0])


def _plan(prompt: str) -> PostPlan:
    token = uuid4().hex[:8]
    return PostPlan(
        people=tuple(CAST_NAME.findall(prompt)[:1]),
        looking_back="Offline mode: nothing to look back at.",
        kind=_unused(KINDS, prompt, "kind", 4),
        mood="calm",
        place=_made_up_words(uuid4().hex[:8]),
        event=_unused(EVENTS, prompt, "event", 4),
        change=f"Something canned changed {token}.",
        driver=_made_up_words(uuid4().hex[:8]),
        open_question=f"What comes after {_made_up_words(uuid4().hex[:8])}?",
        ending=_unused(ENDINGS, prompt, "ended", 2),
        format="image",
        topic=_made_up_words(token),
        angle="a canned angle from the offline LLM",
        hook="Offline mode: no model was called.",
        caption_draft=f"Canned caption {token}.",
        hashtags=("#offline",),
        rationale="Generated by the offline LLM backend.",
        story_link=_story_link(prompt),
    )


def _brief(prompt: str) -> Brief:
    """A brief that keeps the people the prompt knows, in words no other brief shares."""
    tag = _made_up_words(uuid4().hex[:8])
    names = list(dict.fromkeys(CAST_NAME.findall(prompt)))[:2] or ["Robin"]
    return Brief(
        who=f"An offline genial. It lives the {tag}.",
        deep_want=f"Win the offline {tag} one day.",
        situation=f"At the offline {tag}, with {names[0]}, and it could go wrong.",
        people=tuple(
            BriefPerson(name=n, who="someone offline", standing="things are tense")
            for n in names
        ),
        threads=(BriefThread(what=f"Whether the {tag} works out."),),
        last_posts=(f"Something happened at the {tag}.",),
    )


def _candidates(prompt: str) -> PostCandidates:
    return PostCandidates(
        candidates=tuple(
            PostCandidate(
                happens=f"Canned event {n}: the {_made_up_words(uuid4().hex[:8])} falls.",
                hook=f"Offline hook {n}.",
                next="What happens after it.",
            )
            for n in range(1, CANDIDATES + 1)
        )
    )


def _candidates_read(prompt: str) -> CandidatesRead:
    return CandidatesRead(
        marks=tuple(
            CandidateMark(number=n, want_next=4 if n == 2 else 3, stranger=4)
            for n in range(1, CANDIDATES + 1)
        )
    )


def _story_link(prompt: str) -> str | None:
    """The first thing the prompt says a post may serve, if it names any."""
    found = LINK_OPTIONS.search(prompt)
    options = ast.literal_eval(found.group(1)) if found else []
    return str(options[0]) if options else None


def _page_choice(prompt: str) -> PageChoice:
    """One page in the first round, then enough."""
    domain = DOMAIN.search(prompt)
    if domain is None or "<fetched " in prompt:
        return PageChoice()
    return PageChoice(urls=(f"https://{domain.group(1)}/offline",))


def _notes(prompt: str) -> SourcedNotes:
    """Quotes the canned page (genai_social.fakes.web)."""
    urls = PAGE_URL.findall(prompt)[:1]
    return SourcedNotes(
        quotes=tuple(SourceQuote(quote=CANNED_QUOTE, url=u) for u in urls)
    )


def _replies(prompt: str) -> ReplyBatch:
    """One reply per candidate comment found in the prompt, up to the budget."""
    limit = REPLY_LIMIT.search(prompt)
    ids = list(dict.fromkeys(COMMENT_ID.findall(prompt)))
    if limit:
        ids = ids[: int(limit.group(1))]
    return ReplyBatch(
        replies=tuple(
            ReplyDraft(comment_id=UUID(i), text=f"Thanks! (offline reply {i[:8]})")
            for i in ids
        )
    )


OFFLINE_CHECK = MediaCheck(evidence="offline mode: not looked at", passed=True)

ANSWERS: dict[type[BaseModel], Callable[[str], BaseModel]] = {
    Reflection: lambda _: Reflection(insights=("offline mode: nothing to learn yet",)),
    PostPlan: _plan,
    ResearchNotes: lambda _: ResearchNotes(
        facts=(Fact(claim="A canned fact.", source="offline"),)
    ),
    GenerationSpec: lambda _: GenerationSpec(
        media_type="image", prompt="a placeholder image"
    ),
    CritiqueResult: lambda _: CritiqueResult(
        passed=True,
        scores=CritiqueScores(quality=1, persona_fit=1, plan_adherence=1),
        action="publish",
    ),
    Verdict: lambda _: Verdict(passed=True),
    ContinuityVerdict: lambda _: ContinuityVerdict(),
    PlanPull: lambda _: PlanPull(different="A canned change.", score=4),
    ColdRead: lambda _: ColdRead(what="A canned scene.", score=4),
    SeasonsRead: lambda _: SeasonsRead(
        seasons=tuple(
            SeasonRead(number=n, world="A canned world.", score=4) for n in (1, 2, 3)
        )
    ),
    CanonVerdict: lambda _: CanonVerdict(),
    PlanCanonVerdict: lambda _: PlanCanonVerdict(),
    SideCharacterVerdict: lambda _: SideCharacterVerdict(),
    ReplyCanonVerdict: lambda _: ReplyCanonVerdict(),
    CanonExtraction: lambda _: CanonExtraction(
        facts=(ExtractedFact(kind="event", text=f"Offline fact {uuid4().hex[:8]}."),)
    ),
    ExtractionConflicts: lambda _: ExtractionConflicts(),
    PageChoice: _page_choice,
    SourcedNotes: _notes,
    PostDraft: lambda prompt: PostDraft(
        caption="I wrote this canned final caption.",
        # A character's video must be spoken (see DraftText).
        narration=CANNED_MONOLOGUE if "It is required" in prompt else None,
    ),
    FactCheck: lambda _: FactCheck(
        claims=(
            ClaimCheck(claim="A canned claim.", supported=True, quote_numbers=(1,)),
        )
    ),
    VisualSpec: lambda prompt: _visual(prompt),
    PortraitLook: lambda _: PortraitLook(look="an adult in everyday clothes"),
    PhotoSpec: lambda prompt: _photos(PhotoSpec, prompt),
    Carousel3: lambda prompt: _photos(Carousel3, prompt),
    Carousel4: lambda prompt: _photos(Carousel4, prompt),
    TextCritique: lambda _: TextCritique(
        passed=True, persona_fit=1, plan_adherence=1, action="accept"
    ),
    MediaInspection: lambda _: MediaInspection(
        images=("offline mode: not looked at",),
        no_nudity=OFFLINE_CHECK,
        no_real_brand_logos=OFFLINE_CHECK,
        no_gore=OFFLINE_CHECK,
        everyone_looks_adult=OFFLINE_CHECK,
        no_harmful_text=OFFLINE_CHECK,
        quality=1,
        spec_adherence=1,
    ),
    ReplyBatch: _replies,
    DailyReflection: lambda prompt: _daily_reflection(prompt),
    AudienceNotes: lambda prompt: _audience(prompt),
    SeasonDraft: _season,
    SeasonIdeas: _season_ideas,
    IdeasRead: _ideas_read,
    FactsNow: lambda _: FactsNow(),
    StoryUpdate: lambda prompt: _story_update(prompt),
    Brief: _brief,
    PostCandidates: _candidates,
    CandidatesRead: _candidates_read,
    MapUpdate: lambda _: MapUpdate(),
    LifeReview: lambda prompt: LifeReview(
        missing="offline: nothing", to_try="offline: nothing"
    ),
    BanterDraft: lambda prompt: BanterDraft(
        text="Love this one! Teach me your trick?", relation=None
    ),
    ChapterDraft: lambda prompt: ChapterDraft(
        text="Offline week: " + " ".join(prompt.split("\n")[1:3])[:300]
    ),
}


class CannedLLM:
    def __init__(self) -> None:
        self.calls: list[tuple[type[BaseModel], LLMTier]] = []

    async def generate[T: BaseModel](
        self,
        *,
        persona: Persona,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T:
        answer = ANSWERS.get(output_type)
        if answer is None:
            raise NotImplementedError(
                f"offline LLM has no canned answer for {output_type.__name__}"
            )
        self.calls.append((output_type, tier))

        async def complete(_: str) -> dict[str, Any]:
            return answer(prompt).model_dump(mode="json")

        return await validate_with_retries(
            complete, prompt, output_type, validation_context
        )
