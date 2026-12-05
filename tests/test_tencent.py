import json
from pathlib import Path

import httpx
import pytest

from a_share_intraday.analysis import analyze
from a_share_intraday.errors import NoIntradayDataError, SourceError
from a_share_intraday.models import incremental
from a_share_intraday.sources.tencent import TencentSource, parse_tencent_payload

FIXTURE = Path(__file__).parent / "fixtures" / "tencent_sh000001.json"


def _payload() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_incremental_clips_a_reset() -> None:
    import pandas as pd

    steps = incremental(pd.Series([10, 15, 12, 20]))
    assert steps.tolist() == [10, 5, 0, 8]


def test_parse_real_index_fixture() -> None:
    session = parse_tencent_payload(_payload(), "sh000001")
    stats = analyze(session)
    assert session.name == "上证指数"
    assert session.trade_date.isoformat() == "2026-12-04"
    assert session.volume_unit == "手"
    assert session.source == "tencent"
    assert len(session.bars) == 242
    assert session.bars["time"].iloc[0].strftime("%H:%M") == "09:30"
    assert session.bars["time"].iloc[-1].strftime("%H:%M") == "15:00"
    assert session.prev_close == pytest.approx(3664.02)
    assert stats.close_price == pytest.approx(3618.69)
    assert stats.high.time.strftime("%H:%M") == "09:30"
    assert stats.low.time.strftime("%H:%M") == "13:43"
    assert stats.low.price == pytest.approx(3608.48)
    assert session.quote_low == pytest.approx(3607.62)
    assert stats.vwap_method == "volume_weighted"
    assert stats.vwap[-1] == pytest.approx(3644.36, abs=0.02)
    assert stats.change_pct is not None and stats.change_pct < 0
    assert stats.session_complete


def test_stock_turnover_vwap_uses_amount_not_last_price() -> None:
    quote = [""] * 35
    quote[1] = "浦发银行"
    quote[3] = "10.20"
    quote[4] = "10.00"
    quote[5] = "10.00"
    quote[33] = "10.20"
    quote[34] = "10.00"
    payload = {
        "code": 0,
        "data": {
            "sh600000": {
                "data": {
                    "date": "20261204",
                    "data": [
                        "0930 10.00 100 100000.00",
                        "0931 10.20 150 160000.00",
                    ],
                },
                "qt": {"sh600000": quote},
            }
        },
    }
    stats = analyze(parse_tencent_payload(payload, "sh600000"))
    # 160000 / (150 lots * 100 shares) = 10.666..., not the last-price weighted 10.066...
    assert stats.vwap_method == "turnover"
    assert stats.vwap[-1] == pytest.approx(160000 / 15000)


def test_empty_symbol_is_not_a_session() -> None:
    payload = {
        "code": 0,
        "data": {"sh999999": {"data": {"data": ["  0"], "date": ""}, "qt": {"sh999999": []}}},
    }
    with pytest.raises(NoIntradayDataError, match="sh999999"):
        parse_tencent_payload(payload, "sh999999")


def test_fetch_retries_gateway_then_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}
    body = _payload()

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert request.url.params["code"] == "sh000001"
        if calls["n"] == 1:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json=body)

    source = TencentSource(timeout=2, transport=httpx.MockTransport(handler))
    session = source.fetch("sh000001")
    assert calls["n"] == 2
    assert session.code == "sh000001"
    assert len(session.bars) == 242


def test_fetch_timeout_is_a_source_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    source = TencentSource(timeout=1, transport=httpx.MockTransport(handler))
    with pytest.raises(SourceError, match="超时"):
        source.fetch("sh000001")


def test_fetch_http_404_does_not_retry() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(404, text="missing")

    source = TencentSource(timeout=1, transport=httpx.MockTransport(handler))
    with pytest.raises(SourceError, match="404"):
        source.fetch("sh000001")
    assert calls["n"] == 1


def test_fetch_rejects_html() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>no</html>")

    source = TencentSource(timeout=1, transport=httpx.MockTransport(handler))
    with pytest.raises(SourceError, match="JSON"):
        source.fetch("sh000001")
