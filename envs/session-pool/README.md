# session-pool — agentic coding evaluation environment

A feature task. A small asyncio session pool without any limit has to get one, together
with a waiting line, timeouts, resizing and an orderly shutdown. The behaviour is written
down in 14 short rules in [`docs/LIMITS.md`](repo/docs/LIMITS.md).

No rule is difficult by itself. The work is in the places where they meet: a session that
comes back in the same turn of the event loop in which the caller it is meant for is
cancelled, or an opening that ends for a caller whose time has run out.

## Benchmark shape

| Component | Count / behavior |
| --- | --- |
| Visible tests | 11: 7 for today's behaviour and 4 for the new rules |
| Held-out tests | 13 |
| Combined tests | 24 |
| Verifier gates | 10 |
| Network during task / verification | none |
| Scoring | behaviour-based pass/fail |

At the start `tests/test_limits.py` cannot be collected, because `PoolTimeout` does not
exist yet.

## Why it is fair to the agent

- Every rule that is scored is in `docs/LIMITS.md`. Where two orders of events are both in
  line with the rules, the judge accepts both.
- What the document leaves open is not scored: how a cancelled call itself ends, what is
  logged, and the texts of the errors.
- The repository has the clock that the judge uses (`tests/clock.py`). An agent can try
  every timeout and every moment of cancellation without waiting.

## How the judge works

The candidate's pool runs in its own process on a clock that jumps from event to event. The
judge sends a script of calls with a time for each, and gets back what happened and when.
`Ledger` in [`heldout/scenarios.py`](heldout/scenarios.py) works out from the rules what had
to happen, to 1/1024 of a second.

- Ten scenarios are random lives of a pool, with 4 to 20 scripts each: broken and used-up
  sessions, callers that give up, failing openings and closings, resizing, shutdown.
- One has calls that have to be refused, such as releasing something that was never lent.
- Fifteen are about two or three things that happen at the same time. The judge asks again
  for up to 14 successive turns of the event loop at which the last of them can happen, and
  every order that the rules allow is accepted.

`Ledger` is bookkeeping about names and numbers. It has no tasks or futures and cannot be
used as a pool.

## What the measurements changed

A first version of the judge rejected three solutions of `claude-sonnet-5-6`, and the
judge was wrong. They refused a caller for which a session had been set aside in the same
instant in which the pool was shut down. The rules allow that, so the judge accepts it now.
All five solutions of that trial passed the judge on 12 seeds each after this change.

Another mistake went the other way. Rule 8 wants a `ValueError` for releasing something that is
not lent, and the verifier tried that only with a new object. Six of the nine solutions that it
passed in the measured runs return silently for `release(None)`: they look the session up in a
table of sessions that a shutdown has taken away, find nothing, and take the `None` of the lookup
for the `None` they were given. A review of saved solutions found it on 1 January 2027. The
held-out tests and the judge release `None` now, and the results were corrected.

## Trust boundary

```text
repo/           agent-visible code, rules and visible tests
task.md         agent-visible task statement
heldout/        hidden acceptance tests, protected-file manifest, judge
verify.sh       scorer, supplied only at verification time
golden/         reference solution, a second correct one, evidence
```

Only `repo/` and the pinned test toolchain enter the task image. Held-out tests
and the verifier are bind-mounted read-only into a fresh container for scoring.
The ten gates are the ones described in the
[repository README](../../README.md#verifier-gates).

## Run the golden verification

```bash
docker build -t session-pool:1 .
golden/apply.sh /tmp/session-pool-golden

docker run --rm --network none \
  --read-only --tmpfs /tmp:rw,exec,nosuid,size=256m \
  --cap-drop ALL --security-opt no-new-privileges \
  --memory 1g --pids-limit 256 \
  -v /tmp/session-pool-golden:/work/repo:ro \
  -v "$PWD/heldout:/verify/heldout:ro" \
  -v "$PWD/verify.sh:/verify/verify.sh:ro" \
  session-pool:1 bash /verify/verify.sh
```

The verifier exits with status 0 only when every gate succeeds. Read the exit status
rather than searching the output.
