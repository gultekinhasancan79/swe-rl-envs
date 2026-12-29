"""A first set of cases for docs/LIMITS.md."""

from __future__ import annotations

import asyncio

import pytest

from clock import run
from sessionpool import Pool, PoolClosed, PoolTimeout, run_batch


def test_a_batch_stays_within_the_size(controller):
    async def scenario():
        pool = Pool(controller.open, size=3)
        assert len(await run_batch(pool, "abcdefgh")) == 8
        assert controller.most == 3
        # Two seconds to open, and three rounds of one second.
        assert asyncio.get_running_loop().time() == 5

    run(scenario())


def test_callers_are_served_in_turn_and_urgent_ones_first(controller):
    async def scenario():
        pool = Pool(controller.open, size=1)
        order = []

        async def work(name, urgent=False):
            async with pool.session(urgent=urgent):
                order.append(name)
                await asyncio.sleep(1)

        async with asyncio.TaskGroup() as group:
            for name, urgent in (("a", False), ("b", False), ("c", True), ("d", True)):
                group.create_task(work(name, urgent))
        assert order == ["a", "c", "d", "b"]

    run(scenario())


def test_a_caller_does_not_wait_for_ever(controller):
    async def scenario():
        pool = Pool(controller.open, size=1)
        session = await pool.acquire()
        with pytest.raises(PoolTimeout):
            await pool.acquire(timeout=5)
        assert asyncio.get_running_loop().time() == 7
        assert pool.stats().waiting == 0
        await pool.release(session)
        assert await pool.acquire() is session

    run(scenario())


def test_shutdown_waits_for_lent_sessions(controller):
    async def scenario():
        pool = Pool(controller.open, size=1)
        session = await pool.acquire()
        waiting = asyncio.create_task(pool.acquire())
        closing = asyncio.create_task(pool.close())
        await asyncio.sleep(3)
        assert not closing.done()
        with pytest.raises(PoolClosed):
            await waiting
        await pool.release(session)
        await closing
        assert controller.existing == 0

    run(scenario())
