"""`personas import`: what it checks, reports and would put in the repo."""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.personas.__main__ import parse_args
from genai_social.personas.checks import Candidate, Limits
from genai_social.personas.importer import (
    Plan,
    RepoState,
    plan_import,
    pr_body,
    repo_files,
    report,
)
from genai_social.personas.manifest import RIGHTS_STATEMENT, Manifest, sha256
from tests.factories import HANDLE, VOICE, embodied_module, faceless_module
from tests.persona_fakes import (
    CLIP,
    IMAGES,
    LIMITS,
    PNG,
    FakeDrive,
    check,
    folder_files,
    persona_json,
)

EMPTY = RepoState(Manifest(), {})
AT = datetime(2026, 12, 1, 12, tzinfo=UTC)
FOLDER = "services/agents/personas"


def one(
    tmp_path: Path, *, limits: Limits = LIMITS, **changes: bytes | None
) -> Candidate:
    drive = FakeDrive({"Nova_01": folder_files(**changes)})
    [candidate] = asyncio.run(check(drive, tmp_path / "work", limits))
    return candidate


def plan_for(
    tmp_path: Path, *, repo: RepoState = EMPTY, **changes: bytes | None
) -> Plan:
    return plan_import([one(tmp_path, **changes)], repo)  # type: ignore[arg-type]


def merged(plan: Plan) -> RepoState:
    """The repo once the plan's PR is merged."""
    files = repo_files(plan, EMPTY, "Antoine", AT)
    manifest = Manifest.model_validate_json(files.pop(f"{FOLDER}/manifest.json"))
    return RepoState(manifest, {Path(n).stem: data for n, data in files.items()})


def test_a_complete_folder_is_reported_and_imported(tmp_path: Path) -> None:
    plan = plan_for(tmp_path)
    [candidate] = plan.candidates
    assert candidate.errors == [] and candidate.warnings == []
    assert plan.changes == ["new"]
    text = report(plan)
    assert f"{HANDLE} [new]  folder 'Nova_01'" in text
    assert "schema: valid" in text
    assert "of 1500 characters" in text and "to spare" in text
    assert "image front.png: 768x1024" in text and "voice voice.mp3: 12.5 s" in text
    assert set(candidate.files) == {"persona.json", *IMAGES, "voice.mp3"}


def test_the_repo_gets_the_json_as_written_and_the_manifest(tmp_path: Path) -> None:
    written = persona_json(daily_budget_eur=5)
    plan = plan_for(tmp_path, persona_json=written)
    files = repo_files(plan, EMPTY, "Antoine", AT)
    assert set(files) == {f"{FOLDER}/{HANDLE}.json", f"{FOLDER}/manifest.json"}
    assert files[f"{FOLDER}/{HANDLE}.json"] == written  # byte for byte
    entry = Manifest.model_validate_json(files[f"{FOLDER}/manifest.json"]).personas[
        HANDLE
    ]
    assert entry.drive_folder_id == "id-Nova_01"
    voice = entry.files["voice.mp3"]
    assert voice.drive_id == "id-Nova_01.voice.mp3"
    assert (voice.sha256, voice.size) == (sha256(b"12.5"), 4)
    assert voice.modified_time == "2026-12-01T10:00:00Z"
    assert entry.rights.confirmed_by == "Antoine"
    assert (entry.rights.confirmed_at, entry.rights.statement) == (AT, RIGHTS_STATEMENT)


def test_unchanged_changed_and_missing(tmp_path: Path) -> None:
    repo = merged(plan_for(tmp_path / "a"))
    assert plan_for(tmp_path / "b", repo=repo).changes == ["unchanged"]
    assert plan_for(tmp_path / "c", repo=repo, voice_mp3=b"20").changes == ["changed"]
    nothing = plan_import([], repo)
    assert nothing.missing == [HANDLE]
    assert "no longer in Drive (kept)" in report(nothing)
    kept = Manifest.model_validate_json(
        repo_files(nothing, repo, "x", AT)[f"{FOLDER}/manifest.json"]
    )
    assert kept == repo.manifest


def test_an_unchanged_persona_keeps_its_rights_confirmation(tmp_path: Path) -> None:
    repo = merged(plan_for(tmp_path / "a"))
    plan = plan_for(tmp_path / "b", repo=repo)
    files = repo_files(plan, repo, "Someone else", AT)
    assert files[f"{FOLDER}/manifest.json"] == repo.manifest.to_bytes()


