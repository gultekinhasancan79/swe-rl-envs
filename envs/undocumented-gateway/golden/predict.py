"""Reference solution: how many requests of a window the gateway lets through."""

from collections import Counter, deque

FULL = 20_000  # the allowance, in thousandths of a unit


def predict(window):
    have, last, through = FULL, 0, 0
    slow = False
    spending = deque()       # (at, cost) of what got through in the last 10 s
    recent = deque()         # (at, dropped) of every request of the last second
    kinds = {}               # number of a 6 s period -> how many requests of each kind
    for request in window:
        at, kind = request["at"], request["kind"]

        # The allowance grows by 8 units a second, or by 2 for a client that has spent 80
        # units within 10 s, until that sum is down to 30.
        have = min(FULL, have + (at - last) * (2 if slow else 8))
        # After 4 s of silence at most 6 units are left.
        if at - last >= 4_000:
            have = min(have, 6_000)
        last = at
        while spending and spending[0][0] <= at - 10_000:
            spending.popleft()
        spent = sum(cost for _, cost in spending)
        slow = spent > 30_000 if slow else spent >= 80_000

        # Urgent requests cost half up to 24 KB and double above.
        cost = 1_000 * (1 + request["kb"] // 16)
        if request["urgent"]:
            cost = cost // 2 if request["kb"] <= 24 else cost * 2
        # A kind with 70% of the requests of a period costs double two periods later.
        period = at // 6_000
        before = kinds.get(period - 2, Counter())
        if before.total() >= 5 and before[kind] * 100 >= before.total() * 70:
            cost *= 2
        kinds.setdefault(period, Counter())[kind] += 1

        # Writes are dropped while at least 8 requests came within the last second and at
        # least 40% of them were dropped.
        while recent and recent[0][0] <= at - 1_000:
            recent.popleft()
        dropped = sum(was_dropped for _, was_dropped in recent)
        shut = kind == "write" and len(recent) >= 8 and dropped * 100 >= len(recent) * 40

        passes = cost <= have and not shut
        recent.append((at, not passes))
        if passes:
            have -= cost
            spending.append((at, cost))
            through += 1
    return through
