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


# --- the owner's tool: draw only some angles again, in the server's layout ---
#
# The tools container has the persona-assets volume but NOT the spawn-runs volume: its run folder
# is empty. The first real run failed there ("can't be read: assets/personas/.../front.png")
# because the references were looked for only in the run's folder.

SPAWN = uuid4()


class Tool:
    def __init__(self, tmp_path: Path) -> None:
        import dataclasses
        from types import SimpleNamespace

        from genai_social.spawn.run import RunStore

        self.lab, self.made = lab_with_look(tmp_path)  # the worker: its runs/ folder
        Copies(self.lab, self.made, {"side", "front_full"}, always=True)
        run(self.lab.spawner.angles(self.made))
        assert {a.name for a in self.made.angles if a.too_close} == {
            "side",
            "front_full",
        }
        self.handle = self.made.persona.core.handle
        # persona-assets: the imported copies of the files (what the owner's command listed)
        self.assets = tmp_path / "persona-assets"
        self.folder = self.assets / "assets" / "personas" / self.handle
        self.folder.mkdir(parents=True)
        self.old: dict[str, bytes] = {}
        for number, name in enumerate(("front", "front_full", "side", "back")):
            path = grey(
                self.folder / f"{name}.png", 20 + number * 60
            )  # real, different images
            self.old[name] = path.read_bytes()
        # the tools container: the same assets, an EMPTY spawn folder
        self.tools_store = RunStore(tmp_path / "tools-spawn")
        self.spawner = dataclasses.replace(
            self.lab.spawner, store=self.tools_store, persona_assets=self.assets
        )
        self.lab.media.bases = [
            self.assets,
            self.tools_store.assets(self.made.run_id),
        ]
        self.settings = SimpleNamespace(llm_backend="litellm", media_backend="fal")
        self.relinked: list[tuple[str, str]] = []
        self.lines: list[str] = []
        self.draws = 0
        self.sent = 0
        self.fail_on: str | None = None
        self.lab.media.generate = self._plain()  # type: ignore[method-assign]

    def _plain(self):  # type: ignore[no-untyped-def]
        """The copies are over: from now on the model draws new pictures."""
        from genai_social.agents.reasoning.context import StepFailed
        from genai_social.spawn.fakes import FakeSpawnMedia

        async def generate(spec, *, persona, step, part=0):  # type: ignore[no-untyped-def]
            if self.fail_on and self.fail_on in spec.prompt:
                raise StepFailed("fal refused the picture")
            self.draws += 1
            self.sent += 1
            return await FakeSpawnMedia.generate(
                self.lab.media, spec, persona=persona, step=step, part=part
            )

        return generate

    def go(self, *argv: str) -> int:
        from decimal import Decimal

        from genai_social.spawn.redo_angles import run as redo

        async def find(handle: str):  # type: ignore[no-untyped-def]
            return SPAWN if handle == self.handle else None

        async def load(spawn_id: str) -> SpawnRun:
            return self.made

        async def relink(persona_id, label: str, uri: str) -> None:  # type: ignore[no-untyped-def]
            self.relinked.append((label, uri))

        return run(
            redo(
                find,
                load,
                lambda: self.spawner,
                relink,
                self.settings,  # type: ignore[arg-type]
                self.lab.config,
                [self.handle, *argv],
                self.lines.append,
                lambda: (self.sent, Decimal(self.sent) * Decimal("0.035")),
            )
        )

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def files(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in sorted(self.folder.iterdir())}


def test_the_dry_run_prints_the_worst_case_checks_the_files_and_sends_nothing(
    tmp_path: Path,
) -> None:
    tool = Tool(tmp_path)
    assert tool.go("--only", "side,front_full") == 0
    assert "worst case total: USD" in tool.text and "too close" in tool.text
    assert "checked: the 4 reference files open" in tool.text
    assert "Nothing was sent" in tool.text
    assert tool.go("--only", "side,front_full", "--go") == 2
    assert tool.go("--only", "side,front_full", "--go", "--max-usd", "0.01") == 2
    assert tool.go("--only", "nonsense") == 2
    assert tool.draws == 0 and tool.relinked == []  # nothing was ever sent


def test_a_reference_file_that_does_not_open_stops_the_dry_run_before_go_is_offered(
    tmp_path: Path,
) -> None:
    tool = Tool(tmp_path)
    (tool.folder / "front.png").unlink()  # the file the first real run could not read
    before = tool.files()
    assert tool.go("--only", "side") == 1
    assert "Not ready, nothing was paid and nothing was changed" in tool.text
    assert "can't read assets/personas/" in tool.text and "front.png" in tool.text
    assert "Add --go" not in tool.text  # --go is not offered
    assert tool.go("--only", "side", "--go", "--max-usd", "5") == 1
    assert tool.draws == 0 and tool.relinked == [] and tool.files() == before


