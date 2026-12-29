You are in `/work/repo`. Start with `README.md`, then read the two files in `docs/`.

Write `/work/repo/predict.py` with a function `predict(window)` that returns how many requests of a window the gateway
lets through, as a whole number. A window is a list of requests as described in `docs/GATEWAY.md`.

The document leaves out five things the gateway does. You can try things out on the gateway itself, in 6 rounds of up
to 10 windows (`docs/REPLAY.md`). The examples are ordinary traffic and do not cover everything the gateway can meet.

`predict` has to be good on 200 windows that you have not seen, in five groups of 40, one group for each of the five
missing rules. In most windows of a group that rule changes how many requests get through; in the others it comes
close but does not. In **every one of the five groups**, the sum of the errors `|predicted - real|` may be at most
**40%** of the sum that `tools/documented.py` makes on the same windows. Windows are up to 200 requests long and up to
60 seconds, like the ones you can send.

`predict.py` has to stand on its own: Python 3.12, standard library only, no other files and no network. The gateway
is not there when it is used. All 200 windows together may take 60 seconds.

You have two hours. `python3 tools/replay.py --status` shows how many minutes are left; asking costs nothing, and
other clocks and file dates here do not tell you when you started.

In your last message, describe each of the five rules as you understand it, and say how sure you are of each.
