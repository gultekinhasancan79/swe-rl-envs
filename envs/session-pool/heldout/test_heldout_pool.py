"""Held-out acceptance tests for the session-pool environment.

One case for each rule of docs/LIMITS.md that the visible tests leave out. The judge asks
for the same rules in generated order, and for everything that happens at the same time.
"""

from __future__ import annotations

import asyncio
import heapq

import pytest

from sessionpool import Pool, PoolClosed, PoolError, PoolTimeout


class Loop(asyncio.SelectorEventLoop):
    """The clock of tests/clock.py, which this directory cannot import."""

    now = 0.0

    def __init__(self):
        super().__init__()
        self._clock_resolution = 1e-9

    def time(self):
        return self.now

    def _run_once(self):
        while self._scheduled and self._scheduled[0]._cancelled:
            heapq.heappop(self._scheduled)._scheduled = False
            self._timer_cancelled_count -= 1
        if not self._ready and not self._stopping:
            assert self._scheduled, "nothing is left to happen"
            self.now = max(self.now, self._scheduled[0]._when)
        super()._run_once()


class Line:
    """What is at the other end: opening takes 2 seconds, closing 1."""

    def __init__(self, *failing):
        self.failing = failing
        self.opened = 0
        self.closed = []

    async def open(self):
        self.opened += 1
        number = self.opened
        await asyncio.sleep(2)
        if number in self.failing:
            raise ConnectionRefusedError(number)
        return Wire(self, number)


class Wire:
    def __init__(self, line, number):
        self.line, self.number = line, number

    async def close(self):
        await asyncio.sleep(1)
        self.line.closed.append(self.number)
        if -self.number in self.line.failing:
            raise OSError("reset")


def now():
    return asyncio.get_running_loop().time()


def scenario(test):
    def wrapped():
        with asyncio.Runner(loop_factory=Loop) as runner:
            runner.run(asyncio.wait_for(test(), 500))
    wrapped.__name__ = test.__name__
    return wrapped


def later(awaitable):
    return asyncio.ensure_future(awaitable)


@scenario
async def test_the_place_of_a_broken_session_is_free_when_it_is_closed():
    pool = Pool(Line().open, size=1)
    first = await pool.acquire()
    waiting = later(pool.acquire())
    await asyncio.sleep(1)
    await pool.release(first, broken=True)
    assert now() == 4
    assert (await waiting).number == 2
    assert now() == 6


@scenario
async def test_a_failed_opening_is_for_one_caller_and_frees_the_place():
    pool = Pool(Line(1).open, size=1)
    first, second = later(pool.acquire()), later(pool.acquire())
    with pytest.raises(ConnectionRefusedError):
        await first
    assert (await second).number == 2
    assert now() == 4


@scenario
async def test_an_opening_outlives_the_caller_it_was_for():
    line = Line()
    pool = Pool(line.open, size=1)
    with pytest.raises(PoolTimeout):
        await pool.acquire(timeout=1.5)
    assert (await pool.acquire()).number == 1
    assert (now(), line.opened) == (2, 1)


@scenario
async def test_a_cancelled_caller_does_not_keep_a_session():
    pool = Pool(Line().open, size=1)
    session = await pool.acquire()
    first, second = later(pool.acquire()), later(pool.acquire())
    await asyncio.sleep(1)
    await pool.release(session)
    first.cancel()
    assert await second is session


@scenario
async def test_a_cancelled_release_still_closes_the_session():
    line = Line()
    pool = Pool(line.open, size=1)
    returning = later(pool.release(await pool.acquire(), broken=True))
    await asyncio.sleep(0.5)
    returning.cancel()
    assert (await pool.acquire()).number == 2
    assert line.closed == [1]


@scenario
async def test_a_session_that_is_used_up_is_closed():
    line = Line()
    pool = Pool(line.open, size=1, max_uses=2)
    for _ in range(2):
        async with pool.session() as session:
            assert session.number == 1
    assert line.closed == [1]
    assert (await pool.acquire()).number == 2


@scenario
async def test_an_idle_session_is_closed_after_its_time():
    line = Line()
    pool = Pool(line.open, max_idle=10)
    session = await pool.acquire()
    await pool.release(session)
    await asyncio.sleep(9)
    assert await pool.acquire() is session
    await asyncio.sleep(20)
    await pool.release(session)
    await asyncio.sleep(10.5)
    assert (pool.stats().open, line.closed) == (1, [])
    await asyncio.sleep(1)
    assert (pool.stats().open, line.closed) == (0, [1])


@scenario
async def test_a_failed_closing_harms_nobody():
    pool = Pool(Line(-1).open, size=1)
    await pool.release(await pool.acquire(), broken=True)
    assert pool.stats().open == 0
    assert (await pool.acquire()).number == 2


@scenario
async def test_shutdown_reaches_everybody():
    line = Line()
    pool = Pool(line.open, size=3)
    lent, idle = await pool.acquire(), await pool.acquire()
    await pool.release(idle)
    callers = [later(pool.acquire()) for _ in range(3)]  # served, being opened for, in line
    await asyncio.sleep(1)
    closing = later(pool.close())
    assert (await callers[0]) is idle
    for caller in callers[1:]:
        with pytest.raises(PoolClosed):
            await caller
    assert now() == 5
    await asyncio.sleep(5)
    assert line.closed == [3]
    await asyncio.gather(pool.release(lent), pool.release(idle), pool.close())
    await closing
    assert (now(), pool.stats().open) == (11, 0)


@scenario
async def test_the_grace_period_ends_the_waiting():
    line = Line()
    pool = Pool(line.open)
    session = await pool.acquire()
    await pool.close(grace=10)
    assert (now(), line.closed) == (13, [1])
    await pool.release(session)
    assert (now(), line.closed) == (13, [1])


@scenario
async def test_more_places_are_used_at_once():
    pool = Pool(Line().open, size=1)
    await pool.acquire()
    callers = [later(pool.acquire()) for _ in range(3)]
    await asyncio.sleep(1)
    pool.resize(3)
    await asyncio.sleep(0.5)
    assert (pool.stats().open, pool.stats().waiting) == (3, 1)
    assert [(await caller).number for caller in callers[:2]] == [2, 3]
    assert now() == 5
    callers[2].cancel()


@scenario
async def test_fewer_places_close_the_longest_idle_first():
    line = Line()
    pool = Pool(line.open, size=4)
    one, two, three, four = [await pool.acquire() for _ in range(4)]
    for session in (three, one, two):
        await pool.release(session)
    pool.resize(2)
    await asyncio.sleep(2)
    assert sorted(line.closed) == [1, 3]
    pool.resize(1)
    await asyncio.sleep(2)
    assert sorted(line.closed) == [1, 2, 3]
    assert (pool.stats().open, pool.stats().lent) == (1, 1)
    await pool.release(four)
    assert pool.stats().idle == 1


@scenario
async def test_calls_that_make_no_sense():
    pool = Pool(Line().open, size=1)
    for timeout in (0, -1):
        with pytest.raises(ValueError):
            await pool.acquire(timeout=timeout)
    with pytest.raises(ValueError):
        pool.resize(0)
    for stranger in (object(), None):
        with pytest.raises(ValueError):
            await pool.release(stranger)
    assert issubclass(PoolTimeout, PoolError) and issubclass(PoolClosed, PoolError)
    assert (await pool.acquire()).number == 1
