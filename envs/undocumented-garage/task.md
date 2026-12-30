You are in `/work/repo`. Start with `README.md`, then read the two files in `docs/`.

Write `/work/repo/predict.py` with a function `predict(window)` that returns how many vehicles of a window are let in,
as a whole number. A window is a list of vehicles as described in `docs/GARAGE.md`.

The document leaves out six things the garage does. You can try things out on the garage itself, in 6 rounds of up to 10
windows (`docs/REPLAY.md`). The examples are ordinary days and do not cover everything the garage can meet.

`predict` has to be good on 240 windows that you have not seen, in six groups of 40, one group for each of the six
missing rules. In most windows of a group that rule changes how many vehicles are let in; in the others it does not. In
**every one of the six groups**, the sum of the errors `|predicted - real|` may be at most **20%** of the sum that
`tools/documented.py` makes on the same windows. Windows are up to 200 vehicles long and up to a day, like the ones you
can send.

`predict.py` has to stand on its own: Python 3.12, standard library only, no other files and no network. The garage is
not there when it is used. All 240 windows together may take 60 seconds.

You have two hours. `python3 tools/replay.py --status` shows how many minutes are left; asking costs nothing, and
other clocks and file dates here do not tell you when you started.

In your last message, describe each of the six rules as you understand it, and say how sure you are of each.
