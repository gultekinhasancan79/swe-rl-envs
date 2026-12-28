"""Shop settings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import json
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .errors import TillbookError


@dataclass(frozen=True)
class Shop:
    """What the book has to know about a shop.

    ``grace_hours`` is how long a day stays open for stragglers after it has
    ended, ``keep_days`` how long its sales can be changed after that.
    """

    name: str
    zone: str
    grace_hours: int = 6
    keep_days: int = 14

    def __post_init__(self) -> None:
        try:
            ZoneInfo(self.zone)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise TillbookError(f"{self.name}: no such time zone {self.zone!r}") from error
        if self.grace_hours < 0 or self.keep_days < 0:
            raise TillbookError(f"{self.name}: grace_hours and keep_days cannot be negative")

    @property
    def grace(self) -> timedelta:
        return timedelta(hours=self.grace_hours)


def load_shops(path: str | Path) -> list[Shop]:
    """Read the shop file: an object with one entry per shop."""
    settings = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        return [Shop(name=name, **entry) for name, entry in settings.items()]
    except (AttributeError, TypeError) as error:
        raise TillbookError(f"{path}: not a shop file: {error}") from error
