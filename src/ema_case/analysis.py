"""Development-period analyses, with the settings fixed in docs/SPEC_CLARIFICATIONS.md.

They describe the strategy. None of them is used to choose parameters.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

import numpy as np

from ema_case.data import MarketData
from ema_case.execution import Costs, Position, Run, drawdown, simulate
from ema_case.periods import Period
from ema_case.strategy import Params, quick_signals
from ema_case.verdict import profit_factor

SPREADS = ("0", "1", "1.5", "2", "3")
SLIPPAGES = ("0", "0.10", "0.20", "0.50")
COMMISSIONS = ("0", "3.5", "7")
FAST = (10, 15, 20, 25, 30)
SLOW = (40, 50, 60, 80, 100)
STOPS = (1.0, 1.5, 2.0, 2.5, 3.0)
TARGETS = (1.5, 2.0, 3.0, 4.0, 5.0)
SAMPLES = 10_000
SEED = 20270101


def summarise(run: Run) -> dict[str, Any]:
    factor = profit_factor(run.positions)
    return {
        "net": str(run.net),
        "profit_factor": None if factor is None else f"{factor:.6f}",
        "drawdown": f"{drawdown(run):.6f}",
        "trades": len(run.positions),
    }


def _run(data: MarketData, params: Params, period: Period, costs: Costs | None = None) -> Run:
    return simulate(data, quick_signals(data.bars, params, data.contract.size), period, costs)


def cost_tables(data: MarketData, period: Period) -> dict[str, Any]:
    grid = [
        {"spread": spread, "slippage": slip}
        | summarise(_run(data, Params(), period, Costs(Decimal(spread), Decimal(slip))))
        for spread in SPREADS
        for slip in SLIPPAGES
    ]
    fees = [
        {"commission": fee} | summarise(_run(data, Params(), period, Costs(commission_per_lot=Decimal(fee))))
        for fee in COMMISSIONS
    ]
    return {
        "grid": grid,
        "commission": fees,
        "no_swap": summarise(_run(data, Params(), period, Costs(swap=False))),
        "first_tick_spread": summarise(_run(data, Params(), period, Costs(use_first_spread=True))),
    }


def heatmaps(data: MarketData, period: Period) -> dict[str, Any]:
    ema = [
        {"fast": fast, "slow": slow} | summarise(_run(data, Params(fast=fast, slow=slow), period))
        for fast in FAST
        for slow in SLOW
    ]
    exits = [
        {"stop": stop, "target": target} | summarise(_run(data, Params(stop_atr=stop, target_atr=target), period))
        for stop in STOPS
        for target in TARGETS
    ]
    return {"ema": ema, "exits": exits}


def _plus_months(moment: datetime, months: int) -> datetime:
    total = moment.year * 12 + moment.month - 1 + months
    return moment.replace(year=total // 12, month=total % 12 + 1)


def walk_forward(
    data: MarketData, period: Period, train_months: int = 12, test_months: int = 3
) -> list[dict[str, Any]]:
    """Choose the EMA pair with the best training profit, trade it in the following quarter."""
    variants = [Params(fast=fast, slow=slow) for fast in FAST for slow in SLOW]
    answers = {p: quick_signals(data.bars, p, data.contract.size) for p in variants}
    windows = []
    start = period.start
    while (test_end := _plus_months(start, train_months + test_months)) <= period.end:
        test_start = _plus_months(start, train_months)
        train, test = Period("train", start, test_start), Period("test", test_start, test_end)
        best = max(variants, key=lambda p: simulate(data, answers[p], train).net)  # ties: first
        chosen = simulate(data, answers[best], test)
        fixed = simulate(data, answers[Params()], test)
        windows.append(
            {
                "train": f"{start:%Y-%m-%d}",
                "test": f"{test_start:%Y-%m-%d}",
                "test_end": f"{test_end:%Y-%m-%d}",
                "fast": best.fast,
                "slow": best.slow,
                "train_net": str(simulate(data, answers[best], train).net),
                "test_net": str(chosen.net),
                "test_trades": len(chosen.positions),
                "specified_net": str(fixed.net),
                "specified_trades": len(fixed.positions),
            }
        )
        start = _plus_months(start, test_months)
    return windows


def monte_carlo(positions: Sequence[Position], deposit: float = 10_000.0) -> dict[str, Any]:
    """Resampled and reordered trade results. Floats: this is statistics, not accounting."""
    pnl = np.array([float(p.net) for p in positions])
    if len(pnl) == 0:
        raise ValueError("no trades")
    random = np.random.default_rng(SEED)
    drawn = random.choice(pnl, size=(SAMPLES, len(pnl)))
    net = drawn.sum(axis=1)
    losses = -np.minimum(drawn, 0).sum(axis=1)
    factor = np.divide(np.maximum(drawn, 0).sum(axis=1), losses, out=np.full(SAMPLES, np.inf), where=losses > 0)

    def deepest(paths: Any) -> Any:
        equity = np.concatenate([np.full((SAMPLES, 1), deposit), deposit + paths.cumsum(axis=1)], axis=1)
        peak = np.maximum.accumulate(equity, axis=1)
        return ((peak - equity) / peak).max(axis=1)

    shuffled = deepest(random.permuted(np.tile(pnl, (SAMPLES, 1)), axis=1))
    levels = (5, 50, 95)
    return {
        "samples": SAMPLES,
        "seed": SEED,
        "net": [float(x) for x in np.percentile(net, levels)],
        "loss_probability": float((net <= 0).mean()),
        "factor": [float(x) for x in np.percentile(factor, levels, method="nearest")],
        "factor_below_criterion": float((factor < 1.15).mean()),
        "shuffled_drawdown": [float(x) for x in np.percentile(shuffled, levels)],
        "drawdown_above_criterion": float((shuffled > 0.20).mean()),
        "net_samples": net,
        "drawdown_samples": shuffled,
    }


def indicator_check(data: MarketData, params: Params | None = None) -> dict[str, Any]:
    """Largest difference between our indicators and the values MT5 exported, over every bar."""
    from ema_case.strategy import EmaRsiAtr

    strategy = EmaRsiAtr(params, data.contract.size)
    names = ("ema_fast", "ema_slow", "rsi", "atr")
    worst = dict.fromkeys(names, 0.0)
    missing = dict.fromkeys(names, 0)
    exact = dict.fromkeys(names, 0)
    compared = dict.fromkeys(names, 0)
    for bar, expected in zip(data.bars, data.indicators, strict=True):
        strategy.update(bar)
        ours = (strategy.fast.value, strategy.slow.value, strategy.rsi.value, strategy.atr.value)
        for name, a, b in zip(names, ours, expected, strict=True):
            if a is None or b is None:
                missing[name] += (a is None) != (b is None)
            else:
                worst[name] = max(worst[name], abs(a - b))
                exact[name] += a == b
                compared[name] += 1
    return {
        "bars": len(data.bars),
        "largest_difference": worst,
        "compared": compared,
        "bit_identical": exact,
        "one_sided": missing,
    }
