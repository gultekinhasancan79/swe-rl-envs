"""Records as the tills send them.

A record is one version of one sale. The first version has ``rev`` 1. When a
sale is corrected, the till sends the whole sale again with a higher ``rev``;
when it is cancelled, it sends a void, which has a ``rev`` and no amount.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
import json

from .errors import BadRecord


@dataclass(frozen=True)
class Record:
    """One version of a sale. ``amount`` is in cents and ``None`` for a void."""

    shop: str
    sale_id: str
    rev: int
    at: datetime
    amount: int | None

    @property
    def is_void(self) -> bool:
        return self.amount is None

    def as_dict(self) -> dict:
        data = {
            "shop": self.shop,
            "sale": self.sale_id,
            "rev": self.rev,
            "at": format_instant(self.at),
        }
        if self.is_void:
            data["void"] = True
        else:
            data["amount"] = self.amount
        return data


def format_instant(at: datetime) -> str:
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_instant(text: object) -> datetime:
    """Read an ISO 8601 time. Times without an offset are refused."""
    if not isinstance(text, str):
        raise BadRecord(f"not a time: {text!r}")
    try:
        at = datetime.fromisoformat(text)
    except ValueError as error:
        raise BadRecord(f"not a time: {text!r}") from error
    if at.tzinfo is None:
        raise BadRecord(f"time without an offset: {text!r}")
    return at.astimezone(UTC)


def parse_record(source: str | Mapping) -> Record:
    """Turn one journal line, or the mapping it contains, into a record."""
    if isinstance(source, str):
        try:
            source = json.loads(source)
        except json.JSONDecodeError as error:
            raise BadRecord(f"not JSON: {error}") from error
    if not isinstance(source, Mapping):
        raise BadRecord("a record has to be an object")

    void = source.get("void", False)
    if void is not True and void is not False:
        raise BadRecord(f"'void' has to be true or false, not {void!r}")
    if void and "amount" in source:
        raise BadRecord("a void has no amount")
    return Record(
        shop=_text(source, "shop"),
        sale_id=_text(source, "sale"),
        rev=_positive(source, "rev"),
        at=parse_instant(source.get("at")),
        amount=None if void else _positive(source, "amount"),
    )


def _text(source: Mapping, key: str) -> str:
    value = source.get(key)
    if not isinstance(value, str) or not value:
        raise BadRecord(f"{key!r} has to be a non-empty string, not {value!r}")
    return value


def _positive(source: Mapping, key: str) -> int:
    value = source.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise BadRecord(f"{key!r} has to be a positive integer, not {value!r}")
    return value
