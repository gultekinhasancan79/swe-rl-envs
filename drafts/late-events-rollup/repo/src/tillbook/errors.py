"""Everything this package raises on purpose."""

from __future__ import annotations


class TillbookError(Exception):
    """Base class, so that callers can catch the lot."""


class BadRecord(TillbookError):
    """A line from a till that is not a valid record."""


class UnknownShop(TillbookError):
    """A record names a shop that is not configured."""

    def __init__(self, name: str) -> None:
        super().__init__(f"unknown shop {name!r}")
        self.name = name
