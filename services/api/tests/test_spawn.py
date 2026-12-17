"""Spawning a genial (contract 0.16.0): the form, its state, try again and the pick, over
the tables of migration 0036. A fake judge; no worker: the tests move the spawn along with
SQL the way the agents' dispatcher and phases will."""

import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.moderation.fake import FakeClassifier
from platform_api.moderation.verdict import REASONS, Verdict
from platform_api.settings import Settings
from tests.contract import ContractClient
from tests.db import sql
from tests.world import World

pytestmark = pytest.mark.integration

FORM = {
    "name": "Mochi",
    "age": 29,
    "gender": "woman",
    "look": "A round cat in a yellow scarf, soft cartoon style.",
    "personality": "Warm and calm, endlessly curious about people.",
    "voice": "Soft and poetic",
    "story": "Wakes up in a tea shop in Tokyo.",
    "home_city": "Tokyo, Japan",
    "confirmed_original": True,
}


@pytest.fixture
def judge() -> FakeClassifier:
    return FakeClassifier()


@pytest.fixture(autouse=True)
def switched_on(db: str) -> None:
    """The owner's kill switch is on (the tests empty every table, so the row is made)."""
    sql(
        db,
        "INSERT INTO platform.switches (name, enabled, reason) "
        "VALUES ('spawns', true, 'tests')",
    )


@pytest.fixture
def http(settings: Settings, judge: FakeClassifier) -> Iterator[TestClient]:
    with TestClient(create_app(settings, classifier=judge)) as client:
        yield client


def spawn(api: ContractClient, token: str, status: int = 202, **kwargs: Any) -> Any:
    form = {**FORM, **kwargs.pop("form", {})}
    return api.post("/spawn/genials", token, json=form, status=status, **kwargs)


def row(world: World, spawn_id: str, *columns: str) -> tuple[object, ...]:
    [found] = world.sql(
        f"SELECT {', '.join(columns)} FROM platform.spawns WHERE id = %s", spawn_id
    )
    return found


def candidates(
    world: World, media_dir: Path, spawn_id: str, looks: int = 3, voices: int = 3
) -> tuple[list[str], list[str]]:
    """What the looks phase leaves: checked looks, voice samples, and their files."""
    look_ids, voice_ids = [], []
    for position in range(1, looks + 1):
        name, look_id = f"{uuid4()}.jpg", str(uuid4())
        (media_dir / name).write_bytes(b"look")
        world.sql(
            "INSERT INTO platform.spawn_looks (id, spawn_id, set_number, position, "
            "prompt, media_uri, passed_check) VALUES (%s, %s, 1, %s, 'p', %s, true)",
            look_id,
            spawn_id,
            position,
            f"media://{name}",
        )
        look_ids.append(look_id)
    for position in range(1, voices + 1):
        name, voice_id = f"{uuid4()}.mp3", str(uuid4())
        (media_dir / name).write_bytes(b"voice")
        world.sql(
            "INSERT INTO platform.spawn_voices (id, spawn_id, position, model, "
            "media_uri, seconds, clip_sha256) VALUES (%s, %s, %s, 'eleven', %s, 4.5, %s)",
            voice_id,
            spawn_id,
            position,
            f"media://{name}",
            f"{position:064x}",
        )
        voice_ids.append(voice_id)
    return look_ids, voice_ids


def looks_ready(world: World, spawn_id: str, hours: float = 72) -> None:
    world.sql(
        "UPDATE platform.spawns SET status = 'looks_ready', step = NULL, "
        "tries_used = 1, queued_phase = NULL, expires_at = %s WHERE id = %s",
        datetime.now(UTC) + timedelta(hours=hours),
        spawn_id,
    )


def ready(
    api: ContractClient, world: World, media_dir: Path, token: str
) -> tuple[str, list[str], list[str]]:
    spawn_id = spawn(api, token)["id"]
    looks, voices = candidates(world, media_dir, spawn_id)
    looks_ready(world, spawn_id)
    return spawn_id, looks, voices


# --- POST /spawn/genials ---


