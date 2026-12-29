"""A second correct solution with another structure.

It keeps the history of the window as plain records, and every rule is a question about
that history. Units are floats, and the refill is worked out as spending that wears off.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Seen:
    second: float
    kind: str
    cost: float
    passed: bool


def price(request: dict, history: list[Seen]) -> float:
    units = 1.0 + request["kb"] // 16
    if request["urgent"]:
        units *= 0.5 if request["kb"] <= 24 else 2.0
    block = request["at"] // 6000 - 2
    then = [seen.kind for seen in history if int(seen.second * 1000 + 0.5) // 6000 == block]
    if len(then) >= 5 and then.count(request["kind"]) / len(then) >= 0.7 - 1e-9:
        units *= 2.0
    return units


def writes_closed(now: float, history: list[Seen]) -> bool:
    lately = [seen.passed for seen in history if now - seen.second < 1.0 - 1e-9]
    return len(lately) >= 8 and lately.count(False) / len(lately) >= 0.4 - 1e-9


def spent_lately(now: float, history: list[Seen]) -> float:
    return sum(seen.cost for seen in history if seen.passed and now - seen.second < 10.0 - 1e-9)


def predict(window: list[dict]) -> int:
    history: list[Seen] = []
    used, tired = 0.0, False  # `used` is what is missing from the full allowance of 20
    for request in window:
        now = request["at"] / 1000
        pause = now - (history[-1].second if history else 0.0)
        used = max(0.0, used - pause * (2.0 if tired else 8.0))
        if pause >= 4.0 - 1e-9:
            used = max(used, 14.0)
        load = spent_lately(now, history)
        tired = load > 30.0 + 1e-9 if tired else load >= 80.0 - 1e-9
        cost = price(request, history)
        passed = used + cost <= 20.0 + 1e-6 and not (
            request["kind"] == "write" and writes_closed(now, history))
        if passed:
            used += cost
        history.append(Seen(now, request["kind"], cost, passed))
    return sum(seen.passed for seen in history)
