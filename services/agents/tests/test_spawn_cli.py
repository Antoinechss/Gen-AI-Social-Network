"""`uv run spawn`: the commands, the owner's typed approval, and the paid guard."""

import json
from pathlib import Path

import pytest

from genai_social.settings import Settings
from genai_social.spawn.__main__ import main, parse_args, run_command
from genai_social.spawn.build import NotAllowed
from genai_social.spawn.pipeline import StepError
from genai_social.spawn.run import RunStore
from tests.spawn_helpers import FORM, run


def settings(folder: Path, **changes: object) -> Settings:
    return Settings(
        spawn_dir=folder / "runs",
        media_dir=folder / "media",
        **changes,  # type: ignore[arg-type]
    )


def command(
    folder: Path,
    *argv: str,
    typed: str = "",
    terminal: bool = True,
    **changes: object,
) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = run(
        run_command(
            settings(folder, **changes),
            parse_args(argv),
            lines.append,
            lambda prompt: typed,
            lambda: terminal,
        )
    )
    return code, lines


def test_every_command_of_a_run(tmp_path: Path) -> None:
    form = tmp_path / "form.json"
    form.write_text(json.dumps(FORM))
    clip = tmp_path / "voice.mp3"
    clip.write_bytes(b"ID3 a clip")
    assert command(tmp_path, "new", str(form))[0] == 0
    assert command(tmp_path, "looks")[0] == 0
    assert command(tmp_path, "pick", "3")[0] == 0
    assert command(tmp_path, "angles")[0] == 0
    code, lines = command(tmp_path, "voice", str(clip))
    assert code == 0
    code, lines = command(tmp_path, "intro")
    assert code == 0 and any("cost, total" in line for line in lines)
    code, lines = command(tmp_path, "report")
    assert code == 0
    page = Path(lines[-1].removeprefix("wrote "))
    html = page.read_text()
    for part in ("Three looks", "Reference set", "intro", "Costs per step", "Livia"):
        assert part in html
    assert (page.parent / "intro.mp4").is_file() and (
        page.parent / "look3.png"
    ).is_file()
    assert command(tmp_path, "show")[0] == 0


def test_the_owner_types_the_handle_to_approve_a_voice(tmp_path: Path) -> None:
    form = tmp_path / "form.json"
    form.write_text(json.dumps(FORM))
    clip = tmp_path / "voice.mp3"
    clip.write_bytes(b"ID3 a clip")
    command(tmp_path, "new", str(form))
    command(tmp_path, "voice", str(clip))
    folder = RunStore(tmp_path / "runs")
    approvals = folder.folder(folder.latest()) / "approvals.json"
    code, lines = command(tmp_path, "approve-voice", "--by", "x", typed="wrong")
    assert code == 1 and "not approved" in lines and not approvals.exists()
    code, _ = command(
        tmp_path, "approve-voice", "--by", "the owner", typed="test_genial"
    )
    assert code == 0 and approvals.is_file()


def test_a_paid_backend_needs_the_flag(tmp_path: Path) -> None:
    with pytest.raises(NotAllowed):
        command(tmp_path, "show", llm_backend="litellm")
    with pytest.raises(NotAllowed):
        command(tmp_path, "show", media_backend="fal")


def test_a_refused_form_exits_with_a_fixed_sentence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    form = tmp_path / "form.json"
    form.write_text(json.dumps({**FORM, "story": "mail me at a@b.co"}))
    # The environment of the tests is fake: main() reads it through Settings().
    import os

    os.environ["GENAI_SPAWN_DIR"] = str(tmp_path / "runs")
    os.environ["GENAI_MEDIA_DIR"] = str(tmp_path / "media")
    try:
        assert main(["new", str(form)]) == 1
    finally:
        del os.environ["GENAI_SPAWN_DIR"], os.environ["GENAI_MEDIA_DIR"]
    error = capsys.readouterr().err
    assert "nothing was made" in error and "a@b.co" not in error


def test_a_voice_is_never_approved_from_a_script_or_without_a_name(
    tmp_path: Path,
) -> None:
    form = tmp_path / "form.json"
    form.write_text(json.dumps(FORM))
    clip = tmp_path / "voice.mp3"
    clip.write_bytes(b"ID3 a clip")
    command(tmp_path, "new", str(form))
    command(tmp_path, "voice", str(clip))
    store = RunStore(tmp_path / "runs")
    approvals = store.folder(store.latest()) / "approvals.json"
    with pytest.raises(StepError, match="yourself, in a terminal"):  # a pipe
        command(
            tmp_path, "approve-voice", "--by", "x", typed="test_genial", terminal=False
        )
    with pytest.raises(StepError, match="--by"):
        command(tmp_path, "approve-voice", "--by", "  ", typed="test_genial")
    assert not approvals.exists()
    _, lines = command(tmp_path, "approve-voice", "--by", "me", typed="test_genial")
    assert "USD 0.007" in lines[0]  # the price book's, not a number in the code
