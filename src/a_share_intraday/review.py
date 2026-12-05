"""Glue the source, the statistics, the chart, and the Chinese note together."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

from a_share_intraday.analysis import analyze
from a_share_intraday.chart import render_chart
from a_share_intraday.codes import normalize_code
from a_share_intraday.errors import IntradayError
from a_share_intraday.models import ReviewResult
from a_share_intraday.sources import IntradaySource, get_source
from a_share_intraday.summary import render_summary


def review(
    code: str,
    *,
    out_dir: str | Path | None = None,
    source: IntradaySource | None = None,
    source_name: str = "tencent",
    timeout: float = 10.0,
    today: date | None = None,
) -> ReviewResult:
    """Fetch one symbol and build its intraday review.

    When ``out_dir`` is set, a PNG chart and a markdown note are written
    there. The markdown is always returned on the result.
    """
    normalized = normalize_code(code)
    feed = source if source is not None else get_source(source_name, timeout=timeout)
    try:
        session = feed.fetch(normalized)
    except IntradayError:
        raise
    except Exception as exc:
        raise IntradayError(f"获取 {normalized} 失败：{exc}") from exc

    stats = analyze(session)
    markdown = render_summary(session, stats, today=today)
    chart_path: Path | None = None
    summary_path: Path | None = None
    if out_dir is not None:
        directory = Path(out_dir)
        if directory.exists() and not directory.is_dir():
            raise IntradayError(f"输出路径不是目录：{directory}")
        directory.mkdir(parents=True, exist_ok=True)
        stem = f"{session.code}_{session.trade_date:%Y%m%d}"
        chart_path = directory / f"{stem}.png"
        summary_path = directory / f"{stem}.md"
        render_chart(session, stats, chart_path)
        summary_path.write_text(markdown, encoding="utf-8")
    return ReviewResult(
        code=session.code,
        name=session.name,
        trade_date=session.trade_date,
        summary_markdown=markdown,
        chart_path=chart_path,
        summary_path=summary_path,
        session=session,
        analysis=stats,
    )


def review_many(
    codes: Sequence[str],
    *,
    out_dir: str | Path | None = None,
    source: IntradaySource | None = None,
    source_name: str = "tencent",
    timeout: float = 10.0,
    today: date | None = None,
) -> list[ReviewResult]:
    """Review several symbols with one shared source."""
    feed = source if source is not None else get_source(source_name, timeout=timeout)
    return [
        review(
            code,
            out_dir=out_dir,
            source=feed,
            timeout=timeout,
            today=today,
        )
        for code in codes
    ]
