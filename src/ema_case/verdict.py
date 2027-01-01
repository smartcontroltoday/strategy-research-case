"""The pass criteria of SPEC_STRATEGY.md, applied mechanically."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from ema_case.execution import Position

MIN_PROFIT_FACTOR = Decimal("1.15")
MAX_DRAWDOWN = Decimal("0.20")
MIN_TRADES = 30


def profit_factor(positions: Sequence[Position]) -> Decimal | None:
    """Net of costs per trade. ``None`` means there was no losing trade."""
    wins = sum((p.net for p in positions if p.net > 0), Decimal(0))
    losses = -sum((p.net for p in positions if p.net < 0), Decimal(0))
    return wins / losses if losses else None


@dataclass(frozen=True, slots=True)
class Result:
    """What the criteria need from one engine."""

    engine: str
    net: Decimal
    factor: Decimal | None
    drawdown: Decimal  # fraction of the peak
    trades: int

    @classmethod
    def of(cls, engine: str, positions: Sequence[Position], drawdown: Decimal) -> Result:
        net = sum((p.net for p in positions), Decimal(0))
        return cls(engine, net, profit_factor(positions), drawdown, len(positions))

    def checks(self) -> tuple[bool, bool, bool]:
        return (
            self.trades > 0 and (self.factor is None or self.factor >= MIN_PROFIT_FACTOR),
            self.drawdown <= MAX_DRAWDOWN,
            self.trades >= MIN_TRADES,
        )


@dataclass(frozen=True, slots=True)
class Verdict:
    passed: bool
    disagreement: bool  # the engines differ on at least one criterion


def judge(mt5: Result, python: Result) -> Verdict:
    """PASS needs all criteria in both engines. A disagreement therefore always means FAIL."""
    return Verdict(all(mt5.checks()) and all(python.checks()), mt5.checks() != python.checks())
