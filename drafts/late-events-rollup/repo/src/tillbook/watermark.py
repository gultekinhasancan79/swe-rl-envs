"""How far a shop has reported.

Tills send in roughly the order they sell. Once a sale from 14:00 has come in,
we do not expect to see much from before 08:00 any more, given six hours of
grace. The watermark is that 08:00.
"""

from __future__ import annotations

from datetime import datetime, timedelta


class Watermark:
    """The latest time seen minus the grace period. It never moves back."""

    def __init__(self, grace: timedelta) -> None:
        self._grace = grace
        self.reached: datetime | None = None

    def observe(self, at: datetime) -> None:
        candidate = at - self._grace
        if self.reached is None or candidate > self.reached:
            self.reached = candidate
