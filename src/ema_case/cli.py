"""Command line. ``ema-case all`` regenerates every table and chart."""

from __future__ import annotations

import argparse
import getpass
import shutil
import sys
from pathlib import Path

from ema_case import analysis, charts, holdout, tables
from ema_case.mt5_runner import Installation, Mt5Error, clean, compile_expert, run_tester
from ema_case.periods import DEVELOPMENT, HOLDOUT, REHEARSAL, Period
from ema_case.pipeline import Section, compute, publish_report

PERIODS = {p.name: p for p in (DEVELOPMENT, REHEARSAL, HOLDOUT)}


class Workspace:
    """Paths. A rehearsal is the holdout pipeline on development data, kept out of reports/."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.reports = root / "reports"
        self.log = self.reports / "holdout_log.jsonl"

    def raw(self, period: Period) -> Path:
        return self.root / "data" / "broker" / period.name

    def target(self, period: Period) -> tuple[Path, str]:
        """(reports folder, section name) for the results of ``period``."""
        if period is REHEARSAL:
            return self.root / "out" / "rehearsal" / "reports", HOLDOUT.name
        return self.reports, period.name


def mt5_run(space: Workspace, period: Period, open_holdout: bool, retry_reason: str | None) -> None:
    if period is HOLDOUT:
        if not open_holdout:
            holdout.require_development(period.end)
        mt5 = Installation.from_environment()
        holdout.open_once(space.log, "mt5", _command(), space.root, retry_reason)
    else:
        mt5 = Installation.from_environment()
    raw = space.raw(period)
    shutil.rmtree(raw, ignore_errors=True)
    try:
        login = run_tester(mt5, period.start, period.end, raw, open_holdout=period is HOLDOUT)
    except Mt5Error as error:
        if period is HOLDOUT:
            holdout.close(space.log, "mt5", "failed", str(error).replace(str(space.root), "."))
        raise
    reports, name = space.target(period)
    removed = publish_report(raw, reports / "mt5" / name, (login, getpass.getuser()))
    if period is HOLDOUT:
        holdout.close(space.log, "mt5", "finished", "report and export written")
    print(f"Report published; {removed} private strings removed.")


def python_run(space: Workspace, period: Period, open_holdout: bool, retry_reason: str | None) -> None:
    raw = space.raw(period)
    if not raw.exists():
        raise SystemExit(f"data/broker/{period.name} is missing: run mt5-run {period.name} first (see docs/DATA.md)")
    if period is HOLDOUT:
        if not open_holdout:
            holdout.require_development(period.end)
        holdout.open_once(space.log, "python", _command(), space.root, retry_reason)
    reports, name = space.target(period)
    try:
        compute(
            raw,
            period,
            reports / "results" / name,
            analyses=period is DEVELOPMENT,
            holdout_opened=period is HOLDOUT,
        )
    except Exception as error:
        if period is HOLDOUT:
            holdout.close(space.log, "python", "failed", f"{type(error).__name__}: {error}")
        raise
    if period is HOLDOUT:
        holdout.close(space.log, "python", "finished", "results written")


def render(reports: Path, log: Path, documents: list[Path]) -> None:
    """Charts and tables from committed files."""
    folder = reports / "charts"
    folder.mkdir(parents=True, exist_ok=True)
    development = Section(reports, DEVELOPMENT.name)
    opened = Section(reports, HOLDOUT.name) if Section.exists(reports, HOLDOUT.name) else None
    blocks = tables.development_blocks(development) | tables.holdout_blocks(opened, holdout.read_log(log))
    charts.equity(development, "Development period 2024-01 to 2026-06", folder / "development_equity.png")
    charts.differences(tables.reconciliation(development), folder / "reconciliation.png")
    charts.costs(development.analyses["costs"], folder / "costs.png")
    charts.heatmaps(development.analyses["heatmaps"], folder / "heatmaps.png")
    charts.walk_forward(development.analyses["walk_forward"], folder / "walk_forward.png")
    charts.monte_carlo(analysis.monte_carlo(development.report.positions), folder / "monte_carlo.png")
    if opened:
        charts.equity(opened, "Holdout 2026-07 to 2026-12", folder / "holdout_equity.png")
    for document in documents:
        tables.insert(document, blocks)


def run_all(space: Workspace) -> None:
    if space.raw(DEVELOPMENT).exists():
        print("Broker data found: recomputing the development results and analyses.")
        python_run(space, DEVELOPMENT, False, None)
    else:
        print(
            "data/broker/development is not in this clone (broker data is not redistributed, see docs/DATA.md).\n"
            "NOT recomputed, taken from reports/results as committed: the Python trade list and equity, the indicator\n"
            "check, cost sensitivity, heatmaps, walk-forward and the server time table.\n"
            "Recomputed from the committed trade lists: reconciliation, profit factor, Monte Carlo, verdict."
        )
    print("The holdout is never recomputed here; it was opened by its own commands, see reports/holdout_log.jsonl.")
    documents = [space.root / name for name in ("REPORT.md", "README.md", "docs/DATA.md")]
    render(space.reports, space.log, documents)
    print("Written: reports/charts/*.png and the tables in " + ", ".join(d.name for d in documents))


def rehearse(space: Workspace) -> None:
    """The holdout report, built from the last six months of the development period."""
    reports, _ = space.target(REHEARSAL)
    python_run(space, REHEARSAL, False, None)
    for part in ("mt5", "results"):
        shutil.copytree(space.reports / part / DEVELOPMENT.name, reports / part / DEVELOPMENT.name, dirs_exist_ok=True)
    copy = reports.parent / "REPORT.md"
    shutil.copy(space.root / "REPORT.md", copy)
    render(reports, space.log, [copy])
    print(f"Rehearsal written to {copy.relative_to(space.root)}. Its 'holdout' is 2026-01 to 2026-06.")


def demo(space: Workspace, out: Path) -> None:
    """Everything that needs no MT5, on synthetic data."""
    compute(space.root / "data" / "sample", DEVELOPMENT, out / "results", analyses=False, tester=False)
    from ema_case.demo import describe

    print(describe(space.root / "data" / "sample", out / "results"))


def _command() -> str:
    return "ema-case " + " ".join(sys.argv[1:])


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ema-case", description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository folder")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("all", help="regenerate every chart and table")
    commands.add_parser("demo", help="run the Python side on the synthetic sample")
    commands.add_parser("rehearse", help="build the holdout report from the last development months")
    commands.add_parser("mt5-compile", help="compile the EA")
    commands.add_parser("mt5-clean", help="remove the EA and report files from the MetaTrader installation")
    for name, text in (("mt5-run", "run the Strategy Tester"), ("python-run", "run Python on exported bars")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("period", choices=list(PERIODS))
        sub.add_argument("--open-holdout", action="store_true", help="required for the holdout; logged, works once")
        sub.add_argument("--retry-reason", help="after a technical failure without results")
    options = parser.parse_args(arguments)
    space = Workspace(options.root)
    try:
        if options.command == "all":
            run_all(space)
        elif options.command == "demo":
            demo(space, space.root / "out" / "demo")
        elif options.command == "rehearse":
            rehearse(space)
        elif options.command == "mt5-compile":
            print(compile_expert(Installation.from_environment(), space.root / "mql5" / "EmaRsiAtr.mq5"))
        elif options.command == "mt5-clean":
            clean(Installation.from_environment())
        else:
            action = mt5_run if options.command == "mt5-run" else python_run
            action(space, PERIODS[options.period], options.open_holdout, options.retry_reason)
    except (holdout.HoldoutLockedError, Mt5Error) as error:
        raise SystemExit(f"{type(error).__name__}: {error}") from None
