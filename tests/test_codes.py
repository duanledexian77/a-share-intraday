import pytest

from a_share_intraday.codes import MAJOR_INDICES, normalize_code
from a_share_intraday.errors import InvalidCodeError


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("sh000001", "sh000001"),
        ("SH000001", "sh000001"),
        ("  sz399006  ", "sz399006"),
        ("600519", "sh600519"),
        ("600519.SH", "sh600519"),
        ("000001.SZ", "sz000001"),
        ("000001", "sz000001"),
        ("300750", "sz300750"),
        ("688981", "sh688981"),
        ("510300", "sh510300"),
        ("159915", "sz159915"),
        ("113050", "sh113050"),
        ("830799", "bj830799"),
        ("920001", "bj920001"),
        ("399006", "sz399006"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize_code(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "abc", "sh00001", "12345", "600519.HK"])
def test_normalize_rejects(raw: str) -> None:
    with pytest.raises(InvalidCodeError):
        normalize_code(raw)


def test_major_indices_are_prefixed() -> None:
    assert MAJOR_INDICES == ("sh000001", "sz399001", "sz399006", "sh000688")
