"""Segment files: how they are named, found and read."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .codec import BadLine, decode
from .errors import JournalCorrupt

_NAME = re.compile(r"^journal-(\d{12})\.log$")


@dataclass
class Segment:
    """One journal file. ``base`` is the position of its first line."""

    path: Path
    base: int
    count: int = 0

    @property
    def end(self) -> int:
        """Position of the last line; ``base - 1`` for an empty file."""
        return self.base + self.count - 1


@dataclass
class SegmentContents:
    ops: list[dict[str, Any]] = field(default_factory=list)
    #: Bytes taken up by the lines in ``ops``.
    size: int = 0
    #: True when bytes follow that are not a complete line.
    torn: bool = False


def segment_path(directory: Path, base: int) -> Path:
    return directory / f"journal-{base:012d}.log"


def list_segments(directory: Path) -> list[Segment]:
    """All segments in ``directory``, lowest base first."""
    found = []
    for name in os.listdir(directory):
        match = _NAME.match(name)
        if match:
            found.append(Segment(directory / name, int(match.group(1))))
    return sorted(found, key=lambda segment: segment.base)


def read_segment(segment: Segment, *, last: bool) -> SegmentContents:
    """Read one segment.

    A kill in the middle of a write leaves an incomplete line at the very end
    of the last segment. That is reported as ``torn``. A bad line anywhere else
    is damage.
    """
    contents = SegmentContents()
    lines = segment.path.read_bytes().splitlines(keepends=True)
    for index, line in enumerate(lines):
        try:
            op = decode(line)
        except BadLine as exc:
            if last and index == len(lines) - 1 and not line.endswith(b"\n"):
                contents.torn = True
                break
            position = segment.base + index
            raise JournalCorrupt(
                f"{segment.path.name}: record {position}: {exc}"
            ) from None
        contents.ops.append(op)
        contents.size += len(line)
    return contents
