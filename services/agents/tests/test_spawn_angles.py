"""An angle that comes back as a copy of its look: drawn once more with the view said more
strongly, then kept and flagged if it is still too close (never blocking the spawn)."""

from pathlib import Path
from uuid import uuid4

from PIL import Image

from genai_social.spawn.apart import apart
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.run import SpawnRun
from tests.spawn_helpers import Lab, form, run

CONFIG = load_spawn_config()
VIEWS = {view.name: view for view in CONFIG.angles}


def grey(path: Path, value: int) -> Path:
    Image.new("L", (64, 64), value).save(path)
    return path


def test_the_distance_is_0_for_the_same_picture_and_100_for_black_against_white(
    tmp_path: Path,
) -> None:
    black, white = grey(tmp_path / "b.png", 0), grey(tmp_path / "w.png", 255)
    assert apart(black, black) == 0.0
    assert apart(black, white) == 100.0
    assert apart(black, grey(tmp_path / "g.png", 13)) == 5.1  # 13 / 255


def test_the_calibration_separates_the_real_copies_from_the_real_angle() -> None:
    """Elias's numbers: three copies at 0.5 to 0.6, the one real angle at 7.4 to 7.7."""
    floor = CONFIG.angle_check.min_apart
    assert 0.6 < floor < 7.4
    assert floor == 2.0  # the geometric mean of 0.6 and 7.4, rounded


def test_side_and_full_length_are_as_explicit_as_back() -> None:
    side = VIEWS["side"].action + VIEWS["side"].shot_size
    for words in ("true profile", "90 degrees", "one eye visible", "same face"):
        assert words in side
    full = VIEWS["front_full"].action + VIEWS["front_full"].shot_size
    for words in ("whole body", "head to shoes", "small in the frame", "same outfit"):
        assert words in full
    assert VIEWS["side"].retry and VIEWS["front_full"].retry and VIEWS["back"].retry


class Copies:
    """A media client that draws the first try of the angles in `copy` as a copy of the look, and
    the others (and every redraw, if `always`) as a new picture."""

    def __init__(self, lab: Lab, made: SpawnRun, copy: set[str], always: bool) -> None:
        self.lab, self.made, self.copy, self.always = lab, made, copy, always
        self.drawn: list[tuple[str, str]] = []  # (prompt, 'copy' or 'new')
        self.log: list[tuple[str, str, str]] = []
        self._inner = lab.media.generate
        lab.media.generate = self.generate  # type: ignore[method-assign]

    async def generate(self, spec, *, persona, step, part=0):  # type: ignore[no-untyped-def]
        uri = await self._inner(spec, persona=persona, step=step, part=part)
        if step != "SpawnAngle":
            return uri
        name = next(
            (n for n, v in VIEWS.items() if v.shot_size in spec.prompt),
            "back",
        )
        again = sum(1 for _, _, n in self.log if n == name)
        self.log.append((spec.prompt, "", name))
        is_copy = name in self.copy and (self.always or again == 0)
        self.drawn.append((spec.prompt, "copy" if is_copy else "new"))
        if is_copy:
            front = (
                self.lab.store.assets(self.made.run_id)
                / self.made.persona.module.reference_images[0]
            )
            with self.lab.storage.incoming() as incoming:
                incoming.write_bytes(front.read_bytes())
                return self.lab.storage.save(incoming, f"{uuid4()}.png")
        return uri


def lab_with_look(tmp_path: Path) -> tuple[Lab, SpawnRun]:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    return lab, made


def test_a_copy_is_drawn_once_more_with_the_view_said_stronger(tmp_path: Path) -> None:
    lab, made = lab_with_look(tmp_path)
    Copies(lab, made, {"side"}, always=False)
    before = len(lab.media.specs)
    run(lab.spawner.angles(made))
    assert len(lab.media.specs) - before == 4  # three angles and ONE redraw
    side = next(a for a in made.angles if a.name == "side")
    assert not side.too_close and side.apart is not None
    assert side.apart >= CONFIG.angle_check.min_apart
    assert "pure side profile" in side.prompt  # the second try said it more strongly
    others = [a for a in made.angles if a.name != "side"]
    assert all("pure side profile" not in a.prompt for a in others)


def test_one_that_is_still_a_copy_is_kept_and_flagged_and_the_spawn_goes_on(
    tmp_path: Path,
) -> None:
    lab, made = lab_with_look(tmp_path)
    Copies(lab, made, {"side", "front_full"}, always=True)
    before = len(lab.media.specs)
    run(lab.spawner.angles(made))  # does not raise: nothing blocks the spawn
    assert len(lab.media.specs) - before == 5  # at most one redraw each: 3 + 2
    assert [a.name for a in made.angles] == ["front_full", "side", "back"]
    flagged = {a.name for a in made.angles if a.too_close}
    assert flagged == {"front_full", "side"}
    assert all(
        a.apart is not None and a.apart < 2.0 for a in made.angles if a.too_close
    )
    back = next(a for a in made.angles if a.name == "back")
    assert not back.too_close and back.apart is not None


