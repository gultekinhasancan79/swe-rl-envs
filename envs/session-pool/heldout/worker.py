"""Untrusted half of the judge gate: runs inside the candidate process.

It plays a script of calls against the candidate's pool, on a clock that jumps from one
event to the next, and reports what happened and when. What should have happened stays
with the supervisor, so nothing here is worth tampering with: the answers still have to
be right. It starts under ``python -I`` and adds the candidate's directory, its only
argument, after its own imports.
"""

from __future__ import annotations

import asyncio
import heapq
from itertools import count
import json
import logging
import os
import sys

MOST_TURNS = 200_000  # of the loop, in one script


class NothingLeft(BaseException):
    """No task can go on any more, or they go on for ever without the clock moving."""


class JumpingLoop(asyncio.SelectorEventLoop):
    """The loop of tests/clock.py in the repository."""

    def __init__(self) -> None:
        super().__init__()
        self._now = 0.0
        self._clock_resolution = 1e-9
        self._turns = 0

    def time(self) -> float:
        return self._now

    def _run_once(self) -> None:
        while self._scheduled and self._scheduled[0]._cancelled:
            heapq.heappop(self._scheduled)._scheduled = False
            self._timer_cancelled_count -= 1
        self._turns += 1
        if self._turns > MOST_TURNS:
            raise NothingLeft("spinning")
        if not self._ready and not self._stopping:
            if not self._scheduled:
                raise NothingLeft("stuck")
            self._now = max(self._now, self._scheduled[0]._when)
        super()._run_once()


class OpeningError(Exception):
    pass


class ClosingError(Exception):
    pass


class Jammed(Exception):
    pass


async def play(sessionpool, script: dict, events: list) -> None:
    loop = asyncio.get_running_loop()
    numbers = count(1)

    def note(*event) -> None:
        events.append([loop.time(), *event])

    class Session:
        def __init__(self, number: int) -> None:
            self.number = number

        async def close(self) -> None:
            takes, sound = script["closings"][self.number]
            note("closing", self.number)
            try:
                await asyncio.sleep(takes)
            except asyncio.CancelledError:
                note("closing broken off", self.number)
                raise
            note("closed", self.number)
            if not sound:
                raise ClosingError(self.number)

    async def open_session() -> Session:
        number = next(numbers)
        takes, sound = script["openings"][number]
        note("opening", number)
        try:
            await asyncio.sleep(takes)
        except asyncio.CancelledError:
            note("opening broken off", number)
            raise
        if not sound:
            note("opening failed", number)
            raise OpeningError(number)
        note("open", number)
        return Session(number)

    def refused(name: str, error: Exception) -> None:
        # By identity and not by name, as pytest.raises does in the test suites.
        kinds = [kind.__name__ for kind in (sessionpool.PoolTimeout, sessionpool.PoolClosed,
                                            sessionpool.PoolError, OpeningError, ValueError)
                 if isinstance(error, kind)]
        note("refused", name, kinds or type(error).__name__,
             error.args[0] if isinstance(error, OpeningError) else None)

    pool = sessionpool.Pool(open_session, **script["settings"])
    held: dict[str, Session] = {}
    ends: dict[str, asyncio.Future] = {}
    tasks: dict[str, asyncio.Task] = {}

    async def acquire(name: str, options: dict) -> None:
        try:
            session = await pool.acquire(**options)
        except Exception as error:
            refused(name, error)
        else:
            held[name] = session
            note("lent", name, session.number)

    async def use(name: str, options: dict) -> None:
        """The same with the context manager. ``ends`` tells the block to come to an end."""
        try:
            async with pool.session(**options) as session:
                note("lent", name, session.number)
                ends[name] = loop.create_future()
                if await ends[name]:
                    raise Jammed
        except Jammed:
            note("returned", name)
        except Exception as error:
            refused(name, error)
        else:
            note("returned", name)

    async def release(name: str, session: Session, broken: bool) -> None:
        try:
            await pool.release(session, **({"broken": True} if broken else {}))
        except Exception as error:
            refused(name, error)
        else:
            note("returned", name)

    async def close(name: str, options: dict) -> None:
        await pool.close(**options)
        note("shut", name)

    def perform(action: dict) -> None:
        do, name = action["do"], action.get("name")
        if do == "acquire":
            work = use if action["block"] else acquire
            tasks[name] = loop.create_task(work(name, action["options"]))
        elif do == "release":
            if name in ends and not ends[name].done():
                ends[name].set_result(action["broken"])
            elif name in held:
                session = held[name] if action.get("again") else held.pop(name)
                tasks[f"release {name}"] = loop.create_task(
                    release(name, session, action["broken"]))
        elif do == "release stranger":
            tasks[name] = loop.create_task(release(name, action["stranger"], action["broken"]))
        elif do == "cancel":
            if name in tasks:
                tasks[name].cancel()
        elif do == "close":
            tasks[name] = loop.create_task(close(name, action["options"]))
        elif do == "resize":
            note("resized", action["size"])
            try:
                pool.resize(action["size"])
            except Exception as error:
                refused("resize", error)
        elif do == "stats":
            stats = pool.stats()
            note("stats", stats.open, stats.idle, stats.lent, stats.waiting)

    for action in script["actions"]:
        if action["at"] > loop.time():
            await asyncio.sleep(action["at"] - loop.time())
        for _ in range(action.get("steps", 0)):
            await asyncio.sleep(0)
        perform(action)
    await asyncio.gather(*tasks.values(), return_exceptions=True)
    await asyncio.sleep(1000)  # whatever still comes was not expected
    note("end")


def main() -> None:
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # a stray print() in the candidate must not corrupt a reply
    logging.disable(logging.CRITICAL)

    sys.path.append(sys.argv[1])
    import sessionpool

    for line in iter(sys.stdin.readline, ""):
        events: list = []
        answer: dict = {"events": events}
        runner = asyncio.Runner(loop_factory=JumpingLoop)
        try:
            runner.run(play(sessionpool, json.loads(line), events))
        except NothingLeft as reason:
            answer["ended"] = str(reason)
        except Exception as error:
            answer["ended"] = f"{type(error).__name__}: {error}"
        else:
            answer["ended"] = "well"
        # What tasks do when their loop is taken away is nobody's business.
        answer["events"] = list(events)
        replies.write(json.dumps(answer) + "\n")
        replies.flush()
        try:
            runner.get_loop()._turns = 0
            runner.close()
        except (NothingLeft, Exception):
            pass


if __name__ == "__main__":
    main()
