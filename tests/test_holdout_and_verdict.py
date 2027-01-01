from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

import pytest
from helpers import D

from ema_case import mt5_runner
from ema_case.holdout import HoldoutLockedError, close, open_once, read_log
from ema_case.mt5_runner import Installation, Mt5Error, config_text, run_tester, set_text
from ema_case.periods import DEVELOPMENT, HOLDOUT, REHEARSAL
from ema_case.verdict import Result, judge


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for command in (
        ["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"],
        ["commit", "-q", "--allow-empty", "-m", "start"],
    ):  # fmt: skip
        subprocess.run(["git", "-C", str(tmp_path), *command], check=True)
    return tmp_path


def test_the_holdout_opens_once_per_engine(repo: Path) -> None:
    log = repo / "reports" / "log.jsonl"
    first = open_once(log, "mt5", "ema-case mt5-run holdout --open-holdout", repo)
    close(log, "mt5", "finished", "done")
    assert len(first["commit"]) == 40
    assert first["utc"].endswith("+00:00")
    with pytest.raises(HoldoutLockedError, match="already opened"):
        open_once(log, "mt5", "again", repo, retry_reason="I want another look")
    open_once(log, "python", "ema-case python-run holdout --open-holdout", repo)
    assert [r["event"] for r in read_log(log)] == ["opened", "finished", "opened"]


def test_an_opening_without_a_result_still_counts(repo: Path) -> None:
    log = repo / "log.jsonl"
    open_once(log, "mt5", "x", repo)
    with pytest.raises(HoldoutLockedError):
        open_once(log, "mt5", "x", repo, retry_reason="crash")


def test_a_technical_failure_needs_a_written_reason(repo: Path) -> None:
    log = repo / "log.jsonl"
    open_once(log, "mt5", "x", repo)
    close(log, "mt5", "failed", "no connection")
    with pytest.raises(HoldoutLockedError, match="retry-reason"):
        open_once(log, "mt5", "x", repo)
    assert open_once(log, "mt5", "x", repo, retry_reason="no connection")["retry_reason"] == "no connection"


def test_uncommitted_code_blocks_the_holdout(repo: Path) -> None:
    (repo / "code.py").write_text("a = 1\n")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    with pytest.raises(HoldoutLockedError, match="commit all"):
        open_once(repo / "reports" / "log.jsonl", "mt5", "x", repo)


@pytest.fixture
def mt5(tmp_path: Path) -> Installation:
    return Installation(tmp_path, tmp_path / "wine")


def test_the_runner_refuses_the_holdout_and_foreign_terminals(
    mt5: Installation, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*_: object) -> None:
        raise AssertionError("nothing may be started")

    monkeypatch.setattr(Installation, "start", never)
    monkeypatch.setattr(mt5_runner, "terminal_running", lambda: True)
    with pytest.raises(HoldoutLockedError):
        run_tester(mt5, HOLDOUT.start, HOLDOUT.end, tmp_path / "out")
    with pytest.raises(Mt5Error, match="not ours"):
        run_tester(mt5, DEVELOPMENT.start, DEVELOPMENT.end, tmp_path / "out")


@pytest.mark.parametrize("line", ["real account - hedging mode", "contest account"])
def test_anything_but_a_demo_account_is_stopped(tmp_path: Path, line: str) -> None:
    class Process:
        killed = False

        def kill(self) -> None:
            self.killed = True

    (tmp_path / "20270101.log").write_bytes(f"'1': trading has been enabled, {line}\r\n".encode("utf-16-le"))
    process = Process()
    with pytest.raises(Mt5Error, match="not a demo"):
        mt5_runner._watch(process, tmp_path, {}, 60)  # type: ignore[arg-type]
    assert process.killed


def test_tester_configuration() -> None:
    text = config_text(DEVELOPMENT.start, DEVELOPMENT.end, "r", "p.set")
    for line in ("Enabled=0", "AllowLiveTrading=0", "Model=4", "FromDate=2024.01.01", "ToDate=2026.07.01",
                 "Deposit=10000", "Leverage=1:100", "UseCloud=0", "ShutdownTerminal=1"):  # fmt: skip
        assert line in text.splitlines()
    assert "Login" not in text
    assert "Password" not in text
    assert "InpAllowHoldout=false" in set_text(False)


def test_periods_are_those_of_the_specification() -> None:
    assert (DEVELOPMENT.start, DEVELOPMENT.end) == (datetime(2024, 1, 1), datetime(2026, 7, 1))  # noqa: DTZ001
    assert (HOLDOUT.start, HOLDOUT.end) == (datetime(2026, 7, 1), datetime(2027, 1, 1))  # noqa: DTZ001
    assert REHEARSAL.end <= HOLDOUT.start


def result(factor: str | None = "1.15", fall: str = "0.20", trades: int = 30) -> Result:
    return Result("x", D(0), None if factor is None else D(factor), D(fall), trades)


def test_limits_themselves_pass() -> None:
    assert judge(result(), result()).passed
    assert judge(result(factor=None), result(factor=None)).passed


@pytest.mark.parametrize("bad", [{"factor": "1.1499"}, {"fall": "0.2001"}, {"trades": 29}])
def test_one_missed_criterion_fails_and_disagreement_is_reported(bad: dict[str, object]) -> None:
    missed = result(**bad)  # type: ignore[arg-type]
    both, one = judge(missed, missed), judge(result(), missed)
    assert not both.passed
    assert not both.disagreement
    assert not one.passed
    assert one.disagreement


def test_no_trades_is_not_a_pass() -> None:
    assert result(factor=None, trades=0).checks()[0] is False
