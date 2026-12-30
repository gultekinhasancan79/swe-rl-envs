# Task families

Generated tasks of the kind of [`undocumented-gateway`](https://github.com/gultekinhasancan79/swe-rl-envs/tree/main/envs/undocumented-gateway)
and [`undocumented-cache`](https://github.com/gultekinhasancan79/swe-rl-envs/tree/main/envs/undocumented-cache).
A service is running, and its document leaves out some rules. The agent may try out sixty windows
of input on it, gets two numbers back for each, and has to write a program that predicts what the
service does with windows it has not seen.

| Family | The service | What the program predicts | Rules there are |
| --- | --- | --- | ---: |
| `gateway` | lets some requests of a client through and drops the rest | how many get through | 5 |
| `cache` | keeps small objects in 64 KB | how many requests are hits | 6 |

The level says how many rules are missing: 2 in `easy`, 3 in `medium`, 4 in `hard`, 5 in `full` and
6 in `extreme`. The seed draws their numbers, the judge's windows and the examples. The same family,
level and seed always give the same task.

This page does not say what the rules are. In the source repository, `golden/NOTES.md` of each
environment does.

```bash
python harbor/family/make.py gateway medium 1 2 3
python harbor/family/make.py cache extreme 1
harbor run -p harbor/dist-family -a oracle
```

## Measured models

Claude Code 2.1.358 in Harbor 0.31.0, on 30 December 2026. Five tasks a level, seeds 1 to 5, and
one attempt at each. A dash stands for "not run".

| Family | Level | `claude-haiku-5-5` | `claude-sonnet-5-6` | `claude-opus-5-6` |
| --- | --- | ---: | ---: | ---: |
| `gateway` | `easy` | 4 of 5 | - | - |
| | `medium` | 0 of 5 | 2 of 5 | 5 of 5 |
| | `hard` | 0 of 5 | 1 of 5 | 2 of 5 |
| | `full` | - | - | 1 of 5 |
| `cache` | `easy` | 5 of 5 | - | - |
| | `medium` | 5 of 5 | 5 of 5 | 5 of 5 |
| | `hard` | 0 of 5 | 5 of 5 | 5 of 5 |
| | `full` | - | 2 of 5 | 5 of 5 |
| | `extreme` | - | 0 of 5 | 3 of 5 |

- No model did better on a level with more missing rules than on one with fewer.
- Five attempts tell 0 of 5 from 5 of 5. They do not tell 2 of 5 from either of them, or 1 of 5
  from 2 of 5.
- Each attempt was at a task with other numbers, so a level's result is about the level and not
  about one task. It cannot show how much one task differs from the next.
- Attempts took between 2 and 99 minutes. The agent's image had Claude Code installed already;
  otherwise the agent got what `make.py` makes. `measured.json` has the fingerprints of the tasks.
- The verifier of `cache` was changed after some of the attempts. The present one finds the same
  errors in all 55 programs.

The rules do not all count the same. Groups passed, over all levels that have the rule:

| Rule, in the order in which the levels add them | `claude-haiku-5-5` | `claude-sonnet-5-6` | `claude-opus-5-6` |
| --- | ---: | ---: | ---: |
| `gateway` 1 | 14 of 15 | 9 of 10 | 15 of 15 |
| `gateway` 2 | 8 of 15 | 6 of 10 | 15 of 15 |
| `gateway` 3 | 0 of 10 | 9 of 10 | 14 of 15 |
| `gateway` 4 | 0 of 5 | 1 of 5 | 4 of 10 |
| `gateway` 5 | - | - | 3 of 5 |
| `cache` 1 | 15 of 15 | 19 of 20 | 20 of 20 |
| `cache` 2 | 15 of 15 | 20 of 20 | 20 of 20 |
| `cache` 3 | 10 of 10 | 20 of 20 | 20 of 20 |
| `cache` 4 | 0 of 5 | 10 of 15 | 15 of 15 |
| `cache` 5 | - | 2 of 10 | 9 of 10 |
| `cache` 6 | - | 0 of 5 | 4 of 5 |

- What separates the models is the kind of rule and not only how many there are. The first four
  rules of `cache` are ordinary features of a cache, and the two larger models found nearly all of
  them. The last two are not, and one of them shows its effect only some time after its cause.
- In six of the seven unsolved `gateway` attempts of `claude-opus-5-6`, the rule that the program
  got wrong had shown itself in windows that the attempt had sent.

## What is checked without a model

[`tests/family.py`](https://github.com/gultekinhasancan79/swe-rl-envs/blob/main/tests/family.py)
checks a made task. For seeds 1 to 5 of every level of both families:

- The reference solution agrees with the service on every judge window and on at least 500 others.
- A program that lacks one of the rules fails.
- Sixty windows are enough. A solver that knows the shape of the rules and a grid of possible
  numbers found the exact numbers. It does not show how hard it is to find the shapes.

On seed 1 of every level and on `undocumented-cache`, the verifier also scored right programs, programs
with one rule missing or nearly right, and programs that attack the judge, all as expected. CI makes
one task of each level and checks it.

## Limits

- Someone who knows the shapes of the rules and guesses the numbers passes some tasks with two
  rules: up to 30 of 200 guesses. With three rules it is at most 8, with four at most 2, and none
  with more.
- The rules keep their shapes. A model that has learned them from many tasks of a family only has
  to find the numbers. That is a use for training, and a reason not to compare models with the
  family afterwards.
- Everything under "Limits" in the READMEs of the two environments holds here as well.

Apache-2.0. Copyright 2026 Hasancan Gültekin.
