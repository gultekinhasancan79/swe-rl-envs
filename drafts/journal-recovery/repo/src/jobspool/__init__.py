"""jobspool -- a job queue for one process, kept in a directory."""

from __future__ import annotations

from .errors import (
    JournalCorrupt,
    JournalGap,
    SnapshotCorrupt,
    SpoolClosed,
    SpoolError,
    StaleLease,
    UnknownJob,
)
from .inspection import inspect
from .spool import Lease, Spool
from .state import Job

__version__ = "1.6.0"

__all__ = [
    "Job",
    "JournalCorrupt",
    "JournalGap",
    "Lease",
    "SnapshotCorrupt",
    "Spool",
    "SpoolClosed",
    "SpoolError",
    "StaleLease",
    "UnknownJob",
    "inspect",
]
