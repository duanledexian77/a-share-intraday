"""Overlay chart: price, average line, previous close, and volume.

The lunch break is a real gap on the x-axis. The price and average lines are
drawn as separate morning and afternoon segments so they are not joined
across 11:30–13:00.
"""

from __future__ import annotations

from datetime import datetime, time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import FuncFormatter

from a_share_intraday.formatting import format_pct, format_price, price_decimals
from a_share_intraday.models import IntradayAnalysis, IntradaySession, as_datetime

_GAP = 30.0
_OPEN = 9 * 60 + 30
_LUNCH = 11 * 60 + 30
_PM = 13 * 60
_PRICE = "#1f3a5f"
_VWAP = "#d89b0d"
_PREV = "#7b8794"
_UP = "#e24b4b"
_DOWN = "#1aa36a"
_FLAT = "#c5ced6"
_GRID = "#eef1f4"
_MUTED = "#5c6b7a"
_INK = "#1b2430"
_FONT_CANDIDATES = (
    "WenQuanYi Micro Hei",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "SimHei",
    "Microsoft YaHei",
    "PingFang SC",
    "Heiti SC",
    "STHeiti",
    "Arial Unicode MS",
    "Droid Sans Fallback",
)


def render_chart(session: IntradaySession, analysis: IntradayAnalysis, path: Path) -> None:
    """Write a PNG review chart. The Agg backend is used so no display is required."""
    previous = _use_cjk_font()
    try:
        _render(session, analysis, path)
    finally:
        plt.rcParams.update(previous)


def _render(session: IntradaySession, analysis: IntradayAnalysis, path: Path) -> None:
    times = [as_datetime(value) for value in session.bars["time"]]
    price = [float(value) for value in session.bars["price"]]
    volume = [float(value) for value in session.bars["volume"]]
    xs, split = _layout(times)
    reference = analysis.prev_close or analysis.close_price
    font = _font(10)
    title_font = _font(16)
    small = _font(8.5)

    fig = plt.figure(figsize=(11.4, 6.6), dpi=140, facecolor="white")
    grid = fig.add_gridspec(2, 1, height_ratios=[3.25, 1.15], hspace=0.06)
    ax = fig.add_subplot(grid[0, 0])
    axv = fig.add_subplot(grid[1, 0], sharex=ax)
    fig.subplots_adjust(left=0.07, right=0.985, top=0.82, bottom=0.14)

    _header(fig, session, analysis, reference, title_font, font)
    _shade_lunch(ax, axv, split)
    _price_panel(ax, times, xs, price, analysis, reference, font, small)
    _volume_panel(axv, times, xs, price, volume, session, font, small)
    _ticks(ax, axv, times, xs, split, small)
    footer = f"a-share-intraday  ·  {_source_label(session.source)}  ·  仅供复盘，不构成投资建议"
    fig.text(0.07, 0.025, footer, fontproperties=small, color="#98a2b3", ha="left", va="bottom")

    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fig.savefig(path, dpi=140, facecolor="white", bbox_inches="tight", pad_inches=0.28)
    finally:
        plt.close(fig)


def _layout(times: list[datetime]) -> tuple[list[float], bool]:
    has_morning = any(item.time() < time(13, 0) for item in times)
    has_afternoon = any(item.time() >= time(13, 0) for item in times)
    split = has_morning and has_afternoon
    return [_x_of(item, has_morning=has_morning, split=split) for item in times], split


def _x_of(moment: datetime, *, has_morning: bool, split: bool) -> float:
    minutes = moment.hour * 60 + moment.minute
    if not has_morning:
        return float(minutes - _PM)
    if minutes < _PM:
        return float(minutes - _OPEN)
    gap = _GAP if split else 0.0
    return float((_LUNCH - _OPEN) + gap + (minutes - _PM))


def _header(fig, session, analysis, reference, title_font, font) -> None:
    name = session.name if session.name != session.code else session.code
    fig.text(
        0.07,
        0.955,
        f"{name}    {session.code}",
        fontproperties=title_font,
        color=_INK,
        ha="left",
        va="top",
    )
    change = format_pct(analysis.change_pct) if analysis.change_pct is not None else ""
    close = format_price(analysis.close_price, reference)
    subtitle = f"{session.trade_date.isoformat()}      {close}      {change}".rstrip()
    fig.text(
        0.07,
        0.905,
        subtitle,
        fontproperties=font,
        color=_change_color(analysis.change_pct),
        ha="left",
        va="top",
    )
    bits = [f"均价 {format_price(analysis.vwap[-1], reference)}"]
    if analysis.prev_close:
        bits.append(f"昨收 {format_price(analysis.prev_close, reference)}")
    fig.text(
        0.985,
        0.905,
        "    ".join(bits),
        fontproperties=font,
        color=_MUTED,
        ha="right",
        va="top",
    )


