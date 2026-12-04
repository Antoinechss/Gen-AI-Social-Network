"""What an import would change in the repo, and the report about it."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from genai_social.agents.schemas.persona import Persona
from genai_social.personas.checks import Candidate
from genai_social.personas.manifest import (
    FOLDER_IN_REPO,
    MANIFEST_NAME,
    RIGHTS_STATEMENT,
    Entry,
    Manifest,
    Rights,
    persona_file_name,
    sha256,
)

Change = Literal["new", "changed", "unchanged", "skipped"]


@dataclass(frozen=True)
class RepoState:
    """services/agents/personas/ on main."""

    manifest: Manifest
    personas: dict[str, bytes]
    """Handle -> its JSON file."""


@dataclass(frozen=True)
class Plan:
    candidates: list[Candidate]
    changes: list[Change]
    """One per candidate."""
    missing: list[str]
    """Handles in the repo with no folder in Drive. They're kept."""

    @property
    def to_import(self) -> list[Candidate]:
        return [
            candidate
            for candidate, change in zip(self.candidates, self.changes, strict=True)
            if change in ("new", "changed")
        ]


def plan_import(candidates: list[Candidate], repo: RepoState) -> Plan:
    ids = _ids(repo)
    for candidate in candidates:
        if candidate.persona:
            _check_against_repo(candidate, candidate.persona, ids)
    changes = [_change(candidate, repo) for candidate in candidates]
    found = {c.handle for c in candidates}
    folders = {c.folder_id for c in candidates}
    missing = [
        handle
        for handle, entry in sorted(repo.manifest.personas.items())
        # A folder that is there but broken isn't missing.
        if handle not in found and entry.drive_folder_id not in folders
    ]
    return Plan(candidates, changes, missing)


def _ids(repo: RepoState) -> dict[str, UUID]:
    return {
        handle: Persona.model_validate_json(data).core.id
        for handle, data in repo.personas.items()
    }


def _check_against_repo(
    candidate: Candidate, persona: Persona, ids: dict[str, UUID]
) -> None:
    handle, persona_id = persona.core.handle, persona.core.id
    if handle in ids and ids[handle] != persona_id:
        candidate.errors.append(
            f"the repo's {handle!r} has another id: ids never change"
        )
    for other, other_id in ids.items():
        if other_id == persona_id and other != handle:
            candidate.errors.append(
                f"this id already belongs to {other!r}: handles never change"
            )


def _change(candidate: Candidate, repo: RepoState) -> Change:
    handle = candidate.handle
    if not candidate.ok or handle is None:
        return "skipped"
    entry = repo.manifest.personas.get(handle)
    if entry is None:
        return "new"
    same = (
        {name: f.sha256 for name, f in entry.files.items()}
        == {name: f.sha256 for name, f in candidate.files.items()}
        # A file moved or replaced in Drive: `sync` downloads by id.
        and all(
            f.drive_id == candidate.files[name].drive_id
            for name, f in entry.files.items()
        )
        and sha256(repo.personas.get(handle, b"")) == sha256(candidate.json_bytes)
    )
    return "unchanged" if same else "changed"


def repo_files(plan: Plan, repo: RepoState, by: str, at: datetime) -> dict[str, bytes]:
    """Path in the repo -> new content. Personas that aren't imported keep theirs."""
    entries = dict(repo.manifest.personas)
    files: dict[str, bytes] = {}
    for candidate in plan.to_import:
        handle = candidate.handle
        assert handle is not None  # it's being imported
        entries[handle] = Entry(
            drive_folder_id=candidate.folder_id,
            drive_folder_name=candidate.folder_name,
            files=candidate.files,
            rights=Rights(confirmed_by=by, confirmed_at=at, statement=RIGHTS_STATEMENT),
        )
        files[f"{FOLDER_IN_REPO}/{persona_file_name(handle)}"] = candidate.json_bytes
    manifest = Manifest(personas=entries)
    files[f"{FOLDER_IN_REPO}/{MANIFEST_NAME}"] = manifest.to_bytes()
    return files


def report(plan: Plan) -> str:
    lines: list[str] = []
    for candidate, change in zip(plan.candidates, plan.changes, strict=True):
        title = f"{candidate.handle or '(unknown persona)'} [{change}]"
        lines += ["", f"{title}  folder {candidate.folder_name!r}"]
        lines += [f"  {line}" for line in candidate.details]
        if candidate.persona is None:
            lines.append("  added prompt: unknown until persona.json is valid")
        lines += [f"  warning: {line}" for line in candidate.warnings]
        lines += [f"  ERROR: {line}" for line in candidate.errors]
    if not plan.candidates:
        lines += ["", "no persona folders: is the right folder shared, and its id set?"]
    for handle in plan.missing:
        lines += ["", f"{handle}: in the repo, but no longer in Drive (kept)"]
    counts = {c: plan.changes.count(c) for c in ("new", "changed", "unchanged")}
    summary = ", ".join(f"{count} {name}" for name, count in counts.items())
    lines += ["", f"{summary}, {plan.changes.count('skipped')} skipped"]
    return "\n".join(lines).strip("\n")


def pr_body(plan: Plan, by: str) -> str:
    """Handles and file names are in backticks: GitHub would notify an @name."""

    def quoted(text: str) -> str:
        return "`" + text.replace("`", "'").replace("\n", " ") + "`"

    imported = [
        f"- {quoted(candidate.handle or '')} ({change})"
        + "".join(f"\n  - Warning: {quoted(w)}" for w in candidate.warnings)
        for candidate, change in zip(plan.candidates, plan.changes, strict=True)
        if change in ("new", "changed")
    ]
    skipped = [
        f"- Folder {quoted(c.folder_name)}: {quoted('; '.join(c.errors))}"
        for c, change in zip(plan.candidates, plan.changes, strict=True)
        if change == "skipped"
    ]
    missing = [f"- {quoted(h)}" for h in plan.missing]
    rights = (
        "Ready for review. Checked by the import command. Rights confirmed by "
        f"{quoted(by)}: {RIGHTS_STATEMENT}"
    )
    merged = (
        "After merging, in an up-to-date `main`: `uv run personas sync` in "
        "`services/agents`, then `sync_schedules --apply` for new personas."
    )
    again = (
        "Read each JSON. After merging, `uv run personas import` should report "
        "these personas as unchanged."
    )
    not_imported = ["", "Not imported:", *skipped] if skipped else []
    kept = ["", "In the repo but no longer in Drive (kept):", *missing]
    sections = [
        "## Summary",
        "Personas imported from Drive.",
        *imported,
        *not_imported,
        *(kept if missing else []),
        *("", "## Status", rights),
        *("", "## Remaining steps", merged),
        *("", "## How to test", again),
        *("", "## Costs incurred", "None."),
    ]
    return "\n".join(sections) + "\n"
