# cursor-pagination

An event export silently loses records. A client for cursor-paginated APIs stops
too early when the backend filters a page after reading it. The agent gets the
ticket in [`instruction.md`](instruction.md), a small Python package in
`/work/repo` with one failing test, and no network.

| | |
| --- | --- |
| Defect | Protocol contract: a short page is taken for the last one |
| Tests the agent sees | 13, of which 1 fails |
| Tests it does not see | 10, plus 65 generated scenarios |
| Reward | 1 or 0 |
| Agent timeout | 20 minutes |
| Resources | 1 CPU, 2 GB memory, no GPU |

```bash
harbor run -t gultekinhasancan79/cursor-pagination -a oracle
```

## How it is graded

The verifier has a container of its own, without network. It grades `/work/repo`
and discards everything else that comes from the agent. Ten gates run in order: file
integrity, configuration and import checks, the visible tests, the held-out
tests, both together, and a judge.

The judge is the one that decides. It runs the agent's code in a separate process,
serves it generated backends page by page, and compares the result with values
that only the judge knows. It prints its seed in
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
environment/          the agent's image: the package and a pinned pytest
tests/                the verifier's image: gates, hidden tests, judge
solution/             the reference fix
```

Apache-2.0. Copyright 2026 Hasancan Gültekin.
