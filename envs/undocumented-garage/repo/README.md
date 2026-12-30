# Moving the garage

A parking garage decides at the gate which vehicles it lets in. It does not say which ones, or why it turned one away.
The only things that can be read are how many vehicles of a day were let in, and roughly how full it was at the end.

Before the garage gets a new gate we want to know how many vehicles the old one would let in on a given day.
`tools/documented.py` works that out from `docs/GARAGE.md`, and it is often wrong, because the document is incomplete.
The people who set up the gate have left, and nobody can read its code.

- `docs/GARAGE.md`: what is known about the garage.
- `docs/REPLAY.md`: how to try things out on the garage, and how often that can be done.
- `examples/`: eight ordinary days from last week, with what the garage did.
- `tools/documented.py`: the documented rules as a program.
- `tools/replay.py`: sends a round of windows to the garage.
