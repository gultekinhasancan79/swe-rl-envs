"""The parking garage: the documented rules plus six that the agent is not told about.

A window is a list of vehicles in the order in which they arrive, each with ``at`` (whole
minutes, 0 to 1440), ``stay`` (1 to 720 minutes), ``kind`` ("car", "van" or "bike") and
``member``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

SPACES = 20
KINDS = ("car", "van", "bike")
NAMES = ("long", "keep", "size", "exit", "clean", "echo")
# What a program may be off by in one rule without a loss in the group of another. One step also
# covers "more than" for "at least".
STEPS = {"long": {"min": 20}, "keep": {"spaces": 1}, "exit": {"min": 1}, "clean": {"stay": 20, "min": 2},
         "echo": {"period": 1, "pct": 5, "few": 3}}


@dataclass(frozen=True)
class Long:
    """A vehicle that wants to stay for more minutes is turned away."""
    min: int


@dataclass(frozen=True)
class Keep:
    """The last spaces are for members."""
    spaces: int


@dataclass(frozen=True)
class Size:
    """Vehicles of one kind take more than one space."""
    kind: str
    spaces: int


@dataclass(frozen=True)
class Exit:
    """Only one vehicle gets out every so many minutes; the others wait inside."""
    min: int
    first: bool = False  # whether one that has nobody before it waits as well; only nearly() asks that


@dataclass(frozen=True)
class Clean:
    """After a vehicle that stayed for long its space is cleaned for some minutes."""
    stay: int
    min: int
    waited: bool = False  # whether the time that it waits for its way out counts; as in Exit


@dataclass(frozen=True)
class Echo:
    """After a period in which most of those let in were of one kind, that kind takes more spaces some periods later."""
    period: int
    pct: int
    delay: int
    more: int
    few: int = 4  # in a period with fewer vehicles no kind counts as most of them


@dataclass(frozen=True)
class Rules:
    long: Long | None = None
    keep: Keep | None = None
    size: Size | None = None
    exit: Exit | None = None
    clean: Clean | None = None
    echo: Echo | None = None


DOCUMENTED = Rules()


def play(window: list[dict], rules: Rules) -> tuple[list[bool], int]:
    """Which vehicles are let in, and how full it is after the last one: 0 to 3, for each five spaces that are not free."""
    parked = []
    inside: list[tuple[int, int, int, int]] = []  # (when it wants to leave, number, stay, spaces)
    blocked: list[tuple[int, int]] = []           # (until when, spaces)
    came: dict[int, list[str]] = {}               # period -> kinds of the vehicles let in
    out, taken = -SPACES, 0                       # when the last one got out
    for number, vehicle in enumerate(window):
        at, stay, kind = vehicle["at"], vehicle["stay"], vehicle["kind"]
        inside.sort()
        while inside:
            leaves = inside[0][0]
            if rules.exit:
                leaves = max(leaves, out) + rules.exit.min if rules.exit.first else max(leaves, out + rules.exit.min)
            if leaves > at:
                break
            wanted, _, stayed, spaces = inside.pop(0)
            out = leaves
            if rules.clean and stayed + (leaves - wanted if rules.clean.waited else 0) >= rules.clean.stay:
                blocked.append((leaves + rules.clean.min, spaces))
        blocked = [(until, spaces) for until, spaces in blocked if until > at]
        taken = sum(one[3] for one in inside) + sum(spaces for _, spaces in blocked)

        needs = rules.size.spaces if rules.size and kind == rules.size.kind else 1
        if rules.echo:
            before = came.get(at // rules.echo.period - rules.echo.delay, [])
            if len(before) >= rules.echo.few and before.count(kind) * 100 > len(before) * rules.echo.pct:
                needs += rules.echo.more
        left = SPACES - taken - needs
        refused = left < 0
        if rules.long and stay > rules.long.min:
            refused = True
        if rules.keep and not vehicle["member"] and left < rules.keep.spaces:
            refused = True
        parked.append(not refused)
        if refused:
            continue
        inside.append((at + stay, number, stay, needs))
        taken += needs
        if rules.echo:
            came.setdefault(at // rules.echo.period, []).append(kind)
    return parked, min(taken // 5, 3)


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
    if rules.exit:
        yield "exit", replace(rules, exit=replace(rules.exit, first=True))
    if rules.clean:
        yield "clean", replace(rules, clean=replace(rules.clean, waited=True))
