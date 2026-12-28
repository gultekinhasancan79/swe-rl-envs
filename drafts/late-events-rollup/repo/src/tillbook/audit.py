"""The balance check: is all the money in the book, and none of it twice?

This goes back to the journal and does not look at days at all. Whatever the
pages say, their ``net`` has to add up to the sales that stand.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .records import Record


@dataclass(frozen=True)
class Balance:
    """What the journal and the book say about one shop."""

    shop: str
    journal: int
    book: int

    @property
    def difference(self) -> int:
        return self.book - self.journal


def standing_sales(records: Iterable[Record]) -> dict[str, int]:
    """Total of the latest versions per shop. Voided sales count as nothing."""
    latest: dict[tuple[str, str], Record] = {}
    for record in records:
        key = record.shop, record.sale_id
        if key not in latest or latest[key].rev < record.rev:
            latest[key] = record
    totals: dict[str, int] = defaultdict(int)
    for (shop, _), record in latest.items():
        totals[shop] += record.amount or 0
    return dict(totals)


def balance(records: Iterable[Record], pages: Iterable[Mapping]) -> list[Balance]:
    """Compare a journal with statements and open pages, given as mappings."""
    journal = standing_sales(records)
    book: dict[str, int] = defaultdict(int)
    for page in pages:
        book[page["shop"]] += page["net"]
    return [
        Balance(shop, journal.get(shop, 0), book.get(shop, 0))
        for shop in sorted(journal.keys() | book.keys())
    ]
