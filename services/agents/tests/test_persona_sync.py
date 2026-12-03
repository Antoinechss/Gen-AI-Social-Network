"""`personas sync`: the files and database, from what's merged."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

from genai_social.agents.schemas.persona import Persona
from genai_social.personas.importer import RepoState, plan_import, repo_files
from genai_social.personas.manifest import Entry, Manifest
from genai_social.personas.sync import SyncError, SyncReport, sync
from tests.factories import HANDLE, faceless_module, make_persona
from tests.persona_fakes import IMAGES, FakeDrive, check, folder_files, persona_json

ASSETS = f"assets/personas/{HANDLE}"


class Repo:
    """Drive, the repo's folder after a merged import, and an assets folder."""

    def __init__(self, folder: Path, files: dict[str, bytes] | None = None) -> None:
        self.drive = FakeDrive({"Nova_01": files or folder_files()})
        candidates = asyncio.run(check(self.drive, folder / "work"))
        plan = plan_import(candidates, RepoState(Manifest(), {}))
        self.personas = folder / "personas"
        self.personas.mkdir()
        files = repo_files(plan, RepoState(Manifest(), {}), "A", datetime.now(UTC))
        for name, content in files.items():
            (self.personas / Path(name).name).write_bytes(content)
        self.assets = folder / "assets-root"
        self.loaded: list[Persona] = []
        self.drive.downloads.clear()

    def sync(self, existing: tuple[Persona, ...] = ()) -> SyncReport:
        async def upsert(persona: Persona) -> None:
            # Its files are there first.
            assert (self.assets / ASSETS / "front.png").is_file()
            self.loaded.append(persona)

        return asyncio.run(
            sync(self.drive, self.personas, self.assets, upsert, existing)
        )


def test_loads_the_persona_and_copies_its_files(tmp_path: Path) -> None:
    repo = Repo(tmp_path)
    report = repo.sync()
    assert report.loaded == [HANDLE] and report.failed == {}
    assert [p.core.handle for p in repo.loaded] == [HANDLE]
    expected = folder_files()
    for name in (*IMAGES, "voice.mp3"):
        assert (repo.assets / ASSETS / name).read_bytes() == expected[name]
    assert sorted(p.name for p in (repo.assets / ASSETS).iterdir()) == sorted(
        (*IMAGES, "voice.mp3")
    )

    repo.drive.downloads.clear()
    assert repo.sync().copied == []  # nothing is downloaded twice
    assert repo.drive.downloads == []


@pytest.mark.parametrize(
    ("files", "clip"),
    [
        (folder_files(persona_json=persona_json(clip=None)), f"{ASSETS}/voice.mp3"),
        (folder_files(voice_mp3=None, voice_wav=b"10"), f"{ASSETS}/voice.wav"),
        (folder_files(voice_mp3=None), None),
    ],
    ids=["no clip in the JSON", "wav, JSON says mp3", "no voice file"],
)
def test_the_database_gets_the_imported_voice(
    files: dict[str, bytes], clip: str | None, tmp_path: Path
) -> None:
    repo = Repo(tmp_path, files)
    written = (repo.personas / f"{HANDLE}.json").read_bytes()
    assert repo.sync().loaded == [HANDLE]
    [persona] = repo.loaded
    assert persona.module.voice is not None and persona.module.voice.clip == clip
    assert clip is None or (repo.assets / clip).is_file()
    assert (repo.personas / f"{HANDLE}.json").read_bytes() == written


def test_a_file_that_changed_in_drive_replaces_nothing(tmp_path: Path) -> None:
    repo = Repo(tmp_path)
    repo.drive.folders["Nova_01"]["voice.mp3"] = b"13"

    async def upsert(persona: Persona) -> None:
        repo.loaded.append(persona)

    report = asyncio.run(sync(repo.drive, repo.personas, repo.assets, upsert, ()))
    assert "changed since the import" in report.failed[HANDLE]
    assert repo.loaded == [] and report.loaded == []
    assert list((repo.assets / ASSETS).iterdir()) == []


def test_a_json_that_does_not_match_the_manifest_is_refused(tmp_path: Path) -> None:
    repo = Repo(tmp_path)
    path = repo.personas / f"{HANDLE}.json"
    path.write_bytes(path.read_bytes().replace(b'"Nova"', b'"Hacked"'))
    report = repo.sync()
    assert "checksum" in report.failed[HANDLE]
    assert repo.loaded == [] and repo.drive.downloads == []


def test_missing_personas_are_reported_and_never_deleted(tmp_path: Path) -> None:
    repo = Repo(tmp_path)
    (repo.personas / f"{HANDLE}.json").unlink()
    other = make_persona(faceless_module())
    core = other.core.model_copy(update={"handle": "seeded_one"})
    report = repo.sync(existing=(other.model_copy(update={"core": core}),))
    assert report.missing_files == [HANDLE]
    assert report.only_in_database == ["seeded_one"]
    assert "(kept)" in report.text()


def test_without_an_import_there_is_nothing_to_sync(tmp_path: Path) -> None:
    async def upsert(persona: Persona) -> None:
        raise AssertionError

    with pytest.raises(SyncError, match="nothing has been imported"):
        asyncio.run(sync(FakeDrive({}), tmp_path, tmp_path, upsert, ()))


def test_each_loaded_persona_gets_its_avatar_and_a_failure_does_not_undo_it(
    tmp_path: Path,
) -> None:
    repo = Repo(tmp_path)
    asked: list[tuple[str, bool]] = []

    async def upsert(persona: Persona) -> None:
        repo.loaded.append(persona)

    async def avatar(persona: Persona, entry: Entry) -> None:
        asked.append((persona.core.handle, "front.png" in entry.files))
        raise OSError("http://secret-endpoint refused")

    report = asyncio.run(
        sync(repo.drive, repo.personas, repo.assets, upsert, (), avatar)
    )
    assert report.loaded == [HANDLE] and report.failed == {}
    assert asked == [(HANDLE, True)]
    assert f"avatar of {HANDLE} not updated: OSError: run sync again" in report.text()
    assert "secret" not in report.text()
