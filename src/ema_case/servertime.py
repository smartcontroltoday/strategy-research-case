"""Broker server time <-> UTC.

The server runs at New York time + 7 hours: UTC+2 in US winter time, UTC+3 in US summer time. The
clock change happens on a Sunday morning, when gold does not trade, so the mapping is unambiguous for
every bar. ``activity_by_season`` produces the evidence, see docs/DATA.md.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

_NEW_YORK = ZoneInfo("America/New_York")
_BERLIN = ZoneInfo("Europe/Berlin")
_SHIFT = timedelta(hours=7)


def to_utc(server: datetime) -> datetime:
    """Naive server time to aware UTC."""
    if server.tzinfo is not None:
        raise ValueError("server time must be naive")
    return (server - _SHIFT).replace(tzinfo=_NEW_YORK).astimezone(UTC)


def to_server(ts: datetime) -> datetime:
    """Aware time to naive server time."""
    if ts.tzinfo is None:
        raise ValueError("need an aware time")
    return ts.astimezone(_NEW_YORK).replace(tzinfo=None) + _SHIFT


def season(day: date) -> str:
    """Which of the two regions is on summer time at noon of ``day``."""
    noon = datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
    us = bool(noon.astimezone(_NEW_YORK).dst())
    eu = bool(noon.astimezone(_BERLIN).dst())
    return {
        (False, False): "US winter, EU winter",
        (True, False): "US summer, EU winter",
        (True, True): "US summer, EU summer",
        (False, True): "US winter, EU summer",
    }[us, eu]


def activity_by_season(bars: Iterable[tuple[datetime, int]]) -> dict[str, dict[str, object]]:
    """Average tick volume per server hour, split by the clock-change calendar.

    Shanghai has no summer time and its gold market opens at 01:00 UTC. The server hour with the
    Asian activity peak therefore reads off the UTC offset directly.
    """
    sums: dict[str, list[int]] = {}
    days: dict[str, set[date]] = {}
    for server, volume in bars:
        key = season(server.date())
        sums.setdefault(key, [0] * 24)[server.hour] += volume
        days.setdefault(key, set()).add(server.date())
    result: dict[str, dict[str, object]] = {}
    for key, hours in sums.items():
        peak = max(range(1, 8), key=lambda h: hours[h])
        result[key] = {
            "days": len(days[key]),
            "asian_peak_server_hour": peak,
            "implied_utc_offset": peak - 1,
            "volume_by_server_hour": [round(v / len(days[key])) for v in hours],
        }
    return result
