"""Shared fixtures for the fieldlink test suite."""

from __future__ import annotations

from pathlib import Path

import pytest

from fieldlink import Limits, Router, Session
from fieldlink.deframer import Deframer
from fieldlink.frames import describe

FIXTURES = Path(__file__).parent / "fixtures"


class Gateway:
    """A session that remembers what it handled and what it replied."""

    def __init__(self, topics=("boiler/*", "door/events"), limits=None):
        self.handled = []
        self.replies = []
        self._replies = Deframer(1024)
        router = Router()
        for topic in topics:
            router.register(topic, self._handle)
        self.session = Session(router, self._reply, limits or Limits())

    def _handle(self, message):
        self.handled.append((message.channel, message.topic, message.text))

    def _reply(self, data):
        self.replies.extend(describe(frame) for frame in self._replies.feed(data))

    def receive(self, *reads):
        for data in reads:
            self.session.receive(data)


@pytest.fixture
def gateway():
    return Gateway()


@pytest.fixture
def make_gateway():
    return Gateway


@pytest.fixture
def capture():
    """Path of a checked-in capture, by name."""
    return lambda name: FIXTURES / f"{name}.capture"
