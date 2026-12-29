"""Saving a desk between two runs.

The register is written out in full. The open pages are not: they are written
again from the register when the file is read.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
import json
import os
from pathlib import Path

from .book import Book
from .desk import Desk
from .errors import TillbookError
from .records import format_instant, parse_instant, parse_record
from .shops import Shop

FORMAT = 3


def save(desk: Desk, path: str | Path) -> None:
    """Write the state of ``desk`` to ``path``, replacing the file in one go."""
    state = {
        "format": FORMAT,
        "books": {name: _dump(desk.book(name)) for name in desk.shops},
    }
    path = Path(path)
    draft = path.with_name(path.name + ".tmp")
    draft.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")
    os.replace(draft, path)


def load(path: str | Path, shops: Iterable[Shop]) -> Desk:
    """Read a desk back. Shops that are new since then start with an empty book."""
    state = json.loads(Path(path).read_text(encoding="utf-8"))
    if state.get("format") != FORMAT:
        raise TillbookError(f"{path}: format {state.get('format')!r}, expected {FORMAT}")
    desk = Desk(shops)
    for name, saved in state["books"].items():
        _restore(desk.book(name), saved)
    return desk


def _dump(book: Book) -> dict:
    reached, oldest_open = book.watermark.reached, book.oldest_open
    return {
        "watermark": None if reached is None else format_instant(reached),
        "oldest_open": None if oldest_open is None else oldest_open.isoformat(),
        "corrections": {day.isoformat(): amount for day, amount in book.corrections().items()},
        "register": [record.as_dict() for record in book.register],
    }


def _restore(book: Book, saved: dict) -> None:
    if saved["watermark"] is None:
        return
    book.watermark.reached = parse_instant(saved["watermark"])
    for entry in saved["register"]:
        book.register.file(parse_record(entry))
    book.reopen(
        date.fromisoformat(saved["oldest_open"]),
        {date.fromisoformat(day): amount for day, amount in saved["corrections"].items()},
    )