def _shade_lunch(ax, axv, split: bool) -> None:
    if not split:
        return
    left = float(_LUNCH - _OPEN)
    right = left + _GAP
    for panel in (ax, axv):
        panel.axvspan(left, right, color="#f4f6f8", zorder=0)
    ax.text(
        (left + right) / 2,
        0.98,
        "午休",
        transform=ax.get_xaxis_transform(),
        ha="center",
        va="top",
        fontproperties=_font(8),
        color="#98a2b3",
        zorder=2,
    )


def _price_panel(ax, times, xs, price, analysis, reference, font, small) -> None:
    _plot_segments(ax, times, xs, price, color=_PRICE, linewidth=1.7, zorder=3)
    _plot_segments(ax, times, xs, list(analysis.vwap), color=_VWAP, linewidth=1.35, zorder=3)
    if analysis.prev_close:
        ax.axhline(analysis.prev_close, color=_PREV, linestyle="--", linewidth=0.9, zorder=1)
    _maybe_tail_line(ax, times, xs)
    levels = list(price) + list(analysis.vwap)
    if analysis.prev_close and min(price) * 0.9 <= analysis.prev_close <= max(price) * 1.1:
        levels.append(analysis.prev_close)
    low, high = min(levels), max(levels)
    span = max(high - low, max(abs(high) * 0.002, 0.02))
    pad = span * 0.16
    ax.set_ylim(low - pad * 0.85, high + pad)
    _annotate_extremes(ax, times, xs, analysis, reference, small)
    decimals = price_decimals(reference)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _pos, d=decimals: f"{value:.{d}f}"))
    ax.set_ylabel("价格", fontproperties=font, color=_MUTED)
    ax.yaxis.grid(True, color=_GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color("#e6e8eb")
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", labelsize=8, colors=_MUTED, length=0)
    ax.tick_params(axis="x", labelbottom=False, length=0)
    legend_x = xs[max(range(len(price)), key=lambda index: price[index])]
    loc = "upper left" if legend_x > (min(xs) + max(xs)) / 2 else "upper right"
    handles = [
        plt.Line2D([0], [0], color=_PRICE, linewidth=1.7, label="价格"),
        plt.Line2D([0], [0], color=_VWAP, linewidth=1.35, label="均价"),
    ]
    if analysis.prev_close:
        handles.append(
            plt.Line2D([0], [0], color=_PREV, linewidth=0.9, linestyle="--", label="昨收")
        )
    legend = ax.legend(handles=handles, loc=loc, frameon=False, prop=_font(9))
    for text in legend.get_texts():
        text.set_color(_INK)


def _volume_panel(axv, times, xs, price, volume, session, font, small) -> None:
    colors = _bar_colors(price, session.prev_close)
    morning = [index for index, moment in enumerate(times) if moment.time() < time(13, 0)]
    afternoon = [index for index, moment in enumerate(times) if moment.time() >= time(13, 0)]
    for indexes in (morning, afternoon):
        if not indexes:
            continue
        axv.bar(
            [xs[index] for index in indexes],
            [volume[index] for index in indexes],
            width=0.72,
            color=[colors[index] for index in indexes],
            linewidth=0,
            zorder=3,
        )
    _maybe_tail_line(axv, times, xs)
    peak = max(volume) if volume else 1.0
    axv.set_ylim(0, peak * 1.18 if peak > 0 else 1)
    axv.yaxis.set_major_formatter(FuncFormatter(_axis_volume))
    axv.set_ylabel(f"成交量（{session.volume_unit}）", fontproperties=font, color=_MUTED)
    axv.yaxis.grid(True, color=_GRID, linewidth=0.8)
    axv.set_axisbelow(True)
    for side in ("top", "right"):
        axv.spines[side].set_visible(False)
    axv.spines["left"].set_color("#e6e8eb")
    axv.spines["bottom"].set_color("#e6e8eb")
    axv.tick_params(axis="y", labelsize=8, colors=_MUTED, length=0)
    axv.tick_params(axis="x", labelsize=8, colors=_MUTED, length=0)
    del small


def _ticks(ax, axv, times, xs, split: bool, small) -> None:
    has_morning = any(item.time() < time(13, 0) for item in times)
    candidates = [
        time(9, 30),
        time(10, 0),
        time(10, 30),
        time(11, 0),
        time(11, 30),
        time(13, 0),
        time(13, 30),
        time(14, 0),
        time(14, 30),
        time(15, 0),
    ]
    if not has_morning:
        candidates = [item for item in candidates if item >= time(13, 0)]
    xmin, xmax = min(xs), max(xs)
    positions: list[float] = []
    labels: list[str] = []
    for clock in candidates:
        probe = datetime.combine(times[0].date(), clock)
        position = _x_of(probe, has_morning=has_morning, split=split)
        if position < xmin - 1 or position > xmax + 1:
            continue
        positions.append(position)
        labels.append(clock.strftime("%H:%M"))
    axv.set_xticks(positions, labels)
    for label in axv.get_xticklabels():
        label.set_fontproperties(small)
    axv.set_xlim(xmin - 2, xmax + 2)
    del ax


def _plot_segments(ax, times, xs, values, **style) -> None:
    groups = (
        [index for index, moment in enumerate(times) if moment.time() < time(13, 0)],
        [index for index, moment in enumerate(times) if moment.time() >= time(13, 0)],
    )
    for indexes in groups:
        if not indexes:
            continue
        ax.plot(
            [xs[index] for index in indexes],
            [values[index] for index in indexes],
            solid_capstyle="round",
            **style,
        )


def _annotate_extremes(ax, times, xs, analysis, reference, small) -> None:
    xmin, xmax = min(xs), max(xs)
    for extreme, label in ((analysis.high, "高"), (analysis.low, "低")):
        index = next((pos for pos, moment in enumerate(times) if moment == extreme.time), None)
        if index is None:
            continue
        x = xs[index]
        y = extreme.price
        x_frac = 0.5 if xmax == xmin else (x - xmin) / (xmax - xmin)
        # Keep the tag in the padded margin: highs sit above the line, lows below it.
        if label == "高":
            va, dy = "bottom", 8
        else:
            va, dy = "top", -10
        if x_frac > 0.78:
            ha, dx = "right", -8
        elif x_frac < 0.12:
            ha, dx = "left", 8
        else:
            ha, dx = "center", 0
        ax.scatter([x], [y], s=18, color=_PRICE, zorder=5)
        ax.annotate(
            f"{label} {format_price(y, reference)}\n{extreme.time:%H:%M}",
            xy=(x, y),
            xytext=(dx, dy),
            textcoords="offset points",
            ha=ha,
            va=va,
            fontproperties=small,
            color=_INK,
            linespacing=1.15,
            zorder=6,
            bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.9},
        )


