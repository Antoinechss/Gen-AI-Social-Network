"""LiteLLM client: the real LiteLLM code on a fake transport, so
these check the requests actually built. No network, dummy keys."""

import asyncio
import json
import logging
from base64 import b64decode
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any

import httpx
import pytest
from litellm.llms.custom_httpx.http_handler import AsyncHTTPHandler
from pydantic import BaseModel, SecretStr

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.drafting_steps import inspect_media
from genai_social.agents.reasoning.llm_output import OutputValidationError
from genai_social.agents.reasoning.ports import (
    BudgetExceeded,
    LLMTier,
    MediaImage,
    TransientError,
)
from genai_social.agents.schemas.drafting import (
    CharacterInspection,
    FactCheck,
    MediaInspection,
    PageChoice,
    PostDraft,
    SourcedNotes,
    TextCritique,
    VisualSpec,
)
from genai_social.agents.schemas.engagement import DailyReflection, ReplyBatch
from genai_social.agents.schemas.loop import (
    CritiqueResult,
    GenerationSpec,
    PostPlan,
    Reflection,
    ResearchNotes,
    Verdict,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.llm.client import LiteLLMClient, max_image_tokens, output_schema
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units, load_price_book
from genai_social.llm.tracing import Usage
from genai_social.media.client import REFERENCE_SIDE
from genai_social.media.frames import MAX_SIDE
from tests.fakes import FakeLedger, FakePersonas, FakeTracer
from tests.helpers import (
    EMBODIED,
    OTHER_CHARACTER,
    character_inspection,
    media_inspection,
    plan,
)

KEY = "test-key-that-must-never-leak-1234567890"
OUTPUT_TYPES: list[type[BaseModel]] = [
    Reflection,
    PostPlan,
    ResearchNotes,
    GenerationSpec,
    CritiqueResult,
    Verdict,
    ReplyBatch,
    DailyReflection,
    PageChoice,
    SourcedNotes,
    PostDraft,
    FactCheck,
    VisualSpec,
    TextCritique,
    MediaInspection,
    CharacterInspection,
]
Responder = Callable[[httpx.Request], httpx.Response]


def message(
    content: object,
    stop_reason: str = "end_turn",
    tokens: tuple[int, int] = (1000, 200),
) -> httpx.Response:
    text = content if isinstance(content, str) else json.dumps(content)
    return httpx.Response(
        200,
        json={
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude",
            "content": [{"type": "text", "text": text}],
            "stop_reason": stop_reason,
            "usage": {"input_tokens": tokens[0], "output_tokens": tokens[1]},
        },
    )


def api_error(status: int, text: str = "boom") -> httpx.Response:
    return httpx.Response(
        status, json={"type": "error", "error": {"type": "x", "message": text}}
    )


class Backend:
    """A LiteLLM client and an embedder sharing one budget, ledger and tracer."""

    def __init__(
        self,
        *responses: httpx.Response | Exception,
        persona: Persona = OTHER_CHARACTER,
        budget: str = "1.5",
        usd_to_eur: str = "1",
        deadline_s: float = 30,
        respond: Responder | None = None,
        trace_content: bool = False,
    ) -> None:
        self.trace_content = trace_content
        self.requests: list[httpx.Request] = []
        self.ledger = FakeLedger()
        self.tracer = FakeTracer()
        self.persona = persona
        queue = list(responses)

        def handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if respond:
                return respond(request)
            response = queue.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

        self.transport = httpx.MockTransport(handle)
        self.calls = PaidCalls(
            ledger=self.ledger,
            prices=load_price_book(),
            personas=FakePersonas(persona),
            tracer=self.tracer,
            daily_budget_eur=Decimal(budget),
            weekly_media_budget_eur=Decimal(5),
            usd_to_eur=Decimal(usd_to_eur),
        )
        self.deadline_s = deadline_s

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests]

    def generate[T: BaseModel](
        self,
        output_type: type[T],
        tier: LLMTier = "frontier",
        images: tuple[MediaImage, ...] = (),
        step: str = "Plan",
    ) -> T:
        return self.run(
            lambda client: client.generate(
                persona=self.persona,
                step=step,
                tier=tier,
                system="You are Nova.",
                prompt="Plan a post.",
                output_type=output_type,
                images=images,
            )
        )

    def run[T](self, call: Callable[[LiteLLMClient], Awaitable[T]]) -> T:
        async def main() -> T:
            http = AsyncHTTPHandler()
            http.client = httpx.AsyncClient(transport=self.transport)
            client = LiteLLMClient(
                models=load_llm_model_map(),
                api_key=SecretStr(KEY),
                calls=self.calls,
                deadline_s=self.deadline_s,
                http_client=http,
                trace_content=self.trace_content,
            )
            return await call(client)

        return asyncio.run(main())


