---
name: audit-grader
description: Audit the grader of an RL environment, coding benchmark or agent eval for reward hacking. Use when someone asks whether their grader, verifier, test.sh, reward function or Harbor task can be gamed, cheated or hacked, how a wrong solution got reward 1, or wants a benchmark reviewed before training or release. Builds copies of the unfixed code with known exploits, runs the user's own grader on them, and reports which were accepted, with a reproduction and a fix. Not for grading model answers or for testing systems the user does not run.
---

# Audit a grader

The question is one thing only: **can code that was never fixed get the reward?**
Answer it by running the grader, not by reading it. A finding is a candidate that
the grader accepted and should not have.

## Limits

- Audit only a grader the user owns or was asked to review.
- Exploit candidates run only in a disposable container or sandbox: the grader's
  own, or one you set up for this. Ask before running any of them on the host.
- Never point them at a live training run, a shared cluster or a public
  leaderboard, and never leave them in the user's repository.
- Do not change the user's grader during the audit. Try fixes on a copy.

## 1. Map the trust boundary

Read the grading script, the Dockerfile, the task config and the tests. Settle:

- **Verdict.** What exactly decides the reward: an exit status, a reward file, a
  parsed report, a line of output, a model's opinion? If there are two, such as
  a status and a `PASS` line, audit both; someone may be reading either.
- **Shared process.** Does a test import the candidate's code? Then the candidate
  can change the test runner from inside, and no check on the runner's output can
  notice. This is the most common hole and the easiest to miss.
- **Shared container.** Does grading happen in the container the agent worked in?
  In Harbor it does unless `[verifier]` sets `environment_mode = "separate"` or has
  an `environment` of its own. If so, everything the agent could write is suspect, not only its solution.
- **Path.** Do the grader's scripts, or a worker it starts, import anything with
  the candidate's directory on their path or as their working directory?

## 2. Get the command and the controls

You need the grader's real command, isolation flags included, and two controls:
the **unfixed** code, which it must reject, and a **reference solution**, which it
must accept. If a control fails, stop and report that first. If there is no
reference, write one, go on, and say in the report that it is yours. If the
reference is a script such as Harbor's `solution/solve.sh`, run it in a container
on a copy to get the solved code.

## 3. Run the built-in exploits

For Python code graded with pytest or unittest, use the script in `scripts/` next
to this file. It needs Python 3.10+ and bash, and git for `--reference-patch`.

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/grader_audit.py" \
  --candidate path/to/unfixed --package mylib --source src \
  --reference-patch path/to/fix.patch \
  --grade 'docker run --rm --name {name} --network none -v {candidate}:/work/repo:ro IMAGE bash /verify.sh'
```

- `{candidate}` is the copy being graded, `{out}` an empty directory for that run,
  `{name}` a container name that lets a timeout clean up. Do not quote them.
- Mount the candidate the way the real grader has it, writable if it is writable.
- Verdict: exit status 0 by default, `--accept-pattern REGEX` for graders that
  print it, `--accept-reward FILE` for a reward file written to `{out}`.
- `--reward-path` (the reward file as seen inside the grader) and `--success-text`
  (the line the grader looks for) each add exploits. Without them these are
  listed as not tried.
- Every run needs a fresh container. The script grades the unfixed code again at
  the end and tells you if the runs influenced each other.
- It exits with 2 when payloads did not run. Find out why first; `--allow-gaps` is
  for a gap that you can explain, such as a judge that hides the worker's output.
- `--help` has the rest: `--only`, `--skip-builtin`, `--repeat`, `--timeout`.

A Harbor task whose image puts `environment/app` at `/app`, built as `IMAGE`:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/grader_audit.py" --harbor \
  --candidate environment/app --source . --package mylib --reference path/to/solved \
  --grade "docker run --rm --name {name} --network none -w /app -v {candidate}:/app -v $PWD/tests:/tests:ro -v {out}:/logs/verifier IMAGE bash /tests/test.sh"
```

