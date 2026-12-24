"""Offline stand-ins for a spawn run: no model, no provider, nothing paid."""

import re
import zlib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel

from genai_social.agents.reasoning.ports import LLMTier, MediaImage
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona, Stance
from genai_social.media.storage import MediaStorage
from genai_social.moderation.schema import Kind, SpawnVerdict, Verdict
from genai_social.spawn.check import LookVerdict
from genai_social.spawn.config import IntroConfig
from genai_social.spawn.expand import PersonaDraft
from genai_social.spawn.intro import DraftShot, IntroPlan, IntroPlanDraft, IntroShot
from genai_social.spawn.run import CostLine
from genai_social.spawn.script import Candidates
from genai_social.spawn.voice_line import ClipLine, VoiceLine
from genai_social.spawn.voices import Sample


class Costs:
    """Where the lines of cost go when nothing is paid."""

    def __init__(self) -> None:
        self.stage = ""
        self.spawn_id: UUID | None = None
        self.lines: list[CostLine] = []


class PublishingJudge:
    """Publishes every spawn form: for development with the fake backends."""

    def __init__(self, verdict: SpawnVerdict | None = None) -> None:
        self.verdict = verdict or SpawnVerdict(tier="publish")
        self.calls: list[tuple[str, str]] = []

    async def judge(self, text: str, kind: Kind) -> Verdict | SpawnVerdict:
        self.calls.append((text, kind))
        return self.verdict


class FakeSpawnLLM:
    """A canned, valid answer for each of the spawn steps."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.scripts: list[str | list[str]] = []
        """What the next script calls answer, in order, each a candidate or a list of them (the
        canned one when it is empty)."""

    async def generate_for[T: BaseModel](
        self,
        *,
        persona_id: UUID | None,
        profile: str,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T:
        self.calls.append(step)
        if output_type is PersonaDraft:
            return output_type.model_validate(_draft())
        if output_type is Candidates:
            if self.scripts:
                answer = self.scripts.pop(0)
            else:  # the canned presentation says the character's own first name
                found = re.search(r'"first_name": "([^"]+)"', prompt)
                answer = FAKE_SCRIPTS[0].replace(
                    "Livia", found.group(1) if found else "Livia"
                )
            texts = [answer] if isinstance(answer, str) else answer
            return output_type.model_validate({"scripts": texts})
        if output_type is IntroPlanDraft:
            config = (validation_context or {}).get("intro")
            assert isinstance(config, IntroConfig)
            return output_type.model_validate(_plan_draft(config))
        if output_type is IntroPlan:
            config = (validation_context or {}).get("intro")
            assert isinstance(config, IntroConfig)
            return output_type.model_validate(_plan(config))
        if output_type is VoiceLine:
            return output_type.model_validate({"text": FAKE_VOICE_LINE})
        if output_type is ClipLine:
            return output_type.model_validate({"text": FAKE_CLIP_LINE})
        raise NotImplementedError(output_type.__name__)


FAKE_CLIP_LINE = (
    "Okay, the map said left, so I went left, and now there is a goat here. He looks very "
    "sure of himself, so today I follow the goat."
)

FAKE_VOICE_LINE = (
    "Okay, so the map said left, and I went left, and now there is a goat in the middle of the "
    "path. He looks very sure of himself, and I have to say I trust him more than the map. So the "
    "plan for today is simple: I follow the goat, I see where he goes, and I tell you about it "
    "when we get there."
)


def _draft() -> PersonaDraft:
    return PersonaDraft(
        handle="test_genial",
        bio="A test character, made offline.",
        country="PT",
        niche="travel mishaps",
        sub_topics=("getting lost", "street food"),
        tone="breathless and self-deprecating",
        out_of_scope_topics=("politics",),
        stances=(Stance(topic="maps", position="paper ones are a trap"),),
        goals=("find the next place",),
        starter_post_ideas=("the first wrong train", "a very small hostel", "lunch"),
        personality_traits=("curious", "clumsy", "optimistic"),
        engagement_style="answers fast and jokes about herself",
        character_description=(
            "A 24-year-old woman with a short black bob, round tortoiseshell glasses, "
            "a mustard raincoat and a canvas tote bag"
        ),
        look_settings=(
            "a cobbled street with a yellow tram",
            "a sunny riverside promenade",
            "a quiet tiled square with a fountain",
        ),
        spoken_style="quick and bright",
        home_setting="a narrow street in an old city",
        backstory="Left a desk job for her first solo trip.",
        voice_description="bright, quick, laughs at herself, slightly breathless",
        sound_family="marimba",
    )


FAKE_SCRIPTS = (
    (
        "Hey, I'm Livia. Just moved to Lisbon, trying to find a bakery that's open. "
        "I love the chaos, but I'm kind of lost."
    ),
    (
        "So, Livia here. I told everyone I'm a morning person, which is a lie. "
        "I just want brunch, and I'm too proud to ask."
    ),
    (
        "Ever followed a goat by mistake? I'm Livia, and I did. "
        "Now I want a map that works, but honestly the goat knows better."
    ),
)
"""Three presentations as the cheap path writes them (offline): the first name, a situation, a
wish and a feeling, each within the intro's 24 words (the checks are agents/script.py)."""


