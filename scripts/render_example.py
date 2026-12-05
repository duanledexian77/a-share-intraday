"""Write the README chart from the committed Tencent fixture. No network."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from a_share_intraday.analysis import analyze  # noqa: E402
from a_share_intraday.chart import render_chart  # noqa: E402
from a_share_intraday.sources.tencent import parse_tencent_payload  # noqa: E402
from a_share_intraday.summary import render_summary  # noqa: E402


def main() -> None:
    fixture = ROOT / "tests/fixtures/tencent_sh000001.json"
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    session = parse_tencent_payload(payload, "sh000001")
    stats = analyze(session)
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    render_chart(session, stats, docs / "example-sh000001.png")
    text = render_summary(session, stats, today=date(2026, 12, 5))
    (docs / "example-sh000001.md").write_text(text, encoding="utf-8")
    print(docs / "example-sh000001.png")


if __name__ == "__main__":
    main()
