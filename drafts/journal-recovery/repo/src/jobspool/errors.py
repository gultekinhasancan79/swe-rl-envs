"""Everything this package raises on purpose."""

from __future__ import annotations


class SpoolError(Exception):
    """Base class of all errors below."""


class JournalCorrupt(SpoolError):
    """A journal line is damaged, or makes no sense where it stands."""


class JournalGap(SpoolError):
    """Records that are needed are not on disk any more."""


class SnapshotCorrupt(SpoolError):
    """The snapshot file cannot be read."""


class SpoolClosed(SpoolError):
    """The spool was used after ``close()``."""


class StaleLease(SpoolError):
    """The job is not held under this lease (any more)."""


class UnknownJob(SpoolError, KeyError):
    """There is no unfinished job with this id."""

    def __str__(self) -> str:
        return Exception.__str__(self)
