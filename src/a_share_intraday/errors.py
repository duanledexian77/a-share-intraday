"""Errors raised by fetch, parse, and review."""


class IntradayError(Exception):
    """Base error for anything a caller can reasonably handle."""


class InvalidCodeError(IntradayError):
    """The symbol is missing or not an A-share code."""


class UnknownSourceError(IntradayError):
    """The requested market-data source is not registered."""


class SourceError(IntradayError):
    """The upstream request failed or returned a payload we cannot read."""


class NoIntradayDataError(IntradayError):
    """The source responded, but there is no minute session to review.

    Typical causes: a bad code, a halted name, or a session the feed has not
    published yet (weekend, holiday, or before the open).
    """
