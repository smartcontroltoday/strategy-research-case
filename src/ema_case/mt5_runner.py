"""Compile the EA and run it in the MetaTrader 5 Strategy Tester from the command line (Wine).

Only the tester is used. The start configuration switches automated trading off for charts, and the
EA itself refuses to run outside the tester. The installation is given by two environment variables:

    MT5_WINEPREFIX   Wine prefix that contains "drive_c/Program Files/MetaTrader 5"
    MT5_WINE         path of the wine binary
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ema_case.holdout import require_development

EXPERT = "EmaRsiAtr"
FOLDER = "_portfolio_EmaRsiAtr"
WINDOWS_ROOT = r"C:\Program Files\MetaTrader 5"
EXPORTS = ("EmaRsiAtr_bars.csv", "EmaRsiAtr_contract.csv")


class Mt5Error(RuntimeError):
    """The terminal could not be used. No results were produced."""


@dataclass(frozen=True, slots=True)
class Installation:
    prefix: Path
    wine: Path

    @classmethod
    def from_environment(cls) -> Installation:
        try:
            found = cls(Path(os.environ["MT5_WINEPREFIX"]), Path(os.environ["MT5_WINE"]))
        except KeyError as missing:
            raise Mt5Error(f"set the environment variable {missing}") from None
        if not (found.terminal / "terminal64.exe").exists() or not found.wine.exists():
            raise Mt5Error("MT5_WINEPREFIX or MT5_WINE does not point to an installation")
        return found

    @property
    def terminal(self) -> Path:
        return self.prefix / "drive_c" / "Program Files" / "MetaTrader 5"

    @property
    def expert_dir(self) -> Path:
        return self.terminal / "MQL5" / "Experts" / FOLDER

    def start(self, *arguments: str) -> subprocess.Popen[bytes]:
        env = dict(os.environ, WINEPREFIX=str(self.prefix), WINEDEBUG="-all", WINEDLLOVERRIDES="mscoree=")
        return subprocess.Popen(
            [str(self.wine), *arguments],
            env=env,
            cwd=self.terminal,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def terminal_running() -> bool:
    return subprocess.run(["pgrep", "-f", r"terminal64\.exe"], capture_output=True).returncode == 0


def _read(path: Path) -> str:
    raw = path.read_bytes()
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-16-le", "replace")


def compile_expert(mt5: Installation, source: Path) -> str:
    """Compile and return MetaEditor's result line. Anything but 0 errors, 0 warnings is an error."""
    mt5.expert_dir.mkdir(exist_ok=True)
    shutil.copy(source, mt5.expert_dir / source.name)
    log = mt5.expert_dir / f"{source.stem}.log"
    log.unlink(missing_ok=True)
    (mt5.expert_dir / f"{source.stem}.ex5").unlink(missing_ok=True)
    target = rf"{WINDOWS_ROOT}\MQL5\Experts\{FOLDER}\{source.name}"
    # Through a batch file: MetaEditor needs the quotes inside the argument, which Wine would escape.
    batch = mt5.prefix / "drive_c" / "ema_rsi_atr_compile.bat"
    batch.write_text(f'@"{WINDOWS_ROOT}\\metaeditor64.exe" /compile:"{target}" /log\r\n', encoding="ascii", newline="")
    process = mt5.start("cmd", "/c", r"C:\ema_rsi_atr_compile.bat")
    deadline = time.monotonic() + 180
    text = ""
    while time.monotonic() < deadline:
        time.sleep(1)
        if log.exists() and "Result" in (text := _read(log)):
            break
    else:
        process.kill()
        batch.unlink(missing_ok=True)
        raise Mt5Error("MetaEditor wrote no log")
    batch.unlink(missing_ok=True)
    lines = [line for line in text.splitlines() if " : error" in line or " : warning" in line or "Result" in line]
    if not re.search(r"Result:? 0 errors?, 0 warnings?", lines[-1]):
        raise Mt5Error("\n".join(lines))
    return lines[-1].strip()


def config_text(start: datetime, end: datetime, report: str, parameters: str) -> str:
    """Keys as documented at metatrader5.com/en/terminal/help/start_advanced/start."""
    lines = [
        "[Experts]",
        "Enabled=0",
        "AllowLiveTrading=0",
        "AllowDllImport=0",
        "[Tester]",
        rf"Expert={FOLDER}\{EXPERT}",
        f"ExpertParameters={parameters}",
        "Symbol=XAUUSD",
        "Period=H1",
        "Model=4",  # every tick based on real ticks
        "ExecutionMode=0",
        "Optimization=0",
        "ForwardMode=0",
        f"FromDate={start:%Y.%m.%d}",
        f"ToDate={end:%Y.%m.%d}",
        "Deposit=10000",
        "Currency=USD",
        "Leverage=1:100",
        "UseLocal=1",
        "UseRemote=0",
        "UseCloud=0",
        "Visual=0",
        f"Report={report}",
        "ReplaceReport=1",
        "ShutdownTerminal=1",
    ]
    return "\r\n".join(lines) + "\r\n"