def test_a_broken_folder_is_not_reported_as_missing(tmp_path: Path) -> None:
    repo = merged(plan_for(tmp_path / "a"))
    plan = plan_for(tmp_path / "b", repo=repo, persona_json=b"{")
    assert plan.changes == ["skipped"] and plan.missing == []


def test_a_budget_above_the_global_cap_only_warns(tmp_path: Path) -> None:
    budget = persona_json(daily_budget_eur=5)
    candidate = one(tmp_path, persona_json=budget)
    assert candidate.ok
    [warning] = candidate.warnings
    assert warning.startswith("daily_budget_eur 5.0 is above the global daily cap")
    assert "1.5 EUR, which still applies" in warning
    assert candidate.json_bytes == budget
    higher = Limits(LIMITS.video, Decimal(5))
    assert one(tmp_path / "b", limits=higher, persona_json=budget).warnings == []


def test_a_long_look_says_how_much_to_shorten(tmp_path: Path) -> None:
    module = embodied_module(voice=VOICE | {"clip": CLIP}, character_description="x")
    short = one(tmp_path, persona_json=persona_json(module=module))
    length = int(short.details[1].split()[2])
    module["character_description"] = "x" * (1 + 1500 - length + 588)
    candidate = one(tmp_path / "b", persona_json=persona_json(module=module))
    assert "added prompt: 2088 of 1500 characters: shorten by 588" in candidate.details
    assert [e for e in candidate.errors if "shorten it by 588" in e]
    assert not candidate.ok


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"persona_json": None}, "no persona.json"),
        ({"persona_json": b"{not json"}, "schema: persona: Invalid JSON"),
        ({"persona_json": persona_json(handle="No")}, "schema: core.handle"),
        ({"front_png": None}, "'front.png' is in the JSON but not in the folder"),
        ({"front_png": b"GIF89a"}, "'front.png' isn't a readable PNG image"),
        ({"voice_mp3": b"4.9"}, "the voice lasts 4.9 s: it must last 5 to 30 s"),
        ({"voice_mp3": b"30.1"}, "the voice lasts 30.1 s"),
        ({"voice_mp3": b"noise"}, "voice.mp3 isn't a readable mp3 recording"),
        ({"voice_wav": b"10"}, "keep only one voice file"),
    ],
)
def test_problems_are_reported_and_the_persona_is_skipped(
    changes: dict[str, bytes | None], problem: str, tmp_path: Path
) -> None:
    plan = plan_for(tmp_path, **changes)  # type: ignore[arg-type]
    assert plan.changes == ["skipped"] and plan.to_import == []
    assert any(problem in error for error in plan.candidates[0].errors), (
        plan.candidates[0].errors
    )


def test_limits_of_the_voice_are_included(tmp_path: Path) -> None:
    for number, seconds in enumerate((b"5", b"30")):
        assert one(tmp_path / str(number), voice_mp3=seconds).ok


def test_reference_images_must_be_directly_in_the_personas_folder(
    tmp_path: Path,
) -> None:
    images = [f"assets/personas/{HANDLE}/more/{name}" for name in IMAGES]
    module = embodied_module(reference_images=images)
    candidate = one(tmp_path, persona_json=persona_json(module=module, clip=None))
    assert len([e for e in candidate.errors if "directly in" in e]) == 3


@pytest.mark.parametrize("kind", ["mp3", "wav"])
@pytest.mark.parametrize("clip", [None, f"assets/personas/{HANDLE}/other.mp3", CLIP])
def test_either_voice_file_is_accepted_whatever_the_clip_says(
    kind: str, clip: str | None, tmp_path: Path
) -> None:
    written = persona_json(clip=clip)
    files = {"persona_json": written, "voice_mp3": None, f"voice_{kind}": b"10"}
    if kind == "mp3":
        files = {"persona_json": written, "voice_mp3": b"10"}
    candidate = one(tmp_path, **files)  # type: ignore[arg-type]
    assert candidate.ok and candidate.warnings == [] and candidate.json_bytes == written
    assert f"voice voice.{kind}: 10.0 s" in candidate.details
    assert f"voice.{kind}" in candidate.files


