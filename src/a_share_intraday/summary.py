"""Chinese markdown review assembled from the analysis rules."""

from __future__ import annotations

from datetime import date, time, timedelta

from a_share_intraday.formatting import format_amount, format_pct, format_price, format_volume
from a_share_intraday.models import (
    IntradayAnalysis,
    IntradaySession,
    LastHalfHour,
    PointKind,
    Relation,
    TurningPoint,
    as_datetime,
    shanghai_today,
)

_GAP = 0.002
_PUSH = 0.003
_SOURCE_LABELS = {"tencent": "腾讯财经", "sina": "新浪财经"}
_WEEKDAYS = "一二三四五六日"


def render_summary(
    session: IntradaySession,
    analysis: IntradayAnalysis,
    *,
    today: date | None = None,
) -> str:
    """Return the markdown note for one session. ``today`` defaults to Shanghai."""
    current = today or shanghai_today()
    reference = analysis.prev_close or analysis.close_price or analysis.open_price
    fmt = lambda value: format_price(value, reference)  # noqa: E731
    blocks = [
        _title(session),
        _date_line(session, analysis, current),
        "## 总览\n\n" + _table(session, analysis, fmt, current),
        "## 分时路径\n\n" + _path(session, analysis, fmt),
        "## 关键转折\n\n" + _turns(analysis, fmt),
        "## 尾盘 30 分钟\n\n" + _tail(analysis, fmt),
        "## 数据\n\n" + _notes(session, analysis),
        "> 本摘要由行情规则自动生成，只用于复盘记录，不构成投资建议。",
    ]
    return "\n\n".join(blocks).rstrip() + "\n"


def _title(session: IntradaySession) -> str:
    if session.name and session.name != session.code:
        return f"# {session.name}（{session.code}）分时复盘"
    return f"# {session.code} 分时复盘"


def _weekday(day: date) -> str:
    return "周" + _WEEKDAYS[day.weekday()]


def _date_line(session: IntradaySession, analysis: IntradayAnalysis, today: date) -> str:
    trade = f"{session.trade_date.isoformat()}（{_weekday(session.trade_date)}）"
    if today == session.trade_date:
        if analysis.session_complete:
            return f"交易日：{trade}，已收盘。"
        last = as_datetime(session.bars["time"].iloc[-1]).strftime("%H:%M")
        return f"交易日：{trade}，交易进行中，数据截至 {last}。"
    return (
        f"交易日：{trade}。今日（{today.isoformat()}，{_weekday(today)}）不是这个交易日，"
        "下面是最近一个有分时数据的交易日。"
    )


def _table(session: IntradaySession, analysis: IntradayAnalysis, fmt, today: date) -> str:
    close_label = (
        "最新" if today == session.trade_date and not analysis.session_complete else "收盘"
    )
    rows: list[tuple[str, str]] = []
    rows.append(("昨收", fmt(analysis.prev_close) if analysis.prev_close else "—"))
    if analysis.gap_pct is None:
        rows.append(("今开", fmt(analysis.open_price)))
    else:
        gap = f"{_gap_word(analysis.gap_pct)} {format_pct(analysis.gap_pct)}"
        rows.append(("今开", f"{fmt(analysis.open_price)}（{gap}）"))
    if analysis.change_pct is None:
        rows.append((close_label, fmt(analysis.close_price)))
    else:
        change = format_pct(analysis.change_pct)
        rows.append((close_label, f"{fmt(analysis.close_price)}（{change}）"))
    rows.append(
        ("分时最高", _extreme(analysis.high.price, analysis.high.time, session.quote_high, fmt))
    )
    rows.append(
        ("分时最低", _extreme(analysis.low.price, analysis.low.time, session.quote_low, fmt))
    )
    rows.append(("振幅", format_pct(analysis.amplitude, signed=False)))
    rows.append(("均价", fmt(analysis.vwap[-1])))
    rows.append(("成交量", format_volume(analysis.cum_volume, session.volume_unit)))
    if analysis.cum_amount > 0:
        rows.append(("成交额", format_amount(analysis.cum_amount)))
    lines = ["| 项目 | 数值 |", "| --- | --- |"]
    lines.extend(f"| {label} | {value} |" for label, value in rows)
    return "\n".join(lines)


def _extreme(price: float, moment, quote: float | None, fmt) -> str:
    text = f"{fmt(price)}（{moment:%H:%M}）"
    if quote is None:
        return text
    tolerance = max(0.01, abs(price) * 0.0002)
    if abs(quote - price) <= tolerance:
        return text
    return f"{text}；行情 {fmt(quote)}"


def _gap_word(gap: float) -> str:
    if gap >= _GAP:
        return "高开"
    if gap <= -_GAP:
        return "低开"
    return "平开"


