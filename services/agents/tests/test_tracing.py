"""Langfuse tracing: what is sent, and that its failures never break a call."""

import logging
from dataclasses import replace
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from temporalio.testing import ActivityEnvironment

from genai_social.llm.prices import Units
from genai_social.llm.tracing import CallInfo, LangfuseTracer, Usage

PERSONA_ID = uuid4()
INFO = CallInfo(
    kind="generation",
    persona_id=PERSONA_ID,
    persona="mira_moss",
    tier="frontier",
    step="Plan",
    model="anthropic/claude-sonnet-5-5",
    trace_id=None,
)
USAGE = Usage(Units(tokens_in=1000, tokens_out=200), Decimal("0.004"))


def in_memory_tracer() -> tuple[LangfuseTracer, InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    tracer = LangfuseTracer(
        lambda: Langfuse(
            # Langfuse keeps one client per public key, even after shutdown.
            public_key=f"test-{uuid4()}",
            secret_key="sk-lf-test",
            base_url="http://127.0.0.1:9",
            span_exporter=exporter,
            tracer_provider=TracerProvider(),
            media_upload_thread_count=0,
        )
    )
    return tracer, exporter


def test_calls_made_in_an_activity_share_their_workflows_session() -> None:
    tracer, exporter = in_memory_tracer()
    env = ActivityEnvironment()

    def two_calls() -> None:
        tracer.start(INFO).succeed(USAGE)
        tracer.start(INFO).succeed(USAGE)

    env.run(two_calls)
    tracer.shutdown()
    spans = exporter.get_finished_spans()
    assert len({span.context.trace_id for span in spans if span.context}) == 2
    assert [dict(span.attributes or {})["session.id"] for span in spans] == [
        env.info.workflow_id
    ] * 2


def test_traces_persona_tier_step_tokens_and_cost_but_no_content() -> None:
    tracer, exporter = in_memory_tracer()
    tracer.start(INFO).succeed(USAGE)
    tracer.start(INFO).fail("RateLimitError")
    tracer.shutdown()

    ok, failed = exporter.get_finished_spans()
    attributes = dict(ok.attributes or {})
    assert ok.name == attributes["langfuse.trace.name"] == "Plan"
    assert attributes["user.id"] == "mira_moss"
    assert attributes["langfuse.trace.tags"] == ("frontier", "mira_moss")
    assert attributes["langfuse.observation.metadata.persona_id"] == str(
        PERSONA_ID
    ) or (attributes["langfuse.observation.metadata.persona_id"] == f'"{PERSONA_ID}"')
    assert attributes["langfuse.observation.model.name"] == INFO.model
    assert attributes["langfuse.observation.usage_details"] == (
        '{"input": 1000, "output": 200}'
    )
    assert attributes["langfuse.observation.cost_details"] == '{"total": 0.004}'
    assert not [k for k in attributes if k.endswith((".input", ".output"))]
    assert dict(failed.attributes or {})["langfuse.observation.level"] == "ERROR"


def test_the_trace_id_is_known_before_the_call_and_is_the_one_used() -> None:
    tracer, exporter = in_memory_tracer()
    call_ids = [uuid4(), uuid4()]
    trace_ids = [tracer.trace_id(call_id) for call_id in call_ids]
    assert trace_ids == [call_id.hex for call_id in call_ids]
    for trace_id in trace_ids:
        tracer.start(replace(INFO, trace_id=trace_id)).succeed(USAGE)
    tracer.shutdown()
    spans = exporter.get_finished_spans()
    assert [
        format(span.context.trace_id, "032x") for span in spans if span.context
    ] == trace_ids
    assert {dict(s.attributes or {})["langfuse.trace.name"] for s in spans} == {"Plan"}


def test_calls_that_cannot_be_traced_have_no_trace_id() -> None:
    assert LangfuseTracer(broken_setup).trace_id(uuid4()) is None


def test_media_usage_is_traced_as_whole_numbers() -> None:
    tracer, exporter = in_memory_tracer()
    tracer.start(INFO).succeed(Usage(Units(seconds=Decimal("4.2")), Decimal(1)))
    tracer.start(INFO).succeed(Usage(Units(images=2), Decimal(1)))
    tracer.shutdown()
    key = "langfuse.observation.usage_details"
    details = [dict(s.attributes or {})[key] for s in exporter.get_finished_spans()]
    assert details == ['{"seconds": 5}', '{"images": 2}']


class BrokenObservation:
    def update(self, **_: Any) -> None:
        raise RuntimeError("secret-in-message")

    def end(self) -> None:
        raise RuntimeError("secret-in-message")


class BrokenClient:
    def __init__(self, *, starts: bool) -> None:
        self.starts = starts

    def start_observation(self, **_: Any) -> BrokenObservation:
        if not self.starts:
            raise RuntimeError("secret-in-message")
        return BrokenObservation()

    def shutdown(self) -> None:
        raise RuntimeError("secret-in-message")


def broken_setup() -> Any:
    raise RuntimeError("secret-in-message")


@pytest.mark.parametrize(
    "factory",
    [
        broken_setup,
        lambda: BrokenClient(starts=False),
        lambda: BrokenClient(starts=True),
    ],
    ids=["setup", "start", "end"],
)
def test_tracing_failures_are_logged_and_swallowed(
    factory: Any, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        tracer = LangfuseTracer(factory)
        tracer.start(INFO).succeed(USAGE)
        tracer.start(INFO).fail("boom")
        tracer.shutdown()
    assert "Langfuse tracing failed" in caplog.text
    assert "secret-in-message" not in caplog.text


def test_content_is_sent_only_when_the_call_carries_it() -> None:
    tracer, exporter = in_memory_tracer()
    tracer.start(INFO).succeed(USAGE)  # metadata only
    tracer.start(replace(INFO, input=[{"role": "user", "content": "hello"}])).succeed(
        USAGE, "the answer"
    )
    tracer.shutdown()
    plain, with_content = (
        dict(s.attributes or {}) for s in exporter.get_finished_spans()
    )
    assert not any("input" in key or "output" in key for key in plain)
    flat = " ".join(f"{k}={v}" for k, v in with_content.items())
    assert "hello" in flat and "the answer" in flat
