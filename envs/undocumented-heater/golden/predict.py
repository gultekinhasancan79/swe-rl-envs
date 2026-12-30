"""Reference solution: at how many readings of a window the heater is on."""


def predict(window):
    on = False
    started = None     # when the heater last went on
    hottest = 0        # the highest temperature since the heater was last on
    opened = None      # since when the door has been open
    counted = []       # (at, temp) of the readings that were believed
    doubted = None     # the temperature of the last reading, if it was not
    periods = {}       # number of a 900 s period -> whether the heater was on, for every reading
    number = 0
    for reading in window:
        at, temp = reading["at"], reading["temp"]
        opened = None if not reading["door"] else at if opened is None else opened

        # A jump of 4 degrees or more is not believed, unless the reading before said the same.
        believed = counted[-1][1] if counted else temp
        if abs(temp - believed) >= 40 and (doubted is None or abs(temp - doubted) >= 40):
            doubted, temp = temp, believed
        else:
            doubted = None

        # If the heater was on for 60% of a period, it goes off 1.2 degrees earlier two periods later.
        before = periods.get(at // 900 - 2, [])
        weary = len(before) >= 5 and sum(before) * 100 >= len(before) * 60
        # If it was more than 0.3 degrees above the limit since then, it waits for 1.6 degrees less.
        cautious = hottest > 210 + 3
        wanted = temp <= (210 - 12 if weary else 210) if on else temp < (190 - 16 if cautious else 190)
        # A fall of 1 degree or more within 90 s puts it on.
        if any(at - then <= 90 and warmer - temp >= 10 for then, warmer in counted):
            wanted = True
        # It stays on for 240 s at least.
        if on and at - started < 240:
            wanted = True
        # If the door has been open for 60 s, it goes off until the door is shut.
        if opened is not None and at - opened >= 60:
            wanted = False

        counted.append((at, temp))
        if wanted and not on:
            started = at
        on = wanted
        hottest = 0 if on else max(hottest, temp)
        periods.setdefault(at // 900, []).append(on)
        number += on
    return number
