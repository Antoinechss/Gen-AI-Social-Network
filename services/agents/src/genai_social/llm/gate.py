"""The spend gate of a command: one place where every paid call of a run is logged, and
refused above a cap.

`PaidCalls.run` is the one function every paid call goes through (fal, the models,
moderation). Given a gate, it asks it before anything is reserved or sent: the gate logs the
model, the number of calls and the estimated cost in USD, and refuses the call if the run's
total would pass the cap. The cap is 0 unless the person sets it (`--max-usd` on the
commands that pay), so nothing paid runs by default. Agents' workers have no gate: their
limits are the budgets (llm/budget.py).
"""

import logging
from collections.abc import Callable
from decimal import Decimal

from genai_social.agents.reasoning.ports import BudgetExceeded

logger = logging.getLogger(__name__)


class SpendCapExceeded(BudgetExceeded):
    """The run's cap would be passed, so the call wasn't sent."""


class SpendGate:
    def __init__(
        self,
        max_usd: Decimal | int | str = 0,
        *,
        out: Callable[[str], None] | None = None,
    ) -> None:
        """`out` also gets each line (a command prints them); the log gets them always."""
        self.max_usd = Decimal(max_usd)
        if self.max_usd < 0:
            raise ValueError("the cap can't be negative")
        self.total_usd = Decimal(0)
        """What was admitted so far: the calls' worst cases, not their real costs."""
        self.calls = 0
        self._out = out

    def admit(self, model: str, count: int, estimate_usd: Decimal) -> None:
        """Log the call, and refuse it if it would pass the cap. Raises SpendCapExceeded."""
        after = self.total_usd + estimate_usd
        if after > self.max_usd:
            self._say(
                f"REFUSED {model} x{count}: estimated USD {estimate_usd:.4f}, over the "
                f"cap of USD {self.max_usd:.4f} (already USD {self.total_usd:.4f})"
            )
            raise SpendCapExceeded(
                f"{model} x{count} would cost about USD {estimate_usd:.4f}, over this "
                f"run's cap of USD {self.max_usd:.4f} (already USD {self.total_usd:.4f}): "
                "pass --max-usd to raise it"
            )
        self.total_usd = after
        self.calls += count
        self._say(
            f"paid call: {model} x{count}, estimated USD {estimate_usd:.4f} "
            f"(run total USD {after:.4f} of USD {self.max_usd:.4f})"
        )

    def refund(self, estimate_usd: Decimal, count: int = 1) -> None:
        """A call that was admitted but never sent (a budget stopped it)."""
        self.total_usd = max(Decimal(0), self.total_usd - estimate_usd)
        self.calls = max(0, self.calls - count)

    def _say(self, line: str) -> None:
        logger.info(line)
        if self._out is not None:
            self._out(line)