def test_a_form_is_kept_queued_with_a_held_ticket(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.spawner("sam")
    created = spawn(api, sam.token, form={"show_credit": False})

    assert created["status"] == "creating"
    assert (created["step"], created["failure_reason"]) == ("queued", None)
    assert created["looks"] == [] and created["voices"] == []
    assert (created["tries_used"], created["tries_max"]) == (0, 3)
    assert created["new_voices_left"] == 2
    assert (created["ticket"], created["genial"]) == ("held", None)
    status, step, phase, seq, claimed, verdict, show, key = row(
        world,
        created["id"],
        "status, step, queued_phase, phase_seq, claimed_at, verdict, show_credit",
        "idempotency_key",
    )
    assert (status, step, phase, seq, claimed) == (
        "creating",
        "queued",
        "looks",
        0,
        None,
    )
    assert (verdict, show, key) == ("publish", False, None)
    [(form,)] = world.sql(
        "SELECT form FROM platform.spawns WHERE id = %s", created["id"]
    )
    assert form == {
        "name": "Mochi",
        "age": 29,
        "gender": "woman",
        "look": FORM["look"],
        "personality": FORM["personality"],
        "voice": "Soft and poetic",
        "story": FORM["story"],
        "city": "Tokyo, Japan",
        "confirmed": True,
    }
    assert world.count("spawn_ticket_events", "state = 'held'") == 1
    [(attempt_spawn, blocked)] = world.sql(
        "SELECT spawn_id, blocked FROM platform.spawn_attempts"
    )
    assert (str(attempt_spawn), blocked) == (created["id"], False)
    # The judge read what the agents' own `text_for_judge` reads: same fields, same order.
    [(text, kind)] = judge.calls
    assert kind == "spawn"
    assert list(json.loads(text)) == [
        "name", "age", "gender", "look", "personality", "voice", "story", "city",
    ]  # fmt: skip
    assert json.loads(text)["age"] == "29"


def test_an_anonymous_device_needs_an_account(
    api: ContractClient, world: World
) -> None:
    problem = spawn(api, world.device(), status=403)
    assert problem["code"] == "sign_in_required"


def test_a_banned_account_cannot_spawn(api: ContractClient, world: World) -> None:
    sam = world.spawner("sam")
    world.restriction(sam.id)
    assert spawn(api, sam.token, status=403)["code"] == "account_banned"


@pytest.mark.parametrize(
    ("form", "pointer"),
    [
        ({"age": 17}, "/age"),
        ({"age": 100}, "/age"),
        ({"name": "M"}, "/name"),
        ({"gender": "non-binary"}, "/gender"),
        ({"gender": "other"}, "/gender"),
        ({"gender": "Woman"}, "/gender"),
        ({"gender": ""}, "/gender"),
        ({"confirmed_original": False}, "/confirmed_original"),
        ({"look": "see https://example.com"}, "/look"),
        ({"story": "write me at mochi@example.org"}, "/story"),
        ({"voice": "@someone"}, "/voice"),
        ({"personality": "call 06 12 34 56 78"}, "/personality"),
        ({"name": "Mo\nchi"}, "/name"),
        ({"home_city": "   "}, "/home_city"),
    ],
)
def test_a_form_the_pipeline_would_refuse_is_a_422_before_any_judgement(
    api: ContractClient,
    world: World,
    judge: FakeClassifier,
    form: dict[str, Any],
    pointer: str,
) -> None:
    sam = world.spawner("sam")
    problem = spawn(api, sam.token, status=422, form=form)
    assert problem["code"] == "validation_failed"
    assert pointer in [error["pointer"] for error in problem["errors"]]
    assert judge.calls == [] and world.count("spawns") == 0
    assert world.count("spawn_attempts") == 0


def test_a_blocked_form_is_refused_with_a_fixed_reason_and_not_kept(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.spawner("sam")
    judge.table["Taylor"] = Verdict("block", ("real_person",))
    problem = spawn(api, sam.token, status=422, form={"name": "Taylor"})
    assert problem["code"] == "spawn_blocked"
    assert problem["detail"] == REASONS["real_person"]
    assert world.count("spawns") == 0
    [(spawn_id, blocked)] = world.sql(
        "SELECT spawn_id, blocked FROM platform.spawn_attempts"
    )
    assert (spawn_id, blocked) == (None, True)  # counted, and nothing of the text kept


def test_a_form_that_needs_a_person_to_look_is_refused_too(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.spawner("sam")
    judge.table["Mochi"] = Verdict("queue", ("brand",))
    problem = spawn(api, sam.token, status=422)
    assert problem["code"] == "spawn_blocked"
    assert problem["detail"].startswith("This needs a moderator's look first.")
    assert world.count("spawns") == 0


def test_a_street_address_is_blocked_by_code_without_a_paid_call(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.spawner("sam")
    problem = spawn(
        api, sam.token, status=422, form={"story": "Lives at 12 Baker Street."}
    )
    assert problem["code"] == "spawn_blocked"
    assert judge.calls == []
    assert (
        world.count("spawn_attempts") == 0
    )  # free, so it doesn't use up a day's forms


def test_a_judge_that_is_down_is_a_503_not_a_refusal(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.spawner("sam")
    judge.down = True
    problem = spawn(api, sam.token, status=503)
    assert problem["code"] == "moderation_unavailable"
    assert world.count("spawns") == 0 and world.count("spawn_attempts") == 0
    judge.down = False
    spawn(api, sam.token)  # and nothing was held against them


def test_with_no_judge_configured_nothing_is_made(
    settings: Settings, world: World
) -> None:
    sam = world.spawner("sam")
    with TestClient(create_app(settings)) as http:  # moderation off
        problem = spawn(ContractClient(http), sam.token, status=503)
    assert problem["code"] == "moderation_unavailable"


def test_the_kill_switch_answers_before_anything_is_judged_or_kept(
    settings: Settings, world: World, judge: FakeClassifier
) -> None:
    sam = world.spawner("sam")
    paused = settings.model_copy(update={"spawns_paused": True})
    with TestClient(create_app(paused, classifier=judge)) as http:
        problem = spawn(ContractClient(http), sam.token, status=503)
    assert problem["code"] == "spawns_paused"
    assert judge.calls == [] and world.count("spawns") == 0


@pytest.mark.parametrize("state", ["off", "missing"])
def test_the_owners_switch_in_the_database_pauses_spawning(
    api: ContractClient, world: World, judge: FakeClassifier, state: str
) -> None:
    """Off, or no row at all, is off: nothing is judged (a paid call) or kept."""
    sam = world.spawner("sam")
    if state == "off":
        world.sql("UPDATE platform.switches SET enabled = false WHERE name = 'spawns'")
    else:
        world.sql("DELETE FROM platform.switches")
    problem = spawn(api, sam.token, status=503)
    assert problem["code"] == "spawns_paused"
    assert judge.calls == [] and world.count("spawns") == 0
    assert world.count("spawn_attempts") == 0

    world.sql(
        "INSERT INTO platform.switches (name, enabled) VALUES ('spawns', true) "
        "ON CONFLICT (name) DO UPDATE SET enabled = true"
    )
    spawn(api, sam.token)  # back on, it goes through


def test_a_spawn_made_before_the_switch_went_off_is_still_readable_and_replayed(
    api: ContractClient, world: World
) -> None:
    sam = world.spawner("sam")
    key = str(uuid4())
    created = spawn(api, sam.token, headers={"Idempotency-Key": key})
    world.sql("UPDATE platform.switches SET enabled = false WHERE name = 'spawns'")
    assert api.get(f"/spawn/genials/{created['id']}", sam.token)["id"] == created["id"]
    # The same key still returns it: the replay comes before the switch.
    again = spawn(api, sam.token, headers={"Idempotency-Key": key})
    assert again["id"] == created["id"]


def test_one_spawn_at_a_time(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam, ana = world.spawner("sam"), world.spawner("ana")
    first = spawn(api, sam.token)
    problem = spawn(api, sam.token, status=409)
    assert problem["code"] == "active_spawn" and problem["detail"] == first["id"]
    assert len(judge.calls) == 1  # refused before the second judgement
    spawn(api, ana.token)  # someone else is free to
    world.sql(
        "UPDATE platform.spawns SET status = 'failed', failure_reason = 'timed_out', "
        "step = NULL, queued_phase = NULL, ticket = 'refunded' WHERE id = %s",
        first["id"],
    )
    spawn(api, sam.token)  # once it ended, they can start again


def test_two_forms_a_day_blocked_ones_included(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.spawner("sam")
    judge.table["Mochi"] = Verdict("block", ("brand",))
    spawn(api, sam.token, status=422)
    spawn(api, sam.token, status=422)
    problem = spawn(api, sam.token, status=429)
    assert problem["code"] == "rate_limited"
    assert len(judge.calls) == 2
    # The window is a rolling 24 hours: the oldest form stops counting a day after it.
    world.sql(
        "UPDATE platform.spawn_attempts SET created_at = created_at - interval '25 hours' "
        "WHERE id = (SELECT id FROM platform.spawn_attempts ORDER BY created_at LIMIT 1)"
    )
    spawn(api, sam.token, status=422)


def test_the_same_key_after_a_block_gets_the_stored_answer_without_a_new_judgement(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam = world.spawner("sam")
    key = str(uuid4())
    headers = {"Idempotency-Key": key}
    judge.table["Mochi"] = Verdict("block", ("real_person",))
    first = spawn(api, sam.token, status=422, headers=headers)
    assert len(judge.calls) == 1

    # Even with the kill switch's room used up and a judge that is down now: the answer
    # was already given, so it is given again. Nothing is judged and nothing is counted.
    judge.down = True
    again = spawn(api, sam.token, status=422, headers=headers)
    assert (again["code"], again["detail"]) == (first["code"], first["detail"])
    assert again["detail"] == REASONS["real_person"]
    assert len(judge.calls) == 1 and world.count("spawn_attempts") == 1

    # Another key is another form: judged and counted.
    judge.down = False
    judge.table.clear()
    spawn(api, sam.token, headers={"Idempotency-Key": str(uuid4())})
    assert len(judge.calls) == 2 and world.count("spawn_attempts") == 2


def test_a_blocked_key_is_only_the_senders(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam, ana = world.spawner("sam"), world.spawner("ana")
    key = str(uuid4())
    judge.table["Mochi"] = Verdict("block", ("brand",))
    spawn(api, sam.token, status=422, headers={"Idempotency-Key": key})
    judge.table.clear()
    spawn(api, ana.token, headers={"Idempotency-Key": key})  # not sam's answer


def test_the_same_key_returns_the_same_spawn_in_any_state(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    sam, ana = world.spawner("sam"), world.spawner("ana")
    key = str(uuid4())
    headers = {"Idempotency-Key": key}
    first = spawn(api, sam.token, headers=headers)
    again = spawn(api, sam.token, headers=headers)
    assert again["id"] == first["id"]
    assert len(judge.calls) == 1 and world.count("spawns") == 1
    # Whatever its state: here, it ended.
    world.sql(
        "UPDATE platform.spawns SET status = 'expired', step = NULL, "
        "queued_phase = NULL, expires_at = NULL, ticket = 'released'"
    )
    assert spawn(api, sam.token, headers=headers)["status"] == "expired"
    # The key is the person's own.
    other = spawn(api, ana.token, headers=headers)
    assert other["id"] != first["id"]


def test_the_same_key_sent_at_the_same_time_makes_one_spawn(
    http: TestClient, world: World
) -> None:
    sam = world.spawner("sam")
    barrier = Barrier(3)
    key = str(uuid4())

    def send(_: int) -> tuple[int, str]:
        barrier.wait()
        response = http.post(
            "/v0/spawn/genials",
            headers={"Authorization": f"Bearer {sam.token}", "Idempotency-Key": key},
            json=FORM,
        )
        return response.status_code, str(response.json().get("id"))

    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(send, range(3)))
    assert {status for status, _ in answers} <= {202, 409}
    assert world.count("spawns") == 1
    assert len({spawn_id for status, spawn_id in answers if status == 202}) == 1


# --- GET /spawn/genials/{id} ---


def test_only_the_owner_can_read_a_spawn(api: ContractClient, world: World) -> None:
    sam, ana = world.spawner("sam"), world.spawner("ana")
    created = spawn(api, sam.token)
    assert api.get(f"/spawn/genials/{created['id']}", sam.token)["id"] == created["id"]
    for token in (ana.token, sam.token):
        problem = api.get(f"/spawn/genials/{uuid4()}", token, status=404)
        assert problem["code"] == "not_found"
    api.get(f"/spawn/genials/{created['id']}", ana.token, status=404)
    api.get(f"/spawn/genials/{created['id']}", world.device(), status=403)


def test_a_spawn_with_looks_ready_shows_three_looks_and_three_voices_as_links(
    api: ContractClient, world: World, media_dir: Path, http: TestClient
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks, voices = ready(api, world, media_dir, sam.token)
    shown = api.get(f"/spawn/genials/{spawn_id}", sam.token)
    assert shown["status"] == "looks_ready" and shown["step"] is None
    assert [look["id"] for look in shown["looks"]] == looks
    assert [voice["id"] for voice in shown["voices"]] == voices
    assert shown["voices"][0]["duration_s"] == 4.5
    assert shown["expires_at"] is not None
    for item in (*shown["looks"], *shown["voices"]):
        url = item.get("image_url") or item["audio_url"]
        assert "/media/spawn/" in url
        path = url.removeprefix("http://testserver")
        file = http.get(path)  # a link needs no token
        assert file.status_code == 200
        assert file.headers["cache-control"] == "private, no-store"


def test_what_is_not_ready_or_not_checked_is_not_shown(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks, voices = ready(api, world, media_dir, sam.token)
    # An unchecked look, a replaced one, a deleted one and more voices than are offered.
    world.sql(
        "UPDATE platform.spawn_looks SET passed_check = false WHERE id = %s", looks[0]
    )
    world.sql("UPDATE platform.spawn_looks SET current = false WHERE id = %s", looks[1])
    world.sql(
        "UPDATE platform.spawn_voices SET deleted_at = now() WHERE id = %s", voices[0]
    )
    for position in (4, 5):
        world.sql(
            "INSERT INTO platform.spawn_voices (id, spawn_id, position, model, "
            "media_uri, seconds, clip_sha256) VALUES (%s, %s, %s, 'eleven', "
            "%s, 4.5, %s)",
            uuid4(),
            spawn_id,
            position,
            f"media://{uuid4()}.mp3",
            f"{position:064x}",
        )
    shown = api.get(f"/spawn/genials/{spawn_id}", sam.token)
    assert [look["id"] for look in shown["looks"]] == [looks[2]]
    assert len(shown["voices"]) == 3  # at most three, the deleted one not among them
    assert voices[0] not in [voice["id"] for voice in shown["voices"]]
    # While the looks are being made again, there are none to show.
    world.sql(
        "UPDATE platform.spawns SET status = 'creating', step = 'drawing_looks', "
        "expires_at = NULL WHERE id = %s",
        spawn_id,
    )
    creating = api.get(f"/spawn/genials/{spawn_id}", sam.token)
    assert creating["looks"] == [] and creating["voices"] == []
    assert creating["step"] == "drawing_looks"


@pytest.mark.parametrize(
    ("columns", "expected"),
    [
        (
            "status = 'failed', failure_reason = 'busy', step = NULL, queued_phase = NULL, ticket = 'refunded'",
            {"status": "failed", "failure_reason": "busy", "ticket": "refunded"},
        ),
        (
            "status = 'expired', step = NULL, queued_phase = NULL, ticket = 'released'",
            {"status": "expired", "failure_reason": None, "ticket": "released"},
        ),
        (
            "step = 'paused'",
            {"status": "creating", "step": "paused", "ticket": "held"},
        ),
    ],
)
def test_the_states_a_spawn_ends_in_or_waits_in(
    api: ContractClient,
    world: World,
    columns: str,
    expected: dict[str, Any],
) -> None:
    sam = world.spawner("sam")
    spawn_id = spawn(api, sam.token)["id"]
    world.sql(f"UPDATE platform.spawns SET {columns} WHERE id = %s", spawn_id)
    shown = api.get(f"/spawn/genials/{spawn_id}", sam.token)
    assert {key: shown[key] for key in expected} == expected
    assert shown["looks"] == [] and shown["genial"] is None


@pytest.mark.parametrize(("credit", "name"), [(True, "sam"), (False, None)])
def test_a_spawned_genial_is_credited_only_if_the_owner_wants(
    api: ContractClient,
    world: World,
    media_dir: Path,
    credit: bool,
    name: str | None,
) -> None:
    sam = world.spawner("sam")
    spawn_id = spawn(api, sam.token, form={"show_credit": credit})["id"]
    looks, voices = candidates(world, media_dir, spawn_id)
    mochi = world.agent("mochi_tea")
    world.sql(
        "UPDATE platform.spawns SET status = 'spawned', step = NULL, queued_phase = NULL, "
        "ticket = 'consumed', chosen_look_id = %s, chosen_voice_id = %s, "
        "persona_id = %s WHERE id = %s",
        looks[1],
        voices[0],
        mochi.id,
        spawn_id,
    )
    shown = api.get(f"/spawn/genials/{spawn_id}", sam.token)
    assert shown["status"] == "spawned"
    assert [look["id"] for look in shown["looks"]] == [looks[1]]  # only the picked
    assert [voice["id"] for voice in shown["voices"]] == [voices[0]]
    genial = shown["genial"]
    assert genial["handle"] == "mochi_tea" and genial["origin"] == "spawned"
    assert (genial["spawned_by"] or {}).get("username") == name


def test_a_link_works_only_for_its_file_and_for_ten_minutes(
    api: ContractClient,
    world: World,
    media_dir: Path,
    http: TestClient,
    settings: Settings,
) -> None:
    sam = world.spawner("sam")
    spawn_id, _, _ = ready(api, world, media_dir, sam.token)
    url = api.get(f"/spawn/genials/{spawn_id}", sam.token)["looks"][0]["image_url"]
    path = url.removeprefix("http://testserver")
    _, _, _, expires, signature, name = path.split("/")
    assert abs(int(expires) - datetime.now(UTC).timestamp() - 600) < 5
    assert http.get(path).status_code == 200
    assert http.head(path).status_code == 200
    # Another file, another expiry, another signature, or one that has passed: nothing.
    other = next(media_dir.glob("*.mp3")).name
    for bad in (
        f"/media/spawn/{expires}/{signature}/{other}",
        f"/media/spawn/{int(expires) + 1}/{signature}/{name}",
        f"/media/spawn/{expires}/{'A' * len(signature)}/{name}",
        f"/media/spawn/{int(datetime.now(UTC).timestamp()) - 1}/{signature}/{name}",
        f"/media/spawn/{expires}/{signature}/..%2f{name}",
    ):
        assert http.get(bad).status_code == 404
    # The public route never serves it: no post shows it.
    assert http.get(f"/media/{name}").status_code == 404


# --- POST /spawn/genials/{id}/looks ---


def test_try_again_queues_the_looks_again(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, _, _ = ready(api, world, media_dir, sam.token)
    again = api.post(f"/spawn/genials/{spawn_id}/looks", sam.token, status=202)
    assert (again["status"], again["step"]) == ("creating", "queued")
    assert again["looks"] == [] and again["tries_used"] == 1
    assert row(world, spawn_id, "queued_phase", "phase_seq", "expires_at") == (
        "looks",
        1,
        None,
    )
    # It is creating now, so asking again is too early.
    problem = api.post(f"/spawn/genials/{spawn_id}/looks", sam.token, status=409)
    assert problem["code"] == "spawn_not_ready"


def test_three_sets_in_all(api: ContractClient, world: World, media_dir: Path) -> None:
    sam = world.spawner("sam")
    spawn_id, _, _ = ready(api, world, media_dir, sam.token)
    world.sql("UPDATE platform.spawns SET tries_used = 3 WHERE id = %s", spawn_id)
    problem = api.post(f"/spawn/genials/{spawn_id}/looks", sam.token, status=409)
    assert problem["code"] == "no_tries_left"


def test_try_again_after_expiry_and_for_a_stranger(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam, ana = world.spawner("sam"), world.spawner("ana")
    spawn_id, _, _ = ready(api, world, media_dir, sam.token)
    api.post(f"/spawn/genials/{spawn_id}/looks", ana.token, status=404)
    looks_ready(world, spawn_id, hours=-1)  # its 72 hours have gone
    problem = api.post(f"/spawn/genials/{spawn_id}/looks", sam.token, status=409)
    assert problem["code"] == "spawn_expired"


# --- POST /spawn/genials/{id}/voices ---


def test_new_voices_queue_the_voices_phase_and_keep_the_looks_tries(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks, _ = ready(api, world, media_dir, sam.token)
    before = api.get(f"/spawn/genials/{spawn_id}", sam.token)
    assert (before["new_voices_left"], len(before["looks"])) == (2, len(looks))
    again = api.post(f"/spawn/genials/{spawn_id}/voices", sam.token, status=202)
    assert (again["status"], again["step"]) == ("creating", "queued")
    assert again["voices"] == [] and again["new_voices_left"] == 1
    assert again["tries_used"] == before["tries_used"]  # the looks' tries are not used
    assert row(world, spawn_id, "queued_phase", "phase_seq", "expires_at") == (
        "voices",
        1,
        None,
    )
    # It is creating now, so asking again is too early.
    problem = api.post(f"/spawn/genials/{spawn_id}/voices", sam.token, status=409)
    assert problem["code"] == "spawn_not_ready"


def test_two_new_sets_of_voices_in_all(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, _, _ = ready(api, world, media_dir, sam.token)
    world.sql("UPDATE platform.spawns SET voice_tries_left = 0 WHERE id = %s", spawn_id)
    problem = api.post(f"/spawn/genials/{spawn_id}/voices", sam.token, status=409)
    assert problem["code"] == "no_tries_left"
    seen = api.get(f"/spawn/genials/{spawn_id}", sam.token)
    assert seen["new_voices_left"] == 0


def test_new_voices_after_expiry_and_for_a_stranger(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam, ana = world.spawner("sam"), world.spawner("ana")
    spawn_id, _, _ = ready(api, world, media_dir, sam.token)
    api.post(f"/spawn/genials/{spawn_id}/voices", ana.token, status=404)
    looks_ready(world, spawn_id, hours=-1)  # its 72 hours have gone
    problem = api.post(f"/spawn/genials/{spawn_id}/voices", sam.token, status=409)
    assert problem["code"] == "spawn_expired"


# --- PUT /spawn/genials/{id}/choice ---


def test_the_pick_approves_the_voice_and_queues_the_finish(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks, voices = ready(api, world, media_dir, sam.token)
    picked = api.put(
        f"/spawn/genials/{spawn_id}/choice",
        sam.token,
        json={"look_id": looks[1], "voice_id": voices[2]},
    )
    assert (picked["status"], picked["step"], picked["ticket"]) == (
        "spawning",
        "queued",
        "consumed",
    )
    assert (picked["chosen_look_id"], picked["chosen_voice_id"]) == (
        looks[1],
        voices[2],
    )
    assert picked["expires_at"] is None
    assert [look["id"] for look in picked["looks"]] == [looks[1]]
    assert [voice["id"] for voice in picked["voices"]] == [voices[2]]
    assert row(world, spawn_id, "queued_phase", "phase_seq") == ("finish", 1)
    # The approval is for this exact sample, and the person who heard it.
    [(user, provider, sha, used)] = world.sql(
        "SELECT user_id, provider, clip_sha256, call_id FROM platform.spawn_approvals "
        "WHERE spawn_id = %s",
        spawn_id,
    )
    assert (user, provider, sha, used) == (sam.id, "fal", f"{3:064x}", None)
    assert world.count("spawn_ticket_events", "state = 'consumed'") == 1


def test_the_same_pick_twice_is_the_same_answer(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks, voices = ready(api, world, media_dir, sam.token)
    pick = {"look_id": looks[0], "voice_id": voices[0]}
    first = api.put(f"/spawn/genials/{spawn_id}/choice", sam.token, json=pick)
    second = api.put(f"/spawn/genials/{spawn_id}/choice", sam.token, json=pick)
    assert second == first | {"looks": second["looks"], "voices": second["voices"]}
    assert row(world, spawn_id, "phase_seq") == (1,)  # queued once
    assert world.count("spawn_approvals") == 1
    other = {"look_id": looks[1], "voice_id": voices[0]}
    problem = api.put(
        f"/spawn/genials/{spawn_id}/choice", sam.token, json=other, status=409
    )
    assert problem["code"] == "spawn_not_ready"


def test_two_taps_at_once_pick_once(
    http: TestClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    api = ContractClient(http)
    spawn_id, looks, voices = ready(api, world, media_dir, sam.token)
    barrier = Barrier(3)

    def tap(_: int) -> int:
        barrier.wait()
        response = http.put(
            f"/v0/spawn/genials/{spawn_id}/choice",
            headers={"Authorization": f"Bearer {sam.token}"},
            json={"look_id": looks[0], "voice_id": voices[0]},
        )
        return int(response.status_code)

    with ThreadPoolExecutor(3) as pool:
        assert list(pool.map(tap, range(3))) == [200, 200, 200]
    assert row(world, spawn_id, "phase_seq") == (1,)
    assert world.count("spawn_approvals") == 1
    assert world.count("spawn_ticket_events", "state = 'consumed'") == 1


def test_a_pick_that_is_not_on_offer_is_a_422(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks, voices = ready(api, world, media_dir, sam.token)
    problem = api.put(
        f"/spawn/genials/{spawn_id}/choice",
        sam.token,
        json={"look_id": str(uuid4()), "voice_id": voices[0]},
        status=422,
    )
    assert [e["pointer"] for e in problem["errors"]] == ["/look_id"]
    problem = api.put(
        f"/spawn/genials/{spawn_id}/choice",
        sam.token,
        json={"look_id": looks[0], "voice_id": str(uuid4())},
        status=422,
    )
    assert [e["pointer"] for e in problem["errors"]] == ["/voice_id"]
    assert row(world, spawn_id, "status", "ticket") == ("looks_ready", "held")


def test_a_pick_too_soon_too_late_or_by_a_stranger(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam, ana = world.spawner("sam"), world.spawner("ana")
    spawn_id = spawn(api, sam.token)["id"]
    looks, voices = candidates(world, media_dir, spawn_id)
    pick = {"look_id": looks[0], "voice_id": voices[0]}
    path = f"/spawn/genials/{spawn_id}/choice"
    # Still being made.
    assert api.put(path, sam.token, json=pick, status=409)["code"] == "spawn_not_ready"
    looks_ready(world, spawn_id)
    api.put(path, ana.token, json=pick, status=404)
    api.put(path, world.device(), json=pick, status=403)
    # Past its 72 hours, before the reaper has moved it, and after it has.
    looks_ready(world, spawn_id, hours=-1)
    assert api.put(path, sam.token, json=pick, status=409)["code"] == "spawn_expired"
    world.sql(
        "UPDATE platform.spawns SET status = 'expired', step = NULL, expires_at = NULL, "
        "ticket = 'released' WHERE id = %s",
        spawn_id,
    )
    assert api.put(path, sam.token, json=pick, status=409)["code"] == "spawn_expired"
    assert world.count("spawn_approvals") == 0


# --- Erasing the account ---


def test_erasing_the_account_ends_its_spawn(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam, ana = world.spawner("sam"), world.spawner("ana")
    spawn_id, _, _ = ready(api, world, media_dir, sam.token)
    kept = spawn(api, ana.token)["id"]
    api.delete("/me", sam.token, status=202)
    # The rows are gone, with their looks, voices and attempts: the agents' workers check
    # the spawn before every paid call and before the import, and stop.
    assert world.sql("SELECT 1 FROM platform.spawns WHERE id = %s", spawn_id) == []
    for table in ("spawn_looks", "spawn_voices", "spawn_ticket_events"):
        assert world.count(table, "spawn_id = %s", spawn_id) == 0
    assert world.count("spawn_attempts", "user_id = %s", sam.id) == 0
    # Someone else's is untouched.
    assert api.get(f"/spawn/genials/{kept}", ana.token)["id"] == kept


# --- A voice from a clip (ADR 0051) ---


def clip_spawn(
    api: ContractClient, world: World, media_dir: Path, token: str
) -> tuple[str, list[str]]:
    """Looks ready, waiting for the look to be picked: as the worker leaves it."""
    spawn_id = spawn(api, token)["id"]
    looks, _ = candidates(world, media_dir, spawn_id, voices=0)
    world.sql("UPDATE platform.spawns SET voice_kind = 'clip' WHERE id = %s", spawn_id)
    looks_ready(world, spawn_id)
    return spawn_id, looks


def clip(
    world: World,
    media_dir: Path,
    spawn_id: str,
    position: int,
    *,
    keepable: bool = True,
) -> str:
    """One clip the worker made, and the spawn back to `looks_ready`."""
    audio, video, voice_id = f"{uuid4()}.mp3", f"{uuid4()}.mp4", str(uuid4())
    (media_dir / audio).write_bytes(b"voice")
    (media_dir / video).write_bytes(b"clip")
    world.sql(
        "INSERT INTO platform.spawn_voices (id, spawn_id, position, model, media_uri, "
        "seconds, clip_sha256, video_uri, keepable) "
        "VALUES (%s, %s, %s, 'kling', %s, %s, %s, %s, %s)",
        voice_id,
        spawn_id,
        position,
        f"media://{audio}",
        5.6 if keepable else 3.2,
        f"{position:064x}",
        f"media://{video}",
        keepable,
    )
    looks_ready(world, spawn_id)
    return voice_id


def pick_look(
    api: ContractClient, token: str, spawn_id: str, look_id: str, status: int = 202
) -> dict[str, Any]:
    response = api.put(
        f"/spawn/genials/{spawn_id}/look",
        token=token,
        json={"look_id": look_id},
    )
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


def test_picking_the_look_queues_the_first_clip(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks = clip_spawn(api, world, media_dir, sam.token)

    made = pick_look(api, sam.token, spawn_id, looks[1])

    assert (made["voice_kind"], made["status"]) == ("clip", "creating")
    assert made["chosen_look_id"] == looks[1]
    assert made["new_voices_left"] == 2  # the first clip isn't a new voice
    assert row(world, spawn_id, "queued_phase, phase_seq") == ("voices", 1)
    pick_look(api, sam.token, spawn_id, looks[1], status=200)  # a double tap
    assert row(world, spawn_id, "phase_seq") == (1,)  # queued once
    assert (
        pick_look(api, sam.token, spawn_id, looks[0], status=409)["code"]
        == "spawn_not_ready"
    )


def test_a_clip_is_kept_and_its_audio_approved(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks = clip_spawn(api, world, media_dir, sam.token)
    pick_look(api, sam.token, spawn_id, looks[0])
    voice = clip(world, media_dir, spawn_id, 1)

    ready_view = api.get(f"/spawn/genials/{spawn_id}", token=sam.token).json()
    assert [look["id"] for look in ready_view["looks"]] == [looks[0]]
    [offered] = ready_view["voices"]
    assert offered["keepable"] is True and offered["video_url"]
    assert offered["audio_url"] != offered["video_url"]

    chosen = api.put(
        f"/spawn/genials/{spawn_id}/choice",
        token=sam.token,
        json={"look_id": looks[0], "voice_id": voice},
    )
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["status"] == "spawning"
    [(sha,)] = world.sql("SELECT clip_sha256 FROM platform.spawn_approvals")
    assert sha == f"{1:064x}"


def test_a_clip_with_too_little_speech_is_shown_but_never_kept(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks = clip_spawn(api, world, media_dir, sam.token)
    pick_look(api, sam.token, spawn_id, looks[0])
    short = clip(world, media_dir, spawn_id, 1, keepable=False)

    [offered] = api.get(f"/spawn/genials/{spawn_id}", token=sam.token).json()["voices"]
    assert offered["keepable"] is False
    refused = api.put(
        f"/spawn/genials/{spawn_id}/choice",
        token=sam.token,
        json={"look_id": looks[0], "voice_id": short},
    )
    assert refused.status_code == 422
    assert world.count("spawn_approvals") == 0


def test_two_new_clips_and_the_earlier_ones_stay(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks = clip_spawn(api, world, media_dir, sam.token)
    url = f"/spawn/genials/{spawn_id}"
    early = api.post(f"{url}/voices", token=sam.token)
    assert early.status_code == 409  # no look yet, so no clip to replace
    pick_look(api, sam.token, spawn_id, looks[0])
    first = clip(world, media_dir, spawn_id, 1)

    for position in (2, 3):
        assert api.post(f"{url}/voices", token=sam.token).status_code == 202
        clip(world, media_dir, spawn_id, position)

    seen = api.get(url, token=sam.token).json()
    assert next(v["id"] for v in seen["voices"]) == first
    assert len(seen["voices"]) == 3 and seen["new_voices_left"] == 0
    assert api.post(f"{url}/voices", token=sam.token).status_code == 409
    # The look is final once clips are made from it.
    assert api.post(f"{url}/looks", token=sam.token).status_code == 409


def test_a_samples_spawn_has_no_look_only_pick(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.spawner("sam")
    spawn_id, looks, _ = ready(api, world, media_dir, sam.token)
    assert (
        api.get(f"/spawn/genials/{spawn_id}", token=sam.token).json()["voice_kind"]
        == "samples"
    )
    assert (
        pick_look(api, sam.token, spawn_id, looks[0], status=409)["code"]
        == "spawn_not_ready"
    )
