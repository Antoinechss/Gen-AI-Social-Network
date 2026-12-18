"""The admin app: review queue, approve/reject, history, costs. Local use only.

Auth is one admin token: sent once to /login, then kept in an HttpOnly,
SameSite=Strict cookie (which also blocks cross-site form posts); API clients can
send `Authorization: Bearer <token>` instead.

Forms work without JavaScript; HTMX (pinned with an integrity hash) swaps the
post's card in place instead of reloading the page.
"""

import asyncio
import logging
import secrets
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from genai_social.admin import agents as agent_pages
from genai_social.admin.agents import AgentError, AgentStore, Deletable, NoSuchAgent
from genai_social.admin.charts import daily_bars
from genai_social.admin.costs import DAYS, Caps, CostStore, spending
from genai_social.admin.engine import EngineStore
from genai_social.admin.graph import DASHES, GraphStore
from genai_social.admin.moderation import (
    LABELS,
    MAX_REASON_CHARS,
    Action,
    ModerationError,
    ModerationStore,
    ReasonRequired,
    TargetType,
)
from genai_social.admin.places import PlaceReview, StatusChanged
from genai_social.admin.signals import ReviewSignaller, ScheduleSwitch, SignalFailed
from genai_social.admin.spawner_codes import SpawnerStore
from genai_social.admin.spawns import MAX_REASON, SpawnAdmin
from genai_social.admin.stats import StatsStore, line_chart
from genai_social.admin.store import ReviewStore
from genai_social.admin.takedown import Takedowns
from genai_social.admin.today import TodayStore, alerts
from genai_social.admin.upcoming import (
    ComingUp,
    PostSchedules,
    SchedulesUnavailable,
    UpcomingStore,
    coming_up,
)
from genai_social.admin.usage import UsageStore
from genai_social.admin.usage import line_chart as usage_chart
from genai_social.admin.users import PAGE as USERS_PAGE
from genai_social.admin.users import UserStore
from genai_social.agents.workflows.models import ReviewDecision
from genai_social.generation.jobs import GenerationStore, needs_a_look
from genai_social.llm.budget import CATEGORIES
from genai_social.media.s3 import StorageUnavailable
from genai_social.media.storage import (
    MEDIA_TYPES,
    SCHEME,
    MediaStorage,
    NotOurMedia,
)

