"""The voice bake-off: `uv run python -m genai_social.bakeoff <command>`.

  plan                what round 1 would ask for, and its worst-case cost (free)
  round1 --paid --max-usd N  make the voices (paid; needs FAL_KEY and the Langfuse keys;
                      without --max-usd it prints the estimate and sends nothing)
  relabel             draw new letters for what is made (free: files are renamed)
  page                write the blind page (page/index.html), from what is made

State is in .bakeoff/ (git-ignored). A job that may have been sent is never sent again.
"""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded, TransientError
from genai_social.bakeoff.page import write_page
from genai_social.bakeoff.plan import DESIGN_MODELS, TEXT
from genai_social.bakeoff.run import (
    Blocked,
    Round1,
    State,
    draw_labels,
    items,
    relabel,
    worst_case_usd,
)
from genai_social.llm.gate import SpendGate
from genai_social.llm.prices import load_price_book
from genai_social.settings import MissingCredentials, Settings

DEFAULT_DIR = SERVICE_ROOT / ".bakeoff"


class _NoPersonas:
    """Round 1's calls have no persona: nothing asks for one."""

    async def get(self, persona_id: object) -> None:
        raise LookupError("the bake-off has no persona")

    async def all(self) -> tuple[()]:
        return ()


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="bakeoff", description=__doc__)
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    paid = commands.add_parser("round1")
    paid.add_argument("--paid", action="store_true", help="say you mean it")
    paid.add_argument("--only", nargs="*", help="item keys, e.g. livia/minimax")
    paid.add_argument(
        "--max-usd",
        type=Decimal,
        help="the most this run may spend; without it, the estimate is printed and "
        "nothing is sent",
    )
    commands.add_parser("relabel")
    commands.add_parser("page")
    return parser.parse_args(argv)


def show_plan(out: Callable[[str], None], only: set[str] | None = None) -> None:
    """The model, the number of calls and the estimated USD of each: what round 1 would
    send, and nothing is sent."""
    prices = load_price_book()
    costs = worst_case_usd(prices, datetime.now(UTC))
    chosen = [i for i in items() if not only or i.key in only]
    out(f"{len(TEXT)} characters of text for every voice; one call each:")
    for item in chosen:
        out(f"  {item.key:16} {DESIGN_MODELS[item.model]:55} USD {costs[item.key]:.4f}")
    out(
        f"{len(chosen)} call(s), estimated total: "
        f"USD {sum((costs[i.key] for i in chosen), Decimal(0)):.4f}"
    )


async def round1(
    settings: Settings, args: argparse.Namespace, out: Callable[[str], None]
) -> int:
    from genai_social.container import _flush, build_tracer
    from genai_social.db.costs import PostgresCostLedger
    from genai_social.db.engine import create_engine, create_sessions
    from genai_social.llm.metering import PaidCalls
    from genai_social.media.http import HttpsClient

    if not args.paid:
        out("round 1 is paid: run it with --paid after `plan`")
        return 2
    if args.max_usd is None:
        show_plan(out, set(args.only) if args.only else None)
        out(
            "Nothing was sent. Run it again with --max-usd AMOUNT (at least the total)."
        )
        return 2
    if settings.fal_key is None:
        raise MissingCredentials("missing FAL_KEY")
    engine = create_engine(settings.database_url)
    tracer = build_tracer(settings)
    try:
        prices = load_price_book()
        calls = PaidCalls(
            ledger=PostgresCostLedger(create_sessions(engine)),
            prices=prices,
            personas=_NoPersonas(),  # type: ignore[arg-type]
            tracer=tracer,
            daily_budget_eur=settings.daily_budget_eur,
            weekly_media_budget_eur=settings.weekly_media_budget_eur,
            usd_to_eur=settings.usd_to_eur,
            gate=SpendGate(args.max_usd, out=out),
        )
        runner = Round1(args.dir, HttpsClient(), settings.fal_key, calls, prices)
        made = await runner.run(set(args.only) if args.only else None)
        out(f"made {len(made)}: {', '.join(made) or 'nothing new'}")
        return 0
    finally:
        await _flush(tracer)
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.command == "plan":
            show_plan(print)
            return 0
        if args.command == "relabel":
            relabel(State(args.dir), draw_labels())
            print("new letters drawn; run `page` again")
            return 0
        if args.command == "page":
            page = write_page(State(args.dir), args.dir / "page")
            print(f"wrote {page}")
            return 0
        return asyncio.run(round1(Settings(), args, print))
    except (
        Blocked,
        MissingCredentials,
        BudgetExceeded,
        StepFailed,
        TransientError,
    ) as problem:
        print(f"failed: {problem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
