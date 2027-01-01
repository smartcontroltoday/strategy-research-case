"""From raw tester output to committed results, and from committed results to charts and tables.

Two steps, so that a clean clone without the broker's data can still run the second one:

``compute``  needs data/broker/<period> (not committed) and writes reports/results/<period>
``render``   needs reports/mt5 and reports/results only, and writes the charts and the tables in the documents
"""

from __future__ import annotations

import csv
import json
import re
import shutil
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from honest_bt import check_bars

from ema_case import analysis
from ema_case.data import load_market
from ema_case.execution import Position, Run, executions, simulate
from ema_case.mt5_report import Report, parse_report
from ema_case.periods import Period
from ema_case.servertime import activity_by_season, to_server
from ema_case.strategy import Params, signals

REPORT_NAME = "ema_rsi_atr_report.htm"
_FIELDS = ("side", "entry_time", "entry_price", "exit_time", "exit_price", "reason", "ounces", "gross", "swap",
           "commission", "stop", "target", "ambiguous")  # fmt: skip


def publish_report(raw: Path, destination: Path, private: Sequence[str]) -> int:
    """Copy the tester report. Every occurrence of a ``private`` string is removed and counted.

    Nothing else is touched: without an occurrence the copy is byte-identical.
    """
    destination.mkdir(parents=True, exist_ok=True)
    for image in raw.glob("ema_rsi_atr_report*.png"):
        shutil.copy(image, destination / image.name)
    content = (raw / REPORT_NAME).read_bytes()
    removed = 0
    for word in filter(None, private):
        for encoding in ("utf-16-le", "utf-8"):
            needle = word.encode(encoding)
            removed += content.count(needle)
            content = content.replace(needle, "[removed]".encode(encoding))
    (destination / REPORT_NAME).write_bytes(content)
    return removed


def journal_facts(raw: Path) -> dict[str, Any]:
    """What the tester journal says about its data. The journal itself is not committed."""
    text = (raw / "journal.txt").read_text(encoding="utf-8")
    wanted = re.compile(
        r"XAUUSD ?[:,].*?(?:real ticks begin from .*|real ticks (?:absent|discarded) for .*|generating based on .*"
        r"|history begins from .*)"
    )
    notes = dict.fromkeys(match.group().strip() for match in wanted.finditer(text))
    final = re.search(r"level retries (\d+), delayed entries (\d+), lost entries (\d+)", text)
    if not final:
        raise ValueError("the journal has no closing line of the EA")
    counters = dict(zip(("level_retries", "delayed_entries", "lost_entries"), map(int, final.groups()), strict=True))
    return {"data": list(notes), "ea": counters}


