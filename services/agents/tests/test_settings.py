"""Backend selection, required keys, and keeping keys out of every output."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from genai_social.container import open_deps
from genai_social.db.memory import PostgresMemoryStore
from genai_social.settings import ENV_FILE, MissingCredentials, Settings

KEYS = {
    "ANTHROPIC_API_KEY": "anthropic-secret",
    "FAL_KEY": "fal-secret",
    "REPLICATE_API_TOKEN": "replicate-secret",
    "LANGFUSE_PUBLIC_KEY": "pk-lf-secret",
    "LANGFUSE_SECRET_KEY": "sk-lf-secret",
}
UNREACHABLE_DB = "postgresql+psycopg://genai:genai@localhost:1/none"


def load(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return Settings()


def test_tests_never_read_the_developers_env_file() -> None:
    assert str(ENV_FILE) == os.devnull


def test_env_file_is_the_services_own_and_the_environment_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ANTHROPIC_API_KEY=from-file\nGENAI_DAILY_BUDGET_EUR=3\n")
    monkeypatch.setenv("GENAI_DAILY_BUDGET_EUR", "2")
    settings = Settings(_env_file=env_file)  # type: ignore[call-arg]

    key = settings.anthropic_api_key
    # Booleans only: on failure pytest would print the values it compares.
    read_from_file = key is not None and key.get_secret_value() == "from-file"
    exported = "ANTHROPIC_API_KEY" in os.environ
    assert read_from_file
    assert not exported
    assert settings.daily_budget_eur == 2


@pytest.mark.parametrize(
    "module",
    [
        "genai_social.llm.client",
        "genai_social.llm.local_embedder",
        "genai_social.llm.gateway",
        "genai_social.agents.workflows.worker",
    ],
)
def test_importing_our_code_never_loads_dotenv_files(module: str) -> None:
    """LiteLLM calls load_dotenv() when imported in its default mode, which would
    export every key in .env. Checked in a clean process, without the test settings."""
    script = (
        "import dotenv, importlib, sys\n"
        "def refuse(*args, **kwargs): sys.exit('load_dotenv was called')\n"
        "dotenv.load_dotenv = refuse\n"
        f"importlib.import_module({module!r})\n"
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("LITELLM_") and k not in KEYS
    }
    run = subprocess.run(
        [sys.executable, "-c", script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    failed = run.returncode != 0
    assert not failed, "load_dotenv was called, or the import failed"


@pytest.mark.parametrize("backend", ["fal", "replicate"])
def test_real_media_is_never_checked_by_a_fake_model(
    backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = load(monkeypatch, GENAI_MEDIA_BACKEND=backend)
    with pytest.raises(MissingCredentials, match="GENAI_LLM_BACKEND=litellm"):
        settings.check_credentials()


def test_defaults_are_offline_and_need_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load(monkeypatch)
    settings.check_credentials()
    assert not settings.has_paid_backend
    # The embedder is local and free by default (the tests' own environment says fake).
    assert Settings.model_fields["embedder_backend"].default == "local"
    assert not hasattr(settings, "openai_api_key")
    budgets = (settings.persona_daily_budget_eur, settings.daily_budget_eur)
    assert (*budgets, settings.weekly_media_budget_eur) == (6, 15, 45)  # ADR 0028
    assert settings.usd_to_eur == 1


@pytest.mark.parametrize(
    ("backends", "present", "missing"),
    [
        (
            {"GENAI_LLM_BACKEND": "litellm"},
            (),
            "ANTHROPIC_API_KEY, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY",
        ),
        (
            {"GENAI_LLM_BACKEND": "litellm", "GENAI_MEDIA_BACKEND": "fal"},
            ("ANTHROPIC_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"),
            "FAL_KEY",
        ),
        (
            {"GENAI_LLM_BACKEND": "litellm", "GENAI_MEDIA_BACKEND": "replicate"},
            ("ANTHROPIC_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"),
            "REPLICATE_API_TOKEN",
        ),
    ],
    ids=["litellm", "fal", "replicate"],
)
def test_missing_or_blank_keys_stop_startup_by_name(
    backends: dict[str, str],
    present: tuple[str, ...],
    missing: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env = {name: KEYS[name] if name in present else "" for name in KEYS}
    settings = load(monkeypatch, **backends, **env)

    async def start() -> None:
        async with open_deps(settings):
            raise AssertionError("started without its keys")

    with pytest.raises(MissingCredentials, match=f"^missing {missing} \\(") as error:
        asyncio.run(start())
    assert not any(value in str(error.value) for value in KEYS.values())


def test_worker_exits_with_a_clear_error_before_connecting() -> None:
    env = {k: v for k, v in os.environ.items() if k not in KEYS}
    env |= {"GENAI_LLM_BACKEND": "litellm", "TEMPORAL_ADDRESS": "localhost:1"}
    run = subprocess.run(
        [sys.executable, "-m", "genai_social.agents.workflows.worker"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 1
    assert run.stderr.startswith("worker not started: missing ANTHROPIC_API_KEY")
    assert "Traceback" not in run.stderr


def test_real_backends_are_wired_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    from genai_social.llm.client import LiteLLMClient
    from genai_social.llm.local_embedder import LocalEmbedder

    settings = load(
        monkeypatch,
        **KEYS,
        GENAI_LLM_BACKEND="litellm",
        GENAI_EMBEDDER_BACKEND="local",
        GENAI_DATABASE_URL=UNREACHABLE_DB,
        LANGFUSE_HOST="http://127.0.0.1:9",
        LANGFUSE_TRACING_ENABLED="false",
    )

    async def main() -> None:
        async with open_deps(settings) as deps:
            assert isinstance(deps.llm, LiteLLMClient)
            assert isinstance(deps.memory, PostgresMemoryStore)
            assert isinstance(deps.memory._embedder, LocalEmbedder)

    asyncio.run(main())


def test_keys_are_hidden_in_reprs_and_validation_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = load(monkeypatch, **KEYS)
    assert not any(value in repr(settings) for value in KEYS.values())

    monkeypatch.setenv("GENAI_LLM_BACKEND", "anthropic-secret")  # e.g. a mixed-up line
    with pytest.raises(ValidationError) as error:
        Settings()
    assert "anthropic-secret" not in str(error.value)


@pytest.mark.parametrize("budget", ["0", "-1"])
def test_budget_must_be_positive(budget: str, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValidationError, match="DAILY_BUDGET|daily_budget"):
        load(monkeypatch, GENAI_DAILY_BUDGET_EUR=budget)


def test_the_schedule_switches_are_independent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Metrics (free) run by default; the agents' schedules (maybe paid) don't."""
    agents, metrics = "GENAI_SCHEDULES_ENABLED", "GENAI_METRICS_SCHEDULE_ENABLED"

    def switches() -> tuple[bool, bool]:
        settings = Settings()
        return settings.schedules_enabled, settings.metrics_schedule_enabled

    for name in (agents, metrics):
        monkeypatch.delenv(name, raising=False)
    assert switches() == (False, True)
    monkeypatch.setenv(agents, "true")
    assert switches() == (True, True)
    monkeypatch.setenv(metrics, "false")
    assert switches() == (True, False)
    monkeypatch.delenv(agents)
    assert switches() == (False, False)
