"""scripts/ci/prune-images.sh keeps the newest two versions and nothing else is touched."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "ci" / "prune-images.sh"


def run(versions: str, **env: str) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "versions.tsv"
        file.write_text(versions)
        return subprocess.run(
            [str(SCRIPT), "genial-api"],
            capture_output=True,
            text=True,
            check=False,
            env={
                "PATH": os.environ["PATH"],
                "VERSIONS_FILE": str(file),
                "DRY_RUN": "1",
                **env,
            },
        )


LINES = (
    "2026-12-01T10:00:00Z\t101\n2026-12-03T10:00:00Z\t103\n"
    "2026-12-02T10:00:00Z\t102\n2026-12-04T10:00:00Z\t104\n"
)


class PruneImages(unittest.TestCase):
    def test_keeps_the_newest_two_whatever_the_order(self) -> None:
        done = run(LINES)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(
            done.stdout.splitlines(),
            [
                "genial-api: would delete version 102",
                "genial-api: would delete version 101",
            ],
        )

    def test_keep_is_configurable(self) -> None:
        done = run(LINES, KEEP="3")
        self.assertEqual(done.stdout.splitlines(), ["genial-api: would delete version 101"])

    def test_nothing_is_deleted_with_two_or_fewer(self) -> None:
        done = run("2026-12-03T10:00:00Z\t103\n2026-12-04T10:00:00Z\t104\n")
        self.assertIn("nothing to delete", done.stdout)
        self.assertNotIn("would delete", done.stdout)
        self.assertIn("nothing to delete", run("").stdout)

    def test_untagged_versions_are_deleted_and_do_not_count(self) -> None:
        done = run(
            "2026-12-04T10:00:00Z\t104\t1\n2026-12-04T11:00:00Z\t105\t0\n"
            "2026-12-03T10:00:00Z\t103\t1\n2026-12-02T10:00:00Z\t102\t1\n"
        )
        self.assertEqual(
            sorted(done.stdout.splitlines()),
            [
                "genial-api: would delete version 102",
                "genial-api: would delete version 105",
            ],
        )

    def test_nothing_is_deleted_if_only_untagged_ones_are_older(self) -> None:
        done = run("2026-12-04T10:00:00Z\t104\t1\n2026-12-03T10:00:00Z\t103\t1\n")
        self.assertIn("nothing to delete", done.stdout)

    def test_a_bad_keep_or_id_stops_it(self) -> None:
        self.assertEqual(run(LINES, KEEP="0").returncode, 2)
        self.assertEqual(run(LINES, KEEP="x").returncode, 2)
        bad = run("2026-12-04\t3\n2026-12-03\t2\n2026-12-01\t; rm -rf /\n")
        self.assertEqual(bad.returncode, 1)
        self.assertNotIn("would delete version ;", bad.stdout)


if __name__ == "__main__":
    unittest.main()
