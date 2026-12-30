"""Reference solution: how many jobs of a window are printed."""


def predict(window):
    coming = list(window)
    line = []
    free = 0         # when the printer is free
    stopped = 0      # when it last stopped printing or cooling
    in_a_row = 0     # jobs without a pause of 5 s
    team = None      # of the last job
    begun = {}       # number of a 120 s period -> pages of the jobs that were begun in it
    printed = 0
    while coming or line:
        while coming and coming[0]["at"] <= free:
            job = coming.pop(0)
            # Jobs of more than 40 pages are refused.
            if job["pages"] <= 40:
                line.append(job)

        # A job waits for 60 s at most, or for 30 s if the printer was at work for 75% of the
        # period before the last one. A rush job never waits for more than 20 s.
        tight = begun.get(free // 120 - 2, 0) * 100 >= 120 * 75
        longest = 30 if tight else 60
        line = [job for job in line
                if free - job["at"] <= (min(longest, 20) if job["rush"] else longest)]
        if not line:
            free = max(free, coming[0]["at"]) if coming else free
            continue

        # After 18 jobs without a pause the printer cools down for 20 s.
        in_a_row = 0 if free - stopped >= 5 else in_a_row
        if in_a_row >= 18:
            free += 20
            stopped, in_a_row = free, 0
            continue

        # While more than 4 jobs wait, the shortest goes first, rush or not.
        job = min(line, key=lambda job: job["pages"]) if len(line) > 4 else next(
            (job for job in line if job["rush"]), line[0])
        line = [other for other in line if other is not job]
        # A job of another team than the one before takes 5 s longer.
        if team not in (None, job["team"]):
            free += 5
        team = job["team"]
        begun[free // 120] = begun.get(free // 120, 0) + job["pages"]
        free += job["pages"]
        stopped = free
        in_a_row += 1
        printed += 1
    return printed
