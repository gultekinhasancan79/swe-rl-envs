"""The append-only journal.

The journal is a sequence of records, numbered 1, 2, 3, ... across all segment
files. The number is a record's position. It is not written into the line: it
follows from the segment's name, which carries the position of the first line,
and from the line's place in the file.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Iterator

from .codec import encode
from .errors import JournalGap
from .segments import Segment, list_segments, read_segment, segment_path


@dataclass(frozen=True)
class Record:
    position: int
    op: dict[str, Any]


class Journal:
    """Reads and extends the segment files of one directory.

    ``batch`` records are collected and written together. A segment that holds
    ``segment_records`` records or more is not extended any further. With
    ``readonly`` the files are left exactly as they are.
    """

    def __init__(
        self,
        directory: Path,
        *,
        batch: int = 1,
        segment_records: int = 1000,
        readonly: bool = False,
    ) -> None:
        if batch < 1:
            raise ValueError("batch must be at least 1")
        if segment_records < 1:
            raise ValueError("segment_records must be at least 1")
        self._directory = directory
        self._batch = batch
        self._segment_records = segment_records
        self._readonly = readonly

        self._segments: list[Segment] = []
        self._active: Segment | None = None
        self._file: BinaryIO | None = None
        self._waiting: list[bytes] = []
        self._next = 1
        self._scan()

    # -- reading ---------------------------------------------------------------

    @property
    def first(self) -> int | None:
        """Position of the oldest record on disk, or None without segments."""
        return self._segments[0].base if self._segments else None

    @property
    def position(self) -> int:
        """Position of the newest record."""
        return self._next - 1

    @property
    def segments(self) -> list[Segment]:
        return list(self._segments)

    def records(self, after: int = 0) -> Iterator[Record]:
        """The records on disk whose position is greater than ``after``."""
        for segment in list(self._segments):
            if segment.end <= after:
                continue
            last = segment is self._segments[-1]
            contents = read_segment(segment, last=last)
            for position, op in enumerate(contents.ops, start=segment.base):
                if position > after:
                    yield Record(position, op)

    def _scan(self) -> None:
        """Count the records on disk and cut off an incomplete last line."""
        found = list_segments(self._directory)
        for segment in found:
            if self._segments and segment.base != self._next:
                raise JournalGap(
                    f"{segment.path.name} should start at record {self._next}"
                )
            contents = read_segment(segment, last=segment is found[-1])
            if contents.torn and not self._readonly:
                os.truncate(segment.path, contents.size)
            segment.count = len(contents.ops)
            self._segments.append(segment)
            self._next = segment.end + 1
        if self._segments and self._segments[-1].count < self._segment_records:
            self._active = self._segments[-1]

    # -- writing ---------------------------------------------------------------

    def append(self, op: dict[str, Any]) -> Record:
        """Add a record. It is on disk once its batch is full or flushed."""
        if self._readonly:
            raise ValueError("journal was opened read-only")
        record = Record(self._next, op)
        self._waiting.append(encode(op))
        self._next += 1
        if len(self._waiting) >= self._batch:
            self.flush()
        return record

    def flush(self) -> None:
        """Write out the records that are waiting."""
        if not self._waiting:
            return
        if self._active is None:
            base = self._next - len(self._waiting)
            self._active = Segment(segment_path(self._directory, base), base)
            self._segments.append(self._active)
        if self._file is None:
            self._file = open(self._active.path, "ab")
        self._file.write(b"".join(self._waiting))
        self._file.flush()
        os.fsync(self._file.fileno())
        self._active.count += len(self._waiting)
        self._waiting.clear()
        if self._active.count >= self._segment_records:
            self._seal()

    def roll(self) -> None:
        """Finish the current segment; the next record starts a new one."""
        self.flush()
        self._seal()

    def drop_through(self, position: int) -> int:
        """Delete finished segments that end at ``position`` or before it."""
        dropped = 0
        while self._segments:
            oldest = self._segments[0]
            if oldest is self._active or oldest.end > position:
                break
            oldest.path.unlink()
            del self._segments[0]
            dropped += 1
        return dropped

    def close(self) -> None:
        self.flush()
        self._seal()

    def _seal(self) -> None:
        if self._file is not None:
            self._file.close()
        self._file = None
        self._active = None
