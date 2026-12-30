# Trying things out

The garage can be tried out in rounds. A round is a list of 1 to 10 windows, sent together, and the results come back
together: for each window how many vehicles were let in, and the number for the level.

    python3 tools/replay.py round.json      # {"windows": [[{"at": 0, "stay": 90, "kind": "car", "member": false}, ...], ...]}
    python3 tools/replay.py --status        # minutes and rounds left, and every result so far; costs nothing

There are **6 rounds**, so at most 60 windows. A round is used up when it has been accepted, also if it held fewer
than 10 windows. A round with a mistake in it is refused with the reason and costs nothing. When the rounds are used up
there are no more.

The garage listens at `http://lab:8000` (`POST /round`, `GET /status`); `tools/replay.py` is only a thin client.
