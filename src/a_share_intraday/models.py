"""Session and review records shared by the fetchers, analyzer, and CLI."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from enum import Enum
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import pandas as pd

from a_share_intraday.errors import NoIntradayDataError

SHANGHAI = ZoneInfo("Asia/Shanghai")

Relation = Literal["above", "below", "near"]
MoveLabel = Literal["up", "down", "flat"]
VolumeLabel = Literal["heavy", "light", "normal"]


class PointKind(str, Enum):
    """A named intraday event. Values are stable and used by the summary."""

    DAY_HIGH = "day_high"
    DAY_LOW = "day_low"
    VWAP_UP = "vwap_up"
    VWAP_DOWN = "vwap_down"
    PREV_UP = "prev_up"
    PREV_DOWN = "prev_down"
    SHARP_UP = "sharp_up"
    SHARP_DOWN = "sharp_down"
    VOLUME_SPIKE = "volume_spike"


@dataclass(frozen=True, eq=False)
class IntradaySession:
    """One symbol's minute bars for a single trading day.

    ``bars`` columns: ``time``, ``price``, ``volume``, ``amount``,
    ``cum_volume``, ``cum_amount``, ``minute_high``, ``minute_low``.
    ``volume`` and ``amount`` are per-minute increments. ``price`` is the
    minute's last price, which is what the overlay chart draws.
    """

    code: str
    name: str
    trade_date: date
    prev_close: float | None
    bars: pd.DataFrame
    source: str
    volume_unit: str
    quote_open: float | None = None
    quote_high: float | None = None
    quote_low: float | None = None
    quote_price: float | None = None
    quote_vwap: float | None = None
    after_hours_volume: float = 0.0

    def __repr__(self) -> str:
        return (
            f"IntradaySession(code={self.code!r}, name={self.name!r}, "
            f"trade_date={self.trade_date}, bars={len(self.bars)}, source={self.source!r})"
        )


@dataclass(frozen=True)
class Extreme:
    time: datetime
    price: float


@dataclass(frozen=True)
class TurningPoint:
    time: datetime
    kind: PointKind
    price: float
    end_time: datetime | None = None
    ref_price: float | None = None
    magnitude: float | None = None


@dataclass(frozen=True)
class LastHalfHour:
    start: datetime
    end: datetime
    start_price: float
    end_price: float
    high: float
    low: float
    return_pct: float
    volume_share: float
    label: MoveLabel
    volume_label: VolumeLabel
    close_vs_vwap: Relation
    close_vs_prev: Relation | None
    finished: bool


@dataclass(frozen=True)
class IntradayAnalysis:
    open_time: datetime
    open_price: float
    close_price: float
    prev_close: float | None
    change_pct: float | None
    gap_pct: float | None
    amplitude: float
    high: Extreme
    low: Extreme
    vwap: tuple[float, ...]
    vwap_method: Literal["turnover", "volume_weighted"]
    cum_volume: float
    cum_amount: float
    turning_points: tuple[TurningPoint, ...]
    last_half_hour: LastHalfHour | None
    session_complete: bool


@dataclass(frozen=True, eq=False)
class ReviewResult:
    code: str
    name: str
    trade_date: date
    summary_markdown: str
    chart_path: Path | None
    summary_path: Path | None
    session: IntradaySession
    analysis: IntradayAnalysis


def shanghai_today() -> date:
    return datetime.now(SHANGHAI).date()


def as_datetime(value: object) -> datetime:
    """Naive Shanghai wall time, which is how A-share minutes are stamped."""
    if isinstance(value, datetime) and type(value) is datetime:
        if value.tzinfo is not None:
            return value.astimezone(SHANGHAI).replace(tzinfo=None)
        return value
    stamp = pd.Timestamp(value)
    if pd.isna(stamp):
        raise ValueError(f"invalid minute timestamp: {value!r}")
    if stamp.tzinfo is not None:
        stamp = stamp.tz_convert(SHANGHAI).tz_localize(None)
    return datetime(
        int(stamp.year),
        int(stamp.month),
        int(stamp.day),
        int(stamp.hour),
        int(stamp.minute),
        int(stamp.second),
    )


def incremental(cumulative: pd.Series) -> pd.Series:
    """Per-bar increments from a cumulative counter.

    A negative step (the counter reset or a bad print) becomes zero so it
    cannot show up as a volume spike.
    """
    values = pd.to_numeric(cumulative, errors="coerce").fillna(0.0).astype(float)
    if values.empty:
        return values
    steps = values.diff()
    amounts = [0.0 if pd.isna(item) else max(float(item), 0.0) for item in steps]
    amounts[0] = max(float(values.iloc[0]), 0.0)
    return pd.Series(amounts, index=values.index, dtype=float)


def make_session(
    *,
    code: str,
    name: str,
    trade_date: date,
    prev_close: float | None,
    bars: pd.DataFrame,
    source: str,
    volume_unit: str,
    quote_open: float | None = None,
    quote_high: float | None = None,
    quote_low: float | None = None,
    quote_price: float | None = None,
    quote_vwap: float | None = None,
    after_hours_volume: float = 0.0,
) -> IntradaySession:
    """Normalize minute rows into the session the analyzer expects.

    Bars after 15:00 are removed from the continuous-auction chart and their
    volume is reported separately. Bars before 09:30 are dropped when the
    regular session is also present.
    """
    frame = pd.DataFrame(bars).reset_index(drop=True)
    missing = [column for column in ("time", "price") if column not in frame.columns]
    if missing:
        raise ValueError(f"bars 缺少列：{', '.join(missing)}")
    if frame.empty:
        raise NoIntradayDataError(f"{code} 没有分时数据。")

    frame["time"] = frame["time"].map(as_datetime)
    frame["price"] = pd.to_numeric(frame["price"], errors="coerce")
    frame = frame.dropna(subset=["time", "price"])
    frame = frame.loc[frame["price"] > 0].copy()
    if frame.empty:
        raise NoIntradayDataError(f"{code} 没有有效的分时价格。")

    frame = frame.sort_values("time").drop_duplicates("time", keep="last").reset_index(drop=True)
    frame = _fill_volume(frame)
    frame = _fill_amount(frame)
    frame = _fill_wicks(frame)

    clock = frame["time"].map(lambda item: item.time())
    after = clock.map(lambda item: item > time(15, 0))
    before = clock.map(lambda item: item < time(9, 30))
    extra = float(frame.loc[after, "volume"].sum()) + float(after_hours_volume)
    keep = ~after
    if bool((keep & ~before).any()):
        keep = keep & ~before
    frame = frame.loc[keep].reset_index(drop=True)
    if frame.empty:
        raise NoIntradayDataError(f"{code} 没有 09:30–15:00 的分时数据。")

    columns = [
        "time",
        "price",
        "volume",
        "amount",
        "cum_volume",
        "cum_amount",
        "minute_high",
        "minute_low",
    ]
    frame = frame[columns].copy()
    frame["time"] = pd.to_datetime(frame["time"])
    return IntradaySession(
        code=code,
        name=name,
        trade_date=trade_date,
        prev_close=prev_close,
        bars=frame,
        source=source,
        volume_unit=volume_unit,
        quote_open=quote_open,
        quote_high=quote_high,
        quote_low=quote_low,
        quote_price=quote_price,
        quote_vwap=quote_vwap,
        after_hours_volume=extra,
    )


def _fill_volume(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    if "volume" not in out.columns:
        if "cum_volume" not in out.columns:
            raise ValueError("bars 需要 volume 或 cum_volume。")
        out["volume"] = incremental(out["cum_volume"])
    else:
        out["volume"] = pd.to_numeric(out["volume"], errors="coerce").fillna(0.0).clip(lower=0.0)
    if "cum_volume" not in out.columns:
        out["cum_volume"] = out["volume"].cumsum()
    else:
        out["cum_volume"] = pd.to_numeric(out["cum_volume"], errors="coerce").fillna(0.0)
    return out


def _fill_amount(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    if "amount" not in out.columns:
        if "cum_amount" in out.columns:
            out["amount"] = incremental(out["cum_amount"])
        else:
            out["amount"] = 0.0
    else:
        out["amount"] = pd.to_numeric(out["amount"], errors="coerce").fillna(0.0).clip(lower=0.0)
    if "cum_amount" not in out.columns:
        out["cum_amount"] = out["amount"].cumsum()
    else:
        out["cum_amount"] = pd.to_numeric(out["cum_amount"], errors="coerce").fillna(0.0)
    return out


def _fill_wicks(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    if "minute_high" not in out.columns:
        out["minute_high"] = out["price"]
    if "minute_low" not in out.columns:
        out["minute_low"] = out["price"]
    out["minute_high"] = pd.to_numeric(out["minute_high"], errors="coerce").fillna(out["price"])
    out["minute_low"] = pd.to_numeric(out["minute_low"], errors="coerce").fillna(out["price"])
    out["minute_high"] = out[["minute_high", "price"]].max(axis=1)
    out["minute_low"] = out[["minute_low", "price"]].min(axis=1)
    return out
