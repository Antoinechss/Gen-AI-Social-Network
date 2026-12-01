"""Git and GitHub: read personas from main, and open the import PR. Never merges."""

import subprocess
import tempfile
from pathlib import Path

from pydantic import ValidationError

from genai_social.personas.importer import RepoState
from genai_social.personas.manifest import FOLDER_IN_REPO, MANIFEST_NAME, Manifest

BASE = "origin/main"
TITLE = "feat(agents): import personas from Drive"


class RepoError(RuntimeError):
    pass


def run_bytes(folder: Path, *command: str) -> bytes:
    """The command's output, byte for byte. Raises RepoError."""
    try:
        done = subprocess.run(command, cwd=folder, capture_output=True, check=False)
    except OSError as exc:
        raise RepoError(f"{command[0]} can't be run: {type(exc).__name__}") from None
    if done.returncode:
        output = (done.stdout + done.stderr).decode("utf-8", "replace")
        end = "\n".join(output.strip().splitlines()[-20:])
        raise RepoError(f"{' '.join(command[:3])} failed:\n{end}")
    return done.stdout


def run(folder: Path, *command: str) -> str:
    return run_bytes(folder, *command).decode("utf-8", "replace")


def _fetch(root: Path) -> None:
    run(root, "git", "fetch", "--quiet", "origin", "main")


def read_main(root: Path) -> RepoState:
    """Fetches first, so that an import is compared with what's really on main."""
    _fetch(root)
    listing = run(
        root, "git", "ls-tree", "--name-only", BASE, f"{FOLDER_IN_REPO}/"
    ).split()
    contents = {
        Path(path).name: run_bytes(root, "git", "show", f"{BASE}:{path}")
        for path in listing
        if path.endswith(".json")
    }
    try:
        manifest = Manifest.model_validate_json(contents.pop(MANIFEST_NAME, b"{}"))
    except ValidationError:
        raise RepoError(f"{MANIFEST_NAME} on main isn't valid") from None
    return RepoState(manifest, {Path(n).stem: data for n, data in contents.items()})


def check_merged(root: Path) -> None:
    """The personas on disk must be exactly main's: only merged ones are loaded."""
    _fetch(root)
    changed = run(root, "git", "diff", "--name-only", BASE, "--", FOLDER_IN_REPO)
    untracked = run(
        root, "git", "ls-files", "--others", "--exclude-standard", FOLDER_IN_REPO
    )
    if changed.strip() or untracked.strip():
        raise RepoError(
            f"{FOLDER_IN_REPO}/ differs from {BASE}. Merge the import PR, then run "
            "this on an up-to-date main."
        )


def open_pr(
    root: Path,
    files: dict[str, bytes],
    body: str,
    branch: str,
    gh: tuple[str, ...] = ("gh",),
) -> str:
    """Commit `files` on a new branch from main, in a temporary worktree, so the
    current folder isn't touched. Git hooks run as usual. Returns gh's output."""
    _fetch(root)
    with tempfile.TemporaryDirectory(prefix="personas-pr-") as temporary:
        worktree = Path(temporary) / "repo"
        run(
            root, "git", "worktree", "add", "--quiet", "-b", branch, str(worktree), BASE
        )
        pushed = False
        try:
            for name, content in files.items():
                path = worktree / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            run(worktree, "git", "add", "--", *files)
            run(worktree, "git", "commit", "--quiet", "-m", TITLE)
            run(worktree, "git", "push", "--quiet", "-u", "origin", branch)
            pushed = True
            body_file = Path(temporary) / "body.md"
            body_file.write_text(body, "utf-8")
            return run(
                worktree, *gh, "pr", "create", "--base", "main", "--head", branch,
                "--title", TITLE, "--body-file", str(body_file),
            ).strip()  # fmt: skip
        except RepoError as exc:
            if pushed:
                raise RepoError(
                    f"the branch {branch} was pushed, but the PR wasn't opened: {exc}"
                ) from None
            raise
        finally:
            run(root, "git", "worktree", "remove", "--force", str(worktree))
            run(root, "git", "branch", "--quiet", "-D", branch)
