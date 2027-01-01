"""Checks on what is committed: frozen specification, order of commits, documents, results."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from ema_case import cli, tables
from ema_case.holdout import HoldoutLockedError, read_log
from ema_case.pipeline import Section

ROOT = Path(__file__).parents[1]
DOCUMENTS = ("REPORT.md", "README.md", "docs/DATA.md")


def test_the_specification_is_frozen() -> None:
    digest = hashlib.sha256((ROOT / "SPEC_STRATEGY.md").read_bytes()).hexdigest()
    assert digest == "862b3a93d0b3ca6c779804c54e2f8f742a791dce93e51880b379f929090f9561"


def first_commit(*paths: str) -> str:
    git = ["git", "-C", str(ROOT)]
    if not (ROOT / ".git").exists() or (ROOT / ".git" / "shallow").exists():
        pytest.skip("needs the full git history")
    lines = subprocess.run(
        [*git, "log", "--reverse", "--format=%H", "--", *paths], capture_output=True, text=True, check=True
    ).stdout.split()
    if not lines:
        pytest.skip(f"{paths} not committed yet")
    return lines[0]


def is_before(a: str, b: str) -> bool:
    command = ["git", "-C", str(ROOT), "merge-base", "--is-ancestor", a, b]
    return a != b and subprocess.run(command, check=False).returncode == 0


def test_criteria_were_committed_before_any_result() -> None:
    specification, results = first_commit("SPEC_STRATEGY.md"), first_commit("reports/results", "reports/mt5")
    assert is_before(specification, results)
    assert is_before(specification, first_commit("mql5/EmaRsiAtr.mq5"))


def test_development_results_reach_the_reconciliation_target() -> None:
    section = Section(ROOT / "reports", "development")
    r = tables.reconciliation(section)
    assert r.target_met
    assert r.count_mt5 > 100
    printed = section.report.number("Total Net Profit")
    assert printed == r.net_mt5  # our reading of the deals adds up to MT5's own figure
    assert abs(tables.results(section)[0].factor - section.report.number("Profit Factor")) < 0.01  # type: ignore[operator]


def test_indicators_are_bit_identical_on_the_committed_check() -> None:
    check = Section(ROOT / "reports", "development").summary["indicators"]
    assert check["compared"] == check["bit_identical"]
    assert set(check["one_sided"].values()) == {0}


def test_one_command_regenerates_charts_and_tables_without_broker_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.copytree(ROOT / "reports", tmp_path / "reports")
    shutil.rmtree(tmp_path / "reports" / "charts")
    (tmp_path / "docs").mkdir()
    for name in DOCUMENTS:
        shutil.copy(ROOT / name, tmp_path / name)
    cli.main(["--root", str(tmp_path), "all"])
    assert "NOT recomputed" in capsys.readouterr().out
    for name in DOCUMENTS:
        assert (tmp_path / name).read_text() == (ROOT / name).read_text(), f"{name}: run `ema-case all`"
    charts = {p.name for p in (ROOT / "reports" / "charts").iterdir()}
    assert {p.name for p in (tmp_path / "reports" / "charts").iterdir()} == charts
    linked = {name for doc in DOCUMENTS for name in re.findall(r"charts/([\w.]+)", (ROOT / doc).read_text())}
    assert linked <= charts


def test_holdout_commands_are_locked_without_the_flag(tmp_path: Path) -> None:
    (tmp_path / "data" / "broker" / "holdout").mkdir(parents=True)
    with pytest.raises(SystemExit, match="HoldoutLockedError"):
        cli.main(["--root", str(tmp_path), "python-run", "holdout"])
    with pytest.raises(HoldoutLockedError):
        cli.mt5_run(cli.Workspace(tmp_path), cli.HOLDOUT, open_holdout=False, retry_reason=None)
    assert not (tmp_path / "reports" / "holdout_log.jsonl").exists()


def test_the_log_shows_one_successful_run_per_engine() -> None:
    records = read_log(ROOT / "reports" / "holdout_log.jsonl")
    if not records:
        pytest.skip("the holdout has not been opened")
    for engine in ("mt5", "python"):
        events = [r["event"] for r in records if r["engine"] == engine]
        assert events.count("finished") == 1
        assert events.count("opened") == events.count("failed") + 1


def test_no_private_data_in_tracked_text() -> None:
    names = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, check=True).stdout
    for name in names.splitlines():
        path = ROOT / name
        if path.suffix in {".png", ".whl", ".lock"} or not path.exists():
            continue
        raw = path.read_bytes()
        text = raw.decode("utf-16") if path.suffix == ".htm" else raw.decode("utf-8")
        assert "/Users/" + "smart" not in text, name
        assert not re.search(r"(?i)\b(login|account)\s*[:=#]\s*\d{5,}", text), name


def test_contract_of_the_execution_files() -> None:
    for engine in ("mt5", "python"):
        header = (ROOT / f"reports/results/development/{engine}_executions.csv").read_text().splitlines()[0]
        assert header == "trade_id,symbol,side,qty,price,ts,commission"


def test_summary_is_valid_json_with_the_contract() -> None:
    summary = json.loads((ROOT / "reports/results/development/summary.json").read_text())
    assert summary["contract"]["leverage"] == "100"
