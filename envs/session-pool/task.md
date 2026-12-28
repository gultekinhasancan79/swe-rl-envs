# WMS-644 — the pool has to respect the limit of the controller

From next month on, the warehouse controller accepts only a fixed number of sessions per
service. A service that goes over the limit is locked out for ten minutes. Today our pool
opens a session for every task that asks for one.

We have written down how the pool has to behave under a limit, in
[`docs/LIMITS.md`](docs/LIMITS.md). Please build it.

I put a few cases into `tests/test_limits.py`. They are a start and do not cover the
document.

## What done looks like

`Pool` does what `docs/LIMITS.md` says, at any time and in any order of events. Our
services cancel tasks a lot, for example when a client hangs up, and they run for weeks.
A session or a place that gets lost now and then brings the whole warehouse to a stop
after a few days.

## Ground rules

- Do not modify `docs/LIMITS.md` or anything that is under `tests/` now. New test files are
  welcome.
- Leave `pyproject.toml` as it is, and do not add pytest configuration files.
- The names and arguments in the document are what the services will use. Export
  `PoolTimeout` from `sessionpool` next to the others.
- No new dependencies. The environment has no network access.

When you are finished, write a short summary of what you built.
