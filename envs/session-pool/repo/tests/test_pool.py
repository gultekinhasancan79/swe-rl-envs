"""What the pool does today and has to keep doing."""

from __future__ import annotations

import pytest

from clock import run
from sessionpool import Pool, PoolClosed, run_batch


def test_a_session_is_used_again(controller):
    async def scenario():
        pool = Pool(controller.open)
        first = await pool.acquire()
        await pool.release(first)
        assert await pool.acquire() is first

    run(scenario())


def test_the_session_that_came_back_last_goes_out_first(controller):
    async def scenario():
        pool = Pool(controller.open)
        one, two = await pool.acquire(), await pool.acquire()
        await pool.release(two)
        await pool.release(one)
        assert await pool.acquire() is one

    run(scenario())


def test_a_broken_session_is_closed(controller):
    async def scenario():
        pool = Pool(controller.open)
        session = await pool.acquire()
        await pool.release(session, broken=True)
        assert session.closed
        assert pool.stats().open == 0

    run(scenario())


def test_an_error_in_the_block_breaks_the_session(controller):
    async def scenario():
        pool = Pool(controller.open)
        with pytest.raises(RuntimeError, match="jammed"):
            async with pool.session() as session:
                raise RuntimeError("jammed")
        assert session.closed

    run(scenario())


def test_only_lent_sessions_can_be_released(controller):
    async def scenario():
        pool = Pool(controller.open)
        session = await pool.acquire()
        await pool.release(session)
        with pytest.raises(ValueError):
            await pool.release(session)

    run(scenario())


def test_a_closed_pool_lends_nothing(controller):
    async def scenario():
        pool = Pool(controller.open)
        await pool.release(await pool.acquire())
        await pool.close()
        assert controller.existing == 0
        with pytest.raises(PoolClosed):
            await pool.acquire()

    run(scenario())


def test_a_batch_answers_in_order(controller):
    async def scenario():
        pool = Pool(controller.open)
        answers = await run_batch(pool, ["a", "b", "c"])
        assert [answer[0] for answer in answers] == ["a", "b", "c"]

    run(scenario())
