"""A test client that checks every response against the contract."""

import json
import re
from pathlib import Path
from typing import Any

import httpx
import schemathesis
from fastapi.testclient import TestClient

SPEC = (
    Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "platform-api.yaml"
)
PREFIX = "/v0"
EMAIL_DOMAIN = "private-mail.test"
"""Tests only use emails at this domain, which no response may contain, but for the
caller's own in `OWN_EMAIL`."""
OWN_EMAIL = {
    ("GET", "/me"),
    ("POST", "/me/spawner-code"),
    ("POST", "/me/email/confirm"),
}
"""Answer `Me`, whose `email` is the caller's own address."""

METHODS = ("get", "post", "put", "patch", "delete")


@schemathesis.serializer("audio/mp4", "audio/aac")
def _audio(context: object, value: object) -> bytes:
    """A voice note's body (ADR 0065), for the generated requests: whatever bytes."""
    return value if isinstance(value, bytes) else str(value).encode()


schema = schemathesis.openapi.from_path(SPEC)
paths: dict[str, dict[str, Any]] = schema.raw_schema["paths"]
NOT_IMPLEMENTED_YET: set[tuple[str, str]] = {
    ("DELETE", "/me/genials/{handle}"),
    ("PUT", "/me/genials/{handle}/pause"),
    ("DELETE", "/me/genials/{handle}/pause"),
}
"""In the contract (contract-first, ADR 0010) and not served yet: the API PR for it
removes the entry. Every test over the operations leaves these out."""
OPERATIONS = [
    (method.upper(), path)
    for path, item in paths.items()
    for method in METHODS
    if method in item and (method.upper(), path) not in NOT_IMPLEMENTED_YET
]


def definition(method: str, path: str) -> dict[str, Any]:
    operation: dict[str, Any] = paths[path][method.lower()]
    return operation


def allows(method: str, path: str, scheme: str) -> bool:
    """Whether an operation accepts this security scheme."""
    security = definition(method, path).get(
        "security", schema.raw_schema.get("security")
    )
    return any(scheme in requirement for requirement in security or [])


def find_path(method: str, url_path: str) -> str:
    """The contract path that matches a request; fixed paths win over templates."""
    matches = [
        path
        for verb, path in OPERATIONS
        if verb == method and re.fullmatch(re.sub(r"\{\w+\}", "[^/]+", path), url_path)
    ]
    assert matches, f"{method} {url_path} isn't in the contract"
    return min(matches, key=lambda path: path.count("{"))


def check_response(method: str, path: str, response: httpx.Response) -> None:
    """Check a response of the operation at this contract path."""
    name = f"{method} {path}"
    documented = definition(method, path)["responses"]
    status = str(response.status_code)
    assert status in documented, f"{name}: {status} isn't in the contract"

    expected = documented[status]
    if "$ref" in expected:
        key = expected["$ref"].rsplit("/", 1)[-1]
        expected = schema.raw_schema["components"]["responses"][key]
    content_type = response.headers.get("content-type", "").split(";")[0]
    if "content" in expected:
        assert content_type in expected["content"], f"{name}: {content_type}"
    else:
        assert response.content == b"", f"{name}: {status} must have no body"
    for header in expected.get("headers", {}):
        assert header in response.headers, f"{name}: {status} needs {header}"

    schema[path][method].validate_response(response)
    text = response.text
    if (method, path) in OWN_EMAIL and response.status_code == 200:
        body = response.json()
        body.pop("email", None)
        text = json.dumps(body)
    leaked = EMAIL_DOMAIN in text
    assert not leaked, f"{name} returned an email address"


class ContractClient:
    def __init__(self, http: TestClient) -> None:
        self.http = http

    def request(
        self,
        method: str,
        path: str,
        token: str | None = None,
        *,
        status: int = 200,
        json: Any = None,
        content: bytes | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        """Send a request, check its response, and return its JSON body (if any)."""
        sent = {"Authorization": f"Bearer {token}"} if token else {}
        response = self.http.request(
            method,
            PREFIX + path,
            headers=sent | (headers or {}),
            json=json,
            content=content,
            params=params,
        )
        check_response(method, find_path(method, path), response)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def get(self, path: str, token: str | None = None, **kwargs: Any) -> Any:
        return self.request("GET", path, token, **kwargs)

    def post(self, path: str, token: str | None = None, **kwargs: Any) -> Any:
        return self.request("POST", path, token, **kwargs)

    def put(self, path: str, token: str | None = None, **kwargs: Any) -> Any:
        return self.request("PUT", path, token, **kwargs)

    def patch(self, path: str, token: str | None = None, **kwargs: Any) -> Any:
        return self.request("PATCH", path, token, **kwargs)

    def delete(self, path: str, token: str | None = None, **kwargs: Any) -> Any:
        return self.request("DELETE", path, token, **kwargs)

    def pages(
        self, path: str, token: str, limit: int = 2, **params: Any
    ) -> list[list[Any]]:
        """Every page of a list, following its cursors."""
        pages: list[list[Any]] = []
        cursor: dict[str, str] = {}
        while True:
            body = self.get(path, token, params={"limit": limit, **params, **cursor})
            pages.append(body["items"])
            if body["next_cursor"] is None:
                return pages
            cursor = {"cursor": body["next_cursor"]}
            assert len(pages) < 50, "pagination doesn't end"
