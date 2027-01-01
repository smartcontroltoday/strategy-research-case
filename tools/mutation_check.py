# ruff: noqa: E501
"""Break a temporary copy of the code in known ways. Every break must make the tests fail."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parents[1]
MUTATIONS = [
    ("ATR with Wilder smoothing", "indicators.py", "(true_range - self._ranges.popleft()) / n", "(true_range - self.value) / n"),
    ("RSI filter ignored", "strategy.py", " and rsi > p.rsi_level", ""),
    ("cross without the previous bar", "strategy.py", "fast_before <= slow_before and ", ""),
    ("short exits on bid", "execution.py", "shift = _ZERO if way > 0 else spread", "shift = _ZERO"),
    ("long buys at bid", "execution.py", "bar.open + at_open + slip", "bar.open + slip"),
    ("target wins when both levels are hit", "execution.py", "elif way * (bad - held.stop) <= 0:",
     "elif way * (bad - held.stop) <= 0 and not way * (good - held.target) >= 0:"),
    ("gap through the stop fills at the stop", "execution.py", "opening - way * slip, \"sl\"", "held.stop - way * slip, \"sl\""),
    ("order stays pending for a second bar", "execution.py", "        pending = None\n\n", "\n"),
    ("no triple swap", "execution.py", "total += multipliers[day.weekday()]", "total += 1"),
    ("position left open at the end", "execution.py", "elif index == span[-1]:", "elif False:"),
    ("drawdown from closes only", "execution.py", "(peak - mark.worst) / peak", "(peak - mark.close) / peak"),
    ("European clock changes", "servertime.py", 'replace(tzinfo=_NEW_YORK)', 'replace(tzinfo=_BERLIN)'),
    ("negative spreads accepted", "data.py", "if quoted > 0:", "if True:"),
    ("holdout bars load silently", "data.py", "if not holdout_opened:", "if False:"),
    ("holdout opens twice", "holdout.py", 'if earlier[-1]["event"] != "failed":', "if False:"),
    ("holdout allowed in the tester runner", "mt5_runner.py", "if not open_holdout:", "if False:"),
    ("real accounts accepted", "mt5_runner.py", 'if any("demo account" not in kind for kind in kinds):', "if False:"),
    ("one engine is enough for a PASS", "verdict.py", "all(mt5.checks()) and all(python.checks())",
     "all(mt5.checks()) or all(python.checks())"),
    ("match ignores the side", "reconcile.py", "(a.side, hour(a.entry_time))", "(\"buy\", hour(a.entry_time))"),
    ("walk-forward chooses on the test quarter", "analysis.py", "simulate(data, answers[p], train).net",
     "simulate(data, answers[p], test).net"),
]  # fmt: skip


def main() -> int:
    survivors = 0
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "repo"
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".venv", ".git", "out", "broker", "__pycache__"))
        for name, file, old, new in MUTATIONS:
            path = copy / "src" / "ema_case" / file
            original = path.read_text(encoding="utf-8")
            if original.count(old) != 1:
                raise SystemExit(f"{name}: expected one occurrence, found {original.count(old)}")
            path.write_text(original.replace(old, new), encoding="utf-8")
            done = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "--ignore", "tests/test_repository.py"],
                cwd=copy, env={"PYTHONPATH": str(copy / "src"), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True,
            )  # fmt: skip
            path.write_text(original, encoding="utf-8")
            failed = re.search(r"FAILED \S+::(\w+)", done.stdout)
            survivors += done.returncode == 0
            print(
                f"{'SURVIVED' if done.returncode == 0 else 'caught'}: {name} ({failed.group(1) if failed else '-'})",
                flush=True,
            )
    return survivors


if __name__ == "__main__":
    sys.exit(main())
