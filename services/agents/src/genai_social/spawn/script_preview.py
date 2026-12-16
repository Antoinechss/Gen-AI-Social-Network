"""The intro's script for a genial that exists, chosen by the owner, from a terminal (the owner's
own tool, run on the server). One paid call writes 3 candidates; you pick one or type your own, and
the next intro (a remake, or the one `spawn.redo_intro` resumes) says EXACTLY that text, word for
word (the plan only chooses the shots; the words are spread over them by code).

    python -m genai_social.spawn.script_preview <handle>                       # the estimate only
    python -m genai_social.spawn.script_preview <handle> --go --max-usd 0.07   # 3 candidates, pick
    python -m genai_social.spawn.script_preview <handle> --text "Hey, I'm ..."  # your own text (free)

Nothing is sent without `--go` and a cap (`--max-usd`, the spend gate refuses above it); the
worst case is printed first, and nothing is sent if it exceeds the cap. A typed text is checked
and shown, and used even if a check complains, unless it is longer than the video can hold."""

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable, Sequence
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from genai_social.agents.script import first_name
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions, create_engine, create_sessions
from genai_social.db.spawn_tables import SpawnRow
from genai_social.settings import get_settings
from genai_social.spawn.config import IntroConfig, load_spawn_config
from genai_social.spawn.expand import SpawnLLM
from genai_social.spawn.pg_store import PostgresSpawnStore
from genai_social.spawn.run import NoSuchRun, ScriptAttempt, SpawnRun
from genai_social.spawn.script import STEP, ask, judge, verdict


def estimate(config: IntroConfig) -> tuple[str, Decimal, Decimal]:
    """(model, worst case, typical) USD of the one call, as the spend gate counts it."""
    from genai_social.agents.llm_models import load_llm_model_map
    from genai_social.llm.gateway import price_usd

    spec = load_llm_model_map().spec_for("default", "frontier", STEP)
    worst = price_usd(spec.model, 8000, spec.max_output_tokens)
    typical = price_usd(spec.model, 1000, 200)
    return spec.model, Decimal(worst), Decimal(typical)


def saved(run: SpawnRun, text: str, shown: Sequence[ScriptAttempt] = ()) -> None:
    """The chosen text, exactly: the plan is made again for it, and the next intro says it."""
    run.intro_script = text
    run.intro_plan = None
    run.intro_plan_silent = False
    run.intro_script_attempts = [*run.intro_script_attempts, *shown]


async def run(
    find: Callable[[str], Awaitable[UUID | None]],
    load: Callable[[str], Awaitable[SpawnRun]],
    save: Callable[[SpawnRun], Awaitable[None]],
    llm: Callable[[Decimal], SpawnLLM] | None,
    config: IntroConfig,
    argv: Sequence[str],
    out: Callable[[str], None] = print,
    read: Callable[[str], str] = input,
    interactive: bool = True,
) -> int:
    parser = argparse.ArgumentParser(prog="spawn.script_preview", description=__doc__)
    parser.add_argument("handle", help="the genial's handle, without @")
    parser.add_argument("--go", action="store_true", help="send the one paid call")
    parser.add_argument("--max-usd", type=Decimal, default=None, help="the spend cap")
    parser.add_argument("--text", default=None, help="use this text, word for word")
    args = parser.parse_args(argv)
    spawn_id = await find(args.handle.removeprefix("@"))
    if spawn_id is None:
        out("no spawned genial with that handle")
        return 1
    try:
        spawn = await load(str(spawn_id))
    except NoSuchRun:
        out("that spawn has no saved state")
        return 1
    name = first_name(spawn.persona.core.display_name)
    if args.text is not None:
        return await _own(spawn, args.text, config, name, save, out)
    model, worst, typical = estimate(config)
    out(
        f"{spawn.persona.core.display_name} (@{spawn.persona.core.handle}): {model}, 1 call "
        f"(3 candidates in the one answer, no retry), worst case USD {worst:.4f}, typical "
        f"USD {typical:.4f}"
    )
    if not args.go:
        out(
            "Nothing was sent. Add --go and --max-usd (the worst case is the least cap)."
        )
        return 0
    if args.max_usd is None:
        out("--max-usd is required")
        return 2
    if worst > args.max_usd:
        out(f"the worst case exceeds the cap USD {args.max_usd}: nothing was sent")
        return 2
    assert llm is not None
    candidates = await ask(llm(args.max_usd), spawn.persona, config)
    for number, candidate in enumerate(candidates, start=1):
        out(f"\n--- candidate {number} ---\n{verdict(candidate)}")
    if not interactive:
        out(
            "\nNothing was saved. To use one, run again with --text and its exact words."
        )
        return 0
    answer = read(
        f"\nWhich one (1-{len(candidates)}), your own text, or Enter to cancel? "
    ).strip()
    if not answer:
        out("Nothing was saved.")
        return 0
    if answer.isdigit() and 1 <= int(answer) <= len(candidates):
        chosen = candidates[int(answer) - 1]
        saved(spawn, chosen.text, candidates)
        await save(spawn)
        out(
            f"Saved candidate {answer}. The next intro says exactly this: {chosen.text}"
        )
        return 0
    return await _own(spawn, answer, config, name, save, out, candidates)


