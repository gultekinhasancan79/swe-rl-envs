# undocumented-heater

A controller switches the heater of a workshop, and its document leaves out six rules. The agent
gets [`instruction.md`](instruction.md), the document, eight examples and a running controller that
it may ask six times. It has to write a program that predicts at how many readings the heater is
on. During its turn it reaches the controller's container and nothing else.

| | |
| --- | --- |
| Work | Plan experiments, find six undocumented rules, write them down as a program |
| Budget | 6 rounds of up to 10 windows of readings; two numbers come back for each window |
| Windows it is graded on | 240 that it does not see, in six groups, one for each rule |
| Reward | 1 or 0 |
| Agent timeout | 130 minutes; the agent is told two hours |
| Resources | 2 CPUs, 2 GB memory, no GPU; a second small container for the controller |

```bash
harbor run -t gultekinhasancan79/undocumented-heater -a oracle
```

This page does not say what the rules are. The files under `environment/lab`, `tests` and
`solution` do.

## What it measures

Whether a model can find out how a system works that it can only probe a few times. Some of the
rules are ordinary features of such a controller, others are not. The agent cannot check its own result: a
program that fits the sixty windows it has seen can still be wrong on others.

No model has been tried on this task itself. On generated tasks with the same six rules and other
numbers, with Claude Code 2.1.358 in Harbor 0.31.0, `claude-opus-5-6` solved 3 of 5 and
`claude-sonnet-5-6` none of 5, with one attempt at each.

## How it is graded

The verifier has a container of its own, without network. In every one of the six groups, the
error of the agent's program may be at most 20% of the error that the documented rules make. A
program that lacks one rule does not pass.

The program runs as an unprivileged user that can open neither the judge nor the controller's code,
and gets one window at a time. The judge also checks the controller's own record of the rounds. The verifier
was tried with programs that search for the answers, forge replies, write the reward, keep forking,
flood the judge or stop its helpers, and with programs that have one rule missing or nearly right.
They are in the [source repository](https://github.com/gultekinhasancan79/swe-rl-envs).

## Limits

- The rules are public, here and on GitHub. During its turn the agent reaches only the
  controller and the host of its model. That is no protection against a tool that fetches pages on the
  model's side: Claude Code offered none in the measured attempts. A model may also have seen the
  rules in training.
- The two hours are counted from the start of the controller's container, so the time in which Harbor
  installs the agent is lost to it.
- The sandbox provider has to support `docker-compose.yaml` and an allowlist that changes while
  it runs, as Docker on Linux containers does.

## Files

```text
instruction.md        the task
environment/          the agent's image, and in lab/ the image of the controller
tests/                the verifier's image: gates, judge, a copy of the controller's rules
solution/             the reference solution
```

Apache-2.0. Copyright 2026 Hasancan Gültekin.
