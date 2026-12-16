"""The owner's script preview for a genial that exists: the estimate first, one paid call only
with --go and a cap, three candidates, a pick or a text of one's own, and the next intro says
that exact text (spawn/script_preview.py)."""

from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from genai_social.spawn.fakes import FAKE_SCRIPTS, FakeSpawnLLM
from genai_social.spawn.run import SpawnRun
from genai_social.spawn.script_preview import run as preview
from tests.spawn_helpers import Lab, form, run

SPAWN_ID = uuid4()
CAP = Decimal("0.07")


class Harness:
    def __init__(self, tmp_path: Path, answers: list[str] | None = None) -> None:
        self.lab = Lab(tmp_path)
        self.spawn: SpawnRun = run(self.lab.spawner.new(form()))
        self.llm = FakeSpawnLLM()
        self.caps: list[Decimal] = []
        self.saves = 0
        self.lines: list[str] = []
        self.answers = answers or []

    async def find(self, handle: str) -> UUID | None:
        return SPAWN_ID if handle == self.spawn.persona.core.handle else None

    async def load(self, spawn_id: str) -> SpawnRun:
        return self.spawn

    async def save(self, spawn: SpawnRun) -> None:
        self.saves += 1

    def llm_for(self, cap: Decimal) -> FakeSpawnLLM:
        self.caps.append(cap)
        return self.llm

    def go(self, *argv: str, interactive: bool = True) -> int:
        return run(
            preview(
                self.find,
                self.load,
                self.save,
                self.llm_for,
                self.lab.config.intro,
                [self.spawn.persona.core.handle, *argv],
                self.lines.append,
                lambda prompt: self.answers.pop(0),
                interactive,
            )
        )

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def test_without_go_it_prints_the_estimate_and_sends_nothing(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert h.go() == 0
    assert "worst case USD" in h.text and "3 candidates in the one answer" in h.text
    assert "Nothing was sent" in h.text
    assert h.caps == [] and h.llm.calls == [] and h.saves == 0


def test_a_cap_is_required_and_a_cap_below_the_worst_case_stops_it(
    tmp_path: Path,
) -> None:
    h = Harness(tmp_path)
    assert h.go("--go") == 2 and "--max-usd is required" in h.text
    assert h.go("--go", "--max-usd", "0.01") == 2 and "exceeds the cap" in h.text
    assert h.caps == [] and h.llm.calls == []  # nothing was ever sent


def test_it_shows_the_three_candidates_and_saves_the_one_picked_word_for_word(
    tmp_path: Path,
) -> None:
    h = Harness(tmp_path, answers=["2"])
    h.llm.scripts = [list(FAKE_SCRIPTS)]
    assert h.go("--go", "--max-usd", str(CAP)) == 0
    assert h.caps == [CAP] and h.llm.calls == ["SpawnIntroScript"]  # one call
    for n in (1, 2, 3):
        assert f"candidate {n}" in h.text
    assert all(script in h.text for script in FAKE_SCRIPTS)
    assert h.spawn.intro_script == FAKE_SCRIPTS[1] and h.saves == 1
    assert h.spawn.intro_plan is None  # the plan is made again for these words
    assert len(h.spawn.intro_script_attempts) == 3


def test_nothing_is_saved_without_a_choice_or_without_a_terminal(
    tmp_path: Path,
) -> None:
    h = Harness(tmp_path, answers=[""])
    h.llm.scripts = [list(FAKE_SCRIPTS)]
    assert h.go("--go", "--max-usd", str(CAP)) == 0 and h.saves == 0
    assert h.spawn.intro_script == ""
    h2 = Harness(tmp_path / "b")
    h2.llm.scripts = [list(FAKE_SCRIPTS)]
    assert h2.go("--go", "--max-usd", str(CAP), interactive=False) == 0
    assert h2.saves == 0 and "Nothing was saved" in h2.text


def test_one_can_type_a_text_of_ones_own_at_the_prompt_or_with_text(
    tmp_path: Path,
) -> None:
    own = "Hey, I'm Livia. I got lost again, and honestly the goat is my guide."
    h = Harness(tmp_path, answers=[own])
    h.llm.scripts = [list(FAKE_SCRIPTS)]
    assert h.go("--go", "--max-usd", str(CAP)) == 0
    assert h.spawn.intro_script == own
    h2 = Harness(tmp_path / "b")
    assert h2.go("--text", own) == 0 and h2.spawn.intro_script == own
    assert h2.llm.calls == [] and h2.caps == []  # a typed text costs nothing


def test_a_typed_text_that_a_check_dislikes_is_used_unless_it_cannot_fit(
    tmp_path: Path,
) -> None:
    h = Harness(tmp_path)
    nameless = (
        "Just moved here, trying to find a life. I love it, but I'm kind of lonely."
    )
    assert h.go("--text", nameless) == 0 and h.spawn.intro_script == nameless
    assert "BAD" in h.text and "used as you wrote it" in h.text
    long = "Hey, I'm Livia. " + "I really love this city so much. " * 6
    h2 = Harness(tmp_path / "b")
    assert h2.go("--text", long) == 1 and h2.spawn.intro_script == ""
    assert "the video holds at most 26" in h2.text and h2.saves == 0


def test_an_unknown_handle_says_so(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert (
        run(
            preview(
                h.find,
                h.load,
                h.save,
                h.llm_for,
                h.lab.config.intro,
                ["nobody"],
                h.lines.append,
            )
        )
        == 1
    )
    assert "no spawned genial" in h.text


def test_the_next_intro_says_the_chosen_text_word_for_word(tmp_path: Path) -> None:
    h = Harness(tmp_path, answers=["3"])
    h.llm.scripts = [list(FAKE_SCRIPTS)]
    assert h.go("--go", "--max-usd", str(CAP)) == 0
    lab, made = h.lab, h.spawn
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    run(lab.spawner.angles(made))
    clip = tmp_path / "voice.wav"
    clip.write_bytes(b"RIFF....WAVE")
    run(lab.spawner.attach_voice(made, clip, "x"))
    before = lab.llm.calls.count("SpawnIntroScript")
    run(lab.spawner.intro(made))
    assert lab.llm.calls.count("SpawnIntroScript") == before  # no new script is written
    spoken = " ".join(s.says for s in made.intro.shots if s.says)  # type: ignore[union-attr]
    assert spoken == FAKE_SCRIPTS[2]
