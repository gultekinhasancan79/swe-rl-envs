"""Finds the handler for a message and calls it."""

from __future__ import annotations

import logging
from collections.abc import Callable

from .messages import Message

log = logging.getLogger(__name__)

Handler = Callable[[Message], None]


class Router:
    """Maps topics to handlers. One router can serve any number of sessions.

    A topic that ends in ``/*`` covers everything below it. An exact match wins
    over a wildcard, and a longer wildcard over a shorter one.
    """

    def __init__(self) -> None:
        self._exact: dict[str, Handler] = {}
        self._below: dict[str, Handler] = {}

    def register(self, topic: str, handler: Handler) -> None:
        table, key = self._exact, topic
        if topic.endswith("/*"):
            table, key = self._below, topic[:-1]
        if not key:
            raise ValueError("a topic must not be empty")
        if key in table:
            raise ValueError(f"topic {topic!r} already has a handler")
        table[key] = handler

    def find(self, topic: str) -> Handler | None:
        handler = self._exact.get(topic)
        if handler is not None:
            return handler
        end = topic.rfind("/")
        while end >= 0:
            handler = self._below.get(topic[: end + 1])
            if handler is not None:
                return handler
            end = topic.rfind("/", 0, end)
        return None

    def knows(self, topic: str) -> bool:
        return self.find(topic) is not None

    def dispatch(self, message: Message) -> None:
        """Hand ``message`` to its handler.

        A handler that raises must not take the connection down with it: the
        device did nothing wrong. The error is logged and the message is done.
        """
        handler = self.find(message.topic)
        if handler is None:
            log.warning("no handler left for topic %r", message.topic)
            return
        try:
            handler(message)
        except Exception:
            log.exception("handler for topic %r failed", message.topic)