def _path(session: IntradaySession, analysis: IntradayAnalysis, fmt) -> str:
    if len(session.bars) < 5:
        return "分钟数不足，只记录了零星成交，高低点仅供参考。"
    core = _with_gap(_classify(analysis), analysis.gap_pct)
    pieces = [core]
    cross_text = "，".join(_cross_phrase(point) for point in _path_crosses(analysis))
    if cross_text:
        pieces.append(cross_text)
    pieces.append("收在" + _side_word(analysis, "均价线"))
    color = _color_phrase(analysis)
    if color:
        pieces.append(color)
    first = "，".join(pieces) + "。"
    if analysis.high.price == analysis.low.price:
        second = f"分时价格保持在 {fmt(analysis.high.price)}。"
    else:
        high_note = "（开盘）" if analysis.high.time == analysis.open_time else ""
        low_note = "（开盘）" if analysis.low.time == analysis.open_time else ""
        second = (
            f"分时高点 {fmt(analysis.high.price)} 在 {analysis.high.time:%H:%M}{high_note}，"
            f"低点 {fmt(analysis.low.price)} 在 {analysis.low.time:%H:%M}{low_note}。"
        )
    return first + second


def _side_word(analysis: IntradayAnalysis, name: str) -> str:
    relation = _relation(analysis.close_price, analysis.vwap[-1])
    return f"{name}{_relation_word(relation)}"


def _relation(price: float, reference: float) -> Relation:
    if reference == 0:
        return "near"
    diff = (price - reference) / abs(reference)
    if diff >= 0.001:
        return "above"
    if diff <= -0.001:
        return "below"
    return "near"


def _relation_word(relation: Relation) -> str:
    return {"above": "之上", "below": "之下", "near": "附近"}[relation]


def _color_phrase(analysis: IntradayAnalysis) -> str:
    change = analysis.change_pct
    if change is None:
        return ""
    prefix = "暂" if not analysis.session_complete else ""
    if change > 1e-6:
        word = "收红"
    elif change < -1e-6:
        word = "收绿"
    else:
        word = "收平"
    if word == "收平":
        return prefix + word
    return f"{prefix}{word}（{format_pct(change)}）"


def _with_gap(core: str, gap: float | None) -> str:
    if gap is None:
        return core
    for word in ("高开", "低开", "平开"):
        if core.startswith(word):
            return f"{word}（{format_pct(gap)}）{core[len(word) :]}"
    return core


def _classify(analysis: IntradayAnalysis) -> str:
    gap = analysis.gap_pct
    gap_word = None if gap is None else _gap_word(gap)
    span = analysis.high.price - analysis.low.price
    pos = 0.5 if span == 0 else (analysis.close_price - analysis.low.price) / span
    gave_back = analysis.low.time > analysis.high.time and pos <= 0.45
    recovered = analysis.high.time > analysis.low.time and pos >= 0.55
    reference = analysis.prev_close or analysis.open_price
    pushed_high = (
        reference > 0
        and (analysis.high.price - analysis.open_price) / reference >= _PUSH
        and analysis.high.time >= analysis.open_time + timedelta(minutes=5)
    )
    pushed_low = (
        reference > 0
        and (analysis.open_price - analysis.low.price) / reference >= _PUSH
        and analysis.low.time >= analysis.open_time + timedelta(minutes=5)
    )
    if gap_word == "高开" and gave_back:
        return "高开后冲高回落" if pushed_high else "高开后回落"
    if gap_word == "低开" and recovered:
        return "低开后探底回升" if pushed_low else "低开后回升"
    if gap_word is not None and pos >= 0.70:
        return f"{gap_word}后走高"
    if gap_word is not None and pos <= 0.30:
        return f"{gap_word}后走低"
    if gap_word is not None:
        return f"{gap_word}后震荡"
    if gave_back and pos <= 0.25:
        return "单边走低"
    if recovered and pos >= 0.75:
        return "单边走高"
    if analysis.amplitude >= 0.015:
        return "宽幅震荡"
    return "窄幅震荡"


def _path_crosses(analysis: IntradayAnalysis) -> list[TurningPoint]:
    """The breaks that explain the close, not every whipsaw."""
    chosen: list[TurningPoint] = []
    vwap_rel = _relation(analysis.close_price, analysis.vwap[-1])
    vwap_kind = {"below": PointKind.VWAP_DOWN, "above": PointKind.VWAP_UP}.get(vwap_rel)
    if vwap_kind is not None:
        matches = [point for point in analysis.turning_points if point.kind is vwap_kind]
        if matches:
            chosen.append(matches[-1])
    if analysis.prev_close:
        prev_rel = _relation(analysis.close_price, analysis.prev_close)
        prev_kind = {"below": PointKind.PREV_DOWN, "above": PointKind.PREV_UP}.get(prev_rel)
        if prev_kind is not None:
            matches = [point for point in analysis.turning_points if point.kind is prev_kind]
            if matches:
                chosen.append(matches[-1])
    chosen.sort(key=lambda point: point.time)
    return chosen


def _cross_phrase(point: TurningPoint) -> str:
    clock = point.time.strftime("%H:%M")
    if point.kind is PointKind.VWAP_DOWN:
        return f"{clock} 跌破均价线"
    if point.kind is PointKind.VWAP_UP:
        return f"{clock} 站上均价线"
    if point.kind is PointKind.PREV_DOWN:
        return f"{clock} 跌破昨收"
    return f"{clock} 站上昨收"


