"""The lock on the holdout. Every opening is logged before anything is run."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ema_case.periods import HOLDOUT_START


class HoldoutLockedError(PermissionError):
    """Data from 2026-07-01 on was requested without permission, or for a second time."""


def require_development(last_exclusive: datetime) -> None:
    """Refuse a period that reaches into the holdout."""
    if last_exclusive > HOLDOUT_START:
        raise HoldoutLockedError(
            f"the period ends after {HOLDOUT_START:%Y-%m-%d}, which is the holdout. "
            "It is opened once, with --open-holdout, when everything else is finished."
        )


def read_log(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _append(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record) + "\n")


def _commit(repo: Path) -> str:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
        ).stdout.strip()

    # The log itself changes between the two runs, and the results of the first run are new files.
    changed = git("status", "--porcelain", "--untracked-files=no", "--", ".", ":!reports")
    if changed:
        raise HoldoutLockedError("commit all code changes before opening the holdout:\n" + changed)
    return git("rev-parse", "HEAD")


def open_once(
    log: Path, engine: str, command: str, repo: Path, retry_reason: str | None = None
) -> dict[str, Any]:
    """Log the opening for one engine. A second one is refused.

    The only exception is a run that failed technically: it must be logged as ``failed`` and the
    repeat needs a written reason.
    """
    earlier = [r for r in read_log(log) if r["engine"] == engine]
    if earlier:
        if earlier[-1]["event"] != "failed":
            raise HoldoutLockedError(f"the holdout was already opened for {engine}: {earlier[-1]}")
        if not retry_reason:
            raise HoldoutLockedError(f"the {engine} run failed before; give --retry-reason to repeat it")
    record: dict[str, Any] = {
        "event": "opened",
        "engine": engine,
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "command": command,
        "commit": _commit(repo),
    }
    if retry_reason:
        record["retry_reason"] = retry_reason
    _append(log, record)
    return record


def close(log: Path, engine: str, event: str, detail: str) -> None:
    """Log the outcome: ``finished`` or ``failed`` (no results produced)."""
    if event not in ("finished", "failed"):
        raise ValueError(event)
    _append(
        log,
        {
            "event": event,
            "engine": engine,
            "utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "detail": detail,
        },
    )
