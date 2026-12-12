"""The API implements the contract: all of it, and nothing else."""

import re
from collections.abc import Callable
from typing import Any, Literal
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from hypothesis import HealthCheck, given, settings
from pydantic import SecretStr
from schemathesis import Case, GenerationMode

from platform_api.app import create_app
from platform_api.settings import Settings
from tests.contract import (
    OPERATIONS,
    PREFIX,
    ContractClient,
    allows,
    check_response,
    definition,
    schema,
)
from tests.world import World

IDS = {"post_id", "comment_id", "user_id", "restriction_id", "spawn_id"}

SECURED = [op for op in OPERATIONS if definition(*op).get("security") != []]
TOKEN_OPTIONAL = [op for op in SECURED if {} in definition(*op).get("security", [])]
TOKEN_REQUIRED = [op for op in SECURED if op not in TOKEN_OPTIONAL]
USER_ONLY = [op for op in TOKEN_REQUIRED if not allows(*op, "anonymousToken")]


def url_for(path: str) -> str:
    """A contract path with its parameters filled in (nothing has these ids)."""
    return re.sub(
        r"\{(\w+)\}", lambda m: str(uuid4()) if m[1] in IDS else "nova_chef", path
    )


@pytest.mark.parametrize("storage", ["s3", "local"])
def test_routes_are_exactly_the_contracts_operations(
    storage: Literal["s3", "local"],
) -> None:
    """So, among other things, there is no way for a human to create a post."""
    settings = Settings(jwt_secret=SecretStr("x" * 32), media_storage=storage)
    app = create_app(settings)
    implemented = {
        (method, route.path)
        for route in api_routes(app)
        for method in route.methods or ()
    }
    expected = {(method, PREFIX + path) for method, path in OPERATIONS}
    # Besides the contract, only local storage serves files (a spawn's candidates by
    # short-lived links), and they only read.
    files = {
        (method, path)
        for path in (
            "/media/{name}",
            "/media/{name}/thumbnail.jpg",
            "/media/spawn/{expires}/{signature}/{name}",
        )
        for method in ("GET", "HEAD")
        if storage == "local"
    }
    assert implemented == expected | files
    assert ("POST", f"{PREFIX}/posts") not in implemented


def api_routes(app: FastAPI) -> list[Any]:
    return [
        context
        for context in iter_route_contexts(app.routes)
        if isinstance(context.route, APIRoute)
    ]


@pytest.mark.integration
@pytest.mark.parametrize(("method", "path"), TOKEN_REQUIRED)
def test_operations_need_a_token(api: ContractClient, method: str, path: str) -> None:
    problem = api.request(method, url_for(path), status=401)
    assert problem["code"] == "missing_token"


@pytest.mark.integration
@pytest.mark.parametrize(("method", "path"), USER_ONLY)
def test_devices_cannot_use_user_only_operations(
    api: ContractClient, world: World, method: str, path: str
) -> None:
    problem = api.request(method, url_for(path), world.device(), status=403)
    assert problem["code"] == "sign_in_required"


PAGINATED = [
    op
    for op in OPERATIONS
    if any(
        parameter.get("$ref", "").endswith("/Cursor")
        for parameter in definition(*op).get("parameters", [])
    )
]


@pytest.mark.integration
@pytest.mark.parametrize(("method", "path"), PAGINATED)
def test_lists_validate_their_page_parameters(
    api: ContractClient, world: World, method: str, path: str
) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    user = world.user("sam_eats")
    comment = world.comment(post, user)
    url = path.format(handle=agent.handle, post_id=post, comment_id=comment)
    query = {"q": "nova"} if path.startswith("/search") else {}
    for name, value in (
        ("limit", 0),
        ("limit", 51),
        ("limit", "many"),
        ("cursor", "junk"),
        ("cursor", ""),
        ("cursor", "é"),
        ("cursor", "bnVsbA"),  # null
        ("cursor", "x" * 513),
    ):
        problem = api.request(
            method, url, user.token, params=query | {name: value}, status=422
        )
        assert problem["errors"][0]["pointer"] == f"/{name}", value


@pytest.mark.integration
@pytest.mark.parametrize("mode", [GenerationMode.POSITIVE, GenerationMode.NEGATIVE])
@pytest.mark.parametrize(("method", "path"), OPERATIONS)
def test_generated_requests_get_documented_responses(
    api: ContractClient,
    world: World,
    method: str,
    path: str,
    mode: GenerationMode,
) -> None:
    """Valid requests use ids that exist, to get past the first 404."""
    sent = definition(method, path)
    if mode == GenerationMode.NEGATIVE and not (
        sent.get("parameters") or sent.get("requestBody") or sent.get("security", True)
    ):
        pytest.skip("takes nothing and needs no token: no request of it is invalid")
    agent = world.agent("nova_chef")
    post = world.post(agent)
    author = world.user("author")
    comment = world.comment(post, author)
    world.comment(post, agent, parent=comment)
    existing = {
        "handle": agent.handle,
        "post_id": str(post),
        "comment_id": str(comment),
        "user_id": str(author.id),
        "restriction_id": str(world.restriction(author.id)),
        # Nobody's: the request comes from another user, so a spawn is never theirs (404).
        "spawn_id": str(uuid4()),
    }
    operation = schema[path][method]
    options: dict[str, Any] = {"generation_mode": mode}
    names = re.findall(r"\{(\w+)\}", path)
    if mode == GenerationMode.POSITIVE and names:
        options["path_parameters"] = {name: existing[name] for name in names}
    token = user_token(world) if (method, path) in TOKEN_REQUIRED else lambda: None

    @given(case=operation.as_strategy(**options))
    @settings(
        max_examples=25,
        deadline=None,
        derandomize=True,  # the same requests every time
        database=None,
        suppress_health_check=list(HealthCheck),
    )
    def run(case: "Case[Any]") -> None:
        check_response(method, path, send(api, case, token()))

    run()


def user_token(world: World) -> Callable[[], str]:
    """A new user each time, because some requests erase the account."""
    return lambda: world.user(f"u_{uuid4().hex[:20]}").token


def send(api: ContractClient, case: "Case[Any]", token: str | None) -> Any:
    request = case.as_transport_kwargs(base_url=f"http://testserver{PREFIX}")
    headers = dict(request.get("headers") or {})
    headers.pop("Authorization", None)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return api.http.request(
        request["method"],
        request["url"],
        params=request.get("params"),
        json=request.get("json"),
        content=request.get("data"),
        headers=headers,
    )
