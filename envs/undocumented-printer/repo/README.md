# Moving the print room

One printer serves three teams. It does not say which jobs it prints and which it gives up. The only things that can
be read are how many jobs of a run were printed, and roughly how many were waiting at the end.

Before the print room moves we want to know how many jobs will be printed on a given day. `tools/documented.py` works
that out from `docs/PRINTER.md`, and it is often wrong, because the document is incomplete. The people who set up the
queue have left, and nobody can read its code.

- `docs/PRINTER.md`: what is known about the queue.
- `docs/REPLAY.md`: how to try things out on the queue, and how often that can be done.
- `examples/`: eight ordinary runs from last week, with what the queue did.
- `tools/documented.py`: the documented rules as a program.
- `tools/replay.py`: sends a round of windows to the queue.
