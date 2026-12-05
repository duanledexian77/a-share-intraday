import json
from datetime import date
from pathlib import Path

from a_share_intraday.analysis import analyze
from a_share_intraday.chart import render_chart
from a_share_intraday.sources.tencent import parse_tencent_payload
from tests.support import at, build_session

FIXTURE = Path(__file__).parent / "fixtures" / "tencent_sh000001.json"
PNG = b"\x89PNG\r\n\x1a\n"


def test_chart_from_real_fixture(tmp_path: Path) -> None:
    session = parse_tencent_payload(json.loads(FIXTURE.read_text(encoding="utf-8")), "sh000001")
    stats = analyze(session)
    path = tmp_path / "sh000001.png"
    render_chart(session, stats, path)
    data = path.read_bytes()
    assert data.startswith(PNG)
    assert len(data) > 10_000


def test_morning_only_chart(tmp_path: Path) -> None:
    rows = [(at(9, 30 + offset), 100 + offset * 0.1, 500.0) for offset in range(15)]
    session = build_session(rows, prev_close=100.0)
    path = tmp_path / "partial.png"
    render_chart(session, analyze(session), path)
    assert path.read_bytes().startswith(PNG)


def test_chart_creates_parent(tmp_path: Path) -> None:
    session = build_session(
        [(at(10, 0), 10.0, 100.0), (at(10, 1), 10.2, 120.0), (at(14, 0), 10.1, 80.0)],
        prev_close=10.0,
        trade_date=date(2026, 12, 4),
    )
    path = tmp_path / "nested" / "out.png"
    render_chart(session, analyze(session), path)
    assert path.is_file()
