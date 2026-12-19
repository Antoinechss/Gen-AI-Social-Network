"""A spawned genial's post run only goes as far as its entitlements (ADR 0043): the Plan step
takes a post from them and decides the format, the Generate step makes no media without it,
and a house genial's run is as it was. Offline."""

from dataclasses import replace
from datetime import datetime
from typing import Literal
from uuid import UUID

import pytest

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.drafting import PostDraft
from genai_social.entitlements import Standing
from tests.fakes import FakeDeps
from tests.helpers import OTHER_CHARACTER, setup

Kind = Literal["photo", "video"]


class FakeEntitlements:
    def __init__(self, *, spawned: bool = True, give: Kind | None = "photo") -> None:
        self.spawned, self.give = spawned, give
        self.claims: dict[str, Kind] = {}
        self.released: list[str] = []
        self.keep = True

    async def is_spawned(self, persona_id: UUID) -> bool:
        return self.spawned

    async def claim(
        self, persona_id: UUID, run_key: str, now: datetime, big: bool | None = None
    ) -> Kind | None:
        if run_key in self.claims:
            return self.claims[run_key]
        if self.give is None:
            return None
        self.claims[run_key] = self.give
        return self.give

    async def holds(self, run_key: str) -> bool:
        return self.keep and run_key in self.claims

    async def release(self, run_key: str, now: datetime) -> bool:
        self.released.append(run_key)
        return True

    async def live(self) -> list[UUID]:
        return []

    async def standing(self, persona_id: UUID, now: datetime) -> Standing:
        return Standing(0, 0, 0, None)

    async def grant_ticket(
        self, persona_id: UUID, spawn_id: UUID, now: datetime
    ) -> bool:
        return True


def run_with(fakes: FakeDeps, entitlements: FakeEntitlements):  # type: ignore[no-untyped-def]
    import asyncio

    deps: PipelineDeps = replace(fakes.deps, entitlements=entitlements)
    steps = build_pipeline(OTHER_CHARACTER, deps)
    ctx = PipelineContext(persona=OTHER_CHARACTER)
    return asyncio.run(run_pipeline(steps, ctx))


def test_a_spawned_genial_with_nothing_left_posts_nothing_and_pays_nothing() -> None:
    fakes = setup(OTHER_CHARACTER)
    result = run_with(fakes, FakeEntitlements(give=None))
    assert result.status == "dropped"
    assert result.reason == "no entitlement left to post"
    assert fakes.media.specs == []  # not a cent on media


@pytest.mark.parametrize("kind", ["photo", "video"])
def test_the_entitlement_decides_the_format(kind: Kind) -> None:
    # A photo has no spoken line; the canned draft of the video has one.
    fakes = setup(
        OTHER_CHARACTER, *([PostDraft(caption="c")] if kind == "photo" else [])
    )
    entitlements = FakeEntitlements(give=kind)
    result = run_with(fakes, entitlements)
    assert result.status == "submitted"
    plan = result.context.plan
    assert plan is not None and plan.format == ("video" if kind == "video" else "image")
    assert list(entitlements.claims.values()) == [kind]


def test_media_is_not_made_if_the_claim_is_gone() -> None:
    fakes = setup(OTHER_CHARACTER)
    entitlements = FakeEntitlements(give="video")
    entitlements.keep = False  # released meanwhile (the run was cancelled)
    result = run_with(fakes, entitlements)
    assert (result.status, result.reason) == (
        "dropped",
        "the post's entitlement is gone",
    )
    assert fakes.media.specs == []


def test_a_house_genial_is_not_asked_for_an_entitlement() -> None:
    fakes = setup(OTHER_CHARACTER)
    entitlements = FakeEntitlements(spawned=False, give=None)
    result = run_with(fakes, entitlements)
    assert result.status == "submitted"
    assert entitlements.claims == {}
