"""The scripts CI and the Git hooks share."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).parents[1]


def run(script: str, text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [SCRIPTS / script], input=text, capture_output=True, text=True, check=False
    )


class AffectedAreasTest(unittest.TestCase):
    def test_areas(self) -> None:
        everything = {"agents", "api", "contracts", "mobile", "images", "repo"}
        for path, expected in {
            "README.md": set(),
            "docs/decisions/0001-x.md": set(),
            "services/agents/src/genai_social/admin/app.py": {"agents"},
            "services/agents/src/genai_social/db/costs.py": {"agents", "api"},
            "services/agents/migrations/versions/0001.py": {"agents", "api"},
            "services/api/README.md": {"api"},
            "contracts/openapi/platform-api.yaml": {"contracts", "api", "mobile"},
            "contracts/mock-media/serve.mjs": {"contracts"},
            "apps/mobile/src/lib/env.ts": {"mobile"},
            "docker-compose.yml": {"agents", "api"},
            "scripts/s3/seaweedfs-s3.json": {"agents", "repo"},
            "scripts/ci-install-ffmpeg.sh": {"agents", "api", "repo"},
            "scripts/dev-up.sh": {"repo"},
            "services/agents/Dockerfile": {"images", "repo"},
            "services/api/uv.lock": {"api", "images"},
            "docker-compose.alpha.yml": {"repo"},
            "deploy/alpha/Caddyfile": {"repo"},
            "scripts/alpha/deploy.sh": {"repo"},
            ".github/workflows/images.yml": {"images", "repo"},
            ".claude/settings.json": {"repo"},
            ".github/workflows/ci.yml": {"agents", "repo"},
            ".github/workflows/checks.yml": everything,
            "scripts/affected-areas.sh": everything,
        }.items():
            with self.subTest(path=path):
                areas = run("affected-areas.sh", f"{path}\n").stdout.split()
                self.assertEqual(set(areas), expected)

    def test_each_area_is_listed_once(self) -> None:
        paths = "services/api/a.py\nservices/api/b.py\napps/mobile/c.ts\n"
        result = run("affected-areas.sh", paths)
        self.assertEqual(result.stdout, "api\nmobile\n")
        self.assertEqual(run("affected-areas.sh", "").stdout, "")


class CommitMessageTest(unittest.TestCase):
    def test_messages(self) -> None:
        for subject, valid in {
            "feat(agents): check numbers": True,
            "fix: a bug": True,
            "feat(api)!: remove a field": True,
            "Merge pull request #1 from x/y": True,
            "Update things": False,
            "feat:missing space": False,
            "feature(api): wrong type": False,
            "feat(API): wrong scope": False,
            "": False,
        }.items():
            with self.subTest(subject=subject):
                result = run("check-commit-message.sh", f"{subject}\n")
                self.assertEqual(result.returncode == 0, valid)


class ChangelogTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        # Git sets these in hooks: they would point to the real repo.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.git("init", "-q")

    def git(self, *args: str) -> None:
        options = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
        options += ["-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
        options += ["-c", "tag.gpgsign=false"]
        subprocess.run(
            ["git", *options, *args], cwd=self.folder, env=self.env, check=True
        )

    def commit(self, subject: str) -> None:
        self.git("commit", "-q", "--allow-empty", "-m", subject)

    def changelog(self, *args: str) -> str:
        return subprocess.run(
            [SCRIPTS / "changelog.py", *args],
            cwd=self.folder,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    def test_versions_are_newest_first_and_grouped(self) -> None:
        self.commit("feat(api): first")
        self.commit("chore: not shown")
        self.git("tag", "-a", "v0.9.0", "-m", "v0.9.0")
        self.git("tag", "not-a-version")
        self.commit("fix: second")
        self.git("tag", "-a", "v0.10.0", "-m", "v0.10.0")
        self.commit("feat(api)!: third")

        released = self.changelog()
        self.assertLess(released.index("## v0.10.0 ("), released.index("## v0.9.0 ("))
        self.assertIn("### Features\n\n- **api:** first (", released)
        self.assertIn("### Fixes\n\n- second (", released)
        for hidden in ("not shown", "third", "not-a-version"):
            self.assertNotIn(hidden, released)

        upcoming = self.changelog("v1.0.0")
        self.assertIn("### Breaking changes\n\n- **api:** third (", upcoming)
        self.assertLess(upcoming.index("## v1.0.0 ("), upcoming.index("## v0.10.0 ("))


if __name__ == "__main__":
    unittest.main()
