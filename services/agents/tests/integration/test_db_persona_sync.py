"""`personas sync` into a real database."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genai_social.personas import __main__ as commands
from genai_social.personas.importer import RepoState, plan_import, repo_files
from genai_social.personas.manifest import Manifest
from genai_social.settings import Settings
from tests.factories import HANDLE
from tests.integration.db import sql
from tests.persona_fakes import FakeDrive, check, folder_files

pytestmark = pytest.mark.integration


def test_sync_loads_the_database_and_never_deletes(
    db: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    drive = FakeDrive({"Nova_01": folder_files()})
    empty = RepoState(Manifest(), {})
    plan = plan_import(asyncio.run(check(drive, tmp_path / "work")), empty)
    personas = tmp_path / "personas"
    personas.mkdir()
    for name, content in repo_files(plan, empty, "A", datetime.now(UTC)).items():
        (personas / Path(name).name).write_bytes(content)
    monkeypatch.setattr(commands, "build_drive", lambda _: drive)
    monkeypatch.setattr(commands, "check_merged", lambda _: None)
    monkeypatch.setattr(commands, "REPO_FOLDER", personas)
    settings = Settings(database_url=db, assets_dir=tmp_path / "root")

    for _ in range(2):  # running it again changes nothing
        assert asyncio.run(commands.run_sync(settings)) == 0
    assert sql(db, "SELECT handle FROM agent.personas") == [(HANDLE,)]
    assert (tmp_path / "root/assets/personas" / HANDLE / "voice.mp3").is_file()

    (personas / "manifest.json").write_bytes(Manifest().to_bytes())
    capsys.readouterr()
    assert asyncio.run(commands.run_sync(settings)) == 0
    assert f"not in the repo (kept): {HANDLE}" in capsys.readouterr().out
    assert sql(db, "SELECT handle FROM agent.personas") == [(HANDLE,)]
