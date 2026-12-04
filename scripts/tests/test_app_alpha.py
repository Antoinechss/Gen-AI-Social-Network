"""scripts/app-alpha.sh, run with stand-ins for node, curl and npx."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "app-alpha.sh"


class AppAlphaTest(unittest.TestCase):
    def expo_arguments(self, *args: str) -> str:
        """What the script hands to npx, from a copy of it in a made-up checkout."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            shutil.copy(SCRIPT, root / "scripts" / "app-alpha.sh")
            expo = root / "apps" / "mobile" / "node_modules" / ".bin" / "expo"
            expo.parent.mkdir(parents=True)
            stubs = root / "stubs"
            stubs.mkdir()
            for path, body in (
                (expo, "true"),
                (stubs / "node", "true"),
                (stubs / "curl", "printf 401"),
                (stubs / "npx", 'echo "$*"'),
            ):
                path.write_text(f"#!/bin/sh\n{body}\n")
                path.chmod(0o755)
            result = subprocess.run(
                ["bash", root / "scripts" / "app-alpha.sh", *args],
                env={**os.environ, "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}"},
                capture_output=True,
                text=True,
                check=True,
            )
            return result.stdout.strip()

    def test_serves_on_the_wifi_by_default(self) -> None:
        self.assertEqual(self.expo_arguments(), "--no-install expo start --clear")

    def test_the_tunnel_is_ngrok(self) -> None:
        self.assertEqual(
            self.expo_arguments("--tunnel"),
            "--no-install expo start --clear --tunnel ngrok",
        )


if __name__ == "__main__":
    unittest.main()
