"""Read trades and figures from MetaTrader 5's HTML tester report."""

from __future__ import annotations

import html
import itertools
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from ema_case.execution import ExitReason, Position

_DEAL_COLUMNS = (
    "Time", "Deal", "Symbol", "Type", "Direction", "Volume", "Price",
    "Order", "Commission", "Swap", "Profit", "Balance", "Comment",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Report:
    positions: tuple[Position, ...]
    figures: dict[str, str]  # "Profit Factor" -> "1.15", as printed

    def number(self, name: str) -> Decimal:
        """First number of a printed figure: 29.29 for "29.29% (5 175.10)"."""
        found = re.match(r"-?[\d ]+(?:\.\d+)?", self.figures[name])
        if not found:
            raise ValueError(f"{name}: {self.figures[name]!r}")
        return Decimal(found.group().replace(" ", ""))


def decode(raw: bytes) -> str:
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")


def _cells(row: str) -> list[str]:
    found = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S | re.I)
    return [" ".join(html.unescape(re.sub(r"<[^>]+>", "", cell)).split()) for cell in found]


def _money(text: str) -> Decimal:
    return Decimal(text.replace(" ", "") or "0")


def parse_report(path: Path, contract_size: Decimal = Decimal(100)) -> Report:
    """Pair the deals into closed positions. The EA holds one position at a time, which is checked."""
    rows = [_cells(row) for row in re.findall(r"<tr[^>]*>(.*?)</tr>", decode(path.read_bytes()), re.S | re.I)]
    figures: dict[str, str] = {}
    for row in rows:
        for name, value in itertools.pairwise(row):
            if name.endswith(":") and not value.endswith(":"):
                figures.setdefault(name.rstrip(":"), value)

    header = next((i for i, row in enumerate(rows) if tuple(row) == _DEAL_COLUMNS), None)
    if header is None:
        raise ValueError("no deals table in the report")
    positions: list[Position] = []
    entry: dict[str, str] | None = None
    for row in rows[header + 1 :]:
        if len(row) != len(_DEAL_COLUMNS):
            break
        deal = dict(zip(_DEAL_COLUMNS, row, strict=True))
        if deal["Type"] == "balance":
            continue
        if deal["Direction"] == "in":
            if entry is not None:
                raise ValueError(f"second position opened at {deal['Time']}")
            entry = deal
        elif deal["Direction"] == "out" and entry is not None:
            positions.append(_position(entry, deal, contract_size))
            entry = None
        else:
            raise ValueError(f"unexpected deal: {deal}")
    if entry is not None:
        raise ValueError("the last position was never closed")
    return Report(tuple(positions), figures)


def _position(entry: dict[str, str], out: dict[str, str], contract_size: Decimal) -> Position:
    if entry["Volume"] != out["Volume"]:
        raise ValueError("partial close")
    word, _, level = out["Comment"].partition(" ")
    reason: ExitReason
    if word == "sl":
        reason = "sl"
    elif word == "tp":
        reason = "tp"
    elif out["Comment"] == "end of test":
        reason = "end"
    else:
        raise ValueError(f"unknown exit comment {out['Comment']!r}")
    return Position(
        side="buy" if entry["Type"] == "buy" else "sell",
        entry_time=_time(entry["Time"]),
        entry_price=_money(entry["Price"]),
        exit_time=_time(out["Time"]),
        exit_price=_money(out["Price"]),
        reason=reason,
        ounces=Decimal(entry["Volume"]) * contract_size,
        gross=_money(out["Profit"]),
        swap=_money(entry["Swap"]) + _money(out["Swap"]),
        commission=_money(entry["Commission"]) + _money(out["Commission"]),
        stop=Decimal(level) if reason == "sl" else None,
        target=Decimal(level) if reason == "tp" else None,
    )


def _time(text: str) -> datetime:
    return datetime.strptime(text, "%Y.%m.%d %H:%M:%S")  # noqa: DTZ007 (server time)
