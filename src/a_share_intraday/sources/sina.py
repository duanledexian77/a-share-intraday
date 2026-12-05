"""Sina Finance minute source, no API key.

``CN_MarketDataService.getKLineData`` with ``scale=1`` returns the most
recent ``datalen`` one-minute bars, which can spill into the previous
session. Only the latest calendar day is kept. Minute volume is in shares
(股) and amount is in yuan.

The previous close and the Chinese name come from ``hq.sinajs.cn``, which
is encoded in GB18030. Field order: 0 name, 1 open, 2 previous close,
3 price, 4 high, 5 low, 30 trade date.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

import httpx
import pandas as pd

from a_share_intraday.codes import INDEX_NAMES, normalize_code
from a_share_intraday.errors import NoIntradayDataError, SourceError
from a_share_intraday.formatting import parse_float, plausible_price
from a_share_intraday.models import IntradaySession, make_session
from a_share_intraday.sources.base import USER_AGENT, make_client, request_json, request_text

_KLINE_URL = "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
_HQ_URL = "https://hq.sinajs.cn/list={code}"
_DATALEN = "480"
_HQ_RE = re.compile(r'hq_str_[A-Za-z0-9]+="([^"]*)"')


class SinaSource:
    name = "sina"

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.timeout = timeout
        self.transport = transport

    def fetch(self, code: str) -> IntradaySession:
        normalized = normalize_code(code)
        headers = {"User-Agent": USER_AGENT, "Referer": "https://finance.sina.com.cn"}
        with make_client(timeout=self.timeout, headers=headers, transport=self.transport) as client:
            payload = request_json(
                client,
                _KLINE_URL,
                params={
                    "symbol": normalized,
                    "scale": "1",
                    "ma": "no",
                    "datalen": _DATALEN,
                },
                code=normalized,
                source=self.name,
            )
            quote_text = request_text(
                client,
                _HQ_URL.format(code=normalized),
                params=None,
                code=normalized,
                source=self.name,
            )
        return parse_sina_payload(payload, quote_text, normalized)


@dataclass(frozen=True)
class SinaQuote:
    name: str
    open: float | None
    prev_close: float | None
    price: float | None
    high: float | None
    low: float | None
    trade_date: date | None


def parse_sina_payload(payload: object, quote_text: str, code: str) -> IntradaySession:
    normalized = normalize_code(code)
    rows = _rows(payload, normalized)
    if not rows:
        raise NoIntradayDataError(
            f"{normalized} 没有可用的分时数据。代码可能有误，或该日休市、停牌。"
        )
    latest = max(item[0].date() for item in rows)
    day_rows = [item for item in rows if item[0].date() == latest]
    quote = parse_sina_quote(quote_text, normalized)
    use_quote = quote.trade_date is None or quote.trade_date == latest
    prices = [item[1] for item in day_rows]
    frame = pd.DataFrame(
        {
            "time": [item[0] for item in day_rows],
            "price": prices,
            "minute_high": [item[2] for item in day_rows],
            "minute_low": [item[3] for item in day_rows],
            "volume": [item[4] for item in day_rows],
            "amount": [item[5] for item in day_rows],
        }
    )
    frame["cum_volume"] = frame["volume"].cumsum()
    frame["cum_amount"] = frame["amount"].cumsum()
    name = quote.name or INDEX_NAMES.get(normalized, normalized)
    return make_session(
        code=normalized,
        name=name,
        trade_date=latest,
        prev_close=plausible_price(quote.prev_close, prices) if use_quote else None,
        bars=frame,
        source="sina",
        volume_unit="股",
        quote_open=plausible_price(quote.open, prices) if use_quote else None,
        quote_high=plausible_price(quote.high, prices) if use_quote else None,
        quote_low=plausible_price(quote.low, prices) if use_quote else None,
        quote_price=plausible_price(quote.price, prices) if use_quote else None,
    )


def parse_sina_quote(text: str, code: str) -> SinaQuote:
    match = _HQ_RE.search(text or "")
    body = match.group(1).strip() if match else ""
    if not body:
        raise NoIntradayDataError(f"{code} 没有行情快照，可能是代码错误或停牌。")
    parts = body.split(",")

    def number(index: int) -> float | None:
        if index >= len(parts):
            return None
        return parse_float(parts[index])

    trade_date = None
    if len(parts) > 30 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[30].strip()):
        year, month, day = (int(piece) for piece in parts[30].split("-"))
        trade_date = date(year, month, day)
    return SinaQuote(
        name=parts[0].strip() if parts else "",
        open=number(1),
        prev_close=number(2),
        price=number(3),
        high=number(4),
        low=number(5),
        trade_date=trade_date,
    )


def _rows(payload: object, code: str) -> list[tuple[datetime, float, float, float, float, float]]:
    if payload is None:
        raise NoIntradayDataError(f"{code} 没有分时数据，可能是代码错误或停牌。")
    if not isinstance(payload, list):
        raise SourceError(f"新浪分时返回格式异常（{code}）。")
    rows: list[tuple[datetime, float, float, float, float, float]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        parsed = _parse_row(item)
        if parsed is not None:
            rows.append(parsed)
    return rows


def _parse_row(
    item: dict[object, object],
) -> tuple[datetime, float, float, float, float, float] | None:
    try:
        when = datetime.strptime(str(item.get("day") or ""), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    close = parse_float(item.get("close"))
    if close is None or close <= 0:
        return None
    high = parse_float(item.get("high")) or close
    low = parse_float(item.get("low")) or close
    volume = parse_float(item.get("volume")) or 0.0
    amount = parse_float(item.get("amount")) or 0.0
    return (
        when,
        close,
        max(high, close),
        min(low, close) if low > 0 else close,
        max(volume, 0.0),
        max(amount, 0.0),
    )
