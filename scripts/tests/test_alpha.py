"""The alpha deployment: what is reachable, what it needs, and what its scripts refuse.

The compose tests need Docker Compose (CI has it); the others only Python and bash.
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker-compose.alpha.yml"
EXAMPLE = ROOT / "alpha.env.example"
EVERY_ROLE = "db,temporal,web,worker,admin,moderation,tools"
SET_BY_SCRIPTS = {"IMAGE_TAG", "GENIAL_SECRETS_DIR", "GENIAL_EXPORTS_DIR", "GENIAL_MUSIC_DIR"}

spec = importlib.util.spec_from_file_location(
    "check_ports", ROOT / "scripts" / "alpha" / "check_ports.py"
)
check_ports = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_ports)

HAS_COMPOSE = (
    shutil.which("docker") is not None
    and subprocess.run(
        ["docker", "compose", "version"], capture_output=True, check=False
    ).returncode
    == 0
)


def names_in_example() -> list[str]:
    lines = EXAMPLE.read_text().splitlines()
    return [line for line in lines if line.strip() and not line.startswith("#")]


def config(**settings: str) -> dict:
    """The resolved compose file, with made-up values for what is required."""
    required = dict.fromkeys(
        re.findall(r"\$\{(\w+):\?", COMPOSE.read_text()), "test-value"
    )
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp")}
    env |= required | {"COMPOSE_PROFILES": EVERY_ROLE} | settings
    done = subprocess.run(
        ["docker", "compose", "--env-file", os.devnull, "-f", str(COMPOSE)]
        + ["config", "--format", "json"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)


class ExampleSettings(unittest.TestCase):
    def test_it_has_no_secrets(self) -> None:
        for line in names_in_example():
            name, _, value = line.partition("=")
            self.assertRegex(name, r"^[A-Z0-9_]+$")
            if re.search(r"KEY|SECRET|PASSWORD|TOKEN|DATABASE_URL", name):
                self.assertEqual(value, "", name)
            self.assertNotRegex(value, r"\s", name)

    def test_it_names_every_setting_the_compose_file_reads(self) -> None:
        used = set(re.findall(r"(?<!\$)\$\{(\w+)", COMPOSE.read_text()))
        named = {line.partition("=")[0] for line in names_in_example()}
        self.assertEqual(used - named - SET_BY_SCRIPTS, set())


class Ports(unittest.TestCase):
    def service(self, host_ip: str | None, target: int = 5432) -> dict:
        port = {"target": target} | ({"host_ip": host_ip} if host_ip else {})
        return {"services": {"postgres": {"ports": [port]}}}

    def test_only_loopback_and_tailscale_addresses_pass(self) -> None:
        for address in ("127.0.0.1", "::1", "100.101.102.103", "fd7a:115c:a1e0::1"):
            self.assertEqual(check_ports.problems(self.service(address)), [], address)
        for address in (None, "0.0.0.0", "::", "10.0.0.5", "203.0.113.7", "name"):
            self.assertTrue(check_ports.problems(self.service(address)), address)

    def test_only_caddys_web_ports_are_public(self) -> None:
        public = {"ports": [{"target": 80}, {"target": 443}]}
        self.assertEqual(check_ports.problems({"services": {"caddy": public}}), [])
        other = {"ports": [{"target": 2019}]}
        self.assertTrue(check_ports.problems({"services": {"caddy": other}}))
        host = {"network_mode": "host"}
        self.assertTrue(check_ports.problems({"services": {"api": host}}))


class Caddyfile(unittest.TestCase):
    def test_it_forwards_every_path_people_and_the_app_reach_outside_v0(self) -> None:
        """Caddy answers 404 to anything it doesn't list, before the API sees it: the first
        spawn's looks and voices never showed because /media/spawn/ wasn't listed."""
        caddyfile = (ROOT / "deploy" / "alpha" / "Caddyfile").read_text()
        listed = re.search(r"@api path (.*)", caddyfile)
        assert listed is not None
        api = ROOT / "services" / "api" / "src" / "platform_api"
        for module, constant in (
            ("spawn_links.py", "SPAWN_MEDIA_PATH"),
            ("media.py", "PLACEHOLDER_PATH"),
        ):
            found = re.search(
                rf'^{constant}\s*=\s*"(/[^"]+)"', (api / module).read_text(), re.M
            )
            assert found is not None, constant
            self.assertIn(f"{found[1]}/*", listed[1].split(), constant)
        self.assertIn("/v0/*", listed[1].split())

    def test_only_the_voice_note_route_takes_more_than_1mb(self) -> None:
        """A voice note may be 2 MB (the API's own limit): a smaller cap here would cut it off
        before the API sees it. Every other route keeps 1 MB."""
        caddyfile = (ROOT / "deploy" / "alpha" / "Caddyfile").read_text()
        matchers = dict(re.findall(r"^\t(@\w+) ((?:not )?path \S+)$", caddyfile, re.M))
        limits = {
            matchers[name]: size
            for name, size in re.findall(
                r"^\trequest_body (@\w+) \{\n\t\tmax_size (\S+)\n", caddyfile, re.M
            )
        }
        self.assertEqual(
            limits,
            {"path /v0/spawn/vision": "2.5MB", "not path /v0/spawn/vision": "1MB"},
        )
        self.assertEqual(caddyfile.count("max_size"), 2)
        api = ROOT / "services" / "api" / "src" / "platform_api"
        service = (api / "vision" / "service.py").read_text()
        self.assertIn("MAX_BYTES = 2 * 1024 * 1024\n", service)
        self.assertGreater(2.5 * 1000 * 1000, 2 * 1024 * 1024)


class LegalPages(unittest.TestCase):
    def test_the_two_pages_the_app_links_to_are_plain_static_files(self) -> None:
        links = (ROOT / "apps" / "mobile" / "src" / "lib" / "legalLinks.ts").read_text()
        pages = re.findall(r"'https://genialsocial\.app/(\w+)'", links)
        self.assertEqual(sorted(pages), ["privacy", "terms"])
        caddyfile = (ROOT / "deploy" / "alpha" / "Caddyfile").read_text()
        self.assertIn("@page path /terms /privacy\n", caddyfile)
        compose = (ROOT / "docker-compose.alpha.yml").read_text()
        self.assertIn("./deploy/alpha/legal:/srv/legal:ro", compose)
        for page in pages:
            html = (ROOT / "deploy" / "alpha" / "legal" / f"{page}.html").read_text()
            self.assertNotRegex(html.lower(), r"<script|<iframe|<form| on\w+=")
            self.assertIn("background: #fff; color: #000;", html, page)

    def test_each_page_holds_its_parts_of_the_legal_text(self) -> None:
        folder = ROOT / "deploy" / "alpha" / "legal"
        for page, parts in (("terms", ["I", "II"]), ("privacy", ["III"])):
            html = (folder / f"{page}.html").read_text()
            self.assertEqual(re.findall(r"<h2>Part (I+)\. ", html), parts, page)
            self.assertNotIn("Placeholder", html, page)
            self.assertNotRegex(html, r"\[[^\]]*\]", page)  # no blank left to fill in


@unittest.skipUnless(HAS_COMPOSE, "Docker Compose isn't available")
class Compose(unittest.TestCase):
    def test_by_default_only_caddy_is_reachable_from_the_internet(self) -> None:
        resolved = config()
        self.assertEqual(check_ports.problems(resolved), [])
        published = {
            name
            for name, service in resolved["services"].items()
            if service.get("ports")
        }
        self.assertEqual(
            published, {"caddy", "postgres", "temporal", "temporal-ui", "admin"}
        )

    def test_opening_the_database_to_the_internet_is_caught(self) -> None:
        for name in ("POSTGRES_BIND", "TEMPORAL_BIND"):
            self.assertTrue(check_ports.problems(config(**{name: "0.0.0.0"})), name)

    def test_first_boot_is_free_and_paused(self) -> None:
        env = config()["services"]["worker"]["environment"]
        for name in ("LLM", "MEDIA"):
            self.assertEqual(env[f"GENAI_{name}_BACKEND"], "fake")
        # The embedder is local: free, bundled in the image (ADR 0023).
        self.assertEqual(env["GENAI_EMBEDDER_BACKEND"], "local")
        self.assertEqual(env["GENAI_SCHEDULES_ENABLED"], "false")

    def test_every_data_volume_is_made_for_the_app_and_named_by_a_setting(self) -> None:
        """A volume of the agents' image under /data is only usable if the image creates the
        folder for its user (else the volume is root's) and a setting points the code at
        it (else it writes into the image, which it can't): the first spawn failed on this."""
        dockerfile = (ROOT / "services" / "agents" / "Dockerfile").read_text()
        created = re.search(r"install -d -o app -g app (.*)", dockerfile)
        assert created is not None
        made = set(created[1].replace("\\", " ").split())
        named = {
            value
            for _, value in re.findall(r"(GENAI_\w+_DIR)=(/data/\S+)", dockerfile)
        }
        mounted = {
            volume["target"]
            for service in config()["services"].values()
            for volume in service.get("volumes", [])
            if volume["type"] == "volume" and volume["target"].startswith("/data/")
        }
        self.assertIn("/data/spawn", mounted)  # the check below isn't empty
        self.assertEqual(mounted - made, set(), "not created for the app")
        self.assertEqual(mounted - named, set(), "no GENAI_*_DIR names it")

    def test_each_service_only_gets_the_secrets_it_needs(self) -> None:
        marked = {
            name: f"marker-{name}"
            for name in (
                "ANTHROPIC_API_KEY",
                "GENAI_S3_SECRET_ACCESS_KEY",
                "BACKUP_S3_SECRET_ACCESS_KEY",
                "POSTGRES_PASSWORD",
                "GENAI_ADMIN_TOKEN",
                "API_JWT_SECRET",
                "MODERATION_TOKEN",
                "GENAI_NTFY_TOPIC",
            )
        }
        services = config(**marked)["services"]

        def holders(name: str) -> set[str]:
            return {
                service
                for service, definition in services.items()
                if marked[name] in definition.get("environment", {}).values()
            }

        self.assertEqual(
            holders("ANTHROPIC_API_KEY"), {"worker", "tools", "moderation"}
        )
        self.assertEqual(
            holders("GENAI_S3_SECRET_ACCESS_KEY"), {"worker", "admin", "tools"}
        )
        self.assertEqual(
            holders("BACKUP_S3_SECRET_ACCESS_KEY"), {"backup", "restore"}
        )
        self.assertEqual(holders("POSTGRES_PASSWORD"), {"postgres", "restore"})
        self.assertEqual(holders("GENAI_ADMIN_TOKEN"), {"admin"})
        self.assertEqual(holders("API_JWT_SECRET"), {"api"})
        self.assertEqual(holders("MODERATION_TOKEN"), {"api", "moderation"})
        # The alerts' topic is a secret: whoever knows it reads what is sent to it.
        self.assertEqual(holders("GENAI_NTFY_TOPIC"), {"worker", "tools"})

    def test_moderation_only_runs_when_it_is_turned_on(self) -> None:
        # The service refuses to start without its token: the default settings must not
        # start it, or every deploy would fail.
        services = config()["services"]
        self.assertEqual(services["moderation"]["profiles"], ["moderation"])
        example = EXAMPLE.read_text()
        profiles = re.search(r"^COMPOSE_PROFILES=(.*)$", example, re.M)
        assert profiles is not None
        self.assertNotIn("moderation", profiles[1].split(","))
        self.assertIn("API_MODERATION_BACKEND=off", example)
        # Without the profile, the service isn't rendered at all.
        self.assertNotIn(
            "moderation",
            config(COMPOSE_PROFILES=profiles[1])["services"],
        )

    def test_caddy_can_only_reach_the_api(self) -> None:
        services = config()["services"]
        on_edge = {
            name
            for name, service in services.items()
            if "edge" in service.get("networks", {})
        }
        self.assertEqual(on_edge, {"caddy", "api"})
        self.assertEqual(set(services["caddy"]["networks"]), {"edge"})

    def test_a_part_moved_elsewhere_is_only_settings(self) -> None:
        resolved = config(
            COMPOSE_PROFILES="worker",
            DATABASE_URL="postgresql+psycopg://a:b@db.example/genai",
            TEMPORAL_ADDRESS="cloud.example:7233",
            TEMPORAL_API_KEY="test-key",
        )
        self.assertEqual(set(resolved["services"]), {"worker"})
        env = resolved["services"]["worker"]["environment"]
        self.assertIn("db.example", env["GENAI_DATABASE_URL"])
        self.assertEqual(env["TEMPORAL_ADDRESS"], "cloud.example:7233")


class Scripts(unittest.TestCase):
    """What deploy.sh refuses, before it touches Docker or Git."""

    def run_script(
        self, script: str, *words: str, mode: int | None = 0o600
    ) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as home:
            settings = Path(home) / "settings"
            if mode is not None:
                settings.write_text("")
                settings.chmod(mode)
            env = os.environ | {
                "GENIAL_HOME": home,
                "GENIAL_SETTINGS_FILE": str(settings),
            }
            return subprocess.run(
                ["bash", str(ROOT / "scripts" / "alpha" / script), *words],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

    def assert_refused(self, done: subprocess.CompletedProcess[str], why: str) -> None:
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn(why, done.stderr)

    def test_deploy_needs_a_private_settings_file(self) -> None:
        tag = "a" * 40
        self.assert_refused(self.run_script("deploy.sh", tag, mode=None), "there is no")
        self.assert_refused(self.run_script("deploy.sh", tag, mode=0o644), "chmod 600")

    def test_deploy_only_takes_commits_of_main(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)

            def git(*words: str) -> str:
                done = subprocess.run(
                    ["git", "-C", folder, *words],
                    capture_output=True,
                    text=True,
                    check=True,
                    env=os.environ
                    | {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t"}
                    | {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"},
                )
                return done.stdout.strip()

            git("init", "-q", "-b", "main")
            (repo / "a").write_text("a")
            git("add", "a")
            git("commit", "-q", "-m", "a")
            git("switch", "-q", "-c", "other")
            (repo / "b").write_text("b")
            git("add", "b")
            git("commit", "-q", "-m", "b")
            other = git("rev-parse", "HEAD")
            with tempfile.TemporaryDirectory() as home:
                settings = Path(home) / "settings"
                settings.write_text("")
                settings.chmod(0o600)
                env = os.environ | {
                    "GENIAL_HOME": home,
                    "GENIAL_SETTINGS_FILE": str(settings),
                    "GENIAL_REPO": folder,
                    "GENIAL_SKIP_FETCH": "1",
                    "GENIAL_MAIN_REF": "main",
                }
                done = subprocess.run(
                    ["bash", str(ROOT / "scripts" / "alpha" / "deploy.sh"), other],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("isn't a commit of main", done.stderr)

    def test_deploy_run_from_the_folder_it_replaces_moves_out_first(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            top = Path(folder).resolve()
            repo, home, tools = top / "repo", top / "home", top / "bin"
            for path in ("deploy/alpha", "scripts/alpha"):
                (repo / path).mkdir(parents=True)
                (repo / path / "file").write_text("x")
            (repo / "docker-compose.alpha.yml").write_text("services: {}")
            author = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t"}
            author |= {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
            for words in (["init", "-q", "-b", "main"], ["add", "."]):
                subprocess.run(["git", "-C", str(repo), *words], check=True)
            subprocess.run(
                ["git", "-C", str(repo), "commit", "-q", "--no-verify", "-m", "a"],
                env=os.environ | author,
                check=True,
            )
            commit = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            inside = home / "live" / "scripts" / "alpha"
            inside.mkdir(parents=True)
            tools.mkdir()
            seen = top / "seen"
            # A Docker that notes where it was run from, then fails.
            (tools / "docker").write_text(f'#!/bin/sh\npwd -P >"{seen}"\nexit 1\n')
            (tools / "docker").chmod(0o755)
            settings = top / "settings"
            settings.write_text("")
            settings.chmod(0o600)
            env = os.environ | {
                "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
                "GENIAL_HOME": str(home),
                "GENIAL_SETTINGS_FILE": str(settings),
                "GENIAL_REPO": str(repo),
                "GENIAL_SKIP_FETCH": "1",
                "GENIAL_MAIN_REF": "main",
            }
            done = subprocess.run(
                ["bash", str(ROOT / "scripts" / "alpha" / "deploy.sh"), commit],
                cwd=inside,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(seen.read_text().strip(), str(home), done.stderr)
        self.assertIn("run cd ~", done.stderr)

    def test_a_lock_left_by_a_dead_run_is_taken_over(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            lock = Path(home) / "state" / "lock"
            lock.mkdir(parents=True)
            (lock / "pid").write_text("999999")  # no such process
            settings = Path(home) / "settings"
            settings.write_text("")
            settings.chmod(0o600)
            env = os.environ | {
                "GENIAL_HOME": home,
                "GENIAL_SETTINGS_FILE": str(settings),
            }
            (Path(home) / "state" / "current").write_text("a" * 40)
            done = subprocess.run(
                ["bash", str(ROOT / "scripts" / "alpha" / "backup.sh")],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertIn("taking over a lock", done.stderr)
            self.assertFalse(lock.exists())  # and released again

    def test_deploy_only_takes_commit_ids(self) -> None:
        for tag in ("latest", "main", "abc", "$(id)", "a" * 41):
            self.assert_refused(self.run_script("deploy.sh", tag), "give a commit")
        self.assert_refused(
            self.run_script("deploy.sh", "rollback"), "no previous release"
        )

    def test_compose_never_prints_the_settings(self) -> None:
        for words in (("config",), ("--profile", "web", "config")):
            self.assert_refused(self.run_script("compose.sh", *words), "secrets")

    def test_backup_and_restore_need_a_deployment(self) -> None:
        self.assert_refused(self.run_script("backup.sh"), "nothing is deployed")
        self.assert_refused(
            self.run_script("restore.sh", "latest"), "deploy a release first"
        )
        self.assert_refused(
            self.run_script("restore.sh", "x; rm -rf /"), "not a backup's name"
        )


if __name__ == "__main__":
    unittest.main()
