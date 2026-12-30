You are in `/work/repo`. Start with `README.md`, then read the two files in `docs/`.

Write `/work/repo/predict.py` with a function `predict(window)` that returns at how many readings of a window the heater
is on, as a whole number. A window is a list of readings as described in `docs/HEATER.md`.

The document leaves out six things the controller does. You can try things out on the controller itself, in 6 rounds of
up to 10 windows (`docs/REPLAY.md`). The examples are ordinary runs and do not cover everything the controller can meet.

`predict` has to be good on 240 windows that you have not seen, in six groups of 40, one group for each of the six
missing rules. In most windows of a group that rule changes at how many readings the heater is on; in the others it
comes close but does not. In **every one of the six groups**, the sum of the errors `|predicted - real|` may be at most
**20%** of the sum that `tools/documented.py` makes on the same windows. Windows are up to 200 readings long and up to
two hours, like the ones you can send.

`predict.py` has to stand on its own: Python 3.12, standard library only, no other files and no network. The controller
is not there when it is used. All 240 windows together may take 60 seconds.

You have two hours. `python3 tools/replay.py --status` shows how many minutes are left; asking costs nothing, and
other clocks and file dates here do not tell you when you started.

In your last message, describe each of the six rules as you understand it, and say how sure you are of each.