def with_limit(limit: float) -> Persona:
    core = OTHER_CHARACTER.core.model_copy(update={"daily_budget_eur": limit})
    return OTHER_CHARACTER.model_copy(update={"core": core})


# --- Requests ---


@pytest.mark.parametrize(
    ("tier", "model", "effort", "most"),
    [
        ("frontier", "claude-sonnet-5-5", "medium", 8000),
        ("mid", "claude-haiku-5-5", "medium", 12000),
        ("cheap", "claude-haiku-5-5", "low", 8000),
    ],
)
def test_request_uses_the_tiers_model_and_native_structured_outputs(
    tier: LLMTier, model: str, effort: str, most: int
) -> None:
    backend = Backend(message(plan().model_dump(mode="json")))
    assert backend.generate(PostPlan, tier, step="DraftText") == plan()

    [body] = backend.bodies
    assert (body["model"], body["max_tokens"]) == (model, most)
    assert body["output_config"]["effort"] == effort
    schema_format = body.get("output_format") or body["output_config"]["format"]
    assert schema_format["type"] == "json_schema"
    # Sonnet 5.5 rejects forced tool use, sampling parameters and thinking budgets.
    assert not {"tools", "tool_choice", "temperature", "top_p", "top_k"} & body.keys()
    assert body.get("thinking", {}).get("type") in (None, "adaptive")
    uses_our_key = backend.requests[0].headers["x-api-key"] == KEY
    assert uses_our_key  # a boolean: pytest prints the values it compares


def unsupported(node: object) -> set[str]:
    """Schema keywords Anthropic's structured outputs reject."""
    found: set[str] = set()
    if isinstance(node, dict):
        banned = {"minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum"}
        banned |= {"exclusiveMaximum", "maxItems", "prefixItems", "oneOf", "pattern"}
        found |= banned & {k for k, v in node.items() if not isinstance(v, dict)}
        if node.get("minItems", 0) not in (0, 1):
            found.add("minItems")
        if (
            node.get("type") == "object"
            and node.get("additionalProperties") is not False
        ):
            found.add("additionalProperties")
        if "anyOf" in node and {"type", "properties"} & node.keys():
            found.add("anyOf with type")
        return found.union(*map(unsupported, node.values()))
    if isinstance(node, list):
        return found.union(*map(unsupported, node))
    return found


@pytest.mark.parametrize("output_type", OUTPUT_TYPES, ids=lambda t: t.__name__)
def test_every_output_schema_is_accepted_by_structured_outputs(
    output_type: type[BaseModel],
) -> None:
    backend = Backend(respond=lambda _: message({}, stop_reason="refusal"))
    with pytest.raises(StepFailed):
        backend.generate(output_type)
    [body] = backend.bodies
    sent = (body.get("output_format") or body["output_config"]["format"])["schema"]
    assert unsupported(sent) == set()
    assert optional(sent) == set()


def every_output_type() -> list[type[BaseModel]]:
    """Every type the code passes as `output_type=`, found in the source."""
    import ast
    import importlib
    from pathlib import Path

    root = Path(__file__).parents[1] / "src"
    found: dict[str, type[BaseModel]] = {}
    for path in sorted((root / "genai_social").rglob("*.py")):
        module = ".".join(path.relative_to(root).with_suffix("").parts)
        for node in ast.walk(ast.parse(path.read_text())):
            if (
                isinstance(node, ast.keyword)
                and node.arg == "output_type"
                and isinstance(node.value, ast.Name)
            ):
                kind = getattr(importlib.import_module(module), node.value.id, None)
                if isinstance(kind, type) and issubclass(kind, BaseModel):
                    found[f"{module}.{kind.__name__}"] = kind
    return list(found.values())