def _maybe_tail_line(ax, times, xs) -> None:
    has_morning = any(item.time() < time(13, 0) for item in times)
    split = has_morning and any(item.time() >= time(13, 0) for item in times)
    probe = datetime.combine(times[0].date(), time(14, 30))
    position = _x_of(probe, has_morning=has_morning, split=split)
    if min(xs) <= position <= max(xs):
        ax.axvline(position, color="#d5dbe3", linewidth=0.8, linestyle=":", zorder=1)


def _bar_colors(price: list[float], prev_close: float | None) -> list[str]:
    colors: list[str] = []
    for index, current in enumerate(price):
        baseline = price[index - 1] if index else prev_close
        if baseline is None or current == baseline:
            colors.append(_FLAT)
        elif current > baseline:
            colors.append(_UP)
        else:
            colors.append(_DOWN)
    return colors


def _axis_volume(value: float, _pos: object) -> str:
    if abs(value) >= 1e8:
        return f"{value / 1e8:.1f}亿"
    if abs(value) >= 1e4:
        return f"{value / 1e4:.0f}万"
    return f"{value:.0f}"


def _change_color(change: float | None) -> str:
    if change is None or abs(change) < 1e-8:
        return _MUTED
    return "#d23b3b" if change > 0 else "#14804a"


def _source_label(source: str) -> str:
    return {"tencent": "腾讯财经", "sina": "新浪财经"}.get(source, source)


def _use_cjk_font() -> dict[str, object]:
    previous = {
        "font.family": plt.rcParams["font.family"],
        "font.sans-serif": plt.rcParams["font.sans-serif"].copy(),
        "axes.unicode_minus": plt.rcParams["axes.unicode_minus"],
    }
    chosen = _font_name()
    if chosen:
        plt.rcParams["font.family"] = "sans-serif"
        plt.rcParams["font.sans-serif"] = [chosen, "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    return previous


def _font(size: float) -> FontProperties:
    chosen = _font_name()
    if chosen:
        return FontProperties(family=chosen, size=size)
    return FontProperties(size=size)


def _font_name() -> str | None:
    from matplotlib import font_manager

    available = {font.name for font in font_manager.fontManager.ttflist}
    return next((name for name in _FONT_CANDIDATES if name in available), None)
