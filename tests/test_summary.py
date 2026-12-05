import json
from datetime import date, timedelta
from pathlib import Path

from a_share_intraday.analysis import analyze
from a_share_intraday.sources.tencent import parse_tencent_payload
from a_share_intraday.summary import render_summary
from tests.support import at, build_session, trading_minutes

FIXTURE = Path(__file__).parent / "fixtures" / "tencent_sh000001.json"
TODAY = date(2026, 12, 5)


def _index_summary() -> str:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    session = parse_tencent_payload(payload, "sh000001")
    return render_summary(session, analyze(session), today=TODAY)


def test_real_index_review_reads_as_a_gap_up_fade() -> None:
    text = _index_summary()
    assert "上证指数（sh000001）" in text
    assert "2026-12-04" in text
    assert "周六" in text
    assert "高开" in text and "回落" in text
    assert "跌破均价线" in text
    assert "跌破昨收" in text
    assert "收绿" in text
    assert "09:30" in text
    assert "13:43" in text
    assert "尾盘" in text
    assert "不构成投资建议" in text
    assert "午休" in text or "午间" in text


def test_in_progress_session_says_so() -> None:
    rows = [(at(9, 30 + offset), 101.0 - offset * 0.05, 1000.0) for offset in range(20)]
    session = build_session(rows, prev_close=100.0, name="测试", code="sh600000")
    text = render_summary(session, analyze(session), today=session.trade_date)
    assert "交易进行中" in text
    assert "尚未进入尾盘" in text
    assert "最新" in text


def test_low_open_recovery_wording() -> None:
    prices = [98.0] * 6 + [99.0, 100.0, 101.0, 102.0, 102.5, 103.0, 103.0, 103.0]
    rows = []
    moment = at(9, 30)
    for price in prices:
        rows.append((moment, price, 1000.0))
        moment += timedelta(minutes=1)
    session = build_session(rows, prev_close=100.0)
    text = render_summary(session, analyze(session), today=date(2026, 12, 4))
    assert "低开" in text
    assert "回升" in text


def test_flat_afternoon_is_not_called_a_rally() -> None:
    rows = [(moment, 100.0, 1000.0) for moment in trading_minutes()]
    session = build_session(rows, prev_close=100.0)
    text = render_summary(session, analyze(session), today=date(2026, 12, 4))
    assert "拉升" not in text
    assert "尾盘" in text
