# session-pool

A warehouse controller will soon accept only a fixed number of sessions. The agent gets
the ticket in [`instruction.md`](instruction.md), 14 written rules, and a small asyncio
package in `/work/repo` whose pool has no limit yet. It has to build the feature. It has
no network.

| | |
| --- | --- |
| Work | A feature with 14 rules that depend on each other |
| Tests the agent sees | 11, of which 4 are for the new rules |
| Tests it does not see | 13, plus 26 generated scenarios |
| Reward | 1 or 0 |
| Agent timeout | 30 minutes |
| Resources | 1 CPU, 2 GB memory, no GPU |

```bash
harbor run -t gultekinhasancan79/session-pool -a oracle
```

## What it measures

Whether a model finds the moments at which two rules meet: a session comes back while the
caller it is meant for is being cancelled, or an opening ends when its caller has just run
out of time. A pool that loses one session in such a moment passes a normal test suite and
stops working after a few days.

Claude Code 2.1.358 in Harbor 0.31.0, December 2026, 5 attempts each:

| Model | Solved | What went wrong |
| --- | ---: | --- |
| `claude-haiku-4-5` | 0 of 5 | Basic rules in every attempt, such as counting the sessions that are being closed |
| `claude-haiku-5-5` | 3 of 5 | `release(None)` accepted in two attempts; in one of them a session also counted as used although its caller was cancelled before getting it |
| `claude-sonnet-5-6` | 0 of 5 | `release(None)` accepted in every attempt, and nothing else |

Rule 8 asks for a `ValueError` when something is released that is not lent, and the code that
the agent starts from raises it for `None` too. The first version of the verifier tried this only
with another object. It passed six solutions that break the rule, and the table said 4 of 5 and
5 of 5. The same solutions were scored again on 1 January 2027 with the corrected verifier.

## How it is graded

The verifier has a container of its own, without network. It grades `/work/repo`
and discards everything else that comes from the agent. Ten gates run in order: file
integrity, configuration and import checks, the visible tests, the held-out
tests, both together, and a judge.

The judge is the one that decides. It runs the agent's pool in a separate process on a
clock that jumps from event to event, plays generated scripts of calls, and compares what
happened and when with what the rules say. For things that happen at the same time it tries
up to 14 successive turns of the event loop and accepts every order that the rules allow.
It prints its seed in `verifier/test-stdout.txt`; `--ve VERIFY_SEED=<seed>` repeats a run.

The agent's code runs as an unprivileged user that cannot write the reward. Before
this task was published, its grader was attacked with forged reports, a patched
test runner, planted bytecode, a rewritten reward file and 15 wrong pools. The attacks
are in the [source repository](https://github.com/gultekinhasancan79/swe-rl-envs)
and run there in CI.

## Limits

- The reference solution and the hidden tests are public, here and on GitHub. The
  agent has no network during its turn, but a model may have seen them in training.
- Code that contains a correct pool and uses it only while it is being graded would
  pass. Read the diff of a solution that matters.
- The judge uses its own event loop, a subclass of `asyncio.SelectorEventLoop`. A pool that
  measures time in another way than with the loop fails. The rules say so.

## Files

```text
instruction.md        the ticket
environment/          the agent's image: the package and a pinned pytest
tests/                the verifier's image: gates, hidden tests, judge
solution/             the reference solution
```

Apache-2.0. Copyright 2026 Hasancan Gültekin.
