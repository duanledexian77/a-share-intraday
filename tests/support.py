"""Session builders for tests. No network."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from a_share_intraday.models import make_session

DAY = date(2026, 12, 4)


def at(hour: int, minute: int, day: date = DAY) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute)


def trading_minutes(day: date = DAY) -> list[datetime]:
    times: list[datetime] = []
    moment = datetime(day.year, day.month, day.day, 9, 30)
    end = datetime(day.year, day.month, day.day, 11, 30)
    while moment <= end:
        times.append(moment)
        moment += timedelta(minutes=1)
    moment = datetime(day.year, day.month, day.day, 13, 0)
    end = datetime(day.year, day.month, day.day, 15, 0)
    while moment <= end:
        times.append(moment)
        moment += timedelta(minutes=1)
    return times


def build_session(rows, **kwargs):
    """``rows`` is ``(datetime, price, volume)``.

    Amount is ``price * volume * 100`` so a stock-style turnover VWAP matches
    the volume-weighted price unless ``amount_scale`` is ``"index"``.
    """
    amount_scale = kwargs.pop("amount_scale", "stock")
    amount_multiplier = 0.0 if amount_scale == "index" else 100.0
    frame = pd.DataFrame(
        {
            "time": [row[0] for row in rows],
            "price": [row[1] for row in rows],
            "volume": [row[2] for row in rows],
            "amount": [row[1] * row[2] * amount_multiplier for row in rows],
        }
    )
    frame["cum_volume"] = frame["volume"].cumsum()
    frame["cum_amount"] = frame["amount"].cumsum()
    defaults = {
        "code": "sh600000",
        "name": "测试",
        "trade_date": DAY,
        "prev_close": 100.0,
        "source": "fixture",
        "volume_unit": "手",
    }
    defaults.update(kwargs)
    return make_session(bars=frame, **defaults)