COOKIE = "genai_admin_token"
TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")
HTMX_URL = "https://unpkg.com/htmx.org@2.0.4/dist/htmx.min.js"
HTMX_INTEGRITY = (
    "sha384-HGfztofotfshcF7+8n44JQL2oJmowVChPTg48S+jvZoztPfvwD79OC/LTtG6dMp+"
)
SECURITY_HEADERS = {
    # Captions and rationales are LLM-written: escaped by Jinja2, and no inline
    # or third-party script runs except the pinned HTMX.
    "Content-Security-Policy": (
        "default-src 'self'; script-src https://unpkg.com; "
        "style-src 'self' 'unsafe-inline'; img-src * data:; media-src *; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

Clock = Callable[[], datetime]


class NotAuthenticated(Exception):
    def __init__(self, page: bool) -> None:
        self.page = page


def _utcnow() -> datetime:
    return datetime.now(UTC)


def time_left(delta: timedelta) -> str:
    if delta <= timedelta(0):
        return "expired"
    hours, rest = divmod(int(delta.total_seconds()), 3600)
    return f"{hours}h {rest // 60:02d}m left"


def _exact(symbol: str, amount: Decimal | None) -> str:
    """Cents from 1, and enough decimals below for costs that are often tiny."""
    if amount is None:
        return "–"
    if amount >= 1 or amount == 0:
        return f"{symbol}{amount:,.2f}"
    small = amount < Decimal("0.0001")
    return f"<{symbol}0.0001" if small else f"{symbol}{amount:.4f}"


def usd(amount: Decimal | None) -> str:
    """Only for tooltips: pages are in euros."""
    return _exact("$", amount)


def eur_exact(amount: Decimal | None) -> str:
    return _exact("€", amount)


def eur(amount: Decimal | None) -> str:
    """In cents, which is enough for the main view."""
    if amount is None:
        return "–"
    return "<€0.01" if 0 < amount < Decimal("0.01") else f"€{amount:,.2f}"


def percent(share: Decimal | None) -> str:
    return "–" if share is None else f"{share:.1%}"


logger = logging.getLogger(__name__)


def utc(at: datetime) -> str:
    return f"{at.astimezone(UTC):%Y-%m-%d %H:%M}"


TEMPLATES.env.filters |= {
    "time_left": time_left,
    "usd": usd,
    "eur": eur,
    "eur_exact": eur_exact,
    "percent": percent,
    "utc": utc,
}


def create_app(
    *,
    token: str,
    store: ReviewStore,
    signaller: ReviewSignaller,
    costs: CostStore,
    caps: Caps,
    today: TodayStore | None = None,
    places: PlaceReview | None = None,
    upcoming: UpcomingStore | None = None,
    post_schedules: PostSchedules | None = None,
    spawner_codes: SpawnerStore | None = None,
    spawns: SpawnAdmin | None = None,
    generation: GenerationStore | None = None,
    stats: StatsStore | None = None,
    users: UserStore | None = None,
    usage: UsageStore | None = None,
    engine: EngineStore | None = None,
    moderation: ModerationStore | None = None,
    agents: AgentStore | None = None,
    schedules: ScheduleSwitch | None = None,
    graphs: GraphStore | None = None,
    takedowns: Takedowns | None = None,
    admin_name: str = "admin",
    inactivity_days: int = 3,
    langfuse_project_url: str | None = None,
    media: MediaStorage | None = None,
    clock: Clock = _utcnow,
) -> FastAPI:
    """`inactivity_days`: the Genials page flags a genial with no post for that long (it only
    flags: pausing is a click). Without `langfuse_project_url`, the Costs page shows trace ids, not links.
    Without `media`, generated media can't be previewed."""
    if not token.strip():
        raise ValueError("an admin token is required (GENAI_ADMIN_TOKEN)")
    expected = token.encode()
    app = FastAPI(title="Genials admin review", docs_url=None, redoc_url=None)

    def authorised(request: Request) -> bool:
        supplied = request.cookies.get(COOKIE)
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            supplied = header[len("bearer ") :]
        return supplied is not None and secrets.compare_digest(
            supplied.encode(), expected
        )

    def page_auth(request: Request) -> None:
        if not authorised(request):
            raise NotAuthenticated(page=True)

    def action_auth(request: Request) -> None:
        if not authorised(request):
            raise NotAuthenticated(page=False)

    @app.exception_handler(NotAuthenticated)
    async def not_authenticated(request: Request, exc: NotAuthenticated) -> Response:
        if exc.page:
            return RedirectResponse("/login", status_code=303)
        return Response("admin token required", status_code=401)

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    def render(
        request: Request, name: str, status_code: int = 200, **context: Any
    ) -> Response:
        context |= {
            "htmx_url": HTMX_URL,
            "htmx_integrity": HTMX_INTEGRITY,
            "has_today": today is not None,
            "has_spawner_codes": spawner_codes is not None,
            "has_spawns": spawns is not None,
            "has_generation": generation is not None,
            "has_stats": stats is not None,
            "has_users": users is not None,
            "has_usage": usage is not None,
            "has_engine": engine is not None,
            "has_moderation": moderation is not None,
            "has_agents": agents is not None,
            "has_graph": graphs is not None,
        }
        return TEMPLATES.TemplateResponse(
            request, name, context, status_code=status_code
        )

    def outcome(request: Request, status_code: int, **context: Any) -> Response:
        """A decision's result: the card's replacement for HTMX, a page otherwise."""
        htmx = request.headers.get("hx-request") == "true"
        name = "_outcome.html" if htmx else "outcome.html"
        return render(request, name, status_code, **context)

    # --- Login ---

    @app.get("/login")
    async def login_page(request: Request) -> Response:
        return render(request, "login.html")

    @app.post("/login")
    async def login(request: Request, token: Annotated[str, Form()] = "") -> Response:
        if not secrets.compare_digest(token.encode(), expected):
            return render(request, "login.html", 401, error="Wrong token.")
        response = RedirectResponse(
            "/today" if today is not None else "/", status_code=303
        )
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict")
        return response

    @app.post("/logout")
    async def logout() -> Response:
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(COOKIE)
        return response

    # --- Pages ---

    # The local proxy sends "/" to the Costs page on its Costs address (scripts/Caddyfile),
    # so links use /queue.
    @app.get("/", dependencies=[Depends(page_auth)])
    @app.get("/queue", dependencies=[Depends(page_auth)])
    async def queue(request: Request) -> Response:
        items = await store.queue()
        return render(request, "queue.html", items=items, now=clock())

    async def upcoming_lines(now: datetime) -> list[ComingUp] | None:
        if upcoming is None or post_schedules is None:
            return None
        genials, video_days = await upcoming.planning(now)
        try:
            runs = await post_schedules.read(
                [g.handle for g in genials if not g.spawned]
            )
        except SchedulesUnavailable:
            logger.warning("can't read the post schedules", exc_info=True)
            runs = None
        return coming_up(genials, runs, video_days)

    async def today_view(
        request: Request, status_code: int = 200, error: str | None = None
    ) -> Response:
        if today is None:
            return Response("not available", status_code=404)
        now = clock()
        counts = await today.today(now)
        report = await costs.report(now, demo=False)
        daily = spending(report, caps, now)[0]
        return render(
            request,
            "today.html",
            status_code,
            today=counts,
            alert_list=alerts(counts, daily, now),
            spending=daily,
            rate=caps.usd_to_eur,
            statuses=await places.waiting() if places is not None else None,
            upcoming=await upcoming_lines(now),
            error=error,
        )

    @app.get("/today", dependencies=[Depends(page_auth)])
    async def today_page(request: Request) -> Response:
        """What needs a look, and what happened since midnight UTC (issue #103)."""
        return await today_view(request)

    @app.post("/statuses/{handle}", dependencies=[Depends(action_auth)])
    async def decide_status(
        request: Request,
        handle: str,
        decision: Annotated[Literal["approve", "reject"], Form()],
        version: Annotated[int, Form()],
        text: Annotated[str, Form()],
    ) -> Response:
        """Publish a genial's map line, or drop it."""
        if places is None:
            return Response("not available", status_code=404)
        try:
            await places.decide(handle, version, text, decision == "approve", clock())
        except StatusChanged as exc:
            return await today_view(request, 409, str(exc))
        # A redirect, so that reloading the page never sends the decision again.
        return RedirectResponse("/today", status_code=303)

    async def spawns_view(
        request: Request, status_code: int = 200, error: str | None = None
    ) -> Response:
        if spawns is None:
            return Response("not available", status_code=404)
        return render(
            request,
            "spawns.html",
            status_code,
            overview=await spawns.overview(),
            max_reason=MAX_REASON,
            error=error,
        )

    @app.get("/generation", dependencies=[Depends(page_auth)])
    async def generation_page(request: Request) -> Response:
        """Every paid job of the last week: live (it refreshes), with the failed and stuck ones
        first (docs/decisions/0049)."""
        if generation is None:
            return Response("not available", status_code=404)
        now = clock()
        jobs = await generation.jobs(now, since=now - timedelta(days=7))
        watch = needs_a_look(jobs)
        running = [j for j in jobs if j.status in ("queued", "running") and not j.stuck]
        return render(
            request,
            "generation.html",
            now=now,
            watch=watch,
            running=running,
            recent=jobs[:100],
            total=len(jobs),
        )

    @app.get("/spawns", dependencies=[Depends(page_auth)])
    async def spawns_page(request: Request) -> Response:
        """The kill switch for making genials, and what is being made."""
        return await spawns_view(request)

    @app.post("/spawns/switch", dependencies=[Depends(action_auth)])
    async def spawns_switch(
        request: Request,
        action: Annotated[Literal["on", "off"], Form()],
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        if spawns is None:
            return Response("not available", status_code=404)
        try:
            await spawns.set_switch(action == "on", reason, admin_name)
        except ModerationError as exc:
            return await spawns_view(request, 422, str(exc))
        return RedirectResponse("/spawns", status_code=303)

    async def spawner_codes_view(
        request: Request, status_code: int = 200, error: str | None = None
    ) -> Response:
        if spawner_codes is None:
            return Response("not available", status_code=404)
        return render(
            request,
            "spawner_codes.html",
            status_code,
            codes=await spawner_codes.codes(),
            spawners=await spawner_codes.spawners(),
            error=error,
        )

    @app.get("/spawner-codes", dependencies=[Depends(page_auth)])
    async def spawner_codes_page(request: Request) -> Response:
        """Tester codes and spawners (ADR 0048)."""
        return await spawner_codes_view(request)

    @app.post("/spawner-codes", dependencies=[Depends(action_auth)])
    async def create_spawner_codes(
        request: Request,
        count: Annotated[int, Form()] = 1,
        labels: Annotated[str, Form()] = "",
    ) -> Response:
        if spawner_codes is None:
            return Response("not available", status_code=404)
        lines = [line for line in labels.splitlines() if line.strip()]
        try:
            await spawner_codes.create(
                lines or [None] * max(0, count), admin_name, clock()
            )
        except ModerationError as exc:
            return await spawner_codes_view(request, 422, str(exc))
        return RedirectResponse("/spawner-codes", status_code=303)

    @app.post("/spawner-codes/{code_id}/revoke", dependencies=[Depends(action_auth)])
    async def revoke_spawner_code(request: Request, code_id: UUID) -> Response:
        if spawner_codes is None:
            return Response("not available", status_code=404)
        try:
            await spawner_codes.revoke(code_id, admin_name, clock())
        except ModerationError as exc:
            return await spawner_codes_view(request, 409, str(exc))
        return RedirectResponse("/spawner-codes", status_code=303)

    @app.post("/spawners", dependencies=[Depends(action_auth)])
    async def make_spawner(
        request: Request,
        username: Annotated[str, Form()],
        reason: Annotated[str, Form()],
        extra: Annotated[int, Form()] = 0,
        grant: Annotated[str, Form()] = "",
    ) -> Response:
        """Makes a user a spawner without a code, or (`grant`) gives a spawner more spawns."""
        if spawner_codes is None:
            return Response("not available", status_code=404)
        try:
            if grant:
                await spawner_codes.grant(username, extra, reason, admin_name)
            else:
                await spawner_codes.make_spawner(username, extra, reason, admin_name)
        except ModerationError as exc:
            return await spawner_codes_view(request, 422, str(exc))
        return RedirectResponse("/spawner-codes", status_code=303)

    @app.get("/users", dependencies=[Depends(page_auth)])
    async def users_page(request: Request, q: str = "") -> Response:
        """Who signed up and how they use the app (ADR 0061). Read-only."""
        if users is None:
            return Response("not available", status_code=404)
        found = await users.users(q)
        return render(request, "users.html", users=found, q=q.strip(), page=USERS_PAGE)

    @app.get("/users/{username}", dependencies=[Depends(page_auth)])
    async def user_page(request: Request, username: str) -> Response:
        if users is None:
            return Response("not available", status_code=404)
        found = await users.user(username)
        if found is None:
            return Response("no such user", status_code=404)
        return render(request, "user.html", detail=found)

    @app.get("/app", dependencies=[Depends(page_auth)])
    async def usage_page(request: Request) -> Response:
        """How the app is used: people, sessions, sign-ups and what they watch (ADR 0061)."""
        if usage is None:
            return Response("not available", status_code=404)
        found = await usage.usage(clock())
        days = [d.day for d in found.days]
        return render(
            request,
            "usage.html",
            usage=found,
            people=usage_chart(
                days,
                {
                    "Active people": [d.daily_active for d in found.days],
                    "Active in the last 7 days": [d.weekly_active for d in found.days],
                    "Sign-ups": [d.signups for d in found.days],
                },
            ),
            actions=usage_chart(
                days,
                {
                    "Views": [d.views for d in found.days],
                    "Likes": [d.likes for d in found.days],
                    "Comments": [d.comments for d in found.days],
                    "Shares": [d.shares for d in found.days],
                },
            ),
        )

    @app.get("/engine", dependencies=[Depends(page_auth)])
    async def engine_page(request: Request) -> Response:
        """What each genial did and cost, and the day's total against the budget (ADR 0061)."""
        if engine is None:
            return Response("not available", status_code=404)
        return render(
            request,
            "engine.html",
            engine=await engine.engine(clock()),
            caps=caps,
            rate=caps.usd_to_eur,
        )

    @app.get("/stats", dependencies=[Depends(page_auth)])
    async def stats_page(request: Request) -> Response:
        """Activity, engagement per agent and the alpha's pass criteria (issue #104)."""
        if stats is None:
            return Response("not available", status_code=404)
        found = await stats.stats(clock())
        most = max([1, *(a.likes + a.comments for a in found.agents)])
        return render(
            request,
            "stats.html",
            stats=found,
            chart=line_chart(found.days),
            most=most,
            rate=caps.usd_to_eur,
        )

    async def history_view(
        request: Request,
        status_code: int = 200,
        error: str | None = None,
        failed: UUID | None = None,
    ) -> Response:
        decisions = await store.history()
        taken = (
            await takedowns.statuses([d.post_id for d in decisions])
            if takedowns is not None
            else {}
        )
        return render(
            request,
            "history.html",
            status_code,
            decisions=decisions,
            can_take_down=takedowns is not None,
            taken=taken,
            max_reason=MAX_REASON_CHARS,
            error=error,
            failed=failed,
        )

    @app.get("/history", dependencies=[Depends(page_auth)])
    async def history(request: Request) -> Response:
        return await history_view(request)

    @app.post("/posts/{post_id}/takedown", dependencies=[Depends(action_auth)])
    async def take_down(
        request: Request, post_id: UUID, reason: Annotated[str, Form()] = ""
    ) -> Response:
        """Unpublish a post, or run the clean-up of one taken down again."""
        if takedowns is None:
            return Response("not available", status_code=404)
        try:
            await takedowns.take_down(post_id, reason, admin_name)
        except ReasonRequired as exc:
            return await history_view(request, 422, str(exc), post_id)
        except ModerationError as exc:
            return await history_view(request, 409, str(exc), post_id)
        # The history says how far the clean-up got.
        return RedirectResponse("/history", status_code=303)

    @app.get("/media/{name}", dependencies=[Depends(page_auth)])
    async def media_file(name: str) -> Response:
        """Our copy of a post's media, which nobody can see before it's reviewed."""
        try:
            if media is None:
                raise NotOurMedia(name)
            path = await asyncio.to_thread(media.path, f"{SCHEME}{name}")
        except NotOurMedia:
            return Response("not found", status_code=404)
        except StorageUnavailable:
            return Response("media storage is unavailable", status_code=503)
        # Range requests work, which browsers need for videos.
        return FileResponse(path, media_type=MEDIA_TYPES[path.suffix[1:]])

    # --- Agents (admin/agents.py) ---

    def _agents() -> AgentStore:
        if agents is None:
            raise HTTPException(404, "not available")
        return agents

    async def agent_view(
        request: Request,
        handle: str,
        status_code: int = 200,
        error: str | None = None,
        failed: str | None = None,
        kept: str = "",
    ) -> Response:
        try:
            memory = await _agents().memory(handle)
        except NoSuchAgent:
            return Response("no such agent", status_code=404)
        return render(
            request,
            "agent.html",
            status_code,
            m=memory,
            error=error,
            failed=failed,
            kept=kept,
            max_reason=agent_pages.MAX_REASON_CHARS,
            max_nudge=agent_pages.MAX_NUDGE_CHARS,
            max_sparks=agent_pages.MAX_GRANT_SPARKS,
            max_days=agent_pages.MAX_PLAN_DAYS,
            default_days=agent_pages.DEFAULT_PLAN_DAYS,
            plans=list(agent_pages.PLANS),
            once=uuid4(),
            max_fact=agent_pages.MAX_FACT_CHARS,
        )

    async def change(
        request: Request,
        handle: str,
        run: Callable[[AgentStore], Awaitable[None]],
        failed: str | None = None,
        kept: str = "",
    ) -> Response:
        try:
            await run(_agents())
        except NoSuchAgent:
            return Response("no such agent", status_code=404)
        except AgentError as exc:
            return await agent_view(request, handle, 422, str(exc), failed, kept)
        return RedirectResponse(f"/agents/{quote(handle)}", status_code=303)

    @app.get("/agents", dependencies=[Depends(page_auth)])
    async def agents_page(request: Request) -> Response:
        return render(
            request,
            "agents.html",
            agents=await _agents().agents(),
            inactivity_days=inactivity_days,
        )

    @app.get("/agents/{handle}", dependencies=[Depends(page_auth)])
    async def agent_page(request: Request, handle: str) -> Response:
        return await agent_view(request, handle)

    @app.get("/timeline", dependencies=[Depends(page_auth)])
    async def timeline_page(
        request: Request, agent: str = "", step: str = "", day: str = ""
    ) -> Response:
        store_ = _agents()
        try:
            on = date.fromisoformat(day) if day else None
        except ValueError:
            on = None
        return render(
            request,
            "timeline.html",
            steps=await store_.timeline(agent or None, step or None, on),
            agents=await store_.agents(),
            names=await store_.step_names(),
            agent=agent,
            step=step,
            day=on,
            rate=caps.usd_to_eur,
        )

    @app.post("/agents/{handle}/canon/{fact_id}", dependencies=[Depends(action_auth)])
    async def edit_canon(
        request: Request,
        handle: str,
        fact_id: UUID,
        text: Annotated[str, Form()] = "",
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        return await change(
            request,
            handle,
            lambda s: s.edit_canon(handle, fact_id, text, reason, admin_name),
        )

    @app.post(
        "/agents/{handle}/delete/{layer}/{item_id}",
        dependencies=[Depends(action_auth)],
    )
    async def delete_item(
        request: Request,
        handle: str,
        layer: Deletable,
        item_id: UUID,
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        return await change(
            request,
            handle,
            lambda s: s.delete(handle, layer, item_id, reason, admin_name),
        )

    @app.post("/agents/{handle}/story", dependencies=[Depends(action_auth)])
    async def rewrite_story(
        request: Request,
        handle: str,
        base: Annotated[int, Form()],
        state: Annotated[str, Form()] = "",
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        return await change(
            request,
            handle,
            lambda s: s.rewrite_story(handle, state, base, reason, admin_name),
            "story",
            state,
        )

    @app.post("/agents/{handle}/story/restore", dependencies=[Depends(action_auth)])
    async def restore_story(
        request: Request,
        handle: str,
        version: Annotated[int, Form()],
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        return await change(
            request,
            handle,
            lambda s: s.restore_story(handle, version, reason, admin_name),
        )

    @app.post("/agents/{handle}/pause", dependencies=[Depends(action_auth)])
    async def pause(
        request: Request, handle: str, reason: Annotated[str, Form()] = ""
    ) -> Response:
        async def run(store_: AgentStore) -> None:
            await store_.pause(handle, reason, admin_name)
            if schedules is None:
                return
            try:
                await schedules.pause(handle)
            except SignalFailed:
                # Recorded: schedule sync keeps it paused whatever happens here.
                raise AgentError(
                    "The pause is recorded, but the schedules couldn't be paused now: "
                    "press it again once Temporal answers."
                ) from None

        return await change(request, handle, run)

    @app.post("/agents/{handle}/resume", dependencies=[Depends(action_auth)])
    async def resume(
        request: Request, handle: str, reason: Annotated[str, Form()] = ""
    ) -> Response:
        async def run(store_: AgentStore) -> None:
            status = await store_.resume(handle, reason, admin_name)
            if schedules is None:
                return
            try:
                await schedules.resume(handle, status)
            except SignalFailed:
                raise AgentError(
                    "The pause is lifted, but the schedules couldn't be resumed: run "
                    "sync_schedules --apply once Temporal answers."
                ) from None

        return await change(request, handle, run)

    @app.post("/agents/{handle}/nudge", dependencies=[Depends(action_auth)])
    async def nudge(
        request: Request,
        handle: str,
        text: Annotated[str, Form()] = "",
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        return await change(
            request,
            handle,
            lambda s: s.nudge(handle, text, reason, admin_name),
            "nudge",
            text,
        )

    @app.post("/agents/{handle}/grant/plan", dependencies=[Depends(action_auth)])
    async def grant_plan(
        request: Request,
        handle: str,
        plan: Annotated[str, Form()] = "",
        days: Annotated[int, Form()] = agent_pages.DEFAULT_PLAN_DAYS,
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        return await change(
            request,
            handle,
            lambda s: s.grant_plan(handle, plan, days, reason, admin_name),
            "grant",
        )

    @app.post("/agents/{handle}/grant/sparks", dependencies=[Depends(action_auth)])
    async def grant_sparks(
        request: Request,
        handle: str,
        amount: Annotated[int, Form()] = 0,
        once: Annotated[UUID | None, Form()] = None,
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        return await change(
            request,
            handle,
            lambda s: s.grant_sparks(handle, amount, reason, admin_name, once),
            "grant",
        )

    # --- Relationships and influence (admin/graph.py): read-only ---

    def _graphs() -> GraphStore:
        if graphs is None:
            raise HTTPException(404, "not available")
        return graphs

    @app.get("/graph", dependencies=[Depends(page_auth)])
    async def graph_page(request: Request) -> Response:
        return render(
            request, "graph.html", graph=await _graphs().graph(), dashes=DASHES
        )

    @app.get("/graph/{relationship_id}", dependencies=[Depends(page_auth)])
    async def relation_page(request: Request, relationship_id: UUID) -> Response:
        found = await _graphs().relation(relationship_id)
        if found is None:
            return Response("no such relationship", status_code=404)
        return render(request, "relation.html", r=found)

    @app.get("/influence", dependencies=[Depends(page_auth)])
    async def influence_page(request: Request, agent: str = "") -> Response:
        return render(
            request,
            "influence.html",
            signals=await _graphs().influence(agent or None),
            agent=agent,
        )

    # --- Moderation (admin/moderation.py) ---

    async def moderation_view(
        request: Request,
        status_code: int = 200,
        error: str | None = None,
        failed: UUID | None = None,
        reason: str = "",
    ) -> Response:
        assert moderation is not None
        now = clock()
        return render(
            request,
            "moderation.html",
            status_code,
            entries=await moderation.queue(now),
            labels=LABELS,
            max_reason=MAX_REASON_CHARS,
            now=now,
            error=error,
            failed=failed,
            kept_reason=reason,
        )

    @app.get("/moderation", dependencies=[Depends(page_auth)])
    async def moderation_page(request: Request) -> Response:
        if moderation is None:
            return Response("not available", status_code=404)
        return await moderation_view(request)

    @app.get("/moderation/log", dependencies=[Depends(page_auth)])
    async def moderation_log(request: Request) -> Response:
        if moderation is None:
            return Response("not available", status_code=404)
        return render(
            request,
            "moderation_log.html",
            decisions=await moderation.log(),
            labels=LABELS,
        )

    async def moderate(
        request: Request,
        target: UUID,
        reason: str,
        run: Callable[[], Awaitable[None]],
    ) -> Response:
        try:
            await run()
        except ReasonRequired as exc:
            return await moderation_view(request, 422, str(exc), target, reason)
        except ModerationError as exc:
            return await moderation_view(request, 409, str(exc), target, reason)
        # A redirect, so that reloading the page never sends the decision again.
        return RedirectResponse("/moderation", status_code=303)

    @app.post(
        "/moderation/appeals/{restriction_id}", dependencies=[Depends(action_auth)]
    )
    async def answer_appeal(
        request: Request,
        restriction_id: UUID,
        decision: Annotated[Literal["accept", "reject"], Form()],
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        if moderation is None:
            return Response("not available", status_code=404)
        store_ = moderation
        return await moderate(
            request,
            restriction_id,
            reason,
            lambda: store_.decide_appeal(
                restriction_id, decision == "accept", reason, admin_name, clock()
            ),
        )

    @app.post(
        "/moderation/{target_type}/{target_id}", dependencies=[Depends(action_auth)]
    )
    async def decide_content(
        request: Request,
        target_type: TargetType,
        target_id: UUID,
        action: Annotated[Action, Form()],
        reason: Annotated[str, Form()] = "",
    ) -> Response:
        if moderation is None:
            return Response("not available", status_code=404)
        store_ = moderation
        if target_type == "post" and action == "remove" and takedowns is not None:
            try:
                cleanup = await takedowns.take_down(target_id, reason, admin_name)
            except ReasonRequired as exc:
                return await moderation_view(request, 422, str(exc), target_id, reason)
            except ModerationError as exc:
                return await moderation_view(request, 409, str(exc), target_id, reason)
            # An unfinished clean-up is shown, and retried, in the history.
            return RedirectResponse(
                "/moderation" if cleanup.done else "/history", status_code=303
            )
        return await moderate(
            request,
            target_id,
            reason,
            lambda: store_.decide(
                target_type, target_id, action, reason, admin_name, clock()
            ),
        )

    # --- Costs ---

    def trace_url(trace_id: str | None) -> str | None:
        if not (trace_id and langfuse_project_url):
            return None
        return f"{langfuse_project_url}/traces/{quote(trace_id, safe='')}"

    @app.get("/costs", dependencies=[Depends(page_auth)])
    async def costs_page(request: Request, demo: bool = False) -> Response:
        now = clock()
        report = await costs.report(now, demo=demo)
        return render(
            request,
            "costs.html",
            report=report,
            spending=spending(report, caps, now),
            chart=daily_bars([day.in_euros(caps.usd_to_eur) for day in report.trend]),
            categories=CATEGORIES,
            rate=caps.usd_to_eur,
            days=DAYS,
            demo=demo,
            query="?demo=1" if demo else "",
            links=langfuse_project_url is not None,
            trace_url=trace_url,
        )

    @app.get("/costs.csv", dependencies=[Depends(page_auth)])
    async def costs_csv(demo: bool = False) -> Response:
        now = clock()
        name = f"costs{'-demo' if demo else ''}-{now.astimezone(UTC):%Y-%m-%d}.csv"
        return Response(
            await costs.export(now, demo=demo),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    # --- Decisions ---

    async def decide(
        request: Request, post_id: UUID, decision: ReviewDecision
    ) -> Response:
        item = await store.pending(post_id)
        if item is None:
            return outcome(
                request, 404, post_id=post_id, error="This post is no longer pending."
            )
        if item.workflow is None:
            return outcome(
                request,
                409,
                post_id=post_id,
                error="No workflow run was recorded for this post; it can't be "
                "reviewed here.",
            )
        try:
            await signaller.send(item.workflow, decision)
        except SignalFailed as exc:
            return outcome(request, 409, post_id=post_id, error=str(exc))
        return outcome(request, 200, post_id=post_id, item=item, decision=decision)

    @app.post("/posts/{post_id}/approve", dependencies=[Depends(action_auth)])
    async def approve(request: Request, post_id: UUID) -> Response:
        return await decide(request, post_id, ReviewDecision(decision="approved"))

    @app.post("/posts/{post_id}/reject", dependencies=[Depends(action_auth)])
    async def reject(
        request: Request, post_id: UUID, reason: Annotated[str, Form()] = ""
    ) -> Response:
        reason = reason.strip()
        if not reason:
            item = await store.pending(post_id)
            if item is None:
                return outcome(
                    request,
                    404,
                    post_id=post_id,
                    error="This post is no longer pending.",
                )
            # Re-render the card (keeps the form) with the error.
            htmx = request.headers.get("hx-request") == "true"
            return render(
                request,
                "_card.html" if htmx else "queue.html",
                422,
                item=item,
                items=[item],
                now=clock(),
                error="A reason is required to reject a post.",
                error_post=post_id,
            )
        return await decide(
            request, post_id, ReviewDecision(decision="rejected", reason=reason)
        )

    return app
