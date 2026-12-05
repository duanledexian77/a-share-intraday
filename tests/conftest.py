"""Offline tests: real HTTP transports are rejected."""

from __future__ import annotations

import httpx
import pytest

_ORIGINAL_HANDLE = httpx.HTTPTransport.handle_request


def _blocked_handle(self, request):  # noqa: ANN001
    raise AssertionError(f"tests must not perform HTTP requests ({request.url})")


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _blocked_handle)
