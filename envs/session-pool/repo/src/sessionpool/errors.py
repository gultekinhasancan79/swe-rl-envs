"""What the pool raises on purpose."""

from __future__ import annotations


class PoolError(Exception):
    """Base class, so that callers can catch the lot."""


class PoolClosed(PoolError):
    """The pool has been shut down."""
