import httpx
import pytest


def test_live_http_is_blocked() -> None:
    with pytest.raises(AssertionError, match="tests must not perform HTTP"):
        httpx.get("https://example.com", timeout=2)
