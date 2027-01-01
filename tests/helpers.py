"""Small hand-made markets."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal

from honest_bt import Bar, Bars

from ema_case.data import Contract, MarketData
from ema_case.servertime import to_utc

D = Decimal
MONDAY = datetime(2024, 1, 8, 10)  # noqa: DTZ001
CONTRACT = Contract("TEST", D(100), D("0.01"), D(-50), D(10), tuple(map(D, (1, 1, 3, 1, 1, 0, 0))), {})


def market(
    rows: Sequence[tuple[float, float, float, float]],
    spread: Sequence[str] | str = "0.20",
    start: datetime = MONDAY,
    times: Sequence[datetime] | None = None,
) -> MarketData:
    """Bars from (open, high, low, close) BID prices, one hour apart unless ``times`` is given."""
    server = tuple(times or (start + timedelta(hours=i) for i in range(len(rows))))
    spreads = tuple(D(s) for s in ([spread] * len(rows) if isinstance(spread, str) else spread))
    bars = Bars(Bar(to_utc(t), "TEST", *(D(str(x)) for x in row), D(1)) for t, row in zip(server, rows, strict=True))
    return MarketData(bars, server, spreads, spreads, ((None,) * 4,) * len(rows), CONTRACT)
