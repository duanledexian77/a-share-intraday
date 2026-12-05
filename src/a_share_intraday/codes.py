"""Symbol normalization for Shanghai, Shenzhen, and Beijing listings."""

from __future__ import annotations

import re

from a_share_intraday.errors import InvalidCodeError

# Order is the default multi-index review order.
MAJOR_INDICES: tuple[str, ...] = (
    "sh000001",
    "sz399001",
    "sz399006",
    "sh000688",
)

INDEX_NAMES: dict[str, str] = {
    "sh000001": "上证指数",
    "sz399001": "深证成指",
    "sz399006": "创业板指",
    "sh000688": "科创50",
}

_EXCHANGE_ALIASES = {"sh": "sh", "ss": "sh", "sz": "sz", "bj": "bj"}
_NORMALIZED = re.compile(r"^(sh|sz|bj)\d{6}$")


def normalize_code(raw: str) -> str:
    """Return ``sh`` / ``sz`` / ``bj`` plus six digits.

    Bare six-digit codes are inferred as listings, not indexes. ``000001``
    becomes ``sz000001`` (平安银行). The Shanghai composite is ``sh000001``.
    """
    if raw is None or not str(raw).strip():
        raise InvalidCodeError("代码是空的。示例：sh000001、600519、000001.SZ。")

    text = str(raw).strip().lower().replace(" ", "").replace("_", "")
    if "." in text:
        number, exchange = text.split(".", 1)
        prefix = _EXCHANGE_ALIASES.get(exchange)
        if prefix is None or not number.isdigit():
            raise InvalidCodeError(f"无法识别代码「{raw}」。请使用 sh000001、600519 或 000001.SZ。")
        text = prefix + number
    elif text[:2] in {"sh", "sz", "bj"}:
        prefix, number = text[:2], text[2:]
        if not number.isdigit():
            raise InvalidCodeError(f"无法识别代码「{raw}」。请使用 sh000001、600519 或 000001.SZ。")
        text = prefix + number
    elif text.isdigit():
        text = _infer_prefix(text) + text
    else:
        raise InvalidCodeError(f"无法识别代码「{raw}」。请使用 sh000001、600519 或 000001.SZ。")

    if not _NORMALIZED.fullmatch(text):
        raise InvalidCodeError(f"无法识别代码「{raw}」。交易所前缀后应为 6 位数字，例如 sh000001。")
    return text


def _infer_prefix(number: str) -> str:
    if len(number) != 6:
        raise InvalidCodeError(f"代码「{number}」应为 6 位数字，例如 600519 或 sh000001。")
    # 11/13 are Shanghai convertibles and bonds; check them before the "1" → Shenzhen rule.
    # 92xxxx is the Beijing board. 900xxx is a Shanghai B-share, so "92" is checked first.
    if number.startswith(("4", "8", "92")):
        return "bj"
    if number.startswith(("5", "6", "9", "11", "13")):
        return "sh"
    if number.startswith(("0", "1", "2", "3")):
        return "sz"
    raise InvalidCodeError(f"无法推断代码「{number}」的交易所，请写上 sh、sz 或 bj 前缀。")
