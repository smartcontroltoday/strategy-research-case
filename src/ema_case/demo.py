"""Text output of ``ema-case demo``."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from honest_bt import audit_lookahead

from ema_case.data import load_market
from ema_case.execution import Costs, drawdown, simulate
from ema_case.periods import DEVELOPMENT
from ema_case.strategy import EmaRsiAtr, Params, signals
from ema_case.verdict import profit_factor


def describe(sample: Path, results: Path) -> str:
    data = load_market(sample)
    answers = signals(data.bars, Params(), data.contract.size)
    span = data.span(DEVELOPMENT)
    audit = audit_lookahead(data.bars, EmaRsiAtr)
    lines = [
        f"Synthetic random walk, {len(data.bars)} H1 bars, {span[0]} of them warm-up. There is no edge to find.",
        f"Look-ahead audit: {'passed' if audit.passed else 'FAILED'} ({audit.runs} runs with a changed future)",
        "",
        f"{'':24}{'trades':>8}{'net USD':>12}{'PF':>8}{'max DD':>9}",
    ]
    for name, costs in (
        ("no spread, no swap", Costs(spread_factor=Decimal(0), swap=False)),
        ("specified costs", Costs()),
        ("plus 0.50 slippage", Costs(slippage=Decimal("0.50"))),
    ):
        run = simulate(data, answers, DEVELOPMENT, costs)
        factor = profit_factor(run.positions)
        shown = "n/a" if factor is None else f"{factor:.2f}"
        lines.append(f"{name:24}{len(run.positions):>8}{run.net:>12,.2f}{shown:>8}{drawdown(run):>9.1%}")
    lines += ["", f"Trade list and equity: {results}"]
    return "\n".join(lines)
