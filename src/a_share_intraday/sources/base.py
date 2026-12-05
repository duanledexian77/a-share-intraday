"""Source protocol and the small HTTP helper the public feeds share."""

from __future__ import annotations

from typing import Protocol

import httpx

from a_share_intraday.errors import SourceError
from a_share_intraday.models import IntradaySession

USER_AGENT = (
    "Mozilla/5.0 (compatible; a-share-intraday/0.1; "
    "+https://github.com/duanledexian77/a-share-intraday)"
)


class IntradaySource(Protocol):
    """Fetches one symbol's most recent intraday session.

    ``fetch`` may receive an un-normalized code. Implementations should
    normalize it and raise :class:`a_share_intraday.errors.IntradayError`
    subclasses instead of leaking transport exceptions.
    """

    name: str

    def fetch(self, code: str) -> IntradaySession: ...


def make_client(
    *,
    timeout: float,
    headers: dict[str, str],
    transport: httpx.BaseTransport | None,
) -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(timeout, connect=min(5.0, timeout)),
        headers=headers,
        transport=transport,
        follow_redirects=True,
    )


def request(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, str] | None,
    code: str,
    source: str,
) -> httpx.Response:
    """GET with one retry on timeouts, connection errors, and HTTP 5xx."""
    last_status: int | None = None
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            response = client.get(url, params=params)
        except httpx.TransportError as exc:
            last_error = exc
            if attempt == 0:
                continue
            if isinstance(exc, httpx.TimeoutException):
                raise SourceError(
                    f"请求超时（{code}，{source}）。可以稍后重试，或换一个 --source。"
                ) from exc
            raise SourceError(
                f"网络请求失败（{code}，{source}）：{exc.__class__.__name__}。"
            ) from exc
        if response.status_code >= 500 and attempt == 0:
            last_status = response.status_code
            continue
        if response.status_code >= 400:
            raise SourceError(f"行情接口返回 HTTP {response.status_code}（{code}，{source}）。")
        return response
    if last_error is not None:
        raise SourceError(f"网络请求失败（{code}，{source}）。") from last_error
    raise SourceError(f"行情接口暂时不可用（HTTP {last_status}，{code}，{source}）。")


def request_json(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, str] | None,
    code: str,
    source: str,
) -> object:
    response = request(client, url, params=params, code=code, source=source)
    try:
        return response.json()
    except ValueError as exc:
        raise SourceError(f"{source} 返回的不是 JSON（{code}）。") from exc


def request_text(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, str] | None,
    code: str,
    source: str,
) -> str:
    response = request(client, url, params=params, code=code, source=source)
    if not response.encoding:
        response.encoding = "utf-8"
    return response.text
