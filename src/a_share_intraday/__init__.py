"""A-share intraday review toolkit.

Fetch the latest trading day's 1-minute bars, compute the average-price
line, turning points, and the last 30 minutes, then write an overlay chart
and a short Chinese note.
"""

from a_share_intraday.analysis import analyze
from a_share_intraday.chart import render_chart
from a_share_intraday.codes import MAJOR_INDICES, normalize_code
from a_share_intraday.review import review, review_many
from a_share_intraday.summary import render_summary

__version__ = "0.1.0"

__all__ = [
    "MAJOR_INDICES",
    "__version__",
    "analyze",
    "normalize_code",
    "render_chart",
    "render_summary",
    "review",
    "review_many",
]