def test_no_output_type_sends_an_optional_field() -> None:
    kinds = every_output_type()
    assert PostPlan in kinds and len(kinds) > len(OUTPUT_TYPES)
    for kind in kinds:
        assert optional(output_schema(kind)) == set(), kind.__name__


def optional(node: object) -> set[str]:
    """Fields an object of the schema doesn't require: in strict mode each one
    multiplies the grammar, and too many are refused ("Schema is too complex")."""
    found: set[str] = set()
    if isinstance(node, dict):
        fields = node.get("properties")
        if isinstance(fields, dict):
            found |= set(fields) - set(node.get("required", []))
        return found.union(*map(optional, node.values()))
    if isinstance(node, list):
        return found.union(*map(optional, node))
    return found


def test_schema_drops_regexes_but_not_a_field_called_pattern() -> None:
    class Shape(BaseModel):
        pattern: str

    assert "pattern" in output_schema(Shape)["properties"]
    assert '"pattern"' not in json.dumps(output_schema(PostPlan))


def test_images_are_sent_before_the_prompt_and_counted_in_the_worst_case() -> None:
    def worst_case(*images: MediaImage) -> tuple[Decimal, Any]:
        backend = Backend(message({"passed": True}))
        backend.generate(Verdict, images=images)
        [reservation] = backend.ledger.reservations.values()
        content = backend.bodies[0]["messages"][0]["content"]
        return reservation.worst_case_usd, content

    without, _ = worst_case()
    images = [MediaImage("image/png", b"one"), MediaImage("image/jpeg", b"two")]
    with_two, content = worst_case(*images)
    assert with_two - without == Decimal("0.02")  # 2 x 5000 tokens at $2/M
    assert [part["type"] for part in content] == ["image", "image", "text"]
    sources = [part["source"] for part in content[:2]]
    assert [(s["media_type"], b64decode(s["data"])) for s in sources] == [
        ("image/png", b"one"),
        ("image/jpeg", b"two"),
    ]


def test_a_known_image_size_lowers_its_worst_case() -> None:
    def tokens(max_side: int | None) -> int:
        return max_image_tokens(MediaImage("image/jpeg", b"x", max_side))

    # The examples in Claude's documentation are 1,296 and 1,521.
    assert (tokens(1000), tokens(1092)) == (1296, 1521)
    assert tokens(1024) == 1369
    assert tokens(None) == tokens(9999) == 5000


VIDEO = GenerationSpec(
    media_type="video", prompt="a hike", duration_s=5, audio="ambient"
)


def test_the_media_critique_fits_what_an_8_second_video_leaves_of_one_euro() -> None:
    """It runs after the video is paid for: if it doesn't fit, the post is lost."""
    images = (MediaImage("image/jpeg", b"frame", MAX_SIDE),) * 5
    answer = media_inspection(images=len(images))
    backend = Backend(message(answer.model_dump(mode="json")))
    result = backend.run(lambda c: inspect_media(c, OTHER_CHARACTER, VIDEO, images))
    assert result == answer
    assert backend.bodies[0]["max_tokens"] == 4000
    [reservation] = backend.ledger.reservations.values()
    assert reservation.worst_case_usd < Decimal("0.07")


def test_comparing_a_character_with_5_references_stays_affordable() -> None:
    frames = (MediaImage("image/jpeg", b"frame", MAX_SIDE),) * 5
    references = (MediaImage("image/jpeg", b"reference", REFERENCE_SIDE),) * 5
    answer = character_inspection(images=len(frames))
    backend = Backend(message(answer.model_dump(mode="json")), persona=EMBODIED)
    result = backend.run(
        lambda c: inspect_media(c, EMBODIED, VIDEO, frames, references)
    )
    assert result == answer
    content = backend.bodies[0]["messages"][0]["content"]
    images = [part["source"]["data"] for part in content if part["type"] == "image"]
    assert [b64decode(data) for data in images[:5]] == [b"reference"] * 5
    [reservation] = backend.ledger.reservations.values()
    assert reservation.worst_case_usd < Decimal("0.08")


