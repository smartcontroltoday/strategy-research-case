"""Charts of the report. Everything is drawn from files in reports/."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import matplotlib as mpl

mpl.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.figure import Figure

from ema_case import analysis
from ema_case.pipeline import Section
from ema_case.reconcile import Reconciliation
from ema_case.verdict import MAX_DRAWDOWN

BLUE, ORANGE = "#257de0", "#f47230"  # Python, MT5; the same in every chart
RAMP = ("#84b9f3", "#338ced", "#1b64be", "#0e3d7e")
INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
DIVERGING = LinearSegmentedColormap.from_list("profit", ["#dc3c3d", "#efefef", "#257de0"])

plt.rcParams.update(
    {
        "font.size": 9, "axes.edgecolor": AXIS, "axes.labelcolor": MUTED, "text.color": INK,
        "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
        "axes.titlesize": 10, "axes.titlelocation": "left", "legend.frameon": False, "savefig.dpi": 130,
        "svg.hashsalt": "ema-case",
    }
)  # fmt: skip


def _save(figure: Figure, path: Path) -> None:
    figure.tight_layout()
    figure.savefig(path, metadata={"Software": None})
    plt.close(figure)


def _dates(axes: Axes) -> None:
    locator = mdates.AutoDateLocator(minticks=4, maxticks=9)
    axes.xaxis.set_major_locator(locator)
    axes.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))


def equity(section: Section, title: str, path: Path) -> None:
    figure, (top, bottom) = plt.subplots(2, 1, figsize=(8.5, 5.2), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    days = [d for d, _, _ in section.equity]
    top.plot(
        days,
        [e for _, e, _ in section.equity],
        color=BLUE,
        lw=1.4,
        label="Python, equity at each day's close",
    )
    closed = [(section.equity[0][0], 10_000.0)]
    total = 10_000.0
    for p in section.report.positions:
        total += float(p.net)
        closed.append((p.exit_time, total))
    top.step([t for t, _ in closed], [v for _, v in closed], where="post", color=ORANGE, lw=1.4,
             label="MT5, balance after each closed trade")  # fmt: skip
    top.axhline(10_000, color=AXIS, lw=1)
    top.set_title(title)
    top.set_ylabel("USD")
    top.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    top.legend(loc="upper left")
    falls = [100 * f for _, _, f in section.equity]
    bottom.fill_between(days, falls, color=BLUE, alpha=0.25, lw=0)
    bottom.plot(days, falls, color=BLUE, lw=1)
    limit = float(MAX_DRAWDOWN) * 100
    bottom.axhline(limit, color=INK, lw=1, ls="--")
    bottom.annotate("limit for the holdout, 20 %", (days[0], limit), xytext=(2, -3), textcoords="offset points",
                    va="top", fontsize=8, color=MUTED)  # fmt: skip
    bottom.set_ylim(max(limit * 1.1, max(falls) * 1.1), 0)
    bottom.set_title("Drawdown from the running peak, Python, worst case inside each bar")
    bottom.set_ylabel("%")
    _dates(bottom)
    _save(figure, path)


def differences(r: Reconciliation, path: Path) -> None:
    figure, axes = plt.subplots(figsize=(8.5, 2.8))
    times = [p.mt5.entry_time for p in r.pairs if p.mt5]
    axes.axhline(0, color=AXIS, lw=1)
    values = [float(p.difference) for p in r.pairs if p.mt5]
    axes.plot(times, values, "o", ms=4.5, color=BLUE, mec="white", mew=0.5)  # type: ignore[arg-type]
    axes.set_title("Difference per trade, Python minus MT5")
    axes.set_ylabel("USD")
    _dates(axes)
    _save(figure, path)


def costs(content: dict[str, Any], path: Path) -> None:
    figure, axes = plt.subplots(figsize=(8.5, 3.4))
    xs = [float(s) for s in analysis.SPREADS]
    for colour, slip in zip(RAMP, analysis.SLIPPAGES, strict=True):
        ys = [float(r["net"]) for r in content["grid"] if r["slippage"] == slip]
        axes.plot(xs, ys, color=colour, lw=2, marker="o", ms=5, label=f"{float(slip):.2f} USD/oz")
    axes.axhline(0, color=INK, lw=1)
    axes.set_xticks(xs, [f"{x:g}x" for x in xs])
    axes.set_xlabel("Spread relative to the broker's")
    axes.set_ylabel("Net profit, USD")
    axes.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    axes.set_title("Net profit under higher costs, development period")
    axes.legend(title="Slippage per fill", loc="center left", bbox_to_anchor=(1, 0.5))
    _save(figure, path)


def _heat(axes: Axes, rows: Sequence[dict[str, Any]], down: str, across: str, chosen: tuple[Any, Any]) -> None:
    lines = list(dict.fromkeys(r[down] for r in rows))
    columns = list(dict.fromkeys(r[across] for r in rows))
    found = {(r[down], r[across]): float(r["net"]) for r in rows}
    grid = [[found[d, a] for a in columns] for d in lines]
    bound = max(1.0, *(abs(v) for v in found.values()))
    axes.imshow(grid, cmap=DIVERGING, norm=TwoSlopeNorm(0, -bound, bound), aspect="auto")
    for i, d in enumerate(lines):
        for j, a in enumerate(columns):
            value = found[d, a]
            dark = abs(value) > 0.7 * bound
            weight = "bold" if (d, a) == chosen else "normal"
            axes.text(j, i, f"{value:,.0f}", ha="center", va="center", color="white" if dark else INK, weight=weight)
            if (d, a) == chosen:
                axes.add_patch(plt.Rectangle((j - 0.47, i - 0.47), 0.94, 0.94, fill=False, ec=INK, lw=1.8))  # type: ignore[attr-defined]
    axes.set_xticks(range(len(columns)), map(str, columns))
    axes.set_yticks(range(len(lines)), map(str, lines))
    axes.grid(False)
    axes.spines[:].set_visible(False)
    axes.tick_params(length=0)


def heatmaps(content: dict[str, Any], path: Path) -> None:
    figure, (left, right) = plt.subplots(1, 2, figsize=(9.5, 3.6))
    _heat(left, content["ema"], "fast", "slow", (20, 50))
    left.set_title("EMA periods")
    left.set_xlabel("Slow EMA")
    left.set_ylabel("Fast EMA")
    _heat(right, content["exits"], "stop", "target", (1.5, 3.0))
    right.set_title("Exit distances, x ATR")
    right.set_xlabel("Target")
    right.set_ylabel("Stop")
    figure.suptitle("Net profit in USD, development period. Outlined: the specified values", x=0.01, ha="left", size=10)
    _save(figure, path)


def walk_forward(windows: list[dict[str, Any]], path: Path) -> None:
    figure, axes = plt.subplots(figsize=(8.5, 3))
    positions = range(len(windows))
    for shift, key, colour, label in (
        (-0.2, "test_net", BLUE, "EMA pair chosen on the previous 12 months"),
        (0.2, "specified_net", "#9c9c9c", "Specified pair 20/50"),
    ):
        axes.bar([p + shift for p in positions], [float(w[key]) for w in windows], 0.37, color=colour, label=label)
    axes.axhline(0, color=INK, lw=1)
    axes.set_xticks(list(positions), [w["test"][:7] for w in windows])
    axes.set_xlabel("Test quarter, first month")
    axes.set_ylabel("Net profit, USD")
    axes.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    axes.grid(axis="x", visible=False)
    axes.set_title("Walk-forward: out-of-sample quarters")
    axes.legend(loc="best")
    _save(figure, path)


def monte_carlo(mc: dict[str, Any], path: Path) -> None:
    figure, (left, right) = plt.subplots(1, 2, figsize=(9.5, 3))
    left.hist(mc["net_samples"], bins=50, color=BLUE, edgecolor="white", lw=0.5)
    left.axvline(0, color=INK, lw=1)
    left.set_title("Net profit, trades drawn with replacement")
    left.set_xlabel("USD")
    left.xaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    right.hist([100 * x for x in mc["drawdown_samples"]], bins=50, color=BLUE, edgecolor="white", lw=0.5)
    right.axvline(20, color=INK, lw=1, ls="--")
    right.set_title("Drawdown, same trades in random order (dashed: 20 %)")
    right.set_xlabel("%")
    for axes in (left, right):
        axes.set_ylabel("Samples")
        axes.grid(axis="x", visible=False)
    _save(figure, path)
