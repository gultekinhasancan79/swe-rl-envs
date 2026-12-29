"""The desk: takes records for all shops and hands out statements."""

from __future__ import annotations

from collections.abc import Iterable

from .book import Book
from .errors import UnknownShop
from .pages import Statement
from .records import Record
from .shops import Shop


class Desk:
    """One book per shop."""

    def __init__(self, shops: Iterable[Shop]) -> None:
        self._books = {shop.name: Book(shop) for shop in shops}

    @property
    def shops(self) -> list[str]:
        return list(self._books)

    def book(self, shop: str) -> Book:
        try:
            return self._books[shop]
        except KeyError:
            raise UnknownShop(shop) from None

    def receive(self, records: Iterable[Record]) -> list[Statement]:
        """Book a batch and return the statements that have become due.

        ``records`` is read as it is booked. If one of them is refused, or if
        reading fails, the error is passed on and what came before it stays.
        """
        for record in records:
            self.book(record.shop).enter(record)
        return [
            statement
            for book in self._books.values()
            for statement in book.close_due()
        ]

    def open_pages(self, shop: str) -> list[Statement]:
        """The figures so far of the days that are not closed yet."""
        return self.book(shop).open_pages()

    def registered(self, shop: str) -> int:
        """How many sales the register of ``shop`` knows, voided ones included."""
        return len(self.book(shop).register)