# --- Answers ---


def test_invalid_answers_are_fed_back_and_each_attempt_is_paid_and_traced() -> None:
    backend = Backend(message("not json"), message({"passed": True}))
    assert backend.generate(Verdict) == Verdict(passed=True)

    retry = json.dumps(backend.bodies[1]["messages"])
    assert "failed validation" in retry
    assert len(backend.ledger.settlements) == len(backend.tracer.calls) == 2


def test_still_invalid_after_the_retries() -> None:
    backend = Backend(respond=lambda _: message({"passed": False}))
    with pytest.raises(OutputValidationError):
        backend.generate(Verdict)
    assert len(backend.requests) == 3


@pytest.mark.parametrize(
    ("stop_reason", "error"),
    [("refusal", "refused"), ("max_tokens", "max_output_tokens")],
)
def test_refused_or_truncated_answers_fail_the_step_but_are_paid(
    stop_reason: str, error: str
) -> None:
    backend = Backend(message("{", stop_reason=stop_reason))
    with pytest.raises(StepFailed, match=error):
        backend.generate(Verdict)
    assert backend.ledger.total == Decimal("0.004")


# --- Budgets ---


def test_real_cost_replaces_the_reservation_and_is_traced() -> None:
    backend = Backend(message({"passed": True}))
    backend.generate(Verdict)

    [reservation] = backend.ledger.reservations.values()
    # Worst case: at least the whole output allowance (8000 tokens at $10/M).
    assert reservation.worst_case_usd > Decimal("0.08")
    # Real: 1000 input at $2/M + 200 output at $10/M = $0.004.
    assert backend.ledger.total == Decimal("0.004")
    [settlement] = backend.ledger.settlements.values()
    assert settlement.computed_usd == settlement.reported_usd == Decimal("0.004")
    assert not settlement.mismatch
    [(info, usage)] = backend.tracer.calls
    assert usage == Usage(Units(1000, 200), Decimal("0.004"))
    assert info.trace_id == reservation.langfuse_trace_id
    assert info.trace_id == reservation.call_id.hex
    assert (info.persona, info.tier, info.step) == ("nova_chef", "frontier", "Plan")
    assert info.model == "anthropic/claude-sonnet-5-5"


@pytest.mark.parametrize(
    ("budget", "persona", "scope"),
    [("0.05", OTHER_CHARACTER, "global"), ("1.5", with_limit(0.05), "persona")],
)
def test_nothing_is_sent_when_a_call_could_pass_a_budget(
    budget: str, persona: Persona, scope: str, caplog: pytest.LogCaptureFixture
) -> None:
    backend = Backend(persona=persona, budget=budget)
    with pytest.raises(BudgetExceeded, match=f"{scope} daily budget"):
        backend.generate(Verdict)
    assert backend.requests == [] and backend.ledger.total == 0
    assert "@nova_chef Plan (frontier) not sent" in caplog.text


def test_costs_are_converted_to_euros_before_they_are_compared() -> None:
    """The worst case is a bit over $0.08, so over EUR 0.04 at 0.5."""
    cheap = Backend(message({"passed": True}), budget="0.06", usd_to_eur="0.5")
    assert cheap.generate(Verdict).passed
    with pytest.raises(BudgetExceeded):
        Backend(budget="0.06", usd_to_eur="1").generate(Verdict)


def test_validation_retries_also_need_budget() -> None:
    backend = Backend(
        message("not json", tokens=(1000, 8000)), budget="0.15"
    )  # first attempt costs $0.082, leaving too little for a second one
    with pytest.raises(BudgetExceeded):
        backend.generate(Verdict)
    assert len(backend.requests) == 1


def test_a_persona_over_its_own_budget_sends_nothing() -> None:
    backend = Backend(persona=with_limit(1e-9))
    with pytest.raises(BudgetExceeded, match="persona daily budget"):
        backend.generate(Verdict)
    assert backend.requests == []


