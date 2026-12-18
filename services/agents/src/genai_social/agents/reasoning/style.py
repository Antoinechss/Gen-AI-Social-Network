"""The writing style of every genial (config/style.toml): how captions, narration,
replies and comments should sound, and the AI-sounding patterns that are refused. No
I/O except reading the config once."""

import os
import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

DEFAULT_STYLE_PATH = Path(__file__).resolve().parents[4] / "config" / "style.toml"

CAPTION_STYLE = (
    "Style: write like a real creator typing a caption on their phone. At most "
    "{lines} short lines, about {aim} characters and never over {chars}, natural and "
    "conversational, "
    "never descriptive or literary: say what is happening or what you think, the way "
    "you would tell a friend. No hashtag walls."
)
_OKAY_SO = re.compile(r"^\s*(?:okay|ok),?\s+so\b[,.]?\s*", re.IGNORECASE)


def without_okay_so(text: str) -> str:
    """The text without an "Okay so" opener: it became every genial's tic, and code takes it
    off rather than ask for the whole draft again."""
    rest = _OKAY_SO.sub("", text, count=1)
    return rest[:1].upper() + rest[1:] if rest.strip() and rest != text else text


SPOKEN_STYLE = (
    "Spoken words: natural talking rhythm. Mix short and long sentences, let some run "
    "on the way people really talk, with a casual filler now and then (never to "
    "open). Energetic and fast, no long pauses, and never a string of "
    "choppy short sentences that sounds written."
)
REPLY_STYLE = (
    "Style: short and casual, one or two quick sentences, like a real creator "
    "answering from their phone. Never literary or poetic. At most {chars} characters."
)
AVOID = (
    "Never use these AI-sounding patterns: 'one X at a time, one Y' rhythms, 'Soo... X' "
    "openers, 'No X, no Y, just me and...', lists of three, rhetorical 'Here's the "
    "thing' or 'The truth is', 'It's not X, it's Y' reveals, and em dashes."
)


@dataclass(frozen=True)
class Banned:
    name: str
    pattern: re.Pattern[str]


@dataclass(frozen=True)
class StyleRules:
    caption_max_chars: int
    caption_max_lines: int
    reply_max_chars: int
    banned: tuple[Banned, ...]

    @property
    def caption(self) -> str:
        return CAPTION_STYLE.format(
            lines=self.caption_max_lines,
            chars=self.caption_max_chars,
            aim=int(self.caption_max_chars * 0.75),
        )

    @property
    def reply(self) -> str:
        return REPLY_STYLE.format(chars=self.reply_max_chars)

    def patterns_in(self, text: str) -> list[str]:
        """The names of the banned patterns the text matches."""
        return [b.name for b in self.banned if b.pattern.search(text)]

    def caption_problems(self, caption: str) -> list[str]:
        problems = [f"avoid {name}" for name in self.patterns_in(caption)]
        if len(caption) > self.caption_max_chars:
            problems.append(
                f"the caption has {len(caption)} characters: at most "
                f"{self.caption_max_chars}, in at most {self.caption_max_lines} lines"
            )
        lines = [line for line in caption.splitlines() if line.strip()]
        if len(lines) > self.caption_max_lines:
            problems.append(
                f"the caption has {len(lines)} lines: at most {self.caption_max_lines}"
            )
        return problems

    def spoken_problems(self, narration: str) -> list[str]:
        return [f"avoid {name}" for name in self.patterns_in(narration)]

    def reply_problem(self, text: str) -> str | None:
        """Why a reply or comment is refused, or None."""
        if found := self.patterns_in(text):
            return f"AI-sounding pattern: {found[0]}"
        if len(text) > self.reply_max_chars:
            return f"longer than {self.reply_max_chars} characters"
        return None


def load_style_rules(path: Path | None = None) -> StyleRules:
    path = path or Path(os.environ.get("GENAI_STYLE_CONFIG", DEFAULT_STYLE_PATH))
    with path.open("rb") as file:
        data = tomllib.load(file)
    return StyleRules(
        **data["limits"],
        banned=tuple(
            Banned(b["name"], re.compile(b["pattern"], re.IGNORECASE))
            for b in data.get("banned", [])
        ),
    )


@cache
def style_rules() -> StyleRules:
    return load_style_rules()
