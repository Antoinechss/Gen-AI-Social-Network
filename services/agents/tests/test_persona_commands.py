"""The commands themselves, with a fake Drive and without Git or GitHub."""

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from genai_social.personas import __main__ as commands
from genai_social.personas.importer import RepoState
from genai_social.personas.manifest import Manifest
from genai_social.settings import Settings
from tests.persona_fakes import ROOT, FakeDrive, folder_files, probe


class Opened(list[tuple[dict[str, bytes], str, str]]):
    def __call__(
        self, root: Path, files: dict[str, bytes], body: str, branch: str
    ) -> str:
        self.append((files, body, branch))
        return "https://example.com/pr/1"


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> Opened:
    calls = Opened()
    drive = FakeDrive({"Nova_01": folder_files()})
    monkeypatch.setattr(commands, "build_drive", lambda _: drive)
    monkeypatch.setattr(commands, "read_main", lambda _: RepoState(Manifest(), {}))
    monkeypatch.setattr(commands, "file_info", probe)
    monkeypatch.setattr(commands.shutil, "which", lambda tool: f"/bin/{tool}")
    monkeypatch.setattr(commands, "open_pr", calls)
    return calls


def settings(**changes: Any) -> Settings:
    return Settings(drive_folder_id=ROOT, **changes)


def run(*words: str) -> int:
    args = commands.parse_args(["import", *words])
    return asyncio.run(commands.run_import(args, settings()))


def test_a_dry_run_only_reports(
    opened: Opened, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run() == 0
    assert opened == []
    out = capsys.readouterr().out
    assert "1 new, 0 changed, 0 unchanged, 0 skipped" in out
    assert "dry run: nothing was changed" in out


def test_apply_opens_one_pr_without_any_image_or_voice(opened: Opened) -> None:
    assert run("--apply", "--confirm-rights", "Antoine") == 0
    [(files, body, branch)] = opened
    assert sorted(Path(name).name for name in files) == [
        "manifest.json",
        "nova_chef.json",
    ]
    assert "Antoine" in body
    datetime.strptime(branch, "personas/import-%Y%m%d-%H%M%S")


@pytest.mark.parametrize(
    ("given", "problem"),
    [
        ({}, "GENAI_DRIVE_KEY_FILE isn't set"),
        ({"drive_key_file": "/nowhere/key.json"}, "there is no file"),
    ],
)
def test_a_missing_key_is_explained(given: dict[str, str], problem: str) -> None:
    with pytest.raises(commands.NotReady, match=problem):
        commands.build_drive(settings(**given))


def test_the_folder_id_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(commands.shutil, "which", lambda tool: f"/bin/{tool}")
    args = commands.parse_args(["import"])
    with pytest.raises(commands.NotReady, match="GENAI_DRIVE_FOLDER_ID"):
        asyncio.run(commands.run_import(args, Settings()))


@pytest.mark.parametrize("release", [False, True], ids=["checkout", "release image"])
def test_sync_compares_with_main_except_in_a_release_image(
    release: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    checked: list[Path] = []

    def stop(root: Path) -> None:
        checked.append(root)
        raise commands.RepoError("differs")

    def no_database(url: str) -> None:
        raise commands.NotReady("reached the database")

    monkeypatch.setattr(commands, "build_drive", lambda _: FakeDrive({}))
    monkeypatch.setattr(commands, "check_merged", stop)
    monkeypatch.setattr(commands, "create_engine", no_database)
    chosen = settings(personas_from_release=release)
    expected = commands.NotReady if release else commands.RepoError
    with pytest.raises(expected):
        asyncio.run(commands.run_sync(chosen))
    assert len(checked) == (0 if release else 1)


def test_archive_needs_a_reason_and_a_name_and_is_a_dry_run_by_default() -> None:
    args = commands.parse_args(
        ["archive", "a_genial", "b_genial", "--reason", "r", "--by", "me"]
    )
    assert args.handles == ["a_genial", "b_genial"] and args.apply is False
    for missing in (
        ["archive", "a"],
        ["archive", "a", "--reason", "r"],
        ["archive", "--reason", "r", "--by", "me"],
    ):
        with pytest.raises(SystemExit):
            commands.parse_args(missing)
    with pytest.raises(SystemExit):
        commands.parse_args(["archive", "a", "--reason", " ", "--by", "me"])
    with pytest.raises(SystemExit):
        commands.parse_args(["unarchive", "a", "--by", " "])
    assert (
        commands.parse_args(["unarchive", "a", "--by", "me", "--apply"]).apply is True
    )
