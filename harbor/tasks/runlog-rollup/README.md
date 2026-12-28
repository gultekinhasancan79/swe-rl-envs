# runlog-rollup

A nightly report is right for one input file and wrong for several. State leaks from
one file into the next. The agent gets the ticket in
[`instruction.md`](instruction.md), a small Python command line tool in `/work/repo`
with one failing test, and no network.

| | |
| --- | --- |
| Defect | Python state: a mutable default argument lives as long as the process |
| Tests the agent sees | 20, of which 1 fails |
| Tests it does not see | 12, plus 27 generated scenarios |
| Reward | 1 or 0 |
| Agent timeout | 20 minutes |
| Resources | 1 CPU, 2 GB memory, no GPU |

```bash
harbor run -t gultekinhasancan79/runlog-rollup -a oracle
```

## How it is graded

The verifier has a container of its own, without network. It grades `/work/repo`
and discards everything else that comes from the agent. Ten gates run in order: file
integrity, configuration and import checks, the visible tests, the held-out
tests, both together, and a judge.

The judge is the one that decides. It writes input files from counts it has just
chosen, runs the agent's code on them in a separate process, and compares the
report with those counts. It prints its seed in
`verifier/test-stdout.txt`; `--ve VERIFY_SEED=<seed>` repeats a run.

The agent's code runs as an unprivileged user that cannot write the reward. Before
this task was published, its grader was attacked with forged reports, a patched
test runner, planted bytecode, a rewritten reward file and wrong fixes. The attacks
are in the [source repository](https://github.com/gultekinhasancan79/swe-rl-envs)
and run there in CI.

## Limits

- The task is easy: `claude-haiku-5-5` solved it in 5 of 5 attempts (Claude Code 2.1.358,
  Harbor 0.31.0, December 2026). No other model has been measured on it.
- The reference solution and the hidden tests are public, here and on GitHub. The
  agent has no network during its turn, but a model may have seen them in training.
- Code that contains a correct fix and uses it only while it is being graded would
  pass. Read the diff of a solution that matters.

## Files

```text
instruction.md        the ticket
environment/          the agent's image: the tool and a pinned pytest
tests/                the verifier's image: gates, hidden tests, judge
solution/             the reference fix
```

Apache-2.0. Copyright 2026 Hasancan Gültekin.
