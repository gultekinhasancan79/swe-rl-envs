"""Runs many commands over one pool."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from sessionpool.pool import Pool


async def run_batch(pool: Pool, commands: Iterable[str]) -> list[Any]:
    """Send every command over a session of its own; the answers in the same order."""

    async def run(command: str) -> Any:
        async with pool.session() as session:
            return await session.send(command)

    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(run(command)) for command in commands]
    return [task.result() for task in tasks]