def test_a_missing_voice_file_only_warns(tmp_path: Path) -> None:
    candidate = one(tmp_path, voice_mp3=None)
    assert candidate.ok
    assert candidate.warnings == [
        "no voice.mp3 or voice.wav: its videos will have no narration"
    ]
    assert "voice.mp3" not in candidate.files


def test_other_files_are_not_imported(tmp_path: Path) -> None:
    drive = FakeDrive({"Nova_01": folder_files() | {"notes.txt": b"secret notes"}})
    [candidate] = asyncio.run(check(drive, tmp_path / "work"))
    assert candidate.ok and "notes.txt" not in candidate.files
    assert candidate.warnings == ["not imported: 'notes.txt'"]
    assert not any("notes" in file for file in drive.downloads)


def test_a_faceless_persona_needs_no_images_or_voice(tmp_path: Path) -> None:
    files = {"persona.json": persona_json(module=faceless_module())}
    drive = FakeDrive({"Flat_01": files})
    [candidate] = asyncio.run(check(drive, tmp_path / "work"))
    assert candidate.ok and set(candidate.files) == {"persona.json"}


def test_one_unreadable_folder_does_not_stop_the_others(tmp_path: Path) -> None:
    other = folder_files(persona_json=persona_json(module=faceless_module()))
    drive = FakeDrive({"A": {"persona.json": other["persona.json"]}, "B": {}})
    drive.broken = {"id-B"}
    first, second = asyncio.run(check(drive, tmp_path / "work"))
    assert first.ok and second.errors == ["Drive answered HTTP 403"]


def test_handles_and_ids_must_be_unique(tmp_path: Path) -> None:
    drive = FakeDrive({"A": folder_files(), "B": folder_files()})
    for candidate in asyncio.run(check(drive, tmp_path / "work")):
        assert "another folder has the same handle" in candidate.errors
        assert "another folder has the same id" in candidate.errors


def test_ids_and_handles_never_change(tmp_path: Path) -> None:
    repo = merged(plan_for(tmp_path / "a"))
    new_id = plan_for(
        tmp_path / "c", repo=repo, persona_json=persona_json(id=str(uuid4()))
    )
    assert "another id" in new_id.candidates[0].errors[0]
    renamed = persona_json(module=faceless_module(), handle="renamed")
    moved = plan_for(tmp_path / "d", repo=repo, persona_json=renamed)
    assert "handles never change" in moved.candidates[0].errors[0]


def test_a_handle_that_would_overwrite_the_manifest_is_refused(tmp_path: Path) -> None:
    written = persona_json(module=faceless_module(), handle="manifest")
    assert "reserved" in one(tmp_path, persona_json=written).errors[0]


def test_the_pr_body_never_mentions_anyone(tmp_path: Path) -> None:
    plan = plan_for(tmp_path, persona_json=persona_json(daily_budget_eur=5))
    body = pr_body(plan, "@someone`")
    assert f"- `{HANDLE}` (new)" in body and "above the global daily cap" in body
    assert "`@someone'`" in body and RIGHTS_STATEMENT in body
    for section in ("Summary", "Status", "Remaining steps", "How to test", "Costs"):
        assert f"## {section}" in body


def test_applying_needs_the_rights_confirmation() -> None:
    assert parse_args(["import"]).apply is False
    for words in (["--apply"], ["--apply", "--confirm-rights", " "]):
        with pytest.raises(SystemExit):
            parse_args(["import", *words])
    parsed = parse_args(["import", "--apply", "--confirm-rights", "Antoine"])
    assert parsed.confirm_rights == "Antoine"


def test_an_avatar_is_imported_and_a_non_square_one_only_warns(tmp_path: Path) -> None:
    drive = FakeDrive({"Nova_01": folder_files() | {"avatar.png": PNG + b"me"}})
    [candidate] = asyncio.run(check(drive, tmp_path / "work"))
    assert candidate.ok and "avatar.png" in candidate.files
    assert candidate.warnings == ["avatar.png isn't square: its center is used"]
    assert "avatar avatar.png: 768x1024" in candidate.details


def test_an_avatar_that_is_not_a_png_skips_the_persona(tmp_path: Path) -> None:
    drive = FakeDrive({"Nova_01": folder_files() | {"avatar.png": b"not a picture"}})
    [candidate] = asyncio.run(check(drive, tmp_path / "work"))
    assert candidate.errors == ["'avatar.png' isn't a readable PNG image"]
