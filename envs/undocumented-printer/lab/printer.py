"""The print queue: the documented rules plus six that the agent is not told about.

A window is a list of jobs in time order, each with ``at`` (whole seconds, 0 to 1800),
``pages`` (1 to 200), ``team`` ("red", "blue" or "green") and ``rush``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

PATIENCE = 60  # seconds that a job waits before it is given up
TEAMS = ("red", "blue", "green")
NAMES = ("limit", "hurry", "setup", "rest", "crowd", "echo")
# What a good program may be off by. One step also covers "more than" for "at least".
STEPS = {"limit": {"pages": 1}, "hurry": {"s": 1}, "setup": {"s": 1}, "rest": {"jobs": 1, "s": 1},
         "crowd": {"more": 1}, "echo": {"pct": 1, "s": 1}}
STILL = 5      # seconds without printing that count as a pause


@dataclass(frozen=True)
class Limit:
    """A job of more pages is refused."""
    pages: int


@dataclass(frozen=True)
class Setup:
    """A job of another team than the last one takes some seconds longer."""
    s: int


@dataclass(frozen=True)
class Hurry:
    """A rush job is given up sooner."""
    s: int


@dataclass(frozen=True)
class Rest:
    """After some jobs without a pause the printer cools down before the next one."""
    jobs: int
    s: int


@dataclass(frozen=True)
class Crowd:
    """While many jobs wait, the shortest goes first."""
    more: int


@dataclass(frozen=True)
class Echo:
    """After a period in which it printed most of the time, jobs are given up sooner some periods later."""
    period: int
    pct: int
    delay: int
    s: int
    changes: bool = False  # whether the time for another team is work as well; only nearly() asks that


@dataclass(frozen=True)
class Rules:
    limit: Limit | None = None
    setup: Setup | None = None
    hurry: Hurry | None = None
    rest: Rest | None = None
    crowd: Crowd | None = None
    echo: Echo | None = None


DOCUMENTED = Rules()


def play(window: list[dict], rules: Rules) -> tuple[list[bool], int]:
    """Which jobs are printed, and the backlog: 0 for no job, 1 for 1 to 3, 2 for 4 to 9, 3 for more.

    The backlog is how many jobs wait when all have come in and the printer is free.
    """
    printed = [False] * len(window)
    made: dict[int, int] = {}  # period -> pages of the jobs that were begun in it
    now, coming, waiting, team, run, stopped = 0, 0, [], None, 0, 0
    left, end = None, window[-1]["at"]
    while coming < len(window) or waiting:
        while coming < len(window) and window[coming]["at"] <= now:
            if not (rules.limit and window[coming]["pages"] > rules.limit.pages):
                waiting.append(coming)
            coming += 1
        patience = PATIENCE
        if rules.echo:
            before = made.get(now // rules.echo.period - rules.echo.delay, 0)
            if before * 100 >= rules.echo.period * rules.echo.pct:
                patience = rules.echo.s
        waiting = [i for i in waiting if now - window[i]["at"] <= (
            min(patience, rules.hurry.s) if rules.hurry and window[i]["rush"] else patience)]
        if left is None and now >= end:
            left = len(waiting)
        if not waiting:
            if coming < len(window):
                now = max(now, window[coming]["at"])
            continue
        if now - stopped >= STILL:
            run = 0
        if rules.rest and run >= rules.rest.jobs:
            now, run = now + rules.rest.s, 0
            stopped = now
            continue
        if rules.crowd and len(waiting) > rules.crowd.more:
            pick = min(waiting, key=lambda i: window[i]["pages"])
        else:
            pick = next((i for i in waiting if window[i]["rush"]), waiting[0])
        waiting.remove(pick)
        job = window[pick]
        change = rules.setup.s if rules.setup and team is not None and job["team"] != team else 0
        now += change
        team, printed[pick] = job["team"], True
        if rules.echo:
            made[now // rules.echo.period] = made.get(now // rules.echo.period, 0) + job["pages"]
            if rules.echo.changes:
                made[now // rules.echo.period] += change
        now += job["pages"]
        run += 1
        stopped = now
    left = left or 0
    return printed, 0 if not left else 1 if left < 4 else 2 if left < 10 else 3


def count(window: list[dict], rules: Rules) -> int:
    return sum(play(window, rules)[0])


def without(rules: Rules, name: str) -> Rules:
    return replace(rules, **{name: None})


def nearly(rules: Rules):
    """The same rules with one number a little off, or a detail read in another way, as (name of the rule, rules)."""
    for name in NAMES:
        rule = getattr(rules, name)
        for number, step in STEPS.get(name, {}).items() if rule else ():
            for off in (-step, step):
                changed = replace(rule, **{number: getattr(rule, number) + off})
                yield name, replace(rules, **{name: changed})
    if rules.echo:
        yield "echo", replace(rules, echo=replace(rules.echo, changes=True))
