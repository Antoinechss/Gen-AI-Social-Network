"""The import PR, with real Git repositories and a stand-in for gh."""

import os
import subprocess
from pathlib import Path

import pytest

from genai_social.personas.manifest import Manifest
from genai_social.personas.repo import (
    RepoError,
    check_merged,
    open_pr,
    read_main,
)

FOLDER = "services/agents/personas"
FILES = {
    f"{FOLDER}/nova_chef.json": b'{"a": 1}\r\n',
    f"{FOLDER}/manifest.json": Manifest().to_bytes(),
}


def git(folder: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=folder, text=True).strip()


@pytest.fixture
def clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")
    origin, folder = tmp_path / "origin.git", tmp_path / "clone"
    git(tmp_path, "init", "--quiet", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "--quiet", str(origin), str(folder))
    git(folder, "switch", "--quiet", "-c", "main")
    attributes = Path(__file__).resolve().parents[3] / ".gitattributes"
    (folder / ".gitattributes").write_bytes(attributes.read_bytes())
    git(folder, "add", ".")
    git(folder, "commit", "--quiet", "-m", "chore: start")
    git(folder, "push", "--quiet", "-u", "origin", "main")
    return folder


def fake_gh(tmp_path: Path, script: str) -> tuple[str, ...]:
    path = tmp_path / "gh.sh"
    path.write_text(script)
    return ("sh", str(path))


def test_the_pr_is_a_new_branch_and_nothing_else_changes(
    clone: Path, tmp_path: Path
) -> None:
    main = git(clone, "rev-parse", "main")
    git(clone, "switch", "--quiet", "-c", "work")
    (clone / "draft.txt").write_text("unfinished")
    seen = tmp_path / "gh-args"
    gh = fake_gh(tmp_path, f'echo "$@" > {seen}; echo https://example.com/pr/1\n')

    url = open_pr(clone, FILES, "## Summary\n", "personas/import-1", gh=gh)

    assert url == "https://example.com/pr/1"
    assert seen.read_text().startswith("pr create --base main --head personas/import-1")
    assert "merge" not in seen.read_text()
    assert git(clone, "branch", "--show-current") == "work"
    assert git(clone, "status", "--porcelain") == "?? draft.txt"
    assert git(clone, "branch", "--list", "personas/*") == ""
    assert len(git(clone, "worktree", "list").splitlines()) == 1
    assert git(clone, "rev-parse", "origin/main") == main
    pushed = "origin/personas/import-1"
    assert git(clone, "diff", "--name-only", main, pushed).splitlines() == sorted(FILES)
    # Byte for byte, line endings included.
    for name, content in FILES.items():
        shown = subprocess.check_output(["git", "show", f"{pushed}:{name}"], cwd=clone)
        assert shown == content


def test_a_failure_leaves_no_worktree_or_local_branch(
    clone: Path, tmp_path: Path
) -> None:
    with pytest.raises(RepoError, match="was pushed, but the PR wasn't opened"):
        open_pr(clone, FILES, "b", "personas/import-2", gh=fake_gh(tmp_path, "exit 1"))
    assert git(clone, "branch", "--list", "personas/*") == ""
    assert len(git(clone, "worktree", "list").splitlines()) == 1


def test_only_merged_personas_can_be_synced(clone: Path) -> None:
    check_merged(clone)
    assert read_main(clone).personas == {}
    for name, content in FILES.items():
        (clone / name).parent.mkdir(parents=True, exist_ok=True)
        (clone / name).write_bytes(content)
    with pytest.raises(RepoError, match="differs from origin/main"):
        check_merged(clone)  # untracked
    git(clone, "add", ".")
    git(clone, "commit", "--quiet", "-m", "feat: personas")
    with pytest.raises(RepoError, match="differs from origin/main"):
        check_merged(clone)  # committed, not merged
    git(clone, "push", "--quiet")
    check_merged(clone)
    repo = read_main(clone)
    assert repo.personas == {"nova_chef": b'{"a": 1}\r\n'}