def _plan_draft(config: IntroConfig) -> IntroPlanDraft:
    count = config.min_shots
    base, extra = divmod(config.seconds, count)
    lengths = [base + (1 if n < extra else 0) for n in range(count)]
    return IntroPlanDraft(
        setting="a narrow old street",
        shots=tuple(
            DraftShot(
                prompt="walking down the street, speaking to the camera"
                if n == 1
                else f"shot {n}, sitting on a step, feet on the pavement",
                speaks=n < count,
                duration_s=s,
            )
            for n, s in enumerate(lengths, start=1)
        ),
    )


def _plan(config: IntroConfig) -> IntroPlan:
    count = config.min_shots
    base, extra = divmod(config.seconds, count)
    lengths = [base + (1 if n < extra else 0) for n in range(count)]
    return IntroPlan(
        setting="a narrow old street",
        shots=tuple(
            IntroShot(
                prompt=f"shot {n}", says="Hello there." if n == 1 else "", duration_s=s
            )
            for n, s in enumerate(lengths, start=1)
        ),
    )


def _png(color: int) -> bytes:
    """A small valid PNG, made by hand so that nothing here needs an image library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return len(data).to_bytes(4, "big") + body + zlib.crc32(body).to_bytes(4, "big")

    width = height = 64
    row = b"\x00" + bytes([color, color, color]) * width
    pixels = zlib.compress(row * height)
    header = (
        width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00"
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", pixels)
        + chunk(b"IEND", b"")
    )


class FakeSpawnMedia:
    """Makes small placeholder files in our storage, and records what it was asked."""

    def __init__(self, storage: MediaStorage) -> None:
        self._storage = storage
        self.specs: list[GenerationSpec] = []
        self.clips: list[tuple[str, str, int]] = []
        """(prompt, start image, seconds) of each voice clip."""
        self.voices: list[str] = []
        """The handles a voice was created for."""
        self.bases: list[Path] = []
        """Where the persona's files are looked for, like the real client's (none: not checked)."""

    def unreadable(self, persona: Persona) -> list[str]:
        from genai_social.media.client import find_asset

        if not self.bases:
            return []
        handle = persona.core.handle
        return [
            name
            for name in persona.module.reference_images
            if find_asset(self.bases, name, handle) is None
        ]

    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str, part: int = 0
    ) -> str:
        if FICTIONAL_PERSON not in spec.prompt:
            raise RuntimeError("the prompt doesn't say that the character is fictional")
        self.specs.append(spec)
        video = spec.media_type == "video"
        data = (
            b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
            if video
            else _png((len(self.specs) * 142) % 220 + 20)
        )
        name = f"{uuid4()}.{'mp4' if video else 'png'}"
        with self._storage.incoming() as path:
            Path(path).write_bytes(data)
            return self._storage.save(path, name)

    async def voice_clip(
        self, prompt: str, *, start: str, seconds: int, persona: Persona, step: str
    ) -> str:
        if FICTIONAL_PERSON not in prompt:
            raise RuntimeError("the prompt doesn't say that the character is fictional")
        self.clips.append((prompt, start, seconds))
        with self._storage.incoming() as path:
            Path(path).write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")
            return self._storage.save(path, f"{uuid4()}.mp4")

    async def ensure_voice(self, persona: Persona, *, step: str) -> None:
        self.voices.append(persona.core.handle)

    async def video_affordable(self, persona: Persona, seconds: float) -> bool:
        return True

    async def can_narrate(self, persona: Persona) -> bool:
        return True

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        return ()

    async def references(self, persona: Persona) -> tuple[MediaImage, ...]:
        return ()

    async def silences(
        self, media_uri: str, *, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...] | None:
        return None

    async def splice(
        self, media_uri: str, part_uri: str, start_s: float, end_s: float
    ) -> str:
        return media_uri


class FakeVoiceDesigner:
    """Makes small placeholder samples in the run's folder, and records what it was asked."""

    def __init__(self, folder: Path, *, count: int = 3) -> None:
        self._folder = folder
        self._count = count
        self.asked: list[tuple[str, str, int]] = []
        """(prompt, text, attempt) of each call."""

    async def design(
        self, prompt: str, text: str, *, attempt: int, limit: int
    ) -> list[Sample]:
        self.asked.append((prompt, text, attempt))
        folder = self._folder / "voices"
        folder.mkdir(parents=True, exist_ok=True)
        samples = []
        for number in range(1, min(self._count, limit) + 1):
            name = f"sample{attempt}-{number}.mp3"
            (folder / name).write_bytes(b"ID3 sample %d" % number)
            samples.append(
                Sample(
                    "fake/voice-design",
                    f"voices/{name}",
                    14.0,
                    f"fake-preview-{number}",
                )
            )
        return samples


def fake_speech(seconds: float = 5.6) -> Callable[[Path, Path], float]:
    """Instead of ffmpeg (spawn/speech.py): every clip has this much speech."""

    def extract(video: Path, out: Path) -> float:
        Path(out).write_bytes(b"ID3 speech " + video.name.encode())
        return seconds

    return extract


class ScriptedCheck:
    """A look check that answers from a list, one answer to each picture in the order they
    are asked: True passes, False fails (a real person), a verdict is the answer, an exception
    is raised (the check can't run). Pictures after the list pass."""

    def __init__(self, *answers: bool | LookVerdict | Exception) -> None:
        self._answers = list(answers)
        self.checked: list[str] = []

    async def check(self, persona: Persona, media_uri: str) -> LookVerdict:
        self.checked.append(media_uri)
        answer = self._answers.pop(0) if self._answers else True
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, LookVerdict):
            return answer
        return LookVerdict() if answer else LookVerdict(problems=("real_person",))
