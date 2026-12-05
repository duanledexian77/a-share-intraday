"""Command-line entry point."""

from __future__ import annotations

import argparse
import sys

from a_share_intraday import __version__
from a_share_intraday.codes import MAJOR_INDICES
from a_share_intraday.errors import IntradayError, UnknownSourceError
from a_share_intraday.review import review
from a_share_intraday.sources import AVAILABLE_SOURCES, get_source


def main(argv: list[str] | None = None) -> int:
    """Run the CLI. Returns a process status code."""
    _configure_stdio()
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "review":
        return _review(parser, args)
    parser.error(f"未知命令：{args.command}")
    return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="a-share-intraday",
        description="拉取 A 股最近交易日的 1 分钟分时，生成叠加图和中文复盘摘要。",
    )
    parser.add_argument("--version", action="version", version=f"a-share-intraday {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    review_parser = sub.add_parser("review", help="生成分时复盘图和中文摘要")
    review_parser.add_argument(
        "codes",
        nargs="*",
        help="代码，如 sh000001、600519、000001.SZ。裸 6 位代码按个股推断交易所。",
    )
    review_parser.add_argument(
        "--indices",
        action="store_true",
        help="复盘上证指数、深证成指、创业板指、科创50",
    )
    review_parser.add_argument(
        "--out",
        default="out",
        help="输出目录，默认 ./out",
    )
    review_parser.add_argument(
        "--source",
        default="tencent",
        choices=AVAILABLE_SOURCES,
        help="行情源，默认 tencent，可选 sina。都不需要 API key。",
    )
    review_parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="请求超时（秒），默认 10",
    )
    review_parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="只打印输出路径，不打印摘要",
    )
    review_parser.epilog = (
        "上证指数请写 sh000001。裸代码 000001 会当成深市个股平安银行。\n"
        "本工具只供复盘记录，不构成投资建议。"
    )
    return parser


def _review(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if args.indices and args.codes:
        parser.error("--indices 与具体代码不能同时使用。")
    if not args.indices and not args.codes:
        parser.error("请提供代码，或使用 --indices。")
    codes = list(MAJOR_INDICES) if args.indices else list(args.codes)
    try:
        source = get_source(args.source, timeout=args.timeout)
    except UnknownSourceError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    failed = 0
    for index, code in enumerate(codes):
        try:
            result = review(code, out_dir=args.out, source=source, today=None)
        except IntradayError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            failed += 1
            continue
        if index and not args.quiet:
            print("\n---\n")
        if not args.quiet:
            print(result.summary_markdown.rstrip())
            print()
        print(f"图表：{result.chart_path}")
        print(f"摘要：{result.summary_path}")
    return 1 if failed else 0


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            continue
