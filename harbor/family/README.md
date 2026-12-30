# The gateway family

Generated tasks of the kind of `undocumented-gateway`. A gateway lets some requests through and
drops the rest, and its document leaves out some rules. The agent may try out sixty windows of
traffic on the running gateway, gets two numbers back for each, and has to write a program that
predicts what the gateway does with traffic it has not seen.

The level says how many rules are missing. The seed draws their numbers, the judge's windows and
the examples. The same level and seed always give the same task.

| Level | Missing rules | Judge windows |
| --- | ---: | ---: |
| `easy` | 2 | 80 |
| `medium` | 3 | 120 |
| `hard` | 4 | 160 |
| `full` | 5 | 200 |

This page does not say what the rules are. In the source repository,
`envs/undocumented-gateway/golden/NOTES.md` does.

```bash
python harbor/family/make.py medium 1 2 3
harbor run -p harbor/dist-family -a oracle
```

## Measured models

Claude Code 2.1.358 in Harbor 0.31.0, on 30 December 2026. Five tasks a level, seeds 1 to 5, and
one attempt at each:

| Level | `claude-haiku-5-5` | `claude-sonnet-5-6` | `claude-opus-5-6` |
| --- | ---: | ---: | ---: |
| `easy` | 4 of 5 | not run | not run |
| `medium` | 0 of 5 | 2 of 5 | 5 of 5 |
| `hard` | 0 of 5 | 1 of 5 | 2 of 5 |
| `full` | not run | not run | 1 of 5 |

- More missing rules made the tasks harder for every model that was tried on more than one level.
- `medium` puts the three models in order. Five attempts tell 0 of 5 from 5 of 5. They do not tell
  2 of 5 from either of them, or 1 of 5 from 2 of 5.
- All seven unsolved attempts of `claude-opus-5-6` failed on one or two rules and got the others
  right. In six of the seven, the rule that the program got wrong had shown itself in windows that
  the attempt had sent.
- Each attempt was at a task with other numbers, so a level's result is about the level and not
  about one task. It cannot show how much one task differs from the next.
- Attempts took between 7 and 48 minutes. The agent's image had Claude Code installed already;
  otherwise the packages were the ones that `make.py` makes. `measured.json` has their fingerprints.

The rules do not all count the same. Groups passed, over all levels that have the rule:

| Rule, in the order in which the levels add them | `claude-haiku-5-5` | `claude-sonnet-5-6` | `claude-opus-5-6` |
| --- | ---: | ---: | ---: |
| 1 | 14 of 15 | 9 of 10 | 15 of 15 |
| 2 | 8 of 15 | 6 of 10 | 15 of 15 |
| 3 | 0 of 10 | 9 of 10 | 14 of 15 |
| 4 | 0 of 5 | 1 of 5 | 4 of 10 |
| 5 | not run | not run | 3 of 5 |

The third rule sets the smallest model apart from the other two. The order comes from ten earlier
attempts of each model at the five-rule task. By these numbers the last two rules could change
places.

## What is checked without a model

[`tests/gateway_family.py`](https://github.com/gultekinhasancan79/swe-rl-envs/blob/main/tests/gateway_family.py)
checks a made task. For seeds 1 to 5 of every level:

- The reference solution agrees with the gateway on every judge window and on 500 others.
- A program that lacks one of the rules fails.
- Sixty windows are enough. A solver that knows the shape of the rules and a grid of possible
  numbers found the exact numbers in both of its runs. It does not show how hard it is to find the
  shapes.

For seed 1 of every level, the verifier also scored right programs, programs without one rule, and
programs that attack the judge: 74 of 74 as expected. CI makes one task of each level and checks it.

## Limits

- Someone who knows the shapes of the rules and guesses the numbers passes some `easy` tasks: up to
  21 of 200 guesses, against at most 7 in `medium`, 2 in `hard` and none in `full`.
- The rules keep their shapes. A model that has learned them from many tasks of this family only has
  to find the numbers. That is a use for training, and a reason not to compare models with it
  afterwards.
- Everything under "Limits" in the README of `undocumented-gateway` holds here as well.

Apache-2.0. Copyright 2026 Hasancan Gültekin.
