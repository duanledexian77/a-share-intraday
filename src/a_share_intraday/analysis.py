"""Intraday statistics: average price, extremes, turns, and the last 30 minutes.

Rules, all clock-time based so a missing minute does not stretch a window,
and none of them cross the lunch break:

* A break of the average line or the previous close must clear about 0.03%
  (and at least half a tick) and hold for five minutes without reclaiming.
* A sharp move is a five-minute return of at least 0.35%, or twice the
  day's typical five-minute move when that is larger. At most three
  non-overlapping moves are kept.
* A volume spike is a minute at least three times the median of the previous
  20 minutes, ignoring the opening auction and the closing auction.
* The last half hour is 14:30 through the last print.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import datetime, time, timedelta
from typing import Literal

import pandas as pd

from a_share_intraday.errors import NoIntradayDataError
from a_share_intraday.models import (
    Extreme,
    IntradayAnalysis,
    IntradaySession,
    LastHalfHour,
    MoveLabel,
    PointKind,
    Relation,
    TurningPoint,
    VolumeLabel,
    as_datetime,
)

CROSS_MARGIN = 0.0003
CROSS_HOLD = timedelta(minutes=5)
CROSS_TAIL = timedelta(minutes=3)
SHARP_WINDOW = timedelta(minutes=5)
SHARP_FLOOR = 0.0035
SHARP_MEDIAN_MULT = 2.0
SPIKE_MULT = 3.0
SPIKE_LOOKBACK = timedelta(minutes=20)
_KIND_PRIORITY = {
    PointKind.DAY_HIGH: 0,
    PointKind.DAY_LOW: 0,
    PointKind.VWAP_UP: 1,
    PointKind.VWAP_DOWN: 1,
    PointKind.PREV_UP: 1,
    PointKind.PREV_DOWN: 1,
    PointKind.SHARP_UP: 2,
    PointKind.SHARP_DOWN: 2,
    PointKind.VOLUME_SPIKE: 3,
}


def analyze(session: IntradaySession) -> IntradayAnalysis:
    """Compute the review statistics for one session."""
    frame = session.bars.reset_index(drop=True)
    if frame.empty:
        raise NoIntradayDataError(f"{session.code} 没有分时数据。")

    times = [as_datetime(value) for value in frame["time"]]
    price = [float(value) for value in frame["price"]]
    volume = [float(value) for value in frame["volume"]]
    vwap, method = _vwap(frame, session.quote_vwap)
    high_index = max(range(len(price)), key=lambda index: price[index])
    low_index = min(range(len(price)), key=lambda index: price[index])
    high = Extreme(times[high_index], price[high_index])
    low = Extreme(times[low_index], price[low_index])

    first = price[0]
    quote_open = session.quote_open
    if quote_open and quote_open > 0 and abs(quote_open - first) / first <= 0.05:
        open_price = float(quote_open)
    else:
        open_price = first
    close_price = price[-1]
    prev = session.prev_close if session.prev_close and session.prev_close > 0 else None
    change = (close_price - prev) / prev if prev else None
    gap = (open_price - prev) / prev if prev else None

    range_high = max(_positive(session.quote_high), float(frame["minute_high"].max()), high.price)
    range_low_candidates = [
        value
        for value in (session.quote_low, float(frame["minute_low"].min()), low.price)
        if value is not None and value > 0
    ]
    range_low = min(range_low_candidates)
    scale = prev or open_price or close_price
    amplitude = (range_high - range_low) / scale if scale else 0.0

    points: list[TurningPoint] = []
    if high.price != low.price or len(price) == 1:
        points.append(TurningPoint(high.time, PointKind.DAY_HIGH, high.price))
        if low.price != high.price:
            points.append(TurningPoint(low.time, PointKind.DAY_LOW, low.price))
    points.extend(_cross_points(times, price, vwap, PointKind.VWAP_UP, PointKind.VWAP_DOWN))
    if prev is not None:
        points.extend(
            _cross_points(
                times,
                price,
                [prev] * len(price),
                PointKind.PREV_UP,
                PointKind.PREV_DOWN,
            )
        )
    points.extend(_sharp_points(times, price))
    points.extend(_spike_points(times, price, volume))

    return IntradayAnalysis(
        open_time=times[0],
        open_price=open_price,
        close_price=close_price,
        prev_close=prev,
        change_pct=change,
        gap_pct=gap,
        amplitude=amplitude,
        high=high,
        low=low,
        vwap=vwap,
        vwap_method=method,
        cum_volume=float(frame["cum_volume"].iloc[-1]),
        cum_amount=float(frame["cum_amount"].iloc[-1]),
        turning_points=_select(points),
        last_half_hour=_last_half_hour(times, price, volume, vwap, prev, amplitude),
        session_complete=_session_complete(times),
    )


def _positive(value: float | None) -> float:
    if value is not None and value > 0:
        return float(value)
    return 0.0


def _vwap(
    frame: pd.DataFrame,
    anchor: float | None,
) -> tuple[tuple[float, ...], Literal["turnover", "volume_weighted"]]:
    price = frame["price"].astype(float)
    volume = frame["volume"].astype(float).clip(lower=0)
    cum_volume = frame["cum_volume"].astype(float)
    cum_amount = frame["cum_amount"].astype(float)
    reference = float(price.median()) if len(price) else 0.0

    weighted_volume = volume.cumsum()
    weighted = (price * volume).cumsum() / weighted_volume.where(weighted_volume > 0)
    per_lot = cum_amount / (cum_volume.where(cum_volume > 0) * 100)
    per_unit = cum_amount / cum_volume.where(cum_volume > 0)
    # An index level is not a yuan price, but amount/volume can still land
    # inside the day's range by coincidence. When the feed publishes an
    # official average, pick the series that reproduces it.
    candidates: list[tuple[Literal["turnover", "volume_weighted"], pd.Series]] = [
        ("turnover", per_lot),
        ("turnover", per_unit),
        ("volume_weighted", weighted),
    ]
    chosen: pd.Series | None = None
    method: Literal["turnover", "volume_weighted"] = "volume_weighted"
    if anchor and anchor > 0:
        best_gap = math.inf
        for candidate_method, series in candidates:
            last = _last_finite(series)
            if last is None:
                continue
            gap = abs(last - anchor) / anchor
            if gap < best_gap:
                best_gap = gap
                chosen = series
                method = candidate_method
        if best_gap > 0.02:
            chosen = None
    if chosen is None:
        if _in_band(per_lot, reference):
            chosen, method = per_lot, "turnover"
        elif _in_band(per_unit, reference):
            chosen, method = per_unit, "turnover"
        else:
            chosen, method = weighted, "volume_weighted"

    filled = chosen.ffill()
    values: list[float] = []
    for raw, fallback in zip(filled.tolist(), price.tolist(), strict=True):
        number = float(raw) if raw is not None and raw == raw else float(fallback)
        values.append(number if math.isfinite(number) else float(fallback))
    return tuple(values), method


def _last_finite(series: pd.Series) -> float | None:
    valid = series.replace([math.inf, -math.inf], math.nan).dropna()
    if valid.empty:
        return None
    return float(valid.iloc[-1])


def _in_band(series: pd.Series, reference: float) -> bool:
    if reference <= 0:
        return False
    valid = series.replace([math.inf, -math.inf], math.nan).dropna()
    if valid.empty:
        return False
    last = float(valid.iloc[-1])
    return 0.5 * reference <= last <= 1.5 * reference


def _cross_points(
    times: Sequence[datetime],
    price: Sequence[float],
    line: Sequence[float],
    up: PointKind,
    down: PointKind,
) -> list[TurningPoint]:
    events = _detect_crosses(times, price, line)
    points: list[TurningPoint] = []
    for index, direction in events:
        kind = up if direction > 0 else down
        points.append(
            TurningPoint(
                time=times[index],
                kind=kind,
                price=price[index],
                ref_price=line[index],
            )
        )
    return points


def _detect_crosses(
    times: Sequence[datetime],
    price: Sequence[float],
    line: Sequence[float],
) -> list[tuple[int, int]]:
    count = len(price)

    def side_at(index: int) -> int | None:
        level = line[index]
        current = price[index]
        if not math.isfinite(level) or not math.isfinite(current) or level == 0:
            return None
        tick = 0.01 if abs(current) >= 1 else 0.001
        band = max(abs(level) * CROSS_MARGIN, tick * 0.5)
        diff = current - level
        if diff >= band:
            return 1
        if diff <= -band:
            return -1
        return None

    def window_ok(start: int, end: int, new_side: int) -> bool:
        confirmed = 0
        for index in range(start, end + 1):
            side = side_at(index)
            if side is None:
                continue
            if side != new_side:
                return False
            confirmed += 1
        return confirmed >= 2

    events: list[tuple[int, int]] = []
    state: int | None = None
    pending_index: int | None = None
    pending_side: int | None = None

    for index in range(count):
        side = side_at(index)
        if pending_index is None:
            if side is None:
                continue
            if state is None:
                if index == 0:
                    state = side
                else:
                    pending_index = index
                    pending_side = side
                continue
            if side != state:
                pending_index = index
                pending_side = side
            continue

        assert pending_side is not None
        elapsed = times[index] - times[pending_index]
        mature = elapsed >= CROSS_HOLD or (index == count - 1 and elapsed >= CROSS_TAIL)
        if not mature:
            continue
        if window_ok(pending_index, index, pending_side):
            events.append((pending_index, pending_side))
            state = pending_side
        pending_index = None
        pending_side = None
        if side is not None and side != state:
            pending_index = index
            pending_side = side
        elif state is None and side is not None:
            state = side
    return events


def _sharp_points(times: Sequence[datetime], price: Sequence[float]) -> list[TurningPoint]:
    moves: list[tuple[int, int, float]] = []
    for index, moment in enumerate(times):
        target = moment - SHARP_WINDOW
        origin: int | None = None
        for earlier in range(index - 1, -1, -1):
            if times[earlier] <= target:
                origin = earlier
                break
        if origin is None or moment - times[origin] > timedelta(minutes=6):
            continue
        if _crosses_lunch(times[origin], moment):
            continue
        base = price[origin]
        if base <= 0:
            continue
        moves.append((origin, index, price[index] / base - 1))
    if not moves:
        return []

    typical = statistics.median(abs(item[2]) for item in moves)
    threshold = max(SHARP_FLOOR, typical * SHARP_MEDIAN_MULT)
    ranked = [item for item in moves if abs(item[2]) >= threshold]
    ranked.sort(key=lambda item: abs(item[2]), reverse=True)
    chosen: list[tuple[int, int, float]] = []
    for start, end, change in ranked:
        if any(not (end < kept[0] or kept[1] < start) for kept in chosen):
            continue
        chosen.append((start, end, change))
        if len(chosen) >= 3:
            break

    points: list[TurningPoint] = []
    for start, end, change in sorted(chosen, key=lambda item: times[item[0]]):
        kind = PointKind.SHARP_UP if change > 0 else PointKind.SHARP_DOWN
        points.append(
            TurningPoint(
                time=times[start],
                end_time=times[end],
                kind=kind,
                price=price[end],
                ref_price=price[start],
                magnitude=change,
            )
        )
    return points


def _spike_points(
    times: Sequence[datetime],
    price: Sequence[float],
    volume: Sequence[float],
) -> list[TurningPoint]:
    found: list[tuple[float, int]] = []
    for index, moment in enumerate(times):
        if _in_auction(moment) or volume[index] <= 0:
            continue
        window_start = moment - SPIKE_LOOKBACK
        history = [
            volume[earlier]
            for earlier in range(index)
            if window_start <= times[earlier] < moment
            and volume[earlier] > 0
            and not _in_auction(times[earlier])
        ]
        if len(history) < 8:
            continue
        median = statistics.median(history)
        if median <= 0:
            continue
        ratio = volume[index] / median
        if ratio >= SPIKE_MULT:
            found.append((ratio, index))

    found.sort(reverse=True)
    chosen: list[tuple[float, int]] = []
    for ratio, index in found:
        if any(abs((times[index] - times[other]).total_seconds()) < 600 for _, other in chosen):
            continue
        chosen.append((ratio, index))
        if len(chosen) >= 2:
            break
    return [
        TurningPoint(
            time=times[index],
            kind=PointKind.VOLUME_SPIKE,
            price=price[index],
            magnitude=ratio,
        )
        for ratio, index in sorted(chosen, key=lambda item: times[item[1]])
    ]


def _last_half_hour(
    times: Sequence[datetime],
    price: Sequence[float],
    volume: Sequence[float],
    vwap: Sequence[float],
    prev: float | None,
    amplitude: float,
) -> LastHalfHour | None:
    indexes = [index for index, moment in enumerate(times) if moment.time() >= time(14, 30)]
    if not indexes:
        return None
    prior = [index for index in range(indexes[0]) if times[index].time() < time(14, 30)]
    baseline = prior[-1] if prior else indexes[0]
    end = indexes[-1]
    start_price = price[baseline]
    end_price = price[end]
    change = end_price / start_price - 1 if start_price else 0.0
    window_price = [price[index] for index in indexes]
    total = sum(volume)
    share = sum(volume[index] for index in indexes) / total if total > 0 else 0.0
    threshold = 0.003 if amplitude < 0.02 else max(0.003, amplitude * 0.15)
    if change >= threshold:
        label: MoveLabel = "up"
    elif change <= -threshold:
        label = "down"
    else:
        label = "flat"
    if share >= 0.18:
        volume_label: VolumeLabel = "heavy"
    elif share <= 0.08:
        volume_label = "light"
    else:
        volume_label = "normal"
    return LastHalfHour(
        start=times[indexes[0]],
        end=times[end],
        start_price=start_price,
        end_price=end_price,
        high=max(window_price),
        low=min(window_price),
        return_pct=change,
        volume_share=share,
        label=label,
        volume_label=volume_label,
        close_vs_vwap=_relation(end_price, vwap[end]),
        close_vs_prev=_relation(end_price, prev) if prev else None,
        finished=times[end].time() >= time(14, 57),
    )


def _relation(price: float, reference: float) -> Relation:
    if reference == 0 or not math.isfinite(reference):
        return "near"
    diff = (price - reference) / abs(reference)
    if diff >= 0.001:
        return "above"
    if diff <= -0.001:
        return "below"
    return "near"


def _session_complete(times: Sequence[datetime]) -> bool:
    if not times:
        return False
    has_morning = any(moment.time() <= time(11, 30) for moment in times)
    has_afternoon = any(moment.time() >= time(13, 0) for moment in times)
    return has_morning and has_afternoon and times[-1].time() >= time(14, 57)


def _crosses_lunch(start: datetime, end: datetime) -> bool:
    return start.time() <= time(11, 30) and end.time() >= time(13, 0)


def _in_auction(moment: datetime) -> bool:
    clock = moment.time()
    if time(9, 30) <= clock <= time(9, 34):
        return True
    return clock >= time(14, 57)


def _select(points: list[TurningPoint]) -> tuple[TurningPoint, ...]:
    def first_last(kind: PointKind, limit: int = 2) -> list[TurningPoint]:
        items = [point for point in points if point.kind is kind]
        items.sort(key=lambda point: point.time)
        if len(items) <= limit:
            return items
        if limit == 1:
            return [items[0]]
        return [items[0], items[-1]]

    sharps = sorted(
        (point for point in points if point.kind in {PointKind.SHARP_UP, PointKind.SHARP_DOWN}),
        key=lambda point: abs(point.magnitude or 0),
        reverse=True,
    )[:3]
    spikes = sorted(
        (point for point in points if point.kind is PointKind.VOLUME_SPIKE),
        key=lambda point: abs(point.magnitude or 0),
        reverse=True,
    )[:2]
    selected = [
        *first_last(PointKind.DAY_HIGH, 1),
        *first_last(PointKind.DAY_LOW, 1),
        *first_last(PointKind.VWAP_UP),
        *first_last(PointKind.VWAP_DOWN),
        *first_last(PointKind.PREV_UP),
        *first_last(PointKind.PREV_DOWN),
        *sharps,
        *spikes,
    ]
    unique: list[TurningPoint] = []
    seen: set[tuple[PointKind, datetime, datetime | None]] = set()
    for point in selected:
        key = (point.kind, point.time, point.end_time)
        if key in seen:
            continue
        seen.add(key)
        unique.append(point)
    unique.sort(key=lambda point: (point.time, point.end_time or point.time, point.kind.value))
    while len(unique) > 8:
        victim = max(
            range(len(unique)),
            key=lambda index: (
                _KIND_PRIORITY.get(unique[index].kind, 9),
                -abs(unique[index].magnitude or 0),
                index,
            ),
        )
        if unique[victim].kind in {PointKind.DAY_HIGH, PointKind.DAY_LOW}:
            break
        unique.pop(victim)
    return tuple(unique)
