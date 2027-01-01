"""The periods of SPEC_STRATEGY.md. Boundaries are broker server time, end exclusive."""

from __future__ import annotations

from datetime import datetime
from typing import NamedTuple


class Period(NamedTuple):
    name: str
    start: datetime  # naive server time, inclusive
    end: datetime  # naive server time, exclusive


# Server time has no fixed UTC offset, so these values are deliberately naive; servertime.py converts.
HOLDOUT_START = datetime(2026, 7, 1)  # noqa: DTZ001
DEVELOPMENT = Period("development", datetime(2024, 1, 1), HOLDOUT_START)  # noqa: DTZ001
HOLDOUT = Period("holdout", HOLDOUT_START, datetime(2027, 1, 1))  # noqa: DTZ001
# A part of the development period. Used to rehearse the holdout pipeline before the freeze.
REHEARSAL = Period("rehearsal", datetime(2026, 1, 1), HOLDOUT_START)  # noqa: DTZ001