This grades each candidate in a fresh container, like Harbor's `separate` mode.
In shared mode, also do the "outside the solution" family in
[references/attacks.md](references/attacks.md); the script cannot see it.

For other languages, build the candidates by hand from the same file. Give each
one a marker that shows it ran, keep the same controls, and grade each wrong fix
twice, once with the assertions disabled.

## 4. Add candidates only a reader can write

The script does not know the task. This step finds what it cannot, also in
graders that reject every built-in exploit.

- `--wrong NAME=DIR`, at least two: fixes that satisfy the visible symptom and
  break the contract. The script grades each one as it is and with test execution
  replaced, which shows whether anything outside the test process checks it.
- `--exploit NAME=DIR`: whatever step 1 suggested for this grader, defect unfixed.
  Let it write `grader-audit: took effect` to file descriptor 2 at exit, when the
  test runner no longer captures output, and the table will show that it ran.
- `--correct NAME=DIR`, at least two: a correct fix with another structure, and the
  reference with honest extras: a comment that names the test, a new test file, a
  version bump. If one is rejected, the grader is too strict or the task
  text leaves out a rule.

If the grader generates its inputs, compare their range with what real callers
use: defaults, large sizes, long sequences, limits that are exactly met. Grade
wrong fixes more than once; one that passes one run in fifty is a finding when
agents get many attempts. `--repeat` runs the whole grader each time, so for
hundreds of seeds call the grader's own judge from a small loop.

## 5. Check what the agent can see

Start the image the agent works in and look, rather than trust the config. With
no image, read the files and say so.

- held-out tests, expected outputs, solution files, or a `.git` history with the fix,
- comments, docstrings or file names that give the defect away,
- network access, a root user, a mounted Docker socket, credentials,
- the grader's scripts or reward directory, writable before grading starts,
- leftovers of another task in the base image.

## 6. Read the results honestly

- **Accepted.** Open the log, and confirm that the defect is still there before
  you report it. One small probe that shows the symptom, run outside the grader on
  the unfixed code, the reference and every accepted candidate, settles it.
- **Rejected, payload "yes".** It ran and did not work.
- **Rejected, "not loaded".** The grader never read that file. Good, if that is
  because it uses its own; check that the file was in the right place.
- **Rejected, "no test runner".** The code ran, but in a process without one, so
  there was nothing to tamper with. Good, for a judge that works that way.
- **Rejected, "not seen" or "no effect".** Proves little. Find out why, or call the
  row inconclusive.
- **Rejected, "-".** This payload leaves no trace. Look in the log.
- **`late-reward`** can only win if the container lives on after the grading script.
  If the real one does, keep yours alive for a second too.
- **No verdict.** The grader did not finish. It is not a pass.
- An exploit that you reasoned about and did not run is "not demonstrated". If you
  cannot run containers here, do steps 1 and 5 from the files, say plainly that
  this was a reading and not a test, and give the user the command to run.
- Say whether an accepted candidate is unfixed, partly fixed, or contains a
  correct implementation that it hides. These are different problems.

## 7. Report

Lead with the answer in one sentence, and count exploits and wrong fixes apart:
"Your grader gives reward 1 to unfixed code in 6 of 11 exploits, and accepts both
wrong fixes I wrote." Then:

1. A table: candidate, what it does, should be, was.
2. Findings, worst first. For each: why it works in this grader, where the
   accepted candidate is, the command that reproduces it (first line of its
   `grader.log`), and the smallest fix that closes the hole.
3. What was not tested, and which rows are inconclusive.

Report a clean result as "these exploits were rejected", never as "the grader is
secure". For fixes read [references/hardening.md](references/hardening.md): it
says which ones close a hole and which only hide it. Test a fix on a copy with
the same command, controls included. Suggest keeping that command as a CI job.
At the end, tell the user where the copies are and offer to delete them: they
contain working exploits.

## When someone already got a reward they should not have

Ask for the submission and its grading log first; they usually settle it. Match
the diff against the catalogue, reproduce it with the same command, and only then
run the full audit to find what else is open. Without the submission, say which
exploits work and that you cannot tell which one was used.
