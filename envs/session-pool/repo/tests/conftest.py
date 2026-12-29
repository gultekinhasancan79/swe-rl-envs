from __future__ import annotations

import asyncio

import pytest


class Session:
    def __init__(self, controller: Controller, number: int) -> None:
        self.controller = controller
        self.number = number
        self.closed = False

    async def send(self, command: str) -> str:
        await asyncio.sleep(1)
        return f"{command} by {self.number}"

    async def close(self) -> None:
        await asyncio.sleep(self.controller.closing_takes)
        self.closed = True
        self.controller.existing -= 1


class Controller:
    """The other side. Counts the sessions and numbers them from 1."""

    def __init__(self) -> None:
        self.opening_takes = 2.0
        self.closing_takes = 1.0
        self.sessions: list[Session] = []
        self.existing = 0
        self.most = 0

    async def open(self) -> Session:
        self.existing += 1
        self.most = max(self.most, self.existing)
        session = Session(self, len(self.sessions) + 1)
        self.sessions.append(session)
        await asyncio.sleep(self.opening_takes)
        return session


@pytest.fixture
def controller() -> Controller:
    return Controller()
