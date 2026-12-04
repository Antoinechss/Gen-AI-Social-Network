"""What the alpha deployment pulls is pinned: actions to a full commit, images to a
digest. A tag can be moved by whoever owns it, and these run with our secrets (the
publish job, the night runner) or on the server (the images)."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
DOCKERFILES = [ROOT / "services" / name / "Dockerfile" for name in ("agents", "api")]
COMPOSE = ROOT / "docker-compose.alpha.yml"
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}")


class Pins(unittest.TestCase):
    def test_actions_are_pinned_to_a_commit(self) -> None:
        uses = [
            (path.name, action)
            for path in WORKFLOWS
            for action in re.findall(r"uses:\s*(\S+)", path.read_text())
            if not action.startswith("./")  # a workflow of this repository
        ]
        self.assertGreater(len(uses), 10)
        for name, action in uses:
            self.assertRegex(action, r"@[0-9a-f]{40}$", f"{name}: {action}")

    def test_base_images_are_pinned_to_a_digest(self) -> None:
        for path in DOCKERFILES:
            stages = set()
            for line in path.read_text().splitlines():
                match = re.match(r"FROM\s+(\S+)(?:\s+AS\s+(\w+))?", line)
                if not match:
                    continue
                if match[1] not in stages:  # not an earlier stage
                    self.assertRegex(match[1], DIGEST, f"{path.name}: {line}")
                stages.add(match[2] or "")

    def test_images_in_the_compose_file_are_pinned_to_a_digest(self) -> None:
        images = re.findall(r"^\s*image:\s*(\S+)", COMPOSE.read_text(), re.M)
        for image in images:
            # Our own images are named by the commit that CI built them from.
            if "${IMAGE_TAG" in image:
                continue
            self.assertRegex(image, DIGEST, image)
        self.assertGreater(len(images), 5)


if __name__ == "__main__":
    unittest.main()
