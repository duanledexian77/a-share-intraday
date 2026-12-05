"""Pluggable intraday sources. Both built-in feeds are public and keyless."""

from __future__ import annotations

import httpx

from a_share_intraday.errors import UnknownSourceError
from a_share_intraday.sources.base import IntradaySource
from a_share_intraday.sources.sina import SinaSource
from a_share_intraday.sources.tencent import TencentSource

AVAILABLE_SOURCES: tuple[str, ...] = ("tencent", "sina")
_ALIASES = {"qq": "tencent", "gtimg": "tencent", "sinajs": "sina"}


def get_source(
    name: str = "tencent",
    *,
    timeout: float = 10.0,
    transport: httpx.BaseTransport | None = None,
) -> IntradaySource:
    """Build a source by name. ``tencent`` is the default; ``sina`` is the other."""
    key = _ALIASES.get(name.strip().lower(), name.strip().lower())
    if key == "tencent":
        return TencentSource(timeout=timeout, transport=transport)
    if key == "sina":
        return SinaSource(timeout=timeout, transport=transport)
    joined = "、".join(AVAILABLE_SOURCES)
    raise UnknownSourceError(f"未知行情源「{name}」。可选：{joined}。")


__all__ = [
    "AVAILABLE_SOURCES",
    "IntradaySource",
    "SinaSource",
    "TencentSource",
    "get_source",
]
