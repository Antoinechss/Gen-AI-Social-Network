"""Every CI job that runs on a machine has a time limit: GitHub's default is 6 hours."""

import re
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
JOB = re.compile(r"^  ([\w-]+):\s*$")


def jobs(text: str) -> dict[str, str]:
    """Each job's own lines, by name."""
    found: dict[str, list[str]] = {}
    name = None
    inside = False
    for line in text.splitlines():
        if line.startswith("jobs:"):
            inside = True
        elif inside and (match := JOB.match(line)):
            name = match.group(1)
            found[name] = []
        elif inside and name:
            found[name].append(line)
    return {name: "\n".join(lines) for name, lines in found.items()}


class Timeouts(unittest.TestCase):
    def test_every_job_on_a_machine_has_a_time_limit(self) -> None:
        without = [
            f"{path.name}: {name}"
            for path in sorted(WORKFLOWS.glob("*.yml"))
            for name, body in jobs(path.read_text()).items()
            if re.search(r"^    runs-on:", body, re.M)
            and not re.search(r"^    timeout-minutes: \d+", body, re.M)
        ]
        self.assertEqual(without, [])


if __name__ == "__main__":
    unittest.main()
