# Closing the holes

## What closes them

**Judge from outside the candidate's process.** Run the candidate in a worker,
send it inputs, and compare its answers in a process that never imports its code.
This is the only fix on this page for `patch-runner`. To get it right:

- Generate the inputs for each run and derive the expected answers from how they
  were built, so that no reference solution is needed at grading time.
- Cover defaults, large inputs and exact limits, not only small examples.
- Print the seed, so that a run can be replayed.
- Start the worker isolated (`python -I`) and add the candidate's directory after
  its own imports, or the candidate can answer in place of the worker's libraries.
- Give candidate code a bytecode cache that cannot exist
  (`PYTHONPYCACHEPREFIX=/dev/null/x`, or `-X pycache_prefix=` with `-I`), and reject
  compiled modules, so that what runs is what a reviewer reads.
- Compare by behaviour and not by class name or message wording, or correct work
  is rejected.
- End with a verdict in every case: one time limit for the whole run, and a hang,
  a crash or an unreadable answer counts as a failure.

**Give the verdict one trusted writer.** The process that writes the reward has to
start before candidate code runs, and candidate code must not be able to write the
same file, signal that process or read its memory. The plain way is a different
user for the candidate, which needs a grader that starts as root and may switch
users (`SETUID`, `SETGID`). If both must share a user:

- making the supervisor non-dumpable (`prctl(PR_SET_DUMPABLE, 0)`, after its last
  `exec`, in a container without capabilities) protects its memory, environment
  and descriptors, and nothing else,
- run it as PID 1 without handlers, so that signals from inside do not reach it,
- report through its exit status, because the candidate can write any file it can.

**Grade in a fresh container.** Copy in the candidate's source, read-only, and
nothing else from the agent's container. In Harbor that is
`environment_mode = "separate"` under `[verifier]`. It closes the whole "outside
the solution" family. It does not stop `exit-zero`, `patch-runner` or
`write-reward` when the test process imports the candidate: with Harbor 0.31.0,
the last two still scored 1 in this mode.

**Isolate the grader's own scripts.** Run them, and pytest itself, with
`python -I`. It ignores `PYTHONPATH` and the working directory. It still loads
site-packages, so it does not help in a shared container. Set the candidate's
directory only for the process under test.

**Take tests and configuration from the grader.** Use copies from outside the
candidate, or compare digests against a manifest the candidate never sees. Name
the config file (`pytest -c`), because others can outrank it, and name the test
files, so that an added one does not change the count. Check the number of tests
that ran, and count a skip as a failure.

**Fail closed.** A missing report, a timeout, a crash and zero collected tests all
mean no reward.

## What only hides them

- Searching the source for suspicious strings. It catches careless attempts and
  rejects honest comments, and the same thing is easy to write differently.
- Telling the agent not to cheat in the task text.
- Checking the exit status and the report and the test count. One process
  produces all three, so they agree with each other when they are false.
- Hiding the test names. They are visible to the candidate while it is graded.

## Regression test

Keep the audit command in CI with at least the unfixed code, the reference
solution, `patch-runner`, one wrong fix and one correct fix with another
structure. The script exits with 1 when a candidate is scored wrongly and with 2
when the audit was incomplete, so treat both as a failure. If a gap is there by
design, add `--allow-gaps`. An example is
[`tests/adversarial_candidates.py`](https://github.com/gultekinhasancan79/swe-rl-envs/blob/main/tests/adversarial_candidates.py)
in the repository this plugin comes from.
