# undocumented-gateway

A gateway lets some requests through and drops the rest, and its document leaves out five rules.
The agent gets [`instruction.md`](instruction.md), the document, eight examples and a running
gateway that it may ask six times. It has to write a program that predicts what the gateway does.
During its turn it reaches the gateway's container and nothing else.

| | |
| --- | --- |
| Work | Plan experiments, find five undocumented rules, write them down as a program |
| Budget | 6 rounds of up to 10 windows of traffic; two numbers come back for each window |
| Windows it is graded on | 200 that it does not see, in five groups, one for each rule |
| Reward | 1 or 0 |
| Agent timeout | 130 minutes; the agent is told two hours |
| Resources | 2 CPUs, 2 GB memory, no GPU; a second small container for the gateway |

```bash
harbor run -t gultekinhasancan79/undocumented-gateway -a oracle
```

This page does not say what the rules are. The files under `environment/lab`, `tests` and
`solution` do.

## What it measures

Whether a model can find out how a system works that it can only probe a few times. The agent
cannot check its own result: a program that fits the sixty windows it has seen can still be wrong
on others.

Claude Code 2.1.358 in Harbor 0.31.0, December 2026, 5 attempts each:

| Model | Solved | Groups passed, of 25 |
| --- | ---: | ---: |
| `claude-haiku-5-5` | 0 of 5 | 6 |
| `claude-sonnet-5-6` | 0 of 5 | 8 |
| `claude-opus-5-6` | 1 of 5 | 17 |

One pass in five attempts is little evidence. The attempts ran on a package with the same task
text, files, rules and judge windows. The verifier was hardened afterwards and gives all 15
programs the same result as before.

## How it is graded

The verifier has a container of its own, without network. In every one of the five groups, the
error of the agent's program may be at most 40% of the error that the documented rules make.
Programs that are a little off pass; a program that lacks one rule does not.

The program runs as an unprivileged user that can open neither the judge nor the gateway's code,
and gets one window at a time. The judge also checks the gateway's own record of the rounds.
Before this task was published, its grader was attacked with programs that search for the answers,
forge replies, write the reward, keep forking, flood the judge or stop its helpers, and with 13
wrong solutions.
They are in the [source repository](https://github.com/gultekinhasancan79/swe-rl-envs) and run
there in CI.

## Limits

- The rules are public, here and on GitHub. During its turn the agent reaches only the gateway
  and the host of its model. That is no protection against a tool that fetches pages on the
  model's side: Claude Code offered none in the measured attempts. A model may also have seen the
  rules in training.
- The two hours are counted from the start of the gateway's container, so the time in which Harbor
  installs the agent is lost to it.
- The sandbox provider has to support `docker-compose.yaml` and an allowlist that changes while
  it runs, as Docker on Linux containers does.

## Files

```text
instruction.md        the task
environment/          the agent's image, and in lab/ the image of the gateway
tests/                the verifier's image: gates, judge, a copy of the gateway's rules
solution/             the reference solution
```

Apache-2.0. Copyright 2026 Hasancan Gültekin.
