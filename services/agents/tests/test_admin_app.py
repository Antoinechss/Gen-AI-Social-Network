"""Admin review app over fake store and signaller: auth, decisions, pages."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from genai_social.admin.__main__ import EXIT_BAD_SETTING, EXIT_NO_TOKEN, main
from genai_social.admin.app import COOKIE, SECURITY_HEADERS, create_app
from genai_social.admin.costs import Caps, CostReport
from genai_social.admin.signals import SignalFailed
from genai_social.admin.store import Decision, QueueItem
from genai_social.agents.reasoning.ports import WorkflowRef
from genai_social.agents.schemas.drafting import (
    PostCritique,
    SourcedNotes,
    SourceQuote,
)
from genai_social.agents.schemas.loop import CritiqueResult
from genai_social.agents.workflows.models import ReviewDecision
from genai_social.media.s3 import StorageUnavailable
from genai_social.media.storage import LocalMediaStorage
from tests.factories import VOICE
from tests.helpers import NOTES, PAGE_URL, QUOTE, media_critique, spec, text_critique

TOKEN = "s3cret-admin-token"
SUBMITTED = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
NOW = SUBMITTED + timedelta(hours=1)
RUN = WorkflowRef("post-mira_moss-2026-11-27T09:00:00Z", "run-1")


def item(**overrides: Any) -> QueueItem:
    base = QueueItem(
        post_id=uuid4(),
        handle="mira_moss",
        format="image",
        media_uri="https://media.example/1.png",
        caption="Tiny ferns <script>alert(1)</script>",
        hashtags=("#ferns", "#propagation"),
        rationale="Propagation posts get saved the most.",
        critique=CritiqueResult.model_validate(
            {
                "passed": True,
                "scores": {"quality": 0.81, "persona_fit": 0.9, "plan_adherence": 0.75},
                "issues": ["slightly dark lighting"],
                "action": "publish",
            }
        ),
        submitted_at=SUBMITTED,
        workflow=RUN,
    )
    return replace(base, **overrides)


class FakeStore:
    def __init__(self, *items: QueueItem, history: Sequence[Decision] = ()) -> None:
        self.items = {i.post_id: i for i in items}
        self.decisions = list(history)

    async def queue(self) -> Sequence[QueueItem]:
        return sorted(self.items.values(), key=lambda i: i.submitted_at)

    async def pending(self, post_id: UUID) -> QueueItem | None:
        return self.items.get(post_id)

    async def history(self, limit: int = 50) -> Sequence[Decision]:
        return self.decisions[:limit]


class FakeSignaller:
    def __init__(self, fail: str | None = None) -> None:
        self.sent: list[tuple[WorkflowRef, ReviewDecision]] = []
        self.fail = fail

    async def send(self, workflow: WorkflowRef, decision: ReviewDecision) -> None:
        if self.fail:
            raise SignalFailed(self.fail)
        self.sent.append((workflow, decision))


CAPS = Caps(Decimal("1.5"), Decimal(5), Decimal(1))


class NoCosts:
    async def report(self, now: datetime, *, demo: bool) -> CostReport:
        raise AssertionError("not used here (see test_admin_costs.py)")

    async def export(self, now: datetime, *, demo: bool) -> str:
        raise AssertionError("not used here (see test_admin_costs.py)")


def client(
    store: FakeStore, signaller: FakeSignaller, *, logged_in: bool = True
) -> TestClient:
    app = create_app(
        token=TOKEN,
        store=store,
        signaller=signaller,
        costs=NoCosts(),
        caps=CAPS,
        clock=lambda: NOW,
    )
    http = TestClient(app, follow_redirects=False)
    if logged_in:
        http.headers["Authorization"] = f"Bearer {TOKEN}"
    return http


HTMX = {"HX-Request": "true"}


# --- Token ---


def test_app_and_cli_refuse_to_start_without_a_token(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(ValueError, match="GENAI_ADMIN_TOKEN"):
        create_app(
            token="  ",
            store=FakeStore(),
            signaller=FakeSignaller(),
            costs=NoCosts(),
            caps=CAPS,
        )

    monkeypatch.chdir(tmp_path)  # no stray .env
    monkeypatch.delenv("GENAI_ADMIN_TOKEN", raising=False)
    assert main([]) == EXIT_NO_TOKEN
    assert "refusing to start: GENAI_ADMIN_TOKEN is not set" in capsys.readouterr().err


@pytest.mark.parametrize(
    "endpoint",
    [
        "r2.cloudflarestorage.com",  # no scheme
        "https://",
        "ftp://files.example.com",
        "https://key:secret@abc.r2.cloudflarestorage.com",
        "http://host:99999",
        "not a url",
    ],
)
def test_a_bad_s3_endpoint_is_named_and_is_not_blamed_on_the_token(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    endpoint: str,
) -> None:
    monkeypatch.chdir(tmp_path)  # no stray .env
    monkeypatch.setenv("GENAI_ADMIN_TOKEN", "a" * 40)  # the token is fine
    monkeypatch.setenv("GENAI_MEDIA_STORAGE", "s3")
    monkeypatch.setenv("GENAI_S3_ENDPOINT", endpoint)
    assert main([]) == EXIT_BAD_SETTING
    err = capsys.readouterr().err
    assert "refusing to start: GENAI_S3_ENDPOINT must be an http(s) address" in err
    assert "GENAI_ADMIN_TOKEN" not in err
    assert "secret" not in err and "99999" not in err  # never the value


def test_another_bad_value_is_not_blamed_on_the_token_either(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import genai_social.admin.__main__ as admin_main

    def broken(settings: object) -> None:
        raise ValueError("Invalid endpoint: https://key:hunter2@host")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(admin_main, "build_app", broken)
    assert main([]) == EXIT_BAD_SETTING
    err = capsys.readouterr().err
    assert "ValueError" in err and "GENAI_ADMIN_TOKEN" not in err
    assert "hunter2" not in err  # only the type of the error is printed


def test_a_good_s3_endpoint_passes_the_check() -> None:
    from genai_social.settings import Settings

    for endpoint in (
        "http://127.0.0.1:8333",
        "https://abc123.r2.cloudflarestorage.com",
        "https://abc123.eu.r2.cloudflarestorage.com",
    ):
        Settings(s3_endpoint=endpoint).check_s3_endpoint()


def test_pages_redirect_to_login_and_actions_need_the_token() -> None:
    target = item()
    signaller = FakeSignaller()
    anonymous = client(FakeStore(target), signaller, logged_in=False)

    for page in ("/", "/history"):
        response = anonymous.get(page)
        assert (response.status_code, response.headers["location"]) == (303, "/login")
    assert anonymous.post(f"/posts/{target.post_id}/approve").status_code == 401
    wrong = {"Authorization": "Bearer not-the-token"}
    assert (
        anonymous.post(f"/posts/{target.post_id}/approve", headers=wrong).status_code
        == 401
    )
    assert (
        anonymous.post(
            f"/posts/{target.post_id}/reject", data={"reason": "no"}, headers=wrong
        ).status_code
        == 401
    )
    assert signaller.sent == []


def test_login_sets_an_httponly_strict_cookie() -> None:
    http = client(FakeStore(item()), FakeSignaller(), logged_in=False)

    assert http.post("/login", data={"token": "nope"}).status_code == 401
    response = http.post("/login", data={"token": TOKEN})
    assert (response.status_code, response.headers["location"]) == (303, "/")
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert http.cookies[COOKIE] == TOKEN
    assert http.get("/").status_code == 200  # the browser flow: cookie, no header


# --- Queue ---


def test_queue_shows_everything_needed_to_decide() -> None:
    video = item(format="video", media_uri="https://media.example/2.mp4")
    offline = item(
        media_uri="fake://media/3.png", submitted_at=SUBMITTED - timedelta(hours=70)
    )
    page = client(FakeStore(item(), video, offline), FakeSignaller()).get("/")

    assert page.status_code == 200
    html = page.text
    assert "3 pending" in html
    for expected in (
        "@mira_moss",
        "#ferns",
        "Propagation posts get saved the most.",
        "quality 0.81",
        "persona fit 0.90",
        "plan adherence 0.75",
        "slightly dark lighting",
        "71h 00m left",  # 72h window, submitted 1h ago
        '<img src="https://media.example/1.png"',
        '<video src="https://media.example/2.mp4"',
        "No preview (image)",
        "fake://media/3.png",
    ):
        assert expected in html, expected
    assert html.index("fake://media/3.png") < html.index(
        "media.example/1.png"
    )  # oldest first
    assert "embodied" not in html  # every persona is a human character (ADR 0028)
    assert "<script>alert(1)</script>" not in html  # LLM text is escaped
    assert "&lt;script&gt;" in html
    for header, value in SECURITY_HEADERS.items():
        assert page.headers[header] == value


# --- Decisions ---


def test_approve_sends_the_review_signal_to_the_recorded_run() -> None:
    target = item()
    signaller = FakeSignaller()

    response = client(FakeStore(target), signaller).post(
        f"/posts/{target.post_id}/approve", headers=HTMX
    )

    assert response.status_code == 200
    assert signaller.sent == [(RUN, ReviewDecision(decision="approved", reason=None))]
    assert "Approved" in response.text and "<html" not in response.text  # fragment


def test_reject_sends_the_trimmed_reason() -> None:
    target = item()
    signaller = FakeSignaller()

    response = client(FakeStore(target), signaller).post(
        f"/posts/{target.post_id}/reject", data={"reason": "  off-brand colours "}
    )

    assert response.status_code == 200
    assert signaller.sent == [
        (RUN, ReviewDecision(decision="rejected", reason="off-brand colours"))
    ]


@pytest.mark.parametrize("form", [{}, {"reason": ""}, {"reason": "   "}])
def test_reject_without_a_reason_is_refused(form: dict[str, str]) -> None:
    target = item()
    signaller = FakeSignaller()

    response = client(FakeStore(target), signaller).post(
        f"/posts/{target.post_id}/reject", data=form, headers=HTMX
    )

    assert response.status_code == 422
    assert signaller.sent == []
    assert "A reason is required to reject a post." in response.text
    assert f'id="post-{target.post_id}"' in response.text  # card kept, form intact


def test_decisions_that_cannot_be_delivered_are_reported() -> None:
    legacy = item(workflow=None)
    finished = item()
    store = FakeStore(legacy, finished)

    gone = client(store, FakeSignaller()).post(f"/posts/{uuid4()}/approve")
    assert gone.status_code == 404 and "no longer pending" in gone.text

    no_run = client(store, FakeSignaller()).post(f"/posts/{legacy.post_id}/approve")
    assert no_run.status_code == 409 and "No workflow run was recorded" in no_run.text

    failing = FakeSignaller(fail="workflow execution already completed")
    failed = client(store, failing).post(f"/posts/{finished.post_id}/approve")
    assert failed.status_code == 409 and "already completed" in failed.text


# --- History ---


def test_history_lists_decisions_with_reasons() -> None:
    decisions = [
        Decision(uuid4(), "studio_hands", "Glaze test", "rejected", "off-brand", NOW),
        Decision(uuid4(), "fact_orbit", "Venus fact", "approved", None, SUBMITTED),
    ]
    html = client(FakeStore(history=decisions), FakeSignaller()).get("/history").text

    assert "Last 2 decisions" in html
    assert html.index("@studio_hands") < html.index("@fact_orbit")
    assert "off-brand" in html and "Approved" in html


# --- Critiques from before and after the media ---


def test_posts_show_what_was_critiqued_and_what_could_not_be() -> None:
    text = text_critique()
    unseen = client(
        FakeStore(item(critique=PostCritique(text=text))), FakeSignaller()
    ).get("/")
    assert "persona fit 0.90" in unseen.text
    assert "couldn't be viewed" in unseen.text
    assert "Media critique" not in unseen.text

    critique = PostCritique(text=text, media=media_critique())
    seen = client(FakeStore(item(critique=critique)), FakeSignaller()).get("/")
    assert "quality 0.70" in seen.text and "spec adherence 0.60" in seen.text
    assert "couldn't be viewed" not in seen.text

    older = client(FakeStore(item()), FakeSignaller()).get("/")
    assert "quality 0.81" in older.text


# --- Narration, generation prompt and sources ---


def card(**overrides: Any) -> str:
    return client(FakeStore(item(**overrides)), FakeSignaller()).get("/").text


def test_posts_show_their_narration_prompt_and_sources() -> None:
    html = card(
        spec=spec(
            prompt="A bowl of lentils",
            negative_prompt="no logos",
            voice=VOICE,
            narration_script="Lentils <b>rock</b>.",
        ),
        sources=NOTES,
    )
    assert "Lentils &lt;b&gt;rock&lt;/b&gt;." in html
    assert "A bowl of lentils" in html and "no logos" in html
    assert QUOTE in html
    assert f'<a href="{PAGE_URL}" target="_blank" rel="noopener noreferrer">' in html
    assert "not recorded for this post" not in html


def test_posts_without_narration_or_sources_say_so() -> None:
    html = card(spec=spec(audio="ambient", voice=None, narration_script=None))
    assert "</strong> none (only music or ambient sounds)" in html
    assert "none (not written from fetched pages)" in html
    assert "Negative prompt" not in html


def test_posts_from_before_specs_were_recorded_say_so() -> None:
    html = card()
    assert "not recorded for this post" in html
    assert "Generation prompt:" not in html


def test_sources_are_escaped_and_only_link_to_https_pages() -> None:
    quote = "<script>alert('a quote from a web page')</script>"
    sources = SourcedNotes(quotes=(SourceQuote(quote=quote, url="javascript:x"),))
    html = card(spec=spec(), sources=sources)
    assert "<script>alert" not in html
    assert "javascript:x" in html and 'href="javascript:' not in html


# --- Layout ---


def test_cards_show_media_then_caption_then_closed_details_then_the_decision() -> None:
    html = card(spec=spec(), sources=NOTES)
    order = [
        html.index(part)
        for part in (
            '<div class="media">',
            '<div class="caption">',
            "<summary>Narration, prompt and sources",
            "<summary>Rationale and critique",
            '<div class="actions">',
        )
    ]
    assert order == sorted(order)
    assert "<details open" not in html
    # The decision isn't inside anything that can be closed.
    assert html.rindex("</details>") < html.index("/approve")
    text = " ".join(html.split())
    assert '<span class="muted">1 quote</span>' in text
    assert '<span class="muted">1 issue</span>' in text


def test_decisions_are_shown_in_words_and_colour() -> None:
    decisions = [
        Decision(uuid4(), "a", "One", "approved", None, NOW),
        Decision(uuid4(), "b", "Two", "rejected", "off-brand", NOW),
    ]
    html = client(FakeStore(history=decisions), FakeSignaller()).get("/history").text
    assert '<span class="state ok">Approved</span>' in html
    assert '<span class="state reached">Rejected</span>' in html
    assert '<a href="/history" aria-current="page">History</a>' in html


def test_every_page_has_the_same_light_style() -> None:
    http = client(FakeStore(item()), FakeSignaller())
    for path in ("/", "/history", "/login"):
        html = http.get(path).text
        assert "color-scheme: light;" in html and "prefers-color-scheme" not in html
        assert "gradient(" not in html  # only on the budget gauges


# --- Addresses ---


def test_the_queue_has_its_own_address_for_the_costs_hostname() -> None:
    admin = client(FakeStore(item()), FakeSignaller())
    assert admin.get("/queue").text == admin.get("/").text
    assert '<a href="/queue">Review queue</a>' in admin.get("/history").text
    current = '<a href="/queue" aria-current="page">Review queue</a>'
    assert current in admin.get("/queue").text


def test_the_queue_address_needs_the_token() -> None:
    anonymous = client(FakeStore(item()), FakeSignaller(), logged_in=False)
    response = anonymous.get("/queue")
    assert (response.status_code, response.headers["location"]) == (303, "/login")


# --- Our own media ---


def test_our_media_is_shown_in_the_card_and_needs_the_token(tmp_path: Path) -> None:
    storage = LocalMediaStorage(tmp_path / "media")
    with storage.incoming() as path:
        path.write_bytes(b"0123456789")
        uri = storage.save(path, f"{uuid4()}.mp4")
    url = f"/media/{uri.removeprefix('media://')}"
    assert f'<video src="{url}"' in card(format="video", media_uri=uri)

    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=NoCosts(),
        caps=CAPS,
        media=storage,
    )
    http = TestClient(app, follow_redirects=False)
    assert http.get(url).status_code == 303
    auth = {"Authorization": f"Bearer {TOKEN}"}
    whole = http.get(url, headers=auth)
    assert (whole.status_code, whole.content) == (200, b"0123456789")
    assert whole.headers["content-type"] == "video/mp4"
    assert whole.headers["x-content-type-options"] == "nosniff"
    part = http.get(url, headers=auth | {"Range": "bytes=2-4"})
    assert (part.status_code, part.content) == (206, b"234")
    for other in (f"{uuid4()}.mp4", "..%2Fsecret.mp4", "secret.mp4"):
        assert http.get(f"/media/{other}", headers=auth).status_code == 404
    without = client(FakeStore(), FakeSignaller())
    assert without.get(url).status_code == 404


def test_storage_that_is_down_is_not_a_missing_file(tmp_path: Path) -> None:
    class Down(LocalMediaStorage):
        def path(self, uri: str) -> Path:
            raise StorageUnavailable("object storage failed")

    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=NoCosts(),
        caps=CAPS,
        media=Down(tmp_path),
    )
    auth = {"Authorization": f"Bearer {TOKEN}"}
    response = TestClient(app).get(f"/media/{uuid4()}.mp4", headers=auth)
    assert response.status_code == 503


def test_the_card_shows_the_alt_texts_that_would_be_published() -> None:
    html = " ".join(
        card(format="image", image_alts=("A cup of coffee.", "<b>A stall</b>")).split()
    )
    assert "published as alt text" in html and "1. A cup of coffee." in html
    assert "2. &lt;b&gt;A stall&lt;/b&gt;" in html
    assert "published as alt text" not in card()
