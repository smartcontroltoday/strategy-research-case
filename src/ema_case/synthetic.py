"""Synthetic bars in the EA's export format, for the demo and the tests.

A random walk in whole cents on the broker's trading calendar. There is nothing to find in it. The
indicator columns are computed by this package, so on this file the indicator check proves only that
reading and writing work; the real check uses MT5's own values.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from pathlib import Path

from ema_case.data import BARS_FILE, CONTRACT_FILE
from ema_case.indicators import Atr, Ema, Rsi

_CONTRACT = {
    "symbol": "SYNTHETIC", "digits": "2", "contract_size": "100", "tick_size": "0.01", "tick_value": "1",
    "stops_level_points": "0", "swap_mode": "SYMBOL_SWAP_MODE_POINTS", "swap_long": "-50", "swap_short": "10",
    "swap_triple_day": "WEDNESDAY", "swap_monday": "1", "swap_tuesday": "1", "swap_wednesday": "3",
    "swap_thursday": "1", "swap_friday": "1", "swap_saturday": "0", "swap_sunday": "0", "leverage": "100",
}  # fmt: skip


def write_sample(folder: Path, start: datetime, bars: int, seed: int = 1) -> None:
    """``start`` is server time. Hours 01:00 to 23:00, Monday to Friday, as the broker quotes gold."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / CONTRACT_FILE).open("w", encoding="ascii", newline="\n") as file:
        file.write("key,value\n" + "".join(f"{k},{v}\n" for k, v in _CONTRACT.items()))
    draw = random.Random(seed)
    fast, slow, rsi, atr = Ema(20), Ema(50), Rsi(14), Atr(14)
    price, time, written = 200_000, start, 0
    with (folder / BARS_FILE).open("w", encoding="ascii", newline="\n") as file:
        file.write("server_time,open,high,low,close,tick_volume,spread,first_spread,ema_fast,ema_slow,rsi,atr\n")
        while written < bars:
            if time.weekday() < 5 and time.hour > 0:
                opening = price + draw.randint(-15, 15)
                path = [opening]
                for _ in range(12):
                    path.append(path[-1] + draw.randint(-120, 120))
                price = path[-1]
                high, low = max(path), min(path)
                o, h, low_, c = (x / 100 for x in (opening, high, low, price))
                values = (fast.update(c), slow.update(c), rsi.update(c), atr.update(h, low_, c))
                shown = ",".join("1.7976931348623157e+308" if v is None else repr(v) for v in values)
                spread = draw.randint(10, 30)
                file.write(
                    f"{time:%Y.%m.%d %H:%M},{o:.2f},{h:.2f},{low_:.2f},{c:.2f},{draw.randint(500, 9000)},"
                    f"{spread},{spread + draw.randint(0, 10)},{shown}\n"
                )
                written += 1
            time += timedelta(hours=1)


if __name__ == "__main__":  # python -m ema_case.synthetic: recreate data/sample
    write_sample(Path("data/sample"), datetime(2023, 12, 1, 1), 1500)  # noqa: DTZ001
