"""Captures of what a device sent, one line per read.

``fieldlink`` gateways started with ``--capture`` append every read to a text
file in hex. Lines that start with ``#`` and blank lines are comments.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path


class CaptureError(ValueError):
    """A capture file has a line that is not hex."""


def load_capture(path: str | Path) -> list[bytes]:
    """Return the reads in ``path`` in the order they happened."""
    reads = []
    with Path(path).open(encoding="ascii") as lines:
        for number, line in enumerate(lines, start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                reads.append(bytes.fromhex(line))
            except ValueError:
                raise CaptureError(f"{path}:{number}: not a line of hex") from None
    return reads


def save_capture(path: str | Path, reads: Iterable[bytes], *, note: str = "") -> None:
    """Write ``reads`` in the format :func:`load_capture` takes."""
    with Path(path).open("w", encoding="ascii") as out:
        for line in note.splitlines():
            out.write(f"# {line}\n")
        for read in reads:
            out.write(read.hex() + "\n")
