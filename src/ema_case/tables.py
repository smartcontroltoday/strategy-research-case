"""Markdown tables for REPORT.md and README.md, written between BEGIN/END markers."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from ema_case import analysis
from ema_case.execution import Position
from ema_case.pipeline import Section
from ema_case.reconcile import CATEGORIES, Reconciliation, reconcile
from ema_case.verdict import MAX_DRAWDOWN, MIN_PROFIT_FACTOR, MIN_TRADES, Result, Verdict, judge, profit_factor


def table(header: Sequence[str], rows: Iterable[Sequence[object]], left: int = 1) -> str:
    """``left`` columns are left-aligned, the rest right-aligned."""
    lines = ["| " + " | ".join(header) + " |"]
    lines.append("|" + "|".join("---" if i < left else "---:" for i in range(len(header))) + "|")
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def money(value: Decimal | str | float) -> str:
    return f"{Decimal(value):,.2f}"


def percent(value: Decimal | str | float, places: int = 2) -> str:
    return f"{Decimal(value) * 100:.{places}f} %"


def ratio(value: Decimal | str | None) -> str:
    return "no losses" if value is None else f"{Decimal(value):.4f}"


def results(section: Section) -> tuple[Result, Result]:
    """(MT5, Python) as the criteria need them."""
    fall = section.report.number("Equity Drawdown Relative") / 100
    return (
        Result.of("MT5", section.report.positions, fall),
        Result.of("Python", section.python, Decimal(section.summary["python"]["drawdown"])),
    )


def reconciliation(section: Section) -> Reconciliation:
    return reconcile(section.report.positions, section.python)


def result_table(section: Section) -> str:
    pair = results(section)
    positions = (section.report.positions, section.python)

    def row(name: str, values: Iterable[str]) -> list[str]:
        return [name, *values]

    return table(
        ("", "MT5", "Python"),
        [
            row("Trades", (str(r.trades) for r in pair)),
            row("Net profit, USD", (money(r.net) for r in pair)),
            row("Profit factor (net of costs)", (ratio(r.factor) for r in pair)),
            row("Maximum equity drawdown", (percent(r.drawdown) for r in pair)),
            row(
                "Winning trades",
                (percent(Decimal(sum(p.net > 0 for p in ps)) / max(len(ps), 1), 1) for ps in positions),
            ),
            row("Swap, USD", (money(sum((p.swap for p in ps), Decimal(0))) for ps in positions)),
            row("Commission, USD", (money(sum((p.commission for p in ps), Decimal(0))) for ps in positions)),
        ],
    )


def match_table(r: Reconciliation) -> str:
    gross = sum((p.mt5.net for p in r.pairs if p.mt5 and p.mt5.net > 0), Decimal(0))
    difference = r.net_python - r.net_mt5
    relative = r.pnl_difference
    return table(
        ("Check", "Result", "Target"),
        [
            ("Trades in MT5 / Python", f"{r.count_mt5} / {r.count_python}", ""),
            ("Matched by side and entry bar", f"{len(r.matched)} ({percent(r.match_rate)})", ">= 95 %"),
            ("Net profit MT5 / Python, USD", f"{money(r.net_mt5)} / {money(r.net_python)}", ""),
            (
                "Net profit difference",
                f"{money(difference)} USD ({'n/a' if relative is None else percent(relative)})",
                "<= 5 %",
            ),
            (
                "Difference relative to MT5 gross profit",
                percent(abs(difference) / gross) if gross else "n/a",
                "",
            ),
            ("Target met", "yes" if r.target_met else "**no**", ""),
        ],
    )


def category_table(r: Reconciliation) -> str:
    return table(
        ("Category", "Cause", "Trades", "Net difference, USD", "Sum of absolute differences, USD"),
        [(name, CATEGORIES[name], n, money(a), money(b)) for name, n, a, b in r.by_category()],
        left=2,
    )


def year_table(section: Section) -> str:
    """Trades and net profit by year of entry and by side."""
    both = (section.report.positions, section.python)
    groups: list[tuple[str, Callable[[Position], bool]]] = [
        (str(year), lambda p, year=year: p.entry_time.year == year)  # type: ignore[misc]
        for year in sorted({p.entry_time.year for p in section.report.positions})
    ]
    groups += [("Long", lambda p: p.side == "buy"), ("Short", lambda p: p.side == "sell")]
    rows = []
    for name, belongs in groups:
        cells: list[str] = []
        for positions in both:
            chosen = [p for p in positions if belongs(p)]
            net = sum((p.net for p in chosen), Decimal(0))
            cells += [str(len(chosen)), money(net), ratio(profit_factor(chosen))]
        rows.append((name, *cells))
    return table(("", "MT5 trades", "MT5 net, USD", "MT5 PF", "Python trades", "Python net, USD", "Python PF"), rows)


def source_table(r: Reconciliation) -> str:
    return table(("Source", "Python minus MT5, USD"), [(k, money(v)) for k, v in r.by_source().items()])


def largest_table(r: Reconciliation, count: int = 5) -> str:
    rows = []
    for p in sorted(r.pairs, key=lambda p: -abs(p.difference))[:count]:
        some = p.mt5 or p.python
        assert some
        prices = [f"{x.entry_price} / {x.exit_price}" if x else "-" for x in (p.mt5, p.python)]
        rows.append((f"{some.entry_time:%Y-%m-%d %H:%M}", some.side, p.category, *prices, money(p.difference)))
    return table(
        (
            "Entry (server time)",
            "Side",
            "Category",
            "MT5 entry / exit",
            "Python entry / exit",
            "Difference, USD",
        ),
        rows,
        3,
    )


def tester_table(section: Section) -> str:
    figures, contract = section.report.figures, section.summary["contract"]
    facts = section.summary["tester"]
    repaired = [x for x in section.summary["repaired_spreads"] if x["server_time"] >= section.summary["server_start"]]
    return table(
        ("Item", "Value"),
        [
            ("Symbol, timeframe, dates given to the tester", f"{figures['Symbol']}, {figures['Period']}"),
            ("First and last bar (server time)", f"{section.summary['first_bar']} / {section.summary['last_bar']}"),
            ("H1 bars in the period / warm-up bars", f"{section.summary['bars']} / {section.summary['warmup_bars']}"),
            ("Modelling", "every tick based on real ticks"),
            ("History quality (as printed)", figures["History Quality"]),
            ("Ticks", f"{int(figures['Ticks']):,}"),
            ("Terminal build", contract["terminal_build"]),
            ("Delayed / lost entries, refused stop levels",
             f"{facts['ea']['delayed_entries']} / {facts['ea']['lost_entries']}, {facts['ea']['level_retries']}"),
            ("Bars with an impossible spread, replaced in Python", len(repaired)),
        ],
        left=2,
    )  # fmt: skip


def contract_table(section: Section) -> str:
    c = section.summary["contract"]
    return table(
        ("Item", "Value"),
        [
            ("Contract size", f"{c['contract_size']} oz per lot"),
            ("Tick size / tick value per lot", f"{c['tick_size']} / {c['tick_value']} USD"),
            ("Minimum stop distance", f"{c['stops_level_points']} points"),
            ("Swap mode", "points per night"),
            ("Swap long / short", f"{float(c['swap_long']):.2f} / {float(c['swap_short']):.2f} points"),
            ("Triple swap", c["swap_triple_day"].capitalize()),
            ("Commission", "none charged in any deal"
             if all(p.commission == 0 for p in section.report.positions) else "see deals"),
            ("Leverage", f"1:{c['leverage']}"),
            ("Execution", c["execution_mode"].removeprefix("SYMBOL_TRADE_EXECUTION_").capitalize()),
            ("Trade session", f"Mon-Fri {c['trade_session_monday']} (quotes from 01:00)"),
        ],
        left=2,
    )  # fmt: skip


def data_notes(section: Section) -> str:
    """The last, whole-period lines and the lines about single days, as the tester wrote them."""
    return "\n".join(["```text", *section.summary["tester"]["data"], "```"])


def indicator_table(section: Section) -> str:
    check = section.summary["indicators"]
    return table(
        ("Indicator", "Values compared", "Bit-identical", "Largest difference", "Defined in one engine only"),
        [
            (name, check["compared"][name], exact, f"{check['largest_difference'][name]:.1e}", check["one_sided"][name])
            for name, exact in check["bit_identical"].items()
        ],
    )


def cost_table(costs: dict[str, Any]) -> str:
    grid = {(r["spread"], r["slippage"]): r for r in costs["grid"]}
    rows = [
        (f"{spread} x", *(f"{money(r['net'])} ({Decimal(r['profit_factor']):.2f})"
                          for slip in analysis.SLIPPAGES for r in [grid[spread, slip]]))
        for spread in analysis.SPREADS
    ]  # fmt: skip
    return table(("Spread", *(f"slippage {s}" for s in analysis.SLIPPAGES)), rows)


def other_cost_table(costs: dict[str, Any]) -> str:
    rows = [(f"Commission {r['commission']} USD per lot and side", r) for r in costs["commission"]]
    rows += [("No swap", costs["no_swap"]), ("Entry spread from the first tick", costs["first_tick_spread"])]
    return table(
        ("Variant", "Net, USD", "Profit factor", "Drawdown", "Trades"),
        [(n, money(r["net"]), ratio(r["profit_factor"]), percent(r["drawdown"]), r["trades"]) for n, r in rows],
    )


def heat_table(rows: list[dict[str, Any]], down: str, across: str) -> str:
    columns = list(dict.fromkeys(r[across] for r in rows))
    lines = list(dict.fromkeys(r[down] for r in rows))
    found = {(r[down], r[across]): r for r in rows}
    return table(
        (f"{down} \\ {across}", *map(str, columns)),
        [(f"**{d}**", *(f"{money(found[d, a]['net'])} ({Decimal(found[d, a]['profit_factor']):.2f})" for a in columns))
         for d in lines],
    )  # fmt: skip


def walk_table(windows: list[dict[str, Any]]) -> str:
    rows: list[tuple[object, ...]] = [
        (
            w["test"],
            f"{w['fast']}/{w['slow']}",
            money(w["train_net"]),
            money(w["test_net"]),
            money(w["specified_net"]),
        )
        for w in windows
    ]
    totals = [sum((Decimal(w[k]) for w in windows), Decimal(0)) for k in ("test_net", "specified_net")]
    rows.append(("**Total**", "", "", *(f"**{money(t)}**" for t in totals)))
    return table(
        ("Test quarter from", "Chosen EMA pair", "Training net", "Test net, chosen", "Test net, 20/50"),
        rows,
        2,
    )


def monte_carlo_table(mc: dict[str, Any]) -> str:
    def three(values: list[float], show: Any) -> tuple[str, ...]:
        return tuple(show(v) for v in values)

    return table(
        ("Quantity", "5 %", "50 %", "95 %", "Probability"),
        [
            ("Net profit, USD (drawn with replacement)", *three(mc["net"], money),
             f"loss: {percent(mc['loss_probability'], 1)}"),
            ("Profit factor (drawn with replacement)", *three(mc["factor"], lambda v: f"{v:.2f}"),
             f"below 1.15: {percent(mc['factor_below_criterion'], 1)}"),
            ("Drawdown on closed trades (reordered)", *three(mc["shuffled_drawdown"], lambda v: percent(v, 1)),
             f"above 20 %: {percent(mc['drawdown_above_criterion'], 1)}"),
        ],
    )  # fmt: skip


def season_table(seasons: dict[str, Any]) -> str:
    return table(
        ("Season", "Days", "Server hour of the Asian peak", "Implied offset"),
        [
            (name, s["days"], f"{s['asian_peak_server_hour']:02d}:00", f"UTC+{s['implied_utc_offset']}")
            for name, s in sorted(seasons.items())
        ],
    )


def verdict_table(pair: tuple[Result, Result]) -> tuple[str, Verdict]:
    verdict = judge(*pair)

    def cell(text: str, passed: bool) -> str:
        return f"{text} ({'pass' if passed else 'FAIL'})"

    both = [(r, r.checks()) for r in pair]
    rows = [
        (f"Profit factor >= {MIN_PROFIT_FACTOR}", *(cell(ratio(r.factor), m[0]) for r, m in both)),
        (f"Maximum equity drawdown <= {MAX_DRAWDOWN * 100:.0f} %",
         *(cell(percent(r.drawdown), m[1]) for r, m in both)),
        (f"At least {MIN_TRADES} trades", *(cell(str(r.trades), m[2]) for r, m in both)),
    ]  # fmt: skip
    text = table(("Criterion", "MT5", "Python"), rows)
    text += f"\n\n**Verdict: {'PASS' if verdict.passed else 'FAIL'}.**"
    if verdict.disagreement:
        text += " The engines disagree on at least one criterion, which the specification counts as FAIL."
    return text, verdict


def log_table(records: list[dict[str, Any]]) -> str:
    return table(
        ("UTC", "Engine", "Event", "Command or detail", "Commit"),
        [(r["utc"], r["engine"], r["event"], f"`{r.get('command') or r.get('detail')}`", r.get("commit", "")[:10])
         for r in records],
        left=5,
    )  # fmt: skip


def development_blocks(section: Section) -> dict[str, str]:
    r = reconciliation(section)
    blocks = {
        "development-results": result_table(section),
        "by-year": year_table(section),
        "match": match_table(r),
        "categories": category_table(r),
        "sources": source_table(r),
        "largest": largest_table(r),
        "tester": tester_table(section),
        "contract": contract_table(section),
        "data-notes": data_notes(section),
        "indicators": indicator_table(section),
        "monte-carlo": monte_carlo_table(analysis.monte_carlo(section.report.positions)),
    }
    if section.analyses:
        a = section.analyses
        blocks |= {
            "costs": cost_table(a["costs"]),
            "other-costs": other_cost_table(a["costs"]),
            "heat-ema": heat_table(a["heatmaps"]["ema"], "fast", "slow"),
            "heat-exits": heat_table(a["heatmaps"]["exits"], "stop", "target"),
            "walk-forward": walk_table(a["walk_forward"]),
            "server-time": season_table(a["server_time"]),
        }
    return blocks


def holdout_blocks(section: Section | None, log: list[dict[str, Any]]) -> dict[str, str]:
    if section is None:
        pending = "_The holdout has not been opened._"
        return dict.fromkeys(
            (
                "verdict",
                "holdout-results",
                "holdout-match",
                "holdout-categories",
                "holdout-tester",
                "holdout-log",
            ),
            pending,
        )
    r = reconciliation(section)
    return {
        "verdict": verdict_table(results(section))[0],
        "holdout-results": result_table(section),
        "holdout-match": match_table(r),
        "holdout-categories": category_table(r),
        "holdout-tester": tester_table(section),
        "holdout-log": log_table(log),
    }


def insert(path: Path, blocks: dict[str, str]) -> None:
    """Replace every marked block of a document. An unknown block name is an error."""
    text = path.read_text(encoding="utf-8")

    def replacement(match: re.Match[str]) -> str:
        name = match.group(1)
        return f"<!-- BEGIN {name} -->\n{blocks[name]}\n<!-- END {name} -->"

    text = re.sub(r"<!-- BEGIN ([\w-]+) -->.*?<!-- END \1 -->", replacement, text, flags=re.S)
    path.write_text(text, encoding="utf-8")
