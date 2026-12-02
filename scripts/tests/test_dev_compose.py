"""The local stack's containers can only be reached from this machine, unless someone
opts in. Their passwords are in Git."""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HAS_COMPOSE = (
    shutil.which("docker") is not None
    and subprocess.run(
        ["docker", "compose", "version"], capture_output=True, check=False
    ).returncode
    == 0
)


@unittest.skipUnless(HAS_COMPOSE, "Docker Compose isn't available")
class DevCompose(unittest.TestCase):
    def test_every_published_port_is_on_this_machine_only(self) -> None:
        env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp")}
        done = subprocess.run(
            ["docker", "compose", "--profile", "dev"]
            + ["-f", str(ROOT / "docker-compose.yml"), "config", "--format", "json"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        services = json.loads(done.stdout)["services"]
        published = [
            (name, port["target"], port.get("host_ip", ""))
            for name, service in services.items()
            for port in service.get("ports", [])
        ]
        self.assertTrue(any(name == "postgres" for name, _, _ in published))
        for name, target, host_ip in published:
            self.assertEqual(host_ip, "127.0.0.1", f"{name} port {target}")


if __name__ == "__main__":
    unittest.main()
