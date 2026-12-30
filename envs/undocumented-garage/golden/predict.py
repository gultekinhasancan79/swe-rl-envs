"""Reference solution: how many vehicles of a window are let in."""


def predict(window):
    inside = []        # [when it wants to leave, stay, spaces] in the order in which they get out
    cleaned = []       # (until when, spaces)
    gone = -100        # when the last one got out
    entered = {}       # number of a 90 min period -> kinds of the vehicles let in
    parked = 0
    for vehicle in window:
        at, stay, kind = vehicle["at"], vehicle["stay"], vehicle["kind"]

        # One vehicle gets out every 2 min. Where one stayed for 150 min or more, it is cleaned
        # for 20 min.
        while inside and max(inside[0][0], gone + 2) <= at:
            wants, stayed, spaces = inside.pop(0)
            gone = max(wants, gone + 2)
            if stayed >= 150:
                cleaned.append((gone + 20, spaces))
        cleaned = [(until, spaces) for until, spaces in cleaned if until > at]
        free = 20 - sum(one[2] for one in inside) - sum(spaces for _, spaces in cleaned)

        # A van takes 2 spaces. If more than 70% of those who got in in the period before the
        # last one were of this kind, it takes 1 more. Fewer than four do not count.
        needs = 2 if kind == "van" else 1
        before = entered.get(at // 90 - 2, [])
        if len(before) >= 4 and before.count(kind) * 100 > len(before) * 70:
            needs += 1
        # The last 4 spaces are for members, and nobody may stay for more than 300 min.
        if needs > free - (0 if vehicle["member"] else 4) or stay > 300:
            continue

        inside.append([at + stay, stay, needs])
        inside.sort(key=lambda one: one[0])
        entered.setdefault(at // 90, []).append(kind)
        parked += 1
    return parked
