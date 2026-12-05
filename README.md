# a-share-intraday

[![CI](https://github.com/duanledexian77/a-share-intraday/actions/workflows/ci.yml/badge.svg)](https://github.com/duanledexian77/a-share-intraday/actions/workflows/ci.yml)

收盘后的复盘不该只剩一根日 K。`a-share-intraday` 拉取最近一个交易日的 1 分钟分时，计算均价线、高低点、关键转折和尾盘半小时，写出一张叠加图和一段中文复盘。

![上证指数 2026-12-04 分时](docs/example-sh000001.png)

> 高开（+0.59%）后回落，10:08 跌破均价线，10:31 跌破昨收，收在均价线之下，收绿（-1.24%）。分时高点 3685.62 在 09:30（开盘），低点 3608.48 在 13:43。

这是 2026-12-04 上证指数的离线样例。完整摘要在 [docs/example-sh000001.md](docs/example-sh000001.md)。

**本项目只供学习与复盘记录，不构成任何投资建议。** 行情来自公开网页接口，可能延迟、缺失或不准确，交易决策请以交易所和持牌行情商为准。

## 能做什么

- 上证指数、深证成指、创业板指、科创 50，以及任意沪深京代码的最近一个交易日 1 分钟分时
- 均价线、昨收、分时高低点和出现时间、累计成交量与成交额
- 关键转折：跌破或站上均价线和昨收、大约 5 分钟的急涨急跌、异常放量
- 尾盘 30 分钟（14:30 之后）的方向、区间和成交占比
- PNG 叠加图：价格、均价、昨收、红涨绿跌的成交量；午休留白，上下午的线不相连
- 一段规则生成的中文 Markdown，可以直接贴进当日复盘

不做什么：不下单，不存多年历史分钟库，不预测涨跌。

## 安装

需要 Python 3.10 或更新版本。

```bash
pip install "a-share-intraday @ git+https://github.com/duanledexian77/a-share-intraday.git"
```

图里的中文使用系统已有的 CJK 字体（文泉驿微米黑、Noto Sans CJK、微软雅黑、苹方等）。没有这些字体时图仍会生成，中文可能显示为方框。

## 命令行

```bash
a-share-intraday review sh000001 --out ./out
a-share-intraday review --indices --out ./out
a-share-intraday review 600519 300750 --source sina --out ./out
```

每个代码写出两份文件：

```text
out/sh000001_20261204.png
out/sh000001_20261204.md
```

`--indices` 依次复盘上证指数 `sh000001`、深证成指 `sz399001`、创业板指 `sz399006`、科创 50 `sh000688`。`--source` 可选 `tencent`（默认）或 `sina`，都不需要 API key。`-q` 只打印文件路径。

裸 6 位代码按个股规则推断交易所：`600519` 变成 `sh600519`，`000001` 变成 `sz000001`（平安银行）。上证指数请写 `sh000001`，不要写 `000001`。

周末、节假日或还没开盘时，接口通常仍返回最近一个已有分时的交易日，摘要里会写明「今日不是这个交易日」。代码错误、停牌，或接口超时、返回空数据时，命令行打印原因并以状态码 1 退出，不会甩出一串网络栈异常。一次请求多个代码时，失败的跳过，其余照常写出。

## Python

```python
from a_share_intraday import review

result = review("sh000001", out_dir="out")
print(result.summary_markdown)
print(result.chart_path)
```

多个代码共用一个连接：

```python
from a_share_intraday import MAJOR_INDICES, review_many

for item in review_many(MAJOR_INDICES, out_dir="out"):
    print(item.code, item.trade_date, item.chart_path)
```

行情源可以换，也可以自己实现。`fetch` 接收代码，返回 `IntradaySession`：

```python
from a_share_intraday.sources import get_source

session = get_source("sina").fetch("sh600519")
```

`session.bars` 的列是 `time`、`price`、`volume`、`amount`、`cum_volume`、`cum_amount`、`minute_high`、`minute_low`。`price` 是这一分钟的最后一笔，也是图上的价格线。

## 指标怎么算

- **个股均价**：累计成交额 ÷ 累计成交量，逐分钟滚动。腾讯的成交量单位是手，所以除数是成交量 × 100；新浪分钟线的成交量单位是股，直接相除。
- **指数均价**：指数点位不是每股成交价，成交额不能换算成点位，默认用分时价格按成交量加权。腾讯行情若给出官方均价，用它来选定口径，避免成交额除出来的数碰巧落在指数区间里。
- **跌破 / 站上**：价格离开均价线或昨收大约 0.03%（且不少于半个最小价位），并在随后约 5 分钟内没有收回。
- **急涨急跌**：5 分钟涨跌至少 0.35%，或当日典型 5 分钟波动的 2 倍，取较大者。窗口不跨午休，最多保留 3 段。
- **放量**：单分钟成交达到此前 20 分钟中位数的 3 倍。9:30–9:34 和 14:57–15:00 的集合竞价时段不参与这个判断。
- **尾盘**：14:30 到最后一笔的涨跌、高低区间，以及成交量占全日的比例。
- **午休**：图上 11:30 与 13:00 之间留出空隙，价格和均价在这里断开。15:00 之后的记录不画进连续竞价分时；如果这部分成交达到全日的 1%，摘要里会单独写一句。

成交量单位沿用数据源：腾讯是手，新浪分钟线是股。同一天用两个源，数字会差 100 倍，单位不同，股数是一样的。

## 行情源

| 名称 | 数据 |
| --- | --- |
| `tencent` | 腾讯财经 `web.ifzq.gtimg.cn` 分时，默认 |
| `sina` | 新浪财经 1 分钟 K 线，另取一笔行情快照补昨收和名称 |

两个源都是公开页面，不需要密钥，也可能变更、限流或在某些网络上打不开。打不开时换 `--source`，或稍后再试。

## 开发

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
```

测试回放 `tests/fixtures/` 里保存的响应，不会访问网络。样例图由其中的 2026-12-04 上证指数样本离线画出：

```bash
python scripts/render_example.py
```

GitHub Actions 在 Python 3.10、3.11、3.12 上运行 Ruff 和 pytest。

## English

`a-share-intraday` downloads the latest trading day's 1-minute bars for China A-shares and writes an overlay chart plus a short review in Chinese. It covers the Shanghai Composite (`sh000001`), Shenzhen Component (`sz399001`), ChiNext (`sz399006`), STAR 50 (`sh000688`), and any other listed code.

The default feed is Tencent Finance. Sina Finance is available with `--source sina`. Neither needs an API key. For a stock, the average-price line is cumulative turnover divided by cumulative volume. For an index, the level is not a yuan price, so the line is the volume-weighted minute price; when Tencent also publishes an official average, that figure picks which series is used. The note then records the previous close, the intraday high and low with their times, breaks of the average line and the previous close, sharp five-minute moves, volume spikes, and the last 30 minutes. On the chart the lunch break (11:30–13:00) is a gap, and the morning and afternoon paths are not joined.

A bare six-digit code is read as a listing. `000001` is the Shenzhen stock 平安银行, not the Shanghai Composite; pass `sh000001` for the index. On a weekend, holiday, or before the open, the feed usually returns the most recent session that has minute bars, and the note says so. A bad code, a halt, or a network failure is reported and the process exits non-zero.

This is not investment advice. The public pages can be delayed, incomplete, or wrong.

```bash
pip install "a-share-intraday @ git+https://github.com/duanledexian77/a-share-intraday.git"
a-share-intraday review sh000001 --out ./out
a-share-intraday review --indices --out ./out
```

```python
from a_share_intraday import review

result = review("sh600519", out_dir="out")
```

Tests replay saved fixtures and do not touch the network. CI runs Ruff and pytest on Python 3.10–3.12. License: MIT.