def set_text(allow_holdout: bool) -> str:
    values = {
        "InpFastEma": "20",
        "InpSlowEma": "50",
        "InpRsiPeriod": "14",
        "InpRsiLevel": "50.0",
        "InpAtrPeriod": "14",
        "InpStopAtr": "1.5",
        "InpTargetAtr": "3.0",
        "InpLots": "0.10",
        "InpMagic": "20270101",
        "InpExport": "true",
        "InpAllowHoldout": "true" if allow_holdout else "false",
    }
    return "".join(f"{key}={value}\r\n" for key, value in values.items())


def _new_text(folder: Path, before: dict[Path, int]) -> str:
    """What was added to the log files of ``folder`` since ``before`` was taken."""
    parts = []
    for path in sorted(folder.glob("2*.log")):
        raw = path.read_bytes()[before.get(path, 0) :]
        parts.append(raw.decode("utf-16-le", "replace").lstrip("\ufeff"))
    return "".join(parts)


def _sizes(folder: Path) -> dict[Path, int]:
    return {path: path.stat().st_size for path in folder.glob("2*.log")}


def run_tester(
    mt5: Installation,
    start: datetime,
    end: datetime,
    out: Path,
    *,
    open_holdout: bool = False,
    timeout: int = 7200,
) -> str:
    """Run one test and collect the raw report, exports and tester journal in ``out`` (not committed).

    Returns the account number from the terminal log, so that the caller can prove that a published
    report does not contain it. It must not be printed or stored.
    """
    if not open_holdout:
        require_development(end)
    if terminal_running():
        raise Mt5Error("a MetaTrader terminal is running; it is not ours, so nothing was started or stopped")
    if not (mt5.expert_dir / f"{EXPERT}.ex5").exists():
        raise Mt5Error("compile the EA first")

    name = "ema_rsi_atr_report"
    for old in mt5.terminal.glob(f"{name}*"):
        old.unlink()
    agents = mt5.terminal / "Tester"
    for folder in agents.glob("Agent-*"):
        for export in EXPORTS:
            (folder / "MQL5" / "Files" / export).unlink(missing_ok=True)
    profile = mt5.terminal / "MQL5" / "Profiles" / "Tester"
    parameters = profile / f"{EXPERT}_case.set"
    parameters.write_bytes(set_text(open_holdout).encode("utf-16"))
    config = mt5.prefix / "drive_c" / "ema_rsi_atr.ini"
    config.write_bytes(config_text(start, end, name, parameters.name).encode("utf-16"))

    terminal_log, tester_log = mt5.terminal / "logs", agents / "logs"
    terminal_before, tester_before = _sizes(terminal_log), _sizes(tester_log)
    agent_before = {folder: _sizes(folder / "logs") for folder in agents.glob("Agent-*")}
    process = mt5.start(rf"{WINDOWS_ROOT}\terminal64.exe", r"/config:C:\ema_rsi_atr.ini")
    try:
        login = _watch(process, terminal_log, terminal_before, timeout)
    finally:
        config.unlink(missing_ok=True)
        parameters.unlink(missing_ok=True)

    out.mkdir(parents=True, exist_ok=True)
    journal = _new_text(tester_log, tester_before)
    for folder in agents.glob("Agent-*"):
        journal += _new_text(folder / "logs", agent_before.get(folder, {}))
    (out / "journal.txt").write_text(journal, encoding="utf-8")
    reports = list(mt5.terminal.glob(f"{name}*"))
    if not any(path.suffix in (".htm", ".html") for path in reports):
        raise Mt5Error(f"the tester wrote no report; see {out / 'journal.txt'}")
    for path in reports:
        shutil.move(path, out / path.name)
    for export in EXPORTS:
        found = [p for folder in agents.glob("Agent-*") if (p := folder / "MQL5" / "Files" / export).exists()]
        if len(found) != 1:
            raise Mt5Error(f"expected one {export}, found {len(found)}")
        shutil.move(found[0], out / export)
    return login


def _watch(process: subprocess.Popen[bytes], logs: Path, before: dict[Path, int], timeout: int) -> str:
    """Wait for the terminal to close itself. Stop it if the account is not a demo account."""
    deadline = time.monotonic() + timeout
    verified = False
    while True:
        time.sleep(2)
        text = _new_text(logs, before)
        kinds = re.findall(r"trading has been (?:enabled|disabled)[^\r\n]*", text)
        if any("demo account" not in kind for kind in kinds):
            process.kill()
            raise Mt5Error("the account is not a demo account; stopped")
        verified = verified or bool(kinds)
        if process.poll() is not None and not terminal_running():
            break
        if time.monotonic() > deadline:
            process.kill()
            raise Mt5Error("timeout")
    if not verified:
        raise Mt5Error("the log does not confirm a demo account")
    found = re.search(r"'(\d+)': authorized on", text)
    if not found:
        raise Mt5Error("the log names no account")
    return found.group(1)


def clean(mt5: Installation) -> None:
    """Remove everything this module created in the installation."""
    if mt5.expert_dir.exists():
        shutil.rmtree(mt5.expert_dir)
    for path in mt5.terminal.glob("ema_rsi_atr_report*"):
        path.unlink()
