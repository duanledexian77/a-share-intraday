import pytest

from a_share_intraday.cli import main
from a_share_intraday.codes import MAJOR_INDICES
from a_share_intraday.errors import NoIntradayDataError, SourceError
from tests.support import at, build_session


class _Stub:
    name = "stub"

    def __init__(self) -> None:
        self.codes: list[str] = []

    def fetch(self, code: str):
        self.codes.append(code)
        rows = [(at(9, 30 + offset), 100.0 + offset * 0.1, 1000.0) for offset in range(12)]
        rows += [(at(13, minute), 101.0, 1000.0) for minute in range(6)]
        return build_session(rows, code=code, name=f"名称{code}", prev_close=100.0)


def test_review_writes_chart_and_note(tmp_path, monkeypatch, capsys) -> None:
    stub = _Stub()
    monkeypatch.setattr("a_share_intraday.cli.get_source", lambda *args, **kwargs: stub)
    status = main(["review", "sh600000", "--out", str(tmp_path), "--quiet"])
    assert status == 0
    assert stub.codes == ["sh600000"]
    charts = list(tmp_path.glob("*.png"))
    notes = list(tmp_path.glob("*.md"))
    assert len(charts) == 1 and len(notes) == 1
    assert "不构成投资建议" in notes[0].read_text(encoding="utf-8")
    captured = capsys.readouterr()
    assert "图表：" in captured.out
    assert "分时复盘" not in captured.out


def test_indices_reviews_the_four_benchmarks(tmp_path, monkeypatch) -> None:
    stub = _Stub()
    monkeypatch.setattr("a_share_intraday.cli.get_source", lambda *args, **kwargs: stub)
    status = main(["review", "--indices", "--out", str(tmp_path), "-q"])
    assert status == 0
    assert stub.codes == list(MAJOR_INDICES)
    assert len(list(tmp_path.glob("*.png"))) == 4


def test_source_error_is_reported_and_continues(tmp_path, monkeypatch, capsys) -> None:
    class _Flaky(_Stub):
        def fetch(self, code: str):
            if code == "sz000001":
                raise SourceError("请求超时（sz000001，tencent）。")
            return super().fetch(code)

    monkeypatch.setattr("a_share_intraday.cli.get_source", lambda *args, **kwargs: _Flaky())
    status = main(["review", "sh600000", "000001", "--out", str(tmp_path), "-q"])
    assert status == 1
    err = capsys.readouterr().err
    assert "超时" in err
    assert len(list(tmp_path.glob("*.png"))) == 1


def test_missing_code_is_usage_error() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["review"])
    assert exc.value.code == 2


def test_indices_with_codes_is_usage_error() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["review", "sh000001", "--indices"])
    assert exc.value.code == 2


def test_version(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "0.1.0" in capsys.readouterr().out


def test_no_data_error(tmp_path, monkeypatch, capsys) -> None:
    class _Empty:
        name = "tencent"

        def fetch(self, code: str):
            raise NoIntradayDataError(f"{code} 没有分时数据。")

    monkeypatch.setattr("a_share_intraday.cli.get_source", lambda *args, **kwargs: _Empty())
    status = main(["review", "sh999999", "--out", str(tmp_path)])
    assert status == 1
    assert "没有分时数据" in capsys.readouterr().err


def test_help() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["review", "--help"])
    assert exc.value.code == 0
