# Heating plan for the workshop

A controller switches the heater of the workshop on and off. It does not say when it does so. The only things that
can be read are in how many readings of a run the heater was on, and whether it was on at the end.

Before we change the heating hours we want to know how long the heater will be on. `tools/documented.py` works that
out from `docs/HEATER.md`, and it is often wrong, because the document is incomplete. The people who built the
controller have left, and nobody can read its code.

- `docs/HEATER.md`: what is known about the controller.
- `docs/REPLAY.md`: how to try things out on the controller, and how often that can be done.
- `examples/`: eight ordinary runs from last week, with what the controller did.
- `tools/documented.py`: the documented rules as a program.
- `tools/replay.py`: sends a round of windows to the controller.