def test_a_ledger_failure_after_a_paid_answer_keeps_the_answer() -> None:
    backend = Backend(message({"passed": True}))
    backend.ledger.settle_error = ConnectionError("database is down")
    assert backend.generate(Verdict).passed
    assert backend.ledger.total > Decimal("0.08")  # the worst case stays reserved


# --- Failures ---


@pytest.mark.parametrize(
    ("failure", "expected", "released"),
    [
        (api_error(429), TransientError, True),
        (api_error(500), TransientError, True),
        (api_error(529), TransientError, True),
        (httpx.ReadTimeout("slow"), TransientError, False),
        (api_error(400, "schema is too complex"), StepFailed, True),
        (api_error(404), StepFailed, True),
    ],
)
def test_provider_errors_are_sent_once_and_classified(
    failure: httpx.Response | Exception, expected: type[Exception], released: bool
) -> None:
    backend = Backend(failure)
    with pytest.raises(expected):
        backend.generate(Verdict)
    assert len(backend.requests) == 1  # retries are Temporal's, through the budget
    assert (backend.ledger.total == 0) == released
    [(_, reason)] = backend.tracer.calls
    assert isinstance(reason, str)


def test_a_slow_call_stops_at_the_deadline_and_stays_reserved() -> None:
    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.Event().wait()
        raise AssertionError

    backend = Backend(deadline_s=0.2)
    backend.transport = httpx.MockTransport(hang)
    with pytest.raises(TransientError, match="within 0.2s") as failure:
        backend.generate(Verdict)
    leaked = KEY in most_detailed_report(failure)
    is_detached = failure.value.__context__ is None
    assert not leaked and is_detached
    assert backend.ledger.total > 0


