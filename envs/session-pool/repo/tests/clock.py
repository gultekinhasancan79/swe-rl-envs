"""An event loop whose clock jumps to the next event instead of waiting for it."""

from __future__ import annotations

import asyncio
import heapq


class Stuck(Exception):
    """Every task waits for something that cannot happen any more."""


class JumpingLoop(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        super().__init__()
        self._now = 0.0
        self._clock_resolution = 1e-9  # with 0, no timer would ever be due

    def time(self) -> float:
        return self._now

    def _run_once(self) -> None:
        while self._scheduled and self._scheduled[0]._cancelled:
            heapq.heappop(self._scheduled)._scheduled = False
            self._timer_cancelled_count -= 1
        if not self._ready and not self._stopping:
            if not self._scheduled:
                raise Stuck("nothing is left to happen")
            self._now = max(self._now, self._scheduled[0]._when)
        super()._run_once()


def run(coroutine):
    """Like asyncio.run, on a jumping clock that starts at 0."""
    with asyncio.Runner(loop_factory=JumpingLoop) as runner:
        return runner.run(coroutine)
