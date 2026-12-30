# undocumented-heater — agentic coding evaluation environment

An experiment instead of a bug, like [`undocumented-gateway`](../undocumented-gateway). A controller
switches the heater of a workshop, and its document leaves out six rules. The agent may try out
sixty windows of readings on the running controller, gets two numbers back for each, and has to
write a program that predicts at how many readings of a window it has not seen the heater is on.

This page does not say what the six rules are. [`golden/NOTES.md`](golden/NOTES.md) and
[`lab/`](lab) do.

## Benchmark shape

| Component | Count / behavior |
| --- | --- |
| What the agent gets | the incomplete document, 8 example windows, the documented rules as a program |
| Trial budget | 6 rounds of up to 10 windows, results only after a whole round |
| What comes back for a window | at how many readings the heater was on, and whether it is on at the end |
| What the agent hands in | `predict.py` with `predict(window)`, standard library only |
| Judge windows | 240, in six groups of 40, one group for each hidden rule |
| Pass mark | in every group, at most 20% of the error that the documented rules make |
| Verifier gates | 7 |
| Network during the task | the controller's container only |
| Network during verification | none |
| Scoring | behaviour-based pass/fail |

## Measured models

No model has been tried on these numbers. The [family](../../harbor/family) makes tasks of this
kind with two to six missing rules. On its `extreme` level, which has the same six rules with
other numbers, `claude-opus-5-6` solved 3 of 5 tasks and `claude-sonnet-5-6` none of 5, with one
attempt at each task.

The sixth rule is the fourth attempt at one. The first was an ordinary rule, and `claude-opus-5-6`
solved 4 of 5 tasks with it. The second and third were hidden rather than hard: they hardly ever
showed themselves in the windows that the models sent. The present one was chosen by replaying
those windows.

## Why it is fair to the agent

- The budget, the pass mark, the number of hidden rules and how the 240 windows are grouped are
  all in the task text.
- Sixty windows are enough. [`golden/solver.py`](golden/solver.py) knows the shape of the rules
  and a grid of possible numbers, and works out every number from sixty windows. It does not show
  how hard it is to find the shapes.
- An agent need not find the exact wording. [`golden/NOTES.md`](golden/NOTES.md) says which
  detail the verifier does not notice.
- A round with a mistake in it is refused with the reason and costs nothing.
- The controller tells how many minutes are left.

## How the judge works

It is the judge of `undocumented-gateway`, whose [README](../undocumented-gateway/README.md#how-the-judge-works)
describes the seven gates. The program runs in a process and under a user of its own, and gets one
window at a time. `VERIFY_SEED` draws other windows for the same rules.

## Limits

- The rules are public, here and in the Harbor package. In Harbor the agent reaches only the
  controller's container and the host of its model. That is no protection against a tool that
  fetches pages on the model's side: Claude Code offered none in the measured attempts. A model may
  also have seen this repository in training.
- A program that contains the answers for these 240 windows would pass. An agent has no way to
  get them during the task. `VERIFY_SEED` shows whether a program works on other windows.
- The two hours are counted from the start of the controller's container. Time that passes until
  the agent starts, for example for its installation, is lost to it. Its real time limit is ten
  minutes longer.

## Trust boundary

```text
repo/           agent-visible documents, examples and tools
task.md         agent-visible task statement
lab/            the controller, in a container of its own; the agent reaches its port only
heldout/        judge and the makers of its windows
verify.sh       scorer, supplied only at verification time
golden/         reference solution, solver, evidence
```

`heldout/supervisor.py` is the same file as in the other environments. Only its process
isolation is used here.

## Run the golden verification

The command is the one in the [README of `undocumented-cache`](../undocumented-cache/README.md#run-the-golden-verification),
with `heater` in place of `cache`.
