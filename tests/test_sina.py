import httpx
import pytest

from a_share_intraday.analysis import analyze
from a_share_intraday.errors import NoIntradayDataError
from a_share_intraday.sources.sina import SinaSource, parse_sina_payload

KLINE = [
    {
        "day": "2026-12-03 15:00:00",
        "open": "9",
        "high": "9",
        "low": "9",
        "close": "9",
        "volume": "50",
        "amount": "450",
    },
    {
        "day": "2026-12-04 09:31:00",
        "open": "10.2",
        "high": "10.5",
        "low": "10.1",
        "close": "10.3",
        "volume": "200",
        "amount": "2060",
    },
    {
        "day": "2026-12-04 09:32:00",
        "open": "10.3",
        "high": "10.5",
        "low": "10.2",
        "close": "10.4",
        "volume": "100",
        "amount": "1040",
    },
    {
        "day": "2026-12-04 15:05:00",
        "open": "10.4",
        "high": "10.4",
        "low": "10.4",
        "close": "10.4",
        "volume": "99999",
        "amount": "1",
    },
]


def _quote() -> str:
    fields = ["浦发银行", "10.200", "10.000", "10.400", "10.500", "10.100"]
    fields.extend(["0"] * 24)
    fields.extend(["2026-12-04", "15:00:00", "00"])
    return 'var hq_str_sh600000="' + ",".join(fields) + '";'


def test_parse_keeps_latest_day_and_drops_after_close() -> None:
    session = parse_sina_payload(KLINE, _quote(), "sh600000")
    stats = analyze(session)
    assert session.name == "浦发银行"
    assert session.trade_date.isoformat() == "2026-12-04"
    assert session.volume_unit == "股"
    assert len(session.bars) == 2
    assert session.bars["time"].iloc[0].strftime("%H:%M") == "09:31"
    assert session.prev_close == pytest.approx(10.0)
    assert session.quote_high == pytest.approx(10.5)
    assert session.after_hours_volume == pytest.approx(99999)
    assert stats.vwap_method == "turnover"
    # amount 3100 / volume 300 shares
    assert stats.vwap[-1] == pytest.approx(3100 / 300)


def test_empty_quote_raises() -> None:
    with pytest.raises(NoIntradayDataError):
        parse_sina_payload(KLINE, 'var hq_str_sh999999="";', "sh999999")


def test_fetch_normalizes_and_reads_gbk_name() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "sinajs" in url:
            assert "list=sh600000" in url
            return httpx.Response(
                200,
                content=_quote().encode("gbk"),
                headers={"Content-Type": "application/javascript; charset=GB18030"},
            )
        assert request.url.params["symbol"] == "sh600000"
        assert request.url.params["scale"] == "1"
        assert request.url.params["datalen"] == "480"
        return httpx.Response(200, json=KLINE)

    session = SinaSource(timeout=2, transport=httpx.MockTransport(handler)).fetch("sh600000")
    assert session.name == "浦发银行"
    assert session.code == "sh600000"
