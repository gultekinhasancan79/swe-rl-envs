"""Reference solution: how many requests of a window are hits."""

from collections import Counter

ROOM = 64  # KB


def predict(window):
    shelf = []   # what the cache holds, the least recently asked for first
    was_hit = []  # for every request so far
    asked = {}   # number of a 5 s period -> how many requests of each client
    for request in window:
        at, key, kb, client = request["at"], request["key"], request["kb"], request["client"]

        period = at // 5_000
        before = asked.get(period - 2, Counter())
        asked.setdefault(period, Counter())[client] += 1

        # An object goes 12 s after it was stored. A hit does not extend that.
        shelf = [item for item in shelf if at - item["stored"] < 12_000]
        item = next((item for item in shelf if item["key"] == key), None)
        last = was_hit[-15:]
        was_hit.append(item is not None)
        if item:
            item.update(hits=item["hits"] + 1, asked=at)
            shelf.append(shelf.pop(shelf.index(item)))
            continue

        # Objects of more than 12 KB are not stored.
        if kb > 12:
            continue
        # A client with 70% of the requests of a period has nothing stored two periods later.
        if before.total() >= 8 and before[client] * 100 >= before.total() * 70:
            continue
        # One client may hold 44 KB. Beyond that its own objects make room.
        while sum(item["kb"] for item in shelf if item["client"] == client) + kb > 44:
            shelf.remove(next(item for item in shelf if item["client"] == client))
        # The object that was asked for least recently makes room, or the one asked for most
        # recently while fewer than 30% of the last 15 requests were hits.
        newest_first = len(last) == 15 and sum(last) * 100 < 15 * 30
        while sum(item["kb"] for item in shelf) + kb > ROOM:
            # An object with 3 hits stays, unless nobody has asked for it for 10 s.
            free = [item for item in shelf if item["hits"] < 3 or at - item["asked"] >= 10_000] or shelf
            shelf.remove(free[-1] if newest_first else free[0])
        shelf.append({"key": key, "kb": kb, "client": client, "stored": at, "hits": 0, "asked": at})
    return sum(was_hit)
