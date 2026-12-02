"""How the worker and admin connect to Temporal, from settings alone."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from temporalio.service import TLSConfig

from genai_social import temporal_client
from genai_social.settings import BackendNotReady, Settings


def settings(**changes: Any) -> Settings:
    return Settings.model_validate(changes)


def connect_with(
    monkeypatch: pytest.MonkeyPatch, chosen: Settings
) -> tuple[str, dict[str, Any]]:
    calls: list[tuple[str, dict[str, Any]]] = []

    async def fake(address: str, **options: Any) -> str:
        calls.append((address, options))
        return "client"

    monkeypatch.setattr(temporal_client.Client, "connect", fake)
    asyncio.run(temporal_client.connect(chosen))
    [call] = calls
    return call


def test_the_local_server_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    address, options = connect_with(monkeypatch, settings())
    assert (address, options["namespace"], options["tls"]) == (
        "localhost:7233",
        "default",
        False,
    )
    assert "api_key" not in options


def test_the_environment_chooses_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEMPORAL_ADDRESS", "ns.example.tmprl.cloud:7233")
    monkeypatch.setenv("TEMPORAL_NAMESPACE", "genial.abc12")
    monkeypatch.setenv("TEMPORAL_API_KEY", "test-api-key")
    address, options = connect_with(monkeypatch, Settings())
    assert address == "ns.example.tmprl.cloud:7233"
    assert options["namespace"] == "genial.abc12"
    assert options["tls"] is True  # a key is never sent in the clear
    sent = options["api_key"] == "test-api-key"
    assert sent


def test_tls_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    _, options = connect_with(monkeypatch, settings(TEMPORAL_TLS="true"))
    assert options["tls"] is True


def test_a_client_certificate_is_read_from_its_files(tmp_path: Path) -> None:
    for name in ("cert", "key", "ca"):
        (tmp_path / name).write_bytes(name.encode())
    config = temporal_client.tls_config(
        settings(
            TEMPORAL_TLS_CLIENT_CERT_PATH=tmp_path / "cert",
            TEMPORAL_TLS_CLIENT_KEY_PATH=tmp_path / "key",
            TEMPORAL_TLS_SERVER_CA_CERT_PATH=tmp_path / "ca",
            TEMPORAL_TLS_SERVER_NAME="temporal.internal",
        )
    )
    assert isinstance(config, TLSConfig)
    assert (config.client_cert, config.server_root_ca_cert) == (b"cert", b"ca")
    assert config.domain == "temporal.internal"
    used = config.client_private_key == b"key"
    assert used


@pytest.mark.parametrize(
    "changes",
    [
        {"TEMPORAL_TLS_CLIENT_CERT_PATH": "/nowhere/cert"},
        {
            "TEMPORAL_TLS_CLIENT_CERT_PATH": "/nowhere/cert",
            "TEMPORAL_TLS_CLIENT_KEY_PATH": "/nowhere/key",
        },
    ],
    ids=["half", "missing files"],
)
def test_a_broken_certificate_setup_is_refused(changes: dict[str, str]) -> None:
    with pytest.raises(BackendNotReady, match="TEMPORAL_TLS_CLIENT"):
        temporal_client.tls_config(settings(**changes))
