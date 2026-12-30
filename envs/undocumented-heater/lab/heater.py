"""The heater's controller: the documented rules plus six that the agent is not told about.

A window is a list of readings in time order, each with ``at`` (whole seconds), ``temp``
(tenths of a degree, -200 to 600) and ``door`` (true if open).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace

LOW, HIGH = 190, 210  # on below 19.0 degrees, off above 21.0
NAMES = ("door", "run", "drop", "spike", "tired", "wary")
# What a good program may be off by. One step also covers "more than" for "at least".
STEPS = {"door": {"s": 1}, "run": {"s": 1}, "drop": {"tenths": 1, "s": 1}, "spike": {"tenths": 1},
         "tired": {"pct": 1, "tenths": 1}, "wary": {"over": 1, "under": 1}}


@dataclass(frozen=True)
class Run:
    """Once on, it stays on for some time."""
    s: int


@dataclass(frozen=True)
class Door:
    """With the door open for long, it goes off until the door is shut again."""
    s: int


@dataclass(frozen=True)
class Spike:
    """A reading far from the last one that counted is ignored, unless the next one agrees."""
    tenths: int


@dataclass(frozen=True)
class Drop:
    """A fast fall switches it on, whatever the temperature is."""
    tenths: int
    s: int


@dataclass(frozen=True)
class Tired:
    """After a period in which it was on for most readings, the upper limit is lower some periods later."""
    period: int
    pct: int
    delay: int
    tenths: int


@dataclass(frozen=True)
class Wary:
    """If it was far above the limit since the heater was last on, it goes on only at a lower temperature."""
    over: int
    under: int


@dataclass(frozen=True)
class Rules:
    door: Door | None = None
    run: Run | None = None
    drop: Drop | None = None
    spike: Spike | None = None
    tired: Tired | None = None
    wary: Wary | None = None


DOCUMENTED = Rules()


def play(window: list[dict], rules: Rules) -> tuple[list[bool], int]:
    """At which readings the heater is on, and whether it is on after the last one."""
    on, since, opened = False, None, None  # since: when it last went on
    warned = False                         # it was far above the limit since the heater was last on
    kept, odd = None, None                 # the last temperature that counted, and a doubtful one
    recent: deque = deque()                # (at, temp) that counted, within the time of a fast fall
    share: dict[int, list[int]] = {}       # period -> [readings with the heater on, readings]
    out = []
    for reading in window:
        at, temp, door = reading["at"], reading["temp"], reading["door"]
        if rules.spike and kept is not None and abs(temp - kept) >= rules.spike.tenths and not (
                odd is not None and abs(temp - odd) < rules.spike.tenths):
            odd, temp = temp, kept
        else:
            odd, kept = None, temp
        opened = (at if opened is None else opened) if door else None

        high = HIGH
        if rules.tired:
            number = at // rules.tired.period
            was_on, readings = share.get(number - rules.tired.delay, (0, 0))
            if readings >= 5 and was_on * 100 >= readings * rules.tired.pct:
                high -= rules.tired.tenths
        low = LOW - rules.wary.under if rules.wary and warned else LOW
        want = temp < low if not on else temp <= high
        if rules.drop:
            while recent and recent[0][0] < at - rules.drop.s:
                recent.popleft()
            if any(before - temp >= rules.drop.tenths for _, before in recent):
                want = True
            recent.append((at, temp))
        if rules.run and on and at - since < rules.run.s:
            want = True
        if rules.door and opened is not None and at - opened >= rules.door.s:
            want = False
        if want and not on:
            since = at
        on = want
        if rules.wary:
            warned = not on and (warned or temp > HIGH + rules.wary.over)
        if rules.tired:
            entry = share.setdefault(at // rules.tired.period, [0, 0])
            entry[0] += on
            entry[1] += 1
        out.append(on)
    return out, int(on)


def count(window: list[dict], rules: Rules) -> int:
    return sum(play(window, rules)[0])


def without(rules: Rules, name: str) -> Rules:
    return replace(rules, **{name: None})


def nearly(rules: Rules):
    """The same rules with one number a little off, as (name of the rule, rules)."""
    for name in NAMES:
        rule = getattr(rules, name)
        for number, step in STEPS.get(name, {}).items() if rule else ():
            for off in (-step, step):
                changed = replace(rule, **{number: getattr(rule, number) + off})
                yield name, replace(rules, **{name: changed})