def _turns(analysis: IntradayAnalysis, fmt) -> str:
    if not analysis.turning_points:
        return "分钟太少，没有形成稳定转折。"
    return "\n".join(f"- {_bullet(point, analysis, fmt)}" for point in analysis.turning_points)


def _bullet(point: TurningPoint, analysis: IntradayAnalysis, fmt) -> str:
    clock = point.time.strftime("%H:%M")
    if point.kind is PointKind.DAY_HIGH:
        note = "，开盘即高点" if point.time == analysis.open_time else ""
        return f"{clock} 分时高点 {fmt(point.price)}{note}"
    if point.kind is PointKind.DAY_LOW:
        note = "，开盘即低点" if point.time == analysis.open_time else ""
        return f"{clock} 分时低点 {fmt(point.price)}{note}"
    level = fmt(point.ref_price or point.price)
    if point.kind is PointKind.VWAP_DOWN:
        return f"{clock} 跌破均价线（价格 {fmt(point.price)}，均价 {level}）"
    if point.kind is PointKind.VWAP_UP:
        return f"{clock} 站上均价线（价格 {fmt(point.price)}，均价 {level}）"
    prev = fmt(point.ref_price or analysis.prev_close or point.price)
    if point.kind is PointKind.PREV_DOWN:
        return f"{clock} 跌破昨收 {prev}（价格 {fmt(point.price)}）"
    if point.kind is PointKind.PREV_UP:
        return f"{clock} 站上昨收 {prev}（价格 {fmt(point.price)}）"
    if point.kind in {PointKind.SHARP_UP, PointKind.SHARP_DOWN}:
        verb = "上涨" if point.kind is PointKind.SHARP_UP else "下跌"
        end = point.end_time or point.time
        move = format_pct(abs(point.magnitude or 0), signed=False)
        start_price = fmt(point.ref_price or point.price)
        return f"{clock}–{end:%H:%M} 约 5 分钟{verb} {move}（{start_price} → {fmt(point.price)}）"
    return (
        f"{clock} 放量，价格 {fmt(point.price)}，"
        f"单分钟成交约为前 20 分钟中位数的 {point.magnitude or 0:.1f} 倍"
    )


def _tail(analysis: IntradayAnalysis, fmt) -> str:
    last = analysis.last_half_hour
    if last is None:
        return "尚未进入尾盘（14:30 之后没有分钟数据）。"
    return _tail_sentence(last, fmt)


def _tail_sentence(last: LastHalfHour, fmt) -> str:
    labels = {"up": "拉升", "down": "回落", "flat": "震荡"}
    volumes = {"heavy": "放量", "light": "缩量", "normal": "量能中性"}
    percent = format_pct(last.return_pct)
    if last.label == "flat" and abs(last.return_pct) < 0.001:
        move = f"基本走平（{percent}）"
    else:
        move = f"{labels[last.label]}（{percent}）"
    span = f"{last.start:%H:%M}–{last.end:%H:%M}"
    if not last.finished:
        span += "（尾盘尚未结束）"
    where = f"收在均价线{_relation_word(last.close_vs_vwap)}"
    if last.close_vs_prev is not None:
        where += f"、昨收{_relation_word(last.close_vs_prev)}"
    share = f"{last.volume_share * 100:.1f}%"
    return (
        f"{span} {move}，{volumes[last.volume_label]}，尾盘成交占全日 {share}。{where}。"
        f"区间 {fmt(last.low)}–{fmt(last.high)}。"
    )


def _notes(session: IntradaySession, analysis: IntradayAnalysis) -> str:
    source = _SOURCE_LABELS.get(session.source, session.source)
    if analysis.vwap_method == "turnover":
        method = "均价口径：累计成交额 ÷ 累计成交量，逐分钟滚动。"
    else:
        method = (
            "均价口径：分时价格按成交量加权。指数点位不是每股成交价，成交额不能直接换算成指数均价。"
        )
    lines = [
        f"- 行情源：{source}。",
        f"- 分钟数：{len(session.bars)}。",
        f"- {method}",
        "- 成交量单位沿用数据源（腾讯财经为手，新浪分钟线为股）。",
    ]
    times = [as_datetime(value) for value in session.bars["time"]]
    has_morning = any(moment.time() < time(13, 0) for moment in times)
    has_afternoon = any(moment.time() >= time(13, 0) for moment in times)
    if has_morning and has_afternoon:
        lines.append("- 午间 11:30–13:00 休市：图上留出空隙，价格线不跨过午休。")
    if session.prev_close is None:
        lines.append("- 缺少昨收，涨跌幅和相对昨收的突破没有计算。")
    total = analysis.cum_volume + session.after_hours_volume
    if total > 0 and session.after_hours_volume / total >= 0.01:
        extra = format_volume(session.after_hours_volume, session.volume_unit)
        lines.append(f"- 15:00 后另有成交 {extra}，未绘入连续竞价分时。")
    return "\n".join(lines)
