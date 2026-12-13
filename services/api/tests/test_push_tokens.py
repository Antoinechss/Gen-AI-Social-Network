"""PUT and DELETE /me/push-token (contract 0.16.0): a device's Expo token, kept for the
agents' sender. A token belongs to one account; tokens add up per user."""

import pytest

from tests.contract import ContractClient
from tests.world import World

pytestmark = pytest.mark.integration

TOKEN = "ExponentPushToken[aaaaaaaaaaaaaaaaaaaaaa]"
OTHER = "ExpoPushToken[bbbbbbbbbbbbbbbbbbbbbb]"


def register(api: ContractClient, token: str, push: str = TOKEN) -> None:
    api.put(
        "/me/push-token",
        token,
        json={"token": push, "platform": "ios"},
        status=204,
    )


def owners(world: World) -> dict[str, str]:
    return {
        str(token): str(user)
        for token, user in world.sql("SELECT token, user_id FROM platform.push_tokens")
    }


def test_a_token_is_kept_and_registering_it_again_changes_nothing(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    register(api, sam.token)
    [(created, updated)] = world.sql(
        "SELECT created_at, updated_at FROM platform.push_tokens"
    )
    register(api, sam.token)

    assert owners(world) == {TOKEN: str(sam.id)}
    [(created_again, updated_again)] = world.sql(
        "SELECT created_at, updated_at FROM platform.push_tokens"
    )
    assert created_again == created and updated_again >= updated  # type: ignore[operator]


def test_a_person_has_several_devices(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    register(api, sam.token)
    api.put(
        "/me/push-token",
        sam.token,
        json={"token": OTHER, "platform": "android"},
        status=204,
    )

    assert owners(world) == {TOKEN: str(sam.id), OTHER: str(sam.id)}
    platforms = world.sql("SELECT platform FROM platform.push_tokens ORDER BY token")
    assert platforms == [("ios",), ("android",)]


def test_a_token_registered_by_another_account_moves(
    api: ContractClient, world: World
) -> None:
    sam, ada = world.user("sam"), world.user("ada")
    register(api, sam.token)
    register(api, ada.token)

    assert owners(world) == {TOKEN: str(ada.id)}


def test_an_anonymous_device_cannot_register(api: ContractClient, world: World) -> None:
    problem = api.put(
        "/me/push-token",
        world.device(),
        json={"token": TOKEN, "platform": "ios"},
        status=403,
    )
    assert problem["code"] == "sign_in_required"
    assert api.put(
        "/me/push-token", json={"token": TOKEN, "platform": "ios"}, status=401
    )
    assert owners(world) == {}


@pytest.mark.parametrize(
    ("body", "pointer"),
    [
        ({"token": "not-a-token", "platform": "ios"}, "/token"),
        ({"token": "ExponentPushToken[]", "platform": "ios"}, "/token"),
        (
            {"token": "ExponentPushToken[" + "a" * 200 + "]", "platform": "ios"},
            "/token",
        ),
        ({"token": "ExpoPushToken[\x00]", "platform": "ios"}, "/token"),
        ({"token": TOKEN, "platform": "web"}, "/platform"),
        ({"token": TOKEN}, "/platform"),
    ],
)
def test_a_bad_token_or_platform_is_refused(
    api: ContractClient, world: World, body: dict[str, str], pointer: str
) -> None:
    sam = world.user("sam")
    problem = api.put("/me/push-token", sam.token, json=body, status=422)
    assert problem["code"] == "validation_failed"
    assert pointer in [error["pointer"] for error in problem["errors"]]
    assert owners(world) == {}


def test_a_token_is_removed_and_the_others_stay(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    register(api, sam.token)
    register(api, sam.token, OTHER)

    api.delete("/me/push-token", sam.token, params={"token": TOKEN}, status=204)
    assert owners(world) == {OTHER: str(sam.id)}
    # Idempotent: a token that isn't registered is a 204 too.
    api.delete("/me/push-token", sam.token, params={"token": TOKEN}, status=204)


def test_nobody_removes_another_accounts_token(
    api: ContractClient, world: World
) -> None:
    sam, ada = world.user("sam"), world.user("ada")
    register(api, sam.token)

    api.delete("/me/push-token", ada.token, params={"token": TOKEN}, status=204)
    assert owners(world) == {TOKEN: str(sam.id)}


def test_delete_needs_a_valid_token_and_a_signed_in_user(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    api.delete("/me/push-token", sam.token, params={"token": "nope"}, status=422)
    api.delete(
        "/me/push-token", sam.token, params={"token": "ExpoPushToken[\x00]"}, status=422
    )
    api.delete("/me/push-token", sam.token, status=422)
    problem = api.delete(
        "/me/push-token", world.device(), params={"token": TOKEN}, status=403
    )
    assert problem["code"] == "sign_in_required"


def test_erasing_the_account_removes_its_tokens(
    api: ContractClient, world: World
) -> None:
    sam, ada = world.user("sam"), world.user("ada")
    register(api, sam.token)
    register(api, ada.token, OTHER)

    api.delete("/me", sam.token, status=202)
    assert owners(world) == {OTHER: str(ada.id)}
