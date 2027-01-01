from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from helpers import D

from ema_case.execution import Position
from ema_case.mt5_report import parse_report
from ema_case.pipeline import REPORT_NAME, journal_facts, publish_report, read_positions, write_positions
from ema_case.reconcile import reconcile

T = datetime(2025, 1, 6, 9)  # noqa: DTZ001
HEAD = ["Time", "Deal", "Symbol", "Type", "Direction", "Volume", "Price",
        "Order", "Commission", "Swap", "Profit", "Balance", "Comment"]  # fmt: skip


def html(deals: list[list[str]], width: int = 13) -> bytes:
    def row(cells: list[str]) -> str:
        return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"

    figures = row(["Profit Factor:", "<b>1.12</b>", "Equity Drawdown Relative:", "<b>30.74% (5 175.10)</b>"])
    figures += row(["Total Net Profit:", "<b>-3 369.81</b>"])
    return ("<table>" + figures + row(HEAD[:width]) + "".join(map(row, deals)) + "</table>").encode("utf-16")


BALANCE = ["2025.01.01 00:00:00", "1", "", "balance", "", "", "", "", "0.00", "0.00", "10 000.00", "10 000.00", ""]
OPEN = ["2025.01.06 09:00:00", "2", "XAUUSD", "sell", "in", "0.1", "2631.58", "2", "-0.10", "0.00", "0.00", "", ""]
CLOSE = ["2025.01.06 13:15:38", "3", "XAUUSD", "buy", "out", "0.1", "2639.08", "3", "-0.10", "1.03", "-75.00", "",
         "sl 2639.03"]  # fmt: skip


def test_deals_become_positions(tmp_path: Path) -> None:
    path = tmp_path / "r.htm"
    path.write_bytes(html([BALANCE, OPEN, CLOSE]))
    report = parse_report(path)
    (p,) = report.positions
    assert (p.side, p.reason, p.stop, p.ounces) == ("sell", "sl", D("2639.03"), D(10))
    assert p.net == D("-75.00") + D("1.03") - D("0.20")
    assert report.number("Equity Drawdown Relative") == D("30.74")
    assert report.number("Total Net Profit") == D("-3369.81")


@pytest.mark.parametrize(
    ("deals", "message"),
    [
        ([OPEN], "never closed"),
        ([OPEN, OPEN], "second position"),
        ([OPEN, [*CLOSE[:-1], "so 50%"]], "unknown exit"),
        ([OPEN, [*CLOSE[:5], "0.05", *CLOSE[6:]]], "partial"),
    ],
)
def test_surprises_in_the_report_are_errors(tmp_path: Path, deals: list[list[str]], message: str) -> None:
    path = tmp_path / "r.htm"
    path.write_bytes(html(deals))
    with pytest.raises(ValueError, match=message):
        parse_report(path)


def test_missing_deals_table(tmp_path: Path) -> None:
    path = tmp_path / "r.htm"
    path.write_bytes(html([], width=5))
    with pytest.raises(ValueError, match="no deals"):
        parse_report(path)


def position(**changes: object) -> Position:
    base = Position("buy", T, D(100), T + timedelta(hours=3, minutes=5), D(104), "tp", D(10), D(40), D(0), D(0))
    return replace(base, **changes)  # type: ignore[arg-type]


def python(**changes: object) -> Position:
    return position(**{"exit_time": T + timedelta(hours=3), **changes})


@pytest.mark.parametrize(
    ("mt5", "ours", "category"),
    [
        (position(), python(), "identical"),
        (position(exit_price=D("104.1")), python(), "exit tick"),
        (position(entry_price=D("100.1")), python(), "entry spread"),
        (position(entry_price=D("100.1"), entry_time=T + timedelta(minutes=5)), python(), "delayed entry"),
        (position(reason="sl"), python(), "exit reason differs"),
        (position(), python(reason="sl", ambiguous=True), "both levels in one bar"),
        (position(), python(exit_time=T + timedelta(hours=4)), "exit in another bar"),
    ],
)
def test_categories(mt5: Position, ours: Position, category: str) -> None:
    assert reconcile([mt5], [ours]).pairs[0].category == category