def test_a_folder_that_takes_no_file_stops_it_too(tmp_path: Path) -> None:
    import os

    if os.geteuid() == 0:
        return  # root writes anywhere
    tool = Tool(tmp_path)
    tool.folder.chmod(0o500)
    try:
        assert tool.go("--only", "side") == 1
        assert "can't write in" in tool.text and "nothing was paid" in tool.text
    finally:
        tool.folder.chmod(0o700)


def test_in_the_servers_layout_it_reads_the_persona_assets_and_replaces_them_keeping_the_old(
    tmp_path: Path,
) -> None:
    tool = Tool(tmp_path)
    assert not list(tool.tools_store.assets(tool.made.run_id).rglob("*.png"))  # empty
    old = {a.name: a for a in tool.made.angles}
    assert tool.go("--only", "side,front_full", "--go", "--max-usd", "5") == 0
    assert tool.draws == 2  # only the two chosen, different the first time
    assert sorted(label for label, _ in tool.relinked) == ["Full length", "Side"]
    new = {a.name: a for a in tool.made.angles}
    assert new["back"] == old["back"]
    for name in ("side", "front_full"):
        assert new[name].media_uri != old[name].media_uri and not new[name].too_close
    assert {a.name for a in tool.made.angles_replaced} == {"side", "front_full"}
    files = tool.files()
    assert files["side.replaced-1.png"] == tool.old["side"]  # the old ones are kept
    assert files["front_full.replaced-1.png"] == tool.old["front_full"]
    assert (
        files["side.png"] != tool.old["side"]
    )  # the reference the next video reads is new
    assert (
        files["back.png"] == tool.old["back"]
        and files["front.png"] == tool.old["front"]
    )


def test_a_failure_prints_one_line_says_nothing_was_paid_and_changes_nothing(
    tmp_path: Path,
) -> None:
    tool = Tool(tmp_path)
    tool.fail_on = (
        "same character as the reference"  # both fail before anything is sent
    )
    before, angles, attempts = (
        tool.files(),
        list(tool.made.angles),
        dict(tool.made.attempts),
    )
    assert tool.go("--only", "side,front_full", "--go", "--max-usd", "5") == 1
    last = tool.lines[-1]
    assert last.startswith("Failed for") and "fal refused the picture" in last
    assert "No paid call was sent." in last and "\n" not in last
    assert tool.relinked == [] and tool.files() == before
    assert tool.made.angles == angles and tool.made.angles_replaced == []
    assert not list(tool.folder.glob("*.replaced-*"))
    assert (
        tool.made.attempts["angles"] == attempts.get("angles", 0) + 1
    )  # only the job-key counter


def test_when_one_angle_fails_the_other_is_replaced_completely_and_it_says_so(
    tmp_path: Path,
) -> None:
    tool = Tool(tmp_path)
    tool.fail_on = "wide shot"  # front_full's view only
    assert tool.go("--only", "side,front_full", "--go", "--max-usd", "5") == 1
    last = tool.lines[-1]
    assert "Failed for front_full" in last and "Replaced: side" in last
    assert [label for label, _ in tool.relinked] == ["Side"]
    files = tool.files()
    assert "side.replaced-1.png" in files and "front_full.replaced-1.png" not in files
    assert files["front_full.png"] == tool.old["front_full"]
    assert [a.name for a in tool.made.angles_replaced] == ["side"]


def test_the_real_client_reads_the_persona_assets_first_and_the_run_folder_after(
    tmp_path: Path,
) -> None:
    from genai_social.agents.reasoning.context import StepFailed
    from tests.media_fakes import fal_provider
    from tests.test_spawn_media import Lab as MediaLab

    studio = MediaLab(tmp_path, fal_provider())
    client, persona = studio.client, studio.persona
    own = tmp_path / "persona-assets"
    handle = persona.core.handle
    for name in persona.module.reference_images:  # the persona's own copies, new
        (own / name).parent.mkdir(parents=True, exist_ok=True)
        (own / name).write_bytes(b"own")
    client._personal = own  # type: ignore[attr-defined]
    assert client.unreadable(persona) == []
    assert client._asset(persona.module.reference_images[0], persona).data == b"own"  # type: ignore[attr-defined]
    empty = tmp_path / "tools-spawn"  # the tools container: no run folder
    empty.mkdir()
    client._assets = empty  # type: ignore[attr-defined]
    assert client.unreadable(persona) == []  # the persona's assets are enough
    (own / persona.module.reference_images[1]).unlink()
    assert client.unreadable(persona) == [persona.module.reference_images[1]]
    try:
        client._asset(persona.module.reference_images[1], persona)  # type: ignore[attr-defined]
    except StepFailed as why:
        assert f"@{handle}'s file can't be read" in str(why) and "looked in" in str(why)
    else:
        raise AssertionError("it should not be readable")
