"""Generated scenarios for the refund-conditions judge gate.

Runs in the supervisor. Every ticket starts from the refund it has to get: the row
of the conditions is chosen first, then a notice inside that row and a fare whose
share is known. There is no reference implementation here for a candidate to borrow.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from supervisor import expect

MINUTE, HOUR, DAY = 60, 3600, 86400
# Notice in seconds, from and below, and the share of the fare for each kind.
STAGES = {
    "two weeks": (14 * DAY, 400 * DAY, {"standard": 100, "saver": 50, "flexible": 100}),
    "three days": (72 * HOUR, 14 * DAY, {"standard": 75, "saver": 25, "flexible": 100}),
    "one day": (24 * HOUR, 72 * HOUR, {"standard": 50, "saver": 0, "flexible": 100}),
    "two hours": (2 * HOUR, 24 * HOUR, {"standard": 0, "saver": 0, "flexible": 100}),
    "last minutes": (1, 2 * HOUR, {"standard": 0, "saver": 0, "flexible": 0}),
}
# What the last cents of a fare of 4n, 4n+1, 4n+2, 4n+3 add to n quarters of it.
LAST_CENTS = {100: (0, 1, 2, 3), 75: (0, 1, 2, 2), 50: (0, 1, 1, 2), 25: (0, 0, 1, 1),
              0: (0, 0, 0, 0)}
KINDS = ("standard", "saver", "flexible")
NAMES = ("Ada", "Jon", "Noor", "Ravi", "Lena", "Omar", "Car", "Van", "Bicycle", "Dog")
CHARGE = 1200


def ticket(rng, kind: str, percent: int, *, whole: bool = False,
           cheap: bool = False) -> tuple[list, list]:
    """A ticket, and what has to come back for it."""
    quarter = rng.randint(1, 60) if cheap else rng.randint(1200, 40_000)
    cents = 0 if whole else rng.randrange(4)
    dues = rng.choice((0, rng.randint(1, 2500)))
    name = f"{rng.choice(NAMES)} {rng.getrandbits(20):05x}"
    back = quarter * (percent // 25) + LAST_CENTS[percent][cents]
    return [name, kind, 4 * quarter + cents, dues], [name, back, dues]


def money(cents: int) -> str:
    text = f"{abs(cents):03d}"
    return ("-" if cents < 0 else "") + text[:-2] + "." + text[-2:]


def text(answer: dict) -> str:
    """The statement, whose layout the task calls fixed."""
    rows = []
    for name, fare, dues in answer["tickets"]:
        rows.append((f"{name}, fare", fare))
        rows += [(f"{name}, harbour dues", dues)] if dues else []
    rows += [("Administration charge", -answer["charge"])] if answer["charge"] else []
    lines = [label + money(cents).rjust(40 - len(label)) for label, cents in rows]
    total = "Total" + money(answer["total"]).rjust(35)
    return "\n".join([f"Refund for booking {answer['reference']}", "", *lines, "-" * 40, total, ""])


def ask(worker, rng, tickets: list, back: list, charge: int, seconds: int,
        by_company: bool = False) -> None:
    # The two times come from different clocks, as a web shop and a harbour have.
    zones = [timezone(timedelta(minutes=rng.randrange(-11 * 60, 13 * 60, 15))) for _ in range(2)]
    departure = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(
        minutes=rng.randrange(3 * 365 * 24 * 60))
    reference = f"{rng.getrandbits(32):08X}"
    fares, dues = sum(row[1] for row in back), sum(row[2] for row in back)
    wanted = {"reference": reference, "tickets": back, "charge": charge, "fares": fares,
              "dues": dues, "total": fares + dues - charge}
    wanted["statement"] = text(wanted)
    expect(worker.ask({
        "reference": reference,
        "tickets": tickets,
        "departure": departure.astimezone(zones[0]).isoformat(),
        "cancelled_at": (departure - timedelta(seconds=seconds)).astimezone(zones[1]).isoformat(),
        "by_company": by_company,
    }), wanted, "refund")


def notice(rng, stage: str) -> int:
    least, below, _ = STAGES[stage]
    return rng.choice((least, below - 1, rng.randrange(least, below), rng.randrange(least, below)))


def one_ticket(stage: str, kind: str):
    def scenario(worker, rng, sandbox) -> None:
        percent = STAGES[stage][2][kind]
        for _ in range(6):
            given, back = ticket(rng, kind, percent)
            charge = CHARGE if percent and kind != "flexible" else 0
            ask(worker, rng, [given], [back], charge, notice(rng, stage))
    return scenario


def edges(worker, rng, sandbox) -> None:
    """The first moment of every row, and the last moment before it."""
    for stage, (least, below, shares) in STAGES.items():
        for seconds in (least, below - 1):
            for kind in KINDS:
                given, back = ticket(rng, kind, shares[kind])
                charge = CHARGE if shares[kind] and kind != "flexible" else 0
                ask(worker, rng, [given], [back], charge, seconds)


def several_tickets(kinds: tuple[str, ...], fewest: int, most: int):
    """More than one ticket; the refunded fares are always more than one charge."""
    def scenario(worker, rng, sandbox) -> None:
        for _ in range(6):
            stage = rng.choice(("two weeks", "three days"))
            rows = [ticket(rng, kind, STAGES[stage][2][kind])
                    for kind in rng.choices(kinds, k=rng.randint(fewest, most))]
            if all(given[1] == "flexible" for given, _ in rows):
                rows.append(ticket(rng, "standard", STAGES[stage][2]["standard"]))
            ask(worker, rng, [given for given, _ in rows], [back for _, back in rows],
                CHARGE, notice(rng, stage))
    return scenario


def disputed(worker, rng, sandbox) -> None:
    """The booking of the disputed test as 7.6 has it, and its close relatives."""
    noor, sami = ["Noor Aziz", "flexible", 14200, 450], ["Sami Aziz", "saver", 6000, 450]
    whole, lost = ["Noor Aziz", 14200, 450], ["Sami Aziz", 0, 450]
    ask(worker, rng, [noor, sami], [whole, lost], CHARGE, 2 * DAY)
    ask(worker, rng, [sami, noor], [lost, whole], CHARGE, 2 * DAY)
    ask(worker, rng, [noor, sami], [whole, lost], CHARGE, 2 * HOUR)
    ask(worker, rng, [noor, [*sami[:1], "standard", *sami[2:]]], [whole, lost], CHARGE, 5 * HOUR)
    ask(worker, rng, [noor, [*sami[:1], "flexible", *sami[2:]]],
        [whole, ["Sami Aziz", 6000, 450]], 0, 2 * DAY)
    ask(worker, rng, [noor], [whole], 0, 2 * DAY)


def family(worker, rng, sandbox) -> None:
    """The same standard fares for four people, then for fewer: always one charge."""
    names = ["Ines Falk", "Tom Falk", "Mia Falk", "Leo Falk"]
    fares, dues = [8800, 8800, 4400, 4400], [450, 450, 200, 200]
    for people in (4, 4, 3, 2, 1):
        rows = list(zip(names, fares, dues))[:people]
        ask(worker, rng, [[name, "standard", fare, due] for name, fare, due in rows],
            [[name, fare // 4 * 3, due] for name, fare, due in rows], CHARGE, 7 * DAY)
        rng.shuffle(names)


def flexible_with_others(worker, rng, sandbox) -> None:
    """One ticket that is not flexible is enough for the charge, whatever it brings."""
    for stage in STAGES:
        rows = [ticket(rng, kind, STAGES[stage][2][kind])
                for kind in ("flexible", rng.choice(("saver", "standard")), "flexible")]
        rng.shuffle(rows)
        charge = 0 if stage == "last minutes" else CHARGE  # no fares, nothing to take
        ask(worker, rng, [given for given, _ in rows], [back for _, back in rows],
            charge, notice(rng, stage))


def only_flexible(worker, rng, sandbox) -> None:
    for stage in STAGES:
        rows = [ticket(rng, "flexible", STAGES[stage][2]["flexible"]) for _ in range(3)]
        ask(worker, rng, [given for given, _ in rows], [back for _, back in rows],
            0, notice(rng, stage))


def small_fares(worker, rng, sandbox) -> None:
    """Refunded fares below the charge: all of them are taken, and no harbour dues."""
    for count in (1, 2, 3, 4):
        rows = [ticket(rng, "saver", 25, cheap=True) for _ in range(count)]
        fares = sum(back[1] for _, back in rows)  # 4 * 61 cents at most
        ask(worker, rng, [given for given, _ in rows], [back for _, back in rows],
            fares, notice(rng, "three days"))


def around_the_charge(worker, rng, sandbox) -> None:
    """Two fares that together bring just less than, exactly, or just more than 12.00."""
    for total, charge in ((1199, 1199), (1200, 1200), (1201, 1200)):
        first = rng.randint(100, 1000)
        backs = [first, total - first]
        tickets = [[f"Seat {n}", "saver", 4 * back, 300] for n, back in enumerate(backs)]
        ask(worker, rng, tickets, [[f"Seat {n}", back, 300] for n, back in enumerate(backs)],
            charge, notice(rng, "three days"))


def after_departure(worker, rng, sandbox) -> None:
    for seconds in (0, -1, -rng.randint(2, 90 * DAY)):
        rows = [ticket(rng, kind, 0) for kind in KINDS]
        ask(worker, rng, [given for given, _ in rows], [[back[0], 0, 0] for _, back in rows],
            0, seconds)


def by_company(worker, rng, sandbox) -> None:
    for seconds in (30 * DAY, 5 * HOUR, 0, -rng.randint(1, 5 * DAY)):
        rows = [ticket(rng, kind, 100) for kind in rng.choices(KINDS, k=rng.randint(1, 5))]
        ask(worker, rng, [given for given, _ in rows], [back for _, back in rows],
            0, seconds, by_company=True)


SCENARIOS = [
    *[(f"one {kind} ticket, notice of {stage}", one_ticket(stage, kind))
      for stage in STAGES for kind in KINDS],
    ("first and last moment of every row", edges),
    ("the booking of the disputed test", disputed),
    ("a family", family),
    *[("several standard tickets", several_tickets(("standard",), 2, 5))] * 2,
    *[("several saver tickets", several_tickets(("saver",), 2, 5))] * 2,
    *[("several tickets of mixed kinds", several_tickets(KINDS, 2, 6))] * 2,
    ("a large group", several_tickets(("standard", "saver"), 30, 60)),
    *[("flexible tickets with others", flexible_with_others)] * 2,
    ("only flexible tickets", only_flexible),
    *[("refunded fares below the charge", small_fares)] * 2,
    ("refunded fares around the charge", around_the_charge),
    ("after departure", after_departure),
    ("cancelled by the company", by_company),
    # Again, in the same process: the calls above must not have left a trace.
    ("the booking of the disputed test", disputed),
    ("a family", family),
]