async def _own(
    spawn: SpawnRun,
    text: str,
    config: IntroConfig,
    name: str,
    save: Callable[[SpawnRun], Awaitable[None]],
    out: Callable[[str], None],
    shown: Sequence[ScriptAttempt] = (),
) -> int:
    attempt = judge(" ".join(text.split()), config, name=name)
    out(verdict(attempt))
    if attempt.words > config.hard_max_words:
        out(
            f"{attempt.words} words: the video holds at most {config.hard_max_words}. "
            "Nothing was saved."
        )
        return 1
    saved(spawn, attempt.text, shown)
    await save(spawn)
    note = (
        "" if attempt.accepted else " (a check complains: it is used as you wrote it)"
    )
    out(f"Saved{note}. The next intro says exactly this, word for word: {attempt.text}")
    return 0


async def main() -> int:
    from genai_social.container import build_llm, build_tracer
    from genai_social.db.costs import PostgresCostLedger
    from genai_social.llm.gate import SpendGate
    from genai_social.llm.prices import load_price_book
    from genai_social.spawn.calls import SpawnCalls

    settings = get_settings()
    engine = create_engine(settings.database_url)
    sessions = create_sessions(engine)
    store = PostgresSpawnStore(sessions, settings.spawn_dir)

    def make_llm(cap: Decimal) -> SpawnLLM:
        settings.check_credentials()
        calls = SpawnCalls(
            ledger=PostgresCostLedger(sessions),
            prices=load_price_book(),
            personas=None,  # type: ignore[arg-type]
            tracer=build_tracer(settings),
            gate=SpendGate(cap, out=print),
            daily_budget_eur=settings.daily_budget_eur,
            weekly_media_budget_eur=settings.weekly_media_budget_eur,
            usd_to_eur=settings.usd_to_eur,
            persona_daily_budget_eur=settings.persona_daily_budget_eur,
            spawn_daily_usd=settings.spawn_daily_usd,
            spawn_cap_usd=settings.spawn_cap_usd,
        )
        return build_llm(settings, calls)  # type: ignore[return-value]

    try:
        return await run(
            lambda handle: _find(sessions, handle),
            store.load,
            store.save,
            make_llm,
            load_spawn_config().intro,
            sys.argv[1:],
            interactive=sys.stdin.isatty(),
        )
    finally:
        await engine.dispose()


async def _find(sessions: Sessions, handle: str) -> UUID | None:
    async with sessions() as session:
        return await session.scalar(
            select(SpawnRow.id)
            .join(PersonaRow, PersonaRow.id == SpawnRow.persona_id)
            .where(PersonaRow.handle == handle)
            .order_by(SpawnRow.created_at.desc())
            .limit(1)
        )


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