def test_exit_at_the_opening_of_the_session() -> None:
    day = datetime(2025, 1, 7, 1)  # noqa: DTZ001
    mt5 = position(exit_time=day + timedelta(minutes=5), exit_price=D(105))
    assert reconcile([mt5], [python(exit_time=day)]).pairs[0].category == "exit at session open"


def test_unmatched_trades_count_against_the_rate_and_the_money() -> None:
    later = T + timedelta(days=1)
    mt5 = [position(), position(entry_time=later, gross=D(-20))]
    ours = [python(), python(entry_time=later, side="sell", gross=D(5))]
    r = reconcile(mt5, ours)
    assert r.match_rate == D("0.5")
    assert [p.category for p in r.pairs[1:]] == ["only in MT5", "only in Python"]
    assert sum((p.difference for p in r.pairs), D(0)) == r.net_python - r.net_mt5 == D(25)
    assert not r.target_met


def test_target_limits() -> None:
    many = [position(entry_time=T + timedelta(days=i)) for i in range(20)]
    exact = [python(entry_time=p.entry_time) for p in many]
    assert reconcile(many, exact).target_met
    assert reconcile(many, [*exact[:-1], replace(exact[-1], gross=D(80))]).pnl_difference == D("0.05")
    assert reconcile(many, [*exact[:-1], replace(exact[-1], gross=D(80))]).target_met
    assert not reconcile(many, [*exact[:-1], replace(exact[-1], gross=D(81))]).target_met
    assert reconcile(many, exact[:19]).match_rate == D("0.95")


def test_sources_explain_the_whole_difference() -> None:
    mt5 = position(entry_price=D("100.3"), exit_price=D("104.4"), gross=D(41), swap=D("-5.06"))
    r = reconcile([mt5], [python()])
    assert sum(r.by_source().values(), D(0)) == r.net_python - r.net_mt5


def test_positions_survive_the_csv(tmp_path: Path) -> None:
    original = (position(stop=D("98.5"), ambiguous=True), python(side="sell", swap=D("1.03")))
    write_positions(tmp_path / "p.csv", original)
    assert read_positions(tmp_path / "p.csv") == original


def test_publishing_removes_only_private_strings(tmp_path: Path) -> None:
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    clean = html([BALANCE, OPEN, CLOSE])
    (raw / REPORT_NAME).write_bytes(clean)
    (raw / "ema_rsi_atr_report.png").write_bytes(b"png")
    assert publish_report(raw, out, ["123456789", ""]) == 0
    assert (out / REPORT_NAME).read_bytes() == clean
    assert (out / "ema_rsi_atr_report.png").exists()
    (raw / REPORT_NAME).write_bytes(clean + "login 123456789".encode("utf-16-le"))
    assert publish_report(raw, out, ["123456789"]) == 1
    assert "123456789".encode("utf-16-le") not in (out / REPORT_NAME).read_bytes()


def test_journal_facts(tmp_path: Path) -> None:
    (tmp_path / "journal.txt").write_text(
        "XX\t0\t01:00:00\tCore 01\tXAUUSD : real ticks begin from 2025.01.02 00:00:00\n"
        "XX\t0\t01:00:00\tTicks\tXAUUSD : real ticks begin from 2025.01.02 00:00:00\n"
        "XX\t0\t01:00:00\tCore 01\t2025.01.31 EmaRsiAtr: level retries 1, delayed entries 2, lost entries 3\n",
        encoding="utf-8",
    )
    facts = journal_facts(tmp_path)
    assert facts["data"] == ["XAUUSD : real ticks begin from 2025.01.02 00:00:00"]
    assert facts["ea"] == {"level_retries": 1, "delayed_entries": 2, "lost_entries": 3}


def test_money_is_decimal() -> None:
    assert isinstance(position().net, Decimal)


def test_side_is_part_of_the_match() -> None:
    assert reconcile([position(side="sell")], [python(side="sell")]).match_rate == 1
    assert reconcile([position(side="sell")], [python(side="buy")]).match_rate == 0
