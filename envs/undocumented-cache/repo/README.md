# Sizing the image cache

The image service keeps small pictures in a cache in front of the store. The cache does not say what it holds or
what it throws out. The only things that can be read are how many requests of a run were hits and how full the
cache was at the end.

Before we change its size we want to know how many hits a run of requests will have. `tools/documented.py` works
that out from `docs/CACHE.md`, and it is often wrong, because the document is incomplete. The people who built the
cache have left, and nobody can read its code.

- `docs/CACHE.md`: what is known about the cache.
- `docs/REPLAY.md`: how to try things out on the cache, and how often that can be done.
- `examples/`: eight runs of ordinary traffic from last week, with what the cache did.
- `tools/documented.py`: the documented rules as a program.
- `tools/replay.py`: sends a round of windows to the cache.
