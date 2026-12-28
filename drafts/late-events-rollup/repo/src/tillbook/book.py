"""The book of one shop: open pages, and the sales they are made of."""

from __future__ import annotations

from datetime import date, timedelta

from .pages import Page, Statement
from .records import Record
from .register import Register
from .shops import Shop
from .tradingday import ONE_DAY, TradingDays, each_day
from .watermark import Watermark


class Book:
    """Takes the records of one shop, in the order in which they arrive."""

    def __init__(self, shop: Shop) -> None:
        self.shop = shop
        self.days = TradingDays(shop.zone)
        self.register = Register(self.days)
        self.watermark = Watermark(shop.grace)
        self.oldest_open: date | None = None
        self._pages: dict[date, Page] = {}

    def enter(self, record: Record) -> None:
        """Book one record. Versions that are not news are ignored."""
        known = self.register.latest(record.sale_id)
        if known is not None and known.rev >= record.rev:
            return
        if known is not None and not known.is_void:
            self._take_off(known)
        if not record.is_void:
            self._put_on(record)
        self.register.file(record)

        self.watermark.observe(record.at)
        if self.oldest_open is None:
            self.oldest_open = self.days.day_of(self.watermark.reached)

    def close_due(self) -> list[Statement]:
        """Close the days that the watermark has passed, oldest first."""
        if self.oldest_open is None:
            return []
        reached = self.days.day_of(self.watermark.reached)
        if reached <= self.oldest_open:
            return []
        closing = list(each_day(self.oldest_open, reached - ONE_DAY))
        statements = [self._statement(day) for day in closing]
        for day in closing:
            self._pages.pop(day, None)
        self.oldest_open = reached
        self.register.forget_before(reached - timedelta(days=self.shop.keep_days))
        return statements

    def open_pages(self) -> list[Statement]:
        """The open pages as they stand, up to the last one with an entry."""
        if self.oldest_open is None:
            return []
        written = [day for day, page in self._pages.items() if not page.is_blank]
        last = max(written, default=self.oldest_open)
        return [self._statement(day) for day in each_day(self.oldest_open, last)]

    def corrections(self) -> dict[date, int]:
        """Corrections on open pages, for the pages that have any."""
        return {day: page.corrections for day, page in self._pages.items() if page.corrections}

    def reopen(self, oldest_open: date | None, corrections: dict[date, int]) -> None:
        """Write the open pages again from the sales in the register."""
        self.oldest_open = oldest_open
        self._pages = {}
        for day, amount in corrections.items():
            self._page(day).corrections = amount
        for sale in self.register:
            day = self.days.day_of(sale.at)
            if not sale.is_void and not self._is_closed(day):
                self._page(day).add(sale.amount)

    def _put_on(self, sale: Record) -> None:
        day = self.days.day_of(sale.at)
        if self._is_closed(day):
            self._page(self.oldest_open).add(sale.amount, late=True)
        else:
            self._page(day).add(sale.amount)

    def _take_off(self, sale: Record) -> None:
        day = self.days.day_of(sale.at)
        if self._is_closed(day):
            self._page(self.oldest_open).corrections -= sale.amount
        else:
            self._page(day).remove(sale.amount)

    def _is_closed(self, day: date) -> bool:
        return self.oldest_open is not None and day < self.oldest_open

    def _page(self, day: date) -> Page:
        return self._pages.setdefault(day, Page())

    def _statement(self, day: date) -> Statement:
        page = self._pages.get(day, Page())
        if page.largest is None:
            page.largest = max(self.register.amounts(day), default=0)
        return Statement(
            shop=self.shop.name,
            day=day,
            hours=self.days.hours_in(day),
            sales=page.sales,
            takings=page.takings,
            largest=page.largest,
            late=page.late,
            corrections=page.corrections,
        )
