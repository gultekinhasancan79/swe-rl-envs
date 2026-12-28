"""A second correct pool.py, built around slots instead of counters.

It shows that the verifier accepts another design: there is one list of slots, each with
a state, and one method that applies the rules until none of them has anything to do.
Callers wait on events, and `asyncio.timeout` ends their patience.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
import logging
from typing import Any

from sessionpool.errors import PoolClosed, PoolTimeout
from sessionpool.stats import Stats

OpenSession = Callable[[], Awaitable[Any]]
OPENING, IDLE, LENT, CLOSING = "opening", "idle", "lent", "closing"


class _Ticket:
    """A caller of ``acquire``."""

    def __init__(self, urgent: bool) -> None:
        self.urgent = urgent
        self.settled = asyncio.Event()
        self.slot: _Slot | None = None
        self.error: BaseException | None = None

    def settle(self, slot: _Slot | None = None, error: BaseException | None = None) -> None:
        self.slot, self.error = slot, error
        self.settled.set()


class _Slot:
    """The place of one session, from its opening to the end of its closing."""

    def __init__(self, ticket: _Ticket) -> None:
        self.state = OPENING
        self.ticket: _Ticket | None = ticket
        self.session: Any = None
        self.uses = 0
        self.rest = 0
        self.emptied = asyncio.Event()


class Pool:
    def __init__(self, open_session: OpenSession, size: int = 8,
                 max_uses: int | None = None, max_idle: float | None = None) -> None:
        if size < 1:
            raise ValueError("size has to be 1 or more")
        self._open_session, self._size = open_session, size
        self._max_uses, self._max_idle = max_uses, max_idle
        self._slots: list[_Slot] = []
        self._line: list[_Ticket] = []
        self._rests = 0
        self._closed = False
        self._empty = asyncio.Event()
        self._overdue: set[int] = set()
        self._overdue_sessions: list[Any] = []
        self._background: set[asyncio.Task] = set()

    async def acquire(self, timeout: float | None = None, urgent: bool = False) -> Any:
        if timeout is not None and timeout <= 0:
            raise ValueError("timeout has to be more than 0")
        if self._closed:
            raise PoolClosed("closed")
        ticket = _Ticket(urgent)
        position = sum(other.urgent for other in self._line) if urgent else len(self._line)
        self._line.insert(position, ticket)
        self._settle()
        try:
            async with asyncio.timeout(timeout):
                await ticket.settled.wait()
        except BaseException as reason:
            self._abandon(ticket)
            if isinstance(reason, TimeoutError):
                raise PoolTimeout(f"nothing within {timeout} s") from None
            raise
        if ticket.error is not None:
            raise ticket.error
        return ticket.slot.session

    async def release(self, session: Any, broken: bool = False) -> None:
        slot = next((s for s in self._slots if s.state == LENT and s.session is session), None)
        if slot is None:
            if id(session) in self._overdue:
                return
            raise ValueError("not lent")
        used_up = self._max_uses is not None and slot.uses >= self._max_uses
        if broken or used_up:
            self._empty_slot(slot)
        else:
            self._rest(slot)
        self._settle()
        if slot.state == CLOSING:
            await slot.emptied.wait()

    @asynccontextmanager
    async def session(self, timeout: float | None = None, urgent: bool = False) -> AsyncIterator[Any]:
        session = await self.acquire(timeout, urgent)
        broken = True
        try:
            yield session
            broken = False
        finally:
            await self.release(session, broken=broken)

    def resize(self, size: int) -> None:
        if size < 1:
            raise ValueError("size has to be 1 or more")
        self._size = size
        self._settle()

    def stats(self) -> Stats:
        states = [slot.state for slot in self._slots]
        return Stats(open=len(states), idle=states.count(IDLE), lent=states.count(LENT),
                     waiting=len(self._line))

    async def close(self, grace: float | None = None) -> None:
        if not self._closed:
            self._closed = True
            opening = [slot.ticket for slot in self._slots if slot.state == OPENING and slot.ticket]
            for ticket in self._line + opening:
                ticket.settle(error=PoolClosed("closed"))
            self._line = []
            for slot in self._slots:
                if slot.state == OPENING:
                    slot.ticket = None
            if grace is not None:
                asyncio.get_running_loop().call_later(grace, self._lose_patience)
            self._settle()
        await self._empty.wait()

    # -- one place for all rules

    def _settle(self) -> None:
        while self._apply_one_rule():
            pass
        if self._closed and not self._slots:
            self._empty.set()

    def _apply_one_rule(self) -> bool:
        idle = sorted((s for s in self._slots if s.state == IDLE), key=lambda s: s.rest)
        staying = sum(slot.state != CLOSING for slot in self._slots)
        if idle and (self._closed or staying > self._size):
            # The rest that began last belongs to a session that has just come back.
            self._empty_slot(idle[0])
        elif idle and self._line:
            self._lend(idle[-1], self._line.pop(0))
        elif self._line and len(self._slots) < self._size:
            slot = _Slot(self._line.pop(0))
            self._slots.append(slot)
            self._spawn(self._fill(slot))
        else:
            return False
        return True

    def _lend(self, slot: _Slot, ticket: _Ticket) -> None:
        slot.state, slot.ticket = LENT, None
        slot.uses += 1
        ticket.settle(slot)

    def _rest(self, slot: _Slot) -> None:
        self._rests += 1
        slot.state, slot.rest = IDLE, self._rests
        if self._max_idle is not None:
            asyncio.get_running_loop().call_later(self._max_idle, self._tire, slot, slot.rest)

    def _tire(self, slot: _Slot, rest: int) -> None:
        if slot.state == IDLE and slot.rest == rest:
            self._empty_slot(slot)
            self._settle()

    def _abandon(self, ticket: _Ticket) -> None:
        if ticket in self._line:
            self._line.remove(ticket)
        for slot in self._slots:
            if slot.ticket is ticket:
                slot.ticket = None
        if ticket.slot is not None and ticket.slot.state == LENT:
            ticket.slot.uses -= 1
            self._rest(ticket.slot)
            self._settle()

    def _lose_patience(self) -> None:
        for slot in [slot for slot in self._slots if slot.state == LENT]:
            self._overdue.add(id(slot.session))
            self._overdue_sessions.append(slot.session)  # keeps the id from being used again
            self._empty_slot(slot)
        self._settle()

    def _empty_slot(self, slot: _Slot) -> None:
        slot.state = CLOSING
        self._spawn(self._drain(slot))

    # -- opening and closing

    def _spawn(self, work) -> None:
        task = asyncio.ensure_future(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def _fill(self, slot: _Slot) -> None:
        try:
            slot.session = await self._open_session()
        except Exception as error:
            self._slots.remove(slot)
            if slot.ticket is not None:
                slot.ticket.settle(error=error)
        else:
            if slot.ticket is not None:
                self._lend(slot, slot.ticket)
            else:
                self._rest(slot)
        self._settle()

    async def _drain(self, slot: _Slot) -> None:
        try:
            await slot.session.close()
        except Exception as error:
            logging.getLogger("sessionpool").warning("closing failed: %r", error)
        self._slots.remove(slot)
        slot.emptied.set()
        self._settle()
