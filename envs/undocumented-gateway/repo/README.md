# Load planning for the staging gateway

All traffic to the staging services goes through one gateway. It lets some requests through and drops the rest, and
it does not tell the client which: every request is answered with `202`. The only things that can be read are how
many requests of a run got through and the gateway's health number.

Before a load test we want to know how many requests will get through. `tools/documented.py` works that out from
`docs/GATEWAY.md`, and it is often wrong, because the document is incomplete. The people who built the gateway have
left, and nobody can read its code.

- `docs/GATEWAY.md`: what is known about the gateway.
- `docs/REPLAY.md`: how to try things out on the gateway, and how often that can be done.
- `examples/`: eight runs of ordinary traffic from last week, with what the gateway did.
- `tools/documented.py`: the documented rules as a program.
- `tools/replay.py`: sends a round of windows to the gateway.