def write_positions(path: Path, positions: Sequence[Position]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(_FIELDS)
        for p in positions:
            values = (getattr(p, name) for name in _FIELDS)
            writer.writerow(
                "" if v is None else v.isoformat(sep=" ") if isinstance(v, datetime) else str(v) for v in values
            )


def read_positions(path: Path) -> tuple[Position, ...]:
    def price(text: str) -> Decimal | None:
        return Decimal(text) if text else None

    with path.open(encoding="utf-8", newline="") as file:
        return tuple(
            Position(
                side="buy" if row["side"] == "buy" else "sell",
                entry_time=datetime.fromisoformat(row["entry_time"]),
                entry_price=Decimal(row["entry_price"]),
                exit_time=datetime.fromisoformat(row["exit_time"]),
                exit_price=Decimal(row["exit_price"]),
                reason="sl" if row["reason"] == "sl" else "tp" if row["reason"] == "tp" else "end",
                ounces=Decimal(row["ounces"]),
                gross=Decimal(row["gross"]),
                swap=Decimal(row["swap"]),
                commission=Decimal(row["commission"]),
                stop=price(row["stop"]),
                target=price(row["target"]),
                ambiguous=row["ambiguous"] == "True",
            )
            for row in csv.DictReader(file)
        )


def write_executions(path: Path, positions: Sequence[Position], symbol: str) -> None:
    rows = executions(positions, symbol)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file, ["trade_id", "symbol", "side", "qty", "price", "ts", "commission"], lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def write_daily_equity(path: Path, run: Run) -> None:
    """One row per server day: equity at the last close and the deepest drawdown of the day."""
    days: dict[date, tuple[Decimal, Decimal]] = {}
    peak = run.deposit
    for mark in run.equity:
        peak = max(peak, mark.best)
        fall = (peak - mark.worst) / peak
        earlier = days.get(mark.server.date(), (Decimal(0), Decimal(0)))[1]
        days[mark.server.date()] = (mark.close, max(earlier, fall))
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(("date", "equity", "drawdown"))
        writer.writerows((day, f"{equity:.2f}", f"{fall:.6f}") for day, (equity, fall) in days.items())


def write_json(path: Path, content: object) -> None:
    path.write_text(json.dumps(content, indent=1, default=str) + "\n", encoding="utf-8")


def compute(
    raw: Path,
    period: Period,
    results: Path,
    *,
    analyses: bool,
    holdout_opened: bool = False,
    tester: bool = True,
) -> Run:
    """Run Python on the exported bars and store everything the documents need.

    ``tester=False`` is for synthetic data, which has no MT5 report.
    """
    data = load_market(raw, holdout_opened=holdout_opened)
    run = simulate(data, signals(data.bars, Params(), data.contract.size), period)
    span = data.span(period)
    results.mkdir(parents=True, exist_ok=True)
    write_positions(results / "python_positions.csv", run.positions)
    write_executions(results / "python_executions.csv", run.positions, data.contract.symbol)
    write_daily_equity(results / "python_equity_daily.csv", run)
    summary: dict[str, Any] = {
        "period": period.name,
        "server_start": period.start,
        "server_end_exclusive": period.end,
        "first_bar": data.server[span[0]],
        "last_bar": data.server[span[-1]],
        "bars": len(span),
        "warmup_bars": span[0],
        "data_fingerprint": data.bars.fingerprint(),
        "quality_errors": len(check_bars(data.bars).errors),
        "repaired_spreads": [{"server_time": t, "points": p} for t, p in data.repaired],
        "python": analysis.summarise(run) | {"ambiguous_bars": sum(p.ambiguous for p in run.positions)},
        "indicators": analysis.indicator_check(data),
        "contract": data.contract.raw,
    }
    if tester:
        report = parse_report(raw / REPORT_NAME, data.contract.size)
        write_executions(results / "mt5_executions.csv", report.positions, data.contract.symbol)
        summary["tester"] = journal_facts(raw)
    write_json(results / "summary.json", summary)
    if analyses:
        write_json(
            results / "analyses.json",
            {
                "costs": analysis.cost_tables(data, period),
                "heatmaps": analysis.heatmaps(data, period),
                "walk_forward": analysis.walk_forward(data, period),
                "server_time": activity_by_season((to_server(bar.ts), int(bar.volume)) for bar in data.bars),
            },
        )
    return run


class Section:
    """One period as stored in the repository."""

    def __init__(self, reports: Path, name: str) -> None:
        results = reports / "results" / name
        self.summary: dict[str, Any] = json.loads((results / "summary.json").read_text(encoding="utf-8"))
        self.python = read_positions(results / "python_positions.csv")
        self.report: Report = parse_report(reports / "mt5" / name / REPORT_NAME)
        with (results / "python_equity_daily.csv").open(encoding="utf-8", newline="") as file:
            self.equity = [
                (date.fromisoformat(r["date"]), float(r["equity"]), float(r["drawdown"])) for r in csv.DictReader(file)
            ]
        path = results / "analyses.json"
        self.analyses: dict[str, Any] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    @staticmethod
    def exists(reports: Path, name: str) -> bool:
        return (reports / "results" / name / "summary.json").exists()
