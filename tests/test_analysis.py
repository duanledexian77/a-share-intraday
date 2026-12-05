from datetime import timedelta

import pandas as pd

from a_share_intraday.analysis import analyze
from a_share_intraday.models import PointKind, make_session
from tests.support import DAY, at, build_session, trading_minutes


def _morning(prices: list[float], start=None):
    if start is None:
        start = at(9, 30)
    rows = []
    moment = start
    for price in prices:
        rows.append((moment, price, 1000.0))
        moment += timedelta(minutes=1)
    return rows


def test_official_average_breaks_an_index_coincidence() -> None:
    # amount/volume (=100) sits inside the price range, while the published
    # average matches the volume-weighted level (105).
    frame = pd.DataFrame(
        {
            "time": [at(9, 30), at(9, 31)],
            "price": [100.0, 110.0],
            "volume": [100.0, 100.0],
            "amount": [10000.0, 10000.0],
        }
    )
    frame["cum_volume"] = frame["volume"].cumsum()
    frame["cum_amount"] = frame["amount"].cumsum()
    session = make_session(
        code="sz399006",
        name="创业板指",
        trade_date=DAY,
        prev_close=100.0,
        bars=frame,
        source="tencent",
        volume_unit="手",
        quote_vwap=105.0,
    )
    stats = analyze(session)
    assert stats.vwap_method == "volume_weighted"
    assert stats.vwap[-1] == pytest_approx(105.0)


def test_sustained_break_of_average_and_previous_close() -> None:
    prices = [101.0] * 8 + [99.0] * 12
    stats = analyze(build_session(_morning(prices), prev_close=100.0))
    kinds = [point.kind for point in stats.turning_points]
    assert PointKind.VWAP_DOWN in kinds
    assert PointKind.PREV_DOWN in kinds
    vwap_break = next(point for point in stats.turning_points if point.kind is PointKind.VWAP_DOWN)
    assert vwap_break.time == at(9, 38)


def test_one_minute_dip_is_not_a_break() -> None:
    prices = [101.0, 101.0, 99.0, 101.0, 101.0, 101.0, 101.0, 101.0, 101.0]
    stats = analyze(build_session(_morning(prices), prev_close=100.0))
    assert PointKind.VWAP_DOWN not in [point.kind for point in stats.turning_points]
    assert PointKind.PREV_DOWN not in [point.kind for point in stats.turning_points]


def test_sharp_drop_and_lunch_gap_is_not_a_five_minute_move() -> None:
    rows = [(at(11, 28), 100.0, 1000.0), (at(11, 29), 100.0, 1000.0), (at(11, 30), 100.0, 1000.0)]
    rows += [(at(13, minute), 90.0, 1000.0) for minute in range(0, 8)]
    # A real five-minute slide inside the afternoon, after the lunch gap.
    slide = [90.0, 89.6, 89.2, 88.8, 88.4, 88.0]
    for offset, price in enumerate(slide):
        rows.append((at(13, 20 + offset), price, 1000.0))
    stats = analyze(build_session(rows, prev_close=100.0))
    downs = [point for point in stats.turning_points if point.kind is PointKind.SHARP_DOWN]
    assert downs
    assert all(point.time.hour == 13 and point.time.minute >= 20 for point in downs)
    assert all(point.end_time is not None and point.end_time.hour == 13 for point in downs)


def test_opening_auction_volume_is_not_a_spike_but_a_later_one_is() -> None:
    rows = []
    moment = at(9, 30)
    for index in range(40):
        volume = 5000.0 if index == 0 else 100.0
        if index == 30:
            volume = 800.0
        rows.append((moment, 100.0, volume))
        moment += timedelta(minutes=1)
    stats = analyze(build_session(rows, prev_close=100.0))
    spikes = [point for point in stats.turning_points if point.kind is PointKind.VOLUME_SPIKE]
    assert len(spikes) == 1
    assert spikes[0].time == at(10, 0)
    assert spikes[0].magnitude is not None and spikes[0].magnitude >= 3


def test_last_half_hour_rally() -> None:
    rows = []
    for moment in trading_minutes(DAY):
        if moment.hour < 14 or (moment.hour == 14 and moment.minute < 30):
            price = 100.0
        else:
            steps = (moment.hour * 60 + moment.minute) - (14 * 60 + 30)
            price = 100.0 + steps / 30
        rows.append((moment, price, 1000.0))
    stats = analyze(build_session(rows, prev_close=100.0))
    last = stats.last_half_hour
    assert last is not None
    assert last.label == "up"
    assert last.volume_label == "normal"
    assert last.finished
    assert last.return_pct == pytest_approx(0.01)


def pytest_approx(value: float):
    import pytest

    return pytest.approx(value, abs=1e-6)
