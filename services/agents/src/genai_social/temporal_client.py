"""Connecting to Temporal, as the Settings say: the local server, one on another host,
or Temporal Cloud (TLS with an API key or a client certificate)."""

from pathlib import Path
from typing import Any

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.service import TLSConfig

from genai_social.settings import BackendNotReady, Settings, get_settings


def _read(path: Path | None, name: str) -> bytes | None:
    if path is None:
        return None
    try:
        return path.read_bytes()
    except OSError:
        raise BackendNotReady(f"{name}: can't read {path}") from None


def tls_config(settings: Settings) -> TLSConfig | bool:
    """False for a plain connection. Raises BackendNotReady."""
    certificate = settings.temporal_tls_client_cert_path
    key = settings.temporal_tls_client_key_path
    if (certificate is None) != (key is None):
        raise BackendNotReady(
            "set both TEMPORAL_TLS_CLIENT_CERT_PATH and "
            "TEMPORAL_TLS_CLIENT_KEY_PATH, or neither"
        )
    ca = settings.temporal_tls_server_ca_cert_path
    name = settings.temporal_tls_server_name
    if certificate or ca or name:
        return TLSConfig(
            server_root_ca_cert=_read(ca, "TEMPORAL_TLS_SERVER_CA_CERT_PATH"),
            domain=name,
            client_cert=_read(certificate, "TEMPORAL_TLS_CLIENT_CERT_PATH"),
            client_private_key=_read(key, "TEMPORAL_TLS_CLIENT_KEY_PATH"),
        )
    # An API key is never sent over a plain connection.
    return settings.temporal_tls or settings.temporal_api_key is not None


async def connect(settings: Settings | None = None) -> Client:
    settings = settings or get_settings()
    options: dict[str, Any] = {}
    if settings.temporal_api_key is not None:
        options["api_key"] = settings.temporal_api_key.get_secret_value()
    return await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
        tls=tls_config(settings),
        data_converter=pydantic_data_converter,
        **options,
    )
