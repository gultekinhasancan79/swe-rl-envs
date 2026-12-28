"""Pages, which are being written, and statements, which have been handed out."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date


@dataclass(frozen=True)
class Statement:
    """The figures of one shop for one trading day. Amounts are in cents."""

    shop: str
    day: date
    hours: float
    sales: int
    takings: int
    largest: int
    late: int
    corrections: int

    @property
    def net(self) -> int:
        return self.takings + self.corrections

    def as_dict(self) -> dict:
        return {**asdict(self), "day": self.day.isoformat(), "net": self.net}


@dataclass
class Page:
    """Running figures for a day that is still open.

    ``largest`` is ``None`` after the largest sale has left the page. Finding
    the runner-up means going through the sales, so it is put off until
    somebody wants to read the figure.
    """

    sales: int = 0
    takings: int = 0
    largest: int | None = 0
    late: int = 0
    corrections: int = 0

    @property
    def is_blank(self) -> bool:
        return self.sales == 0 and self.corrections == 0

    def add(self, amount: int, *, late: bool = False) -> None:
        self.sales += 1
        self.takings += amount
        self.late += late
        if self.largest is not None:
            self.largest = max(self.largest, amount)

    def remove(self, amount: int) -> None:
        self.sales -= 1
        self.takings -= amount
        if amount == self.largest:
            self.largest = None