@pytest.mark.parametrize("status", [400, 401, 403])
def test_keys_never_reach_errors_logs_or_traces(
    status: int, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    echo = f"Incorrect API key provided: {KEY}"
    for use in (lambda b: b.generate(Verdict),):
        backend = Backend(respond=lambda _: api_error(status, echo))
        with pytest.raises(StepFailed) as failure:
            use(backend)
        error = failure.value
        assert error.__cause__ is None and error.__context__ is None
        output = capsys.readouterr()
        leaks = [str(error), repr(backend.tracer.calls), output.out, output.err]
        leaks += [r.getMessage() for r in caplog.records]
        assert not any(KEY in text for text in leaks)


def most_detailed_report(failure: pytest.ExceptionInfo[BaseException]) -> str:
    """Everything pytest could print about our code's frames: arguments and locals
    (as with --showlocals), and any chained exception. Test frames are left out:
    they hold the dummy key on purpose."""
    failure.traceback = failure.traceback.filter(
        lambda entry: "/src/genai_social/" in str(entry.path)
    )
    assert len(failure.traceback) > 0
    return str(failure.getrepr(style="long", showlocals=True, funcargs=True))


@pytest.mark.parametrize("use", ["generate", "embed"])
@pytest.mark.parametrize("kind", ["rejected", "timeout", "bug", "over budget"])
def test_keys_never_reach_the_most_detailed_pytest_report(kind: str, use: str) -> None:
    """Pytest prints the arguments (and, with -l, the locals) of failing functions."""

    def respond(_: httpx.Request) -> httpx.Response:
        if kind == "timeout":
            raise httpx.ReadTimeout("slow")
        if kind == "rejected":
            return api_error(400, f"credit balance is too low for {KEY}")
        return message({"passed": True})

    backend = Backend(
        respond=respond,
        persona=with_limit(1e-9) if kind == "over budget" else OTHER_CHARACTER,
    )
    if kind == "bug":  # an unexpected error raised from inside run()

        class Broken(FakeTracer):
            def start(self, info: object) -> Any:
                raise RuntimeError("unexpected")

        backend.calls._tracer = Broken()

    with pytest.raises(Exception) as failure:
        backend.generate(Verdict)

    leaked = KEY in most_detailed_report(failure)
    assert not leaked, "a key is visible in pytest's failure report"
    # Hidden is not enough: a chained provider error holds frames with the key.
    chained = [failure.value.__cause__, failure.value.__context__]
    if kind in ("rejected", "timeout"):
        is_detached = chained == [None, None]
        assert is_detached, "the provider's exception is still attached"


# --- Langfuse content (ADR 0025) ---


def test_prompts_and_answers_are_sent_to_the_tracer_only_when_asked() -> None:
    off = Backend(message({"passed": True}))
    off.generate(Verdict, step="DraftText")
    [(info, _)] = off.tracer.calls
    assert info.input is None and off.tracer.outputs == [None]  # metadata only

    on = Backend(message({"passed": True}), trace_content=True)
    on.generate(Verdict, step="DraftText")
    [(info, _)] = on.tracer.calls
    assert info.input == [
        {"role": "system", "content": "You are Nova."},
        {"role": "user", "content": "Plan a post."},
    ]
    [output] = on.tracer.outputs
    assert output is not None and "passed" in str(output)


@pytest.mark.parametrize(
    "step",
    [
        *("Plan", "Reflect", "ContinuityCheck", "GroundedResearch", "FindPages1"),
        *("DraftReplies", "DraftReply", "DraftBanter", "DailyReflection"),
        *("StoryUpdate", "DaySummary", "ChapterSummary", "ANewStep"),
    ],
)
def test_other_steps_send_metadata_only_even_with_content_on(step: str) -> None:
    backend = Backend(message({"passed": True}), trace_content=True)
    backend.generate(Verdict, step=step)
    [(info, _)] = backend.tracer.calls
    assert info.input is None and backend.tracer.outputs == [None]


def test_a_call_about_people_never_sends_its_content() -> None:
    """Moderation has no persona: even with content on, nothing leaves."""
    backend = Backend(message({"passed": True}), trace_content=True)

    async def main() -> None:
        http = AsyncHTTPHandler()
        http.client = httpx.AsyncClient(transport=backend.transport)
        client = LiteLLMClient(
            models=load_llm_model_map(),
            api_key=SecretStr(KEY),
            calls=backend.calls,
            http_client=http,
            trace_content=True,
        )
        await client.generate_for(
            persona_id=None,
            profile="default",
            step="DraftText",  # even under a step that agents' calls may send
            tier="cheap",
            system="judge",
            prompt="a person's comment",
            output_type=Verdict,
        )

    asyncio.run(main())
    [(info, _)] = backend.tracer.calls
    assert info.input is None and backend.tracer.outputs == [None]


def test_the_system_prompt_is_cached_for_five_minutes() -> None:
    """ADR 0059: the fixed part every step of a genial shares is marked for the cache;
    what varies (the prompt) is after it and never marked."""
    backend = Backend(message(plan().model_dump(mode="json")))
    backend.generate(PostPlan, "mid")
    [body] = backend.bodies
    [system] = body["system"]
    assert system["cache_control"] == {"type": "ephemeral"}
    assert system["type"] == "text" and system["text"]
    assert "cache_control" not in json.dumps(body["messages"])


def test_a_cached_prompt_is_priced_as_the_provider_bills_it() -> None:
    """ADR 0059: reads and writes of the prompt cache have their own prices, and the
    price book agrees with LiteLLM's cost, so no mismatch is flagged."""
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude",
        "content": [{"type": "text", "text": json.dumps({"passed": True})}],
        "stop_reason": "end_turn",
        "usage": {
            "input_tokens": 200,
            "cache_read_input_tokens": 800,
            "cache_creation_input_tokens": 100,
            "output_tokens": 50,
        },
    }
    backend = Backend(httpx.Response(200, json=body))
    backend.generate(Verdict)
    [settlement] = backend.ledger.settlements.values()
    assert settlement.units == Units(200, 50, cache_read=800, cache_write=100)
    # 200 x $2 + 100 x $2.50 + 800 x $0.10 + 50 x $10, per million.
    assert settlement.cost_usd == Decimal("0.00123")
    assert settlement.computed_usd == Decimal("0.00123")
    assert not settlement.mismatch
