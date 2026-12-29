"""The gateway: the documented rules plus five that the agent is not told about.

A window is a list of requests in time order, each with ``at`` (ms), ``kind`` ("read",
"write" or "list"), ``kb`` (0 to 256) and ``urgent``. The allowance is kept in
thousandths of a unit, so everything is whole-number arithmetic.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace

CAP, RATE = 20_000, 8  # 20 units; 8 units a second are 8 thousandths a millisecond
KINDS = ("read", "write", "list")
NAMES = ("urgent", "slow", "shed", "mix", "idle")


@dataclass(frozen=True)
class Urgent:
    """Small urgent requests are cheap, larger ones are dear."""
    limit_kb: int
    small_pct: int
    large_pct: int


@dataclass(frozen=True)
class Slow:
    """Much spending within the span slows the refill, until spending is well down again."""
    enter: int  # units
    leave: int
    rate: int
    span: int = 10_000


@dataclass(frozen=True)
class Shed:
    """In a rush of requests of which many were dropped, every write is dropped."""
    rush: int
    dropped_pct: int
    span: int


@dataclass(frozen=True)
class Mix:
    """A kind that dominates one period costs more, some periods later."""
    period: int
    share_pct: int
    delay: int
    pct: int


@dataclass(frozen=True)
class Idle:
    """After a silence the allowance is low."""
    gap: int
    units: int


@dataclass(frozen=True)
class Rules:
    urgent: Urgent | None = None
    slow: Slow | None = None
    shed: Shed | None = None
    mix: Mix | None = None
    idle: Idle | None = None


DOCUMENTED = Rules()


def play(window: list[dict], rules: Rules) -> tuple[list[bool], int]:
    """Which requests get through, and the health number after the last one."""
    have, last, slowed = CAP, 0, False
    spent, total = deque(), 0          # (at, cost) of what got through within slow.span
    recent, dropped = deque(), 0       # (at, was it dropped) within shed.span
    seen: dict[int, dict[str, int]] = {}  # period -> requests of each kind
    through = []
    for request in window:
        at, kind, kb = request["at"], request["kind"], request["kb"]
        have = min(CAP, have + (at - last) * (rules.slow.rate if slowed else RATE))
        if rules.idle and at - last >= rules.idle.gap:
            have = min(have, rules.idle.units * 1000)
        last = at
        if rules.slow:
            while spent and spent[0][0] <= at - rules.slow.span:
                total -= spent.popleft()[1]
            slowed = total > rules.slow.leave * 1000 if slowed else total >= rules.slow.enter * 1000

        cost = 1000 * (1 + kb // 16)
        if rules.urgent and request["urgent"]:
            small = kb <= rules.urgent.limit_kb
            cost = cost * (rules.urgent.small_pct if small else rules.urgent.large_pct) // 100
        if rules.mix:
            period = at // rules.mix.period
            before = seen.get(period - rules.mix.delay)
            if before:
                number = sum(before.values())
                if number >= 5 and before.get(kind, 0) * 100 >= number * rules.mix.share_pct:
                    cost = cost * rules.mix.pct // 100
            here = seen.setdefault(period, {})
            here[kind] = here.get(kind, 0) + 1

        ok = cost <= have
        if rules.shed:
            while recent and recent[0][0] <= at - rules.shed.span:
                dropped -= recent.popleft()[1]
            if (kind == "write" and len(recent) >= rules.shed.rush
                    and dropped * 100 >= len(recent) * rules.shed.dropped_pct):
                ok = False
            recent.append((at, not ok))
            dropped += not ok
        if ok:
            have -= cost
            if rules.slow:
                spent.append((at, cost))
                total += cost
        through.append(ok)
    return through, have * 3 // CAP + (0 if slowed else 2)


def count(window: list[dict], rules: Rules) -> int:
    return sum(play(window, rules)[0])


def without(rules: Rules, name: str) -> Rules:
    return replace(rules, **{name: None})
