"""Flow control: how much a device may still send.

A device starts with a credit of ``size`` bytes and spends it on DATA payload.
The gateway gives bytes back once it is done with them. Announcing every few
bytes would cost more than it brings, so they are collected and announced in
one go when they come to half the window.
"""

from __future__ import annotations

from .errors import ProtocolError


class Window:
    def __init__(self, size: int) -> None:
        self.size = size
        #: Credit the device has left, as far as it has been told.
        self.available = size
        self._unannounced = 0

    def charge(self, amount: int) -> None:
        """Book ``amount`` bytes the device has sent."""
        if amount > self.available:
            raise ProtocolError(
                "flow-control", f"{amount} bytes sent with a credit of {self.available}"
            )
        self.available -= amount

    def give_back(self, amount: int) -> int:
        """Return bytes to the device. The result is the credit to announce now."""
        self._unannounced += amount
        if 2 * self._unannounced < self.size:
            return 0
        credit, self._unannounced = self._unannounced, 0
        self.available += credit
        return credit
