"""A pool of sessions."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from sessionpool.errors import PoolClosed
from sessionpool.stats import Stats

OpenSession = Callable[[], Awaitable[Any]]


class Pool:
    """Hands out sessions and keeps them when they come back."""

    def __init__(self, open_session: OpenSession) -> None:
        self._open_session = open_session
        self._idle: list[Any] = []
        self._lent: list[Any] = []
        self._closed = False

    async def acquire(self) -> Any:
        """An idle session if there is one, otherwise a new one."""
        if self._closed:
            raise PoolClosed("the pool is closed")
        session = self._idle.pop() if self._idle else await self._open_session()
        self._lent.append(session)
        return session

    async def release(self, session: Any, *, broken: bool = False) -> None:
        """Take a session back."""
        if not any(session is lent for lent in self._lent):
            raise ValueError("this session is not lent by this pool")
        self._lent = [lent for lent in self._lent if lent is not session]
        if broken or self._closed:
            await session.close()
        else:
            self._idle.append(session)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[Any]:
        """Lend a session for the length of a block."""
        session = await self.acquire()
        try:
            yield session
        except BaseException:
            await self.release(session, broken=True)
            raise
        await self.release(session)

    def stats(self) -> Stats:
        return Stats(open=len(self._idle) + len(self._lent), idle=len(self._idle),
                     lent=len(self._lent))

    async def close(self) -> None:
        """Close the idle sessions, and the others when they come back."""
        self._closed = True
        while self._idle:
            await self._idle.pop().close()