def test_the_check_can_be_turned_off(tmp_path: Path) -> None:
    lab, made = lab_with_look(tmp_path)
    lab.spawner.config = lab.spawner.config.model_copy(
        update={
            "angle_check": lab.spawner.config.angle_check.model_copy(
                update={"min_apart": 0.0}
            )
        }
    )
    Copies(lab, made, {"side"}, always=True)
    before = len(lab.media.specs)
    run(lab.spawner.angles(made))
    assert len(lab.media.specs) - before == 3  # no redraw
    assert all(a.apart is None and not a.too_close for a in made.angles)


# --- the owner's tool: draw only some angles again ---


class Tool:
    def __init__(self, tmp_path: Path) -> None:
        from types import SimpleNamespace

        self.lab, self.made = lab_with_look(tmp_path)
        Copies(self.lab, self.made, {"side", "front_full"}, always=True)
        run(self.lab.spawner.angles(self.made))
        assert {a.name for a in self.made.angles if a.too_close} == {
            "side",
            "front_full",
        }
        self.settings = SimpleNamespace(llm_backend="litellm", media_backend="fal")
        self.assets = tmp_path / "persona-assets"
        handle = self.made.persona.core.handle
        folder = self.assets / "assets" / "personas" / handle
        folder.mkdir(parents=True)
        for name in ("front", "front_full", "side", "back"):
            (folder / f"{name}.png").write_bytes(b"old " + name.encode())
        self.folder = folder
        self.relinked: list[tuple[str, str]] = []
        self.lines: list[str] = []
        self.draws = 0
        self.lab.media.generate = self._plain(self.lab.media.generate)  # type: ignore[method-assign]

    def _plain(self, inner):  # type: ignore[no-untyped-def]
        """The copies are over: from now on the model draws new pictures."""
        from genai_social.spawn.fakes import FakeSpawnMedia

        async def generate(spec, *, persona, step, part=0):  # type: ignore[no-untyped-def]
            self.draws += 1
            return await FakeSpawnMedia.generate(
                self.lab.media, spec, persona=persona, step=step, part=part
            )

        return generate

    def go(self, *argv: str) -> int:
        from genai_social.spawn.redo_angles import run as redo

        async def find(handle: str):  # type: ignore[no-untyped-def]
            return SPAWN if handle == self.made.persona.core.handle else None

        async def load(spawn_id: str) -> SpawnRun:
            return self.made

        async def relink(persona_id, label: str, uri: str) -> None:  # type: ignore[no-untyped-def]
            self.relinked.append((label, uri))

        return run(
            redo(
                find,
                load,
                lambda cap: self.lab.spawner,
                relink,
                self.settings,  # type: ignore[arg-type]
                self.lab.config,
                self.assets,
                [self.made.persona.core.handle, *argv],
                self.lines.append,
            )
        )

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


SPAWN = uuid4()


def test_the_tool_prints_the_worst_case_and_sends_nothing_without_go_and_a_cap(
    tmp_path: Path,
) -> None:
    tool = Tool(tmp_path)
    assert tool.go("--only", "side,front_full") == 0
    assert "worst case total: USD" in tool.text and "too close" in tool.text
    assert "only if a angle fails: drawn once more" in tool.text
    assert tool.go("--only", "side,front_full", "--go") == 2
    assert tool.go("--only", "side,front_full", "--go", "--max-usd", "0.01") == 2
    assert tool.go("--only", "nonsense") == 2
    assert tool.draws == 0 and tool.relinked == []  # nothing was ever sent


def test_it_replaces_the_apps_picture_and_the_reference_file_and_keeps_the_old_ones(
    tmp_path: Path,
) -> None:
    tool = Tool(tmp_path)
    old = {a.name: a for a in tool.made.angles}
    handle = tool.made.persona.core.handle
    run_folder = (
        tool.lab.store.assets(tool.made.run_id) / "assets" / "personas" / handle
    )
    old_bytes = (run_folder / "side.png").read_bytes()
    assert tool.go("--only", "side,front_full", "--go", "--max-usd", "5") == 0
    assert tool.draws == 2  # only the two chosen ones, and they came out different
    assert [label for label, _ in tool.relinked] == ["Full length", "Side"] or sorted(
        label for label, _ in tool.relinked
    ) == ["Full length", "Side"]
    new = {a.name: a for a in tool.made.angles}
    assert new["back"] == old["back"]  # untouched
    for name in ("side", "front_full"):
        assert new[name].media_uri != old[name].media_uri and not new[name].too_close
    assert [a.name for a in tool.made.angles_replaced] == ["front_full", "side"] or {
        a.name for a in tool.made.angles_replaced
    } == {"side", "front_full"}
    # the video reads the run's folder: the new picture is there, the old one is kept
    assert (run_folder / "side.png").read_bytes() != old_bytes
    assert (run_folder / "side.replaced-1.png").read_bytes() == old_bytes or list(
        run_folder.glob("side.replaced-*.png")
    )
    # the agents read the persona's assets: the new picture is there, the old one is kept
    assert (tool.folder / "side.png").read_bytes() == (
        run_folder / "side.png"
    ).read_bytes()
    assert (tool.folder / "side.replaced-1.png").read_bytes() == b"old side"
    assert (tool.folder / "back.png").read_bytes() == b"old back"
    assert (tool.folder / "front.png").read_bytes() == b"old front"
