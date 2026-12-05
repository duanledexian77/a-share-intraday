"""Tencent Finance minute source (``web.ifzq.gtimg.cn``), no API key.

Minute strings are ``HHMM price cumulative_volume cumulative_amount``.
Volume is in lots (手) and amount is in yuan. For a stock, the exchange
average price is cumulative amount / (cumulative volume × 100). An index
level is not a yuan price, so amount and volume are not on that scale and
the analyzer uses a volume-weighted level instead.

The quote array follows the public ``qt.gtimg.cn`` order: 1 name, 3 price,
4 previous close, 5 open, 33 high, 34 low, 51 average price.
"""

from __future__ import annotations

from datetime import date, datetime

import httpx
import pandas as pd

from a_share_intraday.codes import INDEX_NAMES, normalize_code
from a_share_intraday.errors import NoIntradayDataError, SourceError
from a_share_intraday.formatting import parse_float, plausible_price
from a_share_intraday.models import IntradaySession, incremental, make_session
from a_share_intraday.sources.base import USER_AGENT, make_client, request_json

_URL = "https://web.ifzq.gtimg.cn/appstock/app/minute/query"


class TencentSource:
    name = "tencent"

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
        headers = {"User-Agent": USER_AGENT, "Referer": "https://gu.qq.com/"}
        with make_client(timeout=self.timeout, headers=headers, transport=self.transport) as client:
            payload = request_json(
                client,
                _URL,
                params={"code": normalized},
                code=normalized,
                source=self.name,
            )
        return parse_tencent_payload(payload, normalized)


def parse_tencent_payload(payload: object, code: str) -> IntradaySession:
    """Parse a ``minute/query`` JSON document into a session."""
    normalized = normalize_code(code)
    if not isinstance(payload, dict):
        raise SourceError(f"腾讯行情返回格式异常（{normalized}）。")
    status = payload.get("code")
    if status not in (0, "0", None):
        raise SourceError(f"腾讯行情返回错误（{normalized}，code={status}）。")

    data = payload.get("data")
    if not isinstance(data, dict) or not data:
        raise NoIntradayDataError(f"{normalized} 没有分时数据。")
    node = _node(data, normalized)
    block = node.get("data") if isinstance(node.get("data"), dict) else {}
    rows = block.get("data") if isinstance(block, dict) else None
    if not isinstance(rows, list):
        raise NoIntradayDataError(f"{normalized} 没有分时数据，可能是代码错误或停牌。")

    trade_date = _trade_date(block.get("date"), normalized)
    parsed: list[tuple[datetime, float, float, float]] = []
    for line in rows:
        item = _parse_line(str(line), trade_date)
        if item is not None:
            parsed.append(item)
    if not parsed:
        raise NoIntradayDataError(
            f"{normalized} 没有可用的分时数据。代码可能有误，或该日休市、停牌。"
        )

    prices = [item[1] for item in parsed]
    quote = _quote_list(node, normalized)
    frame = pd.DataFrame(parsed, columns=["time", "price", "cum_volume", "cum_amount"])
    frame["volume"] = incremental(frame["cum_volume"])
    frame["amount"] = incremental(frame["cum_amount"])
    return make_session(
        code=normalized,
        name=_name(quote, normalized),
        trade_date=trade_date,
        prev_close=plausible_price(_quote_number(quote, 4), prices),
        bars=frame,
        source="tencent",
        volume_unit="手",
        quote_open=plausible_price(_quote_number(quote, 5), prices),
        quote_high=plausible_price(_quote_number(quote, 33), prices),
        quote_low=plausible_price(_quote_number(quote, 34), prices),
        quote_price=plausible_price(_quote_number(quote, 3), prices),
        quote_vwap=plausible_price(_quote_number(quote, 51), prices),
    )


def _node(data: dict[object, object], code: str) -> dict[object, object]:
    direct = data.get(code)
    if isinstance(direct, dict):
        return direct
    for key, value in data.items():
        if str(key).lower() == code and isinstance(value, dict):
            return value
    raise NoIntradayDataError(f"{code} 没有分时数据，可能是代码错误或停牌。")


def _trade_date(value: object, code: str) -> date:
    text = str(value or "").strip()
    if len(text) == 8 and text.isdigit():
        try:
            return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
        except ValueError:
            pass
    raise NoIntradayDataError(f"{code} 的行情没有交易日，可能是代码错误或非交易日。")


def _parse_line(line: str, trade_date: date) -> tuple[datetime, float, float, float] | None:
    parts = line.split()
    if len(parts) < 3 or len(parts[0]) != 4 or not parts[0].isdigit():
        return None
    hour, minute = int(parts[0][:2]), int(parts[0][2:])
    if hour > 23 or minute > 59:
        return None
    price = parse_float(parts[1])
    cum_volume = parse_float(parts[2])
    cum_amount = parse_float(parts[3]) if len(parts) > 3 else 0.0
    if price is None or price <= 0 or cum_volume is None:
        return None
    return (
        datetime(trade_date.year, trade_date.month, trade_date.day, hour, minute),
        price,
        cum_volume,
        0.0 if cum_amount is None else cum_amount,
    )


def _quote_list(node: dict[object, object], code: str) -> list[object]:
    quote = node.get("qt")
    if not isinstance(quote, dict):
        return []
    direct = quote.get(code)
    if isinstance(direct, list):
        return direct
    for key, value in quote.items():
        if str(key).lower() == code and isinstance(value, list):
            return value
    return []


def _quote_number(quote: list[object], index: int) -> float | None:
    if index >= len(quote):
        return None
    return parse_float(quote[index])


def _name(quote: list[object], code: str) -> str:
    if len(quote) > 1:
        text = str(quote[1]).strip()
        if text and parse_float(text) is None:
            return text
    return INDEX_NAMES.get(code, code)
