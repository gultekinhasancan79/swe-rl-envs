"""The numbers of a pool, for the dashboard."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Stats:
    open: int
    idle: int
    lent: int
