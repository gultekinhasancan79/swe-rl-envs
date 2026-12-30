# Task families

Generated tasks of the kind of [`undocumented-gateway`](https://github.com/gultekinhasancan79/swe-rl-envs/tree/main/envs/undocumented-gateway),
[`undocumented-cache`](https://github.com/gultekinhasancan79/swe-rl-envs/tree/main/envs/undocumented-cache),
[`undocumented-heater`](https://github.com/gultekinhasancan79/swe-rl-envs/tree/main/envs/undocumented-heater),
[`undocumented-printer`](https://github.com/gultekinhasancan79/swe-rl-envs/tree/main/envs/undocumented-printer)
and [`undocumented-garage`](https://github.com/gultekinhasancan79/swe-rl-envs/tree/main/envs/undocumented-garage).
A service is running, and its document leaves out some rules. The agent may try out sixty windows
of input on it, gets two numbers back for each, and has to write a program that predicts what the
service does with windows it has not seen.

| Family | The service | What the program predicts | Rules there are |
| --- | --- | --- | ---: |
| `gateway` | lets some requests of a client through and drops the rest | how many get through | 5 |
| `cache` | keeps small objects in 64 KB | how many requests are hits | 6 |
| `heater` | switches a heater by the temperature | at how many readings it is on | 6 |
| `printer` | prints the jobs of three teams | how many jobs are printed | 6 |
| `garage` | lets vehicles into a parking garage | how many get in | 6 |

The level says how many rules are missing: 2 in `easy`, 3 in `medium`, 4 in `hard`, 5 in `full` and
6 in `extreme`. The seed draws their numbers, the judge's windows and the examples. The same family,
level and seed always give the same task.

The windows and examples are always new, but there are only so many sets of numbers for the rules:

| Level | Missing rules | `gateway` | `cache` | `heater` | `printer` | `garage` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `easy` | 2 | 1,050 | 42 | 25 | 20 | 30 |
| `medium` | 3 | 37,800 | 210 | 300 | 100 | 150 |
| `hard` | 4 | 1,512,000 | 2,520 | 1,500 | 1,200 | 300 |
| `full` | 5 | 81,648,000 | 30,240 | 81,000 | 4,800 | 2,700 |
| `extreme` | 6 | - | 816,480 | 972,000 | 388,800 | 145,800 |

This page does not say what the rules are. In the source repository, `golden/NOTES.md` of each
environment does.

```bash
python harbor/family/make.py gateway medium 1 2 3
python harbor/family/make.py cache extreme 1
python harbor/family/make.py heater hard 1
python harbor/family/make.py printer full 1
python harbor/family/make.py garage extreme 1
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
| `heater` | `easy` | 5 of 5 | - | - |
| | `medium` | 2 of 5 | 5 of 5 | - |
| | `hard` | 1 of 5 | 5 of 5 | 5 of 5 |
| | `full` | - | 2 of 5 | 5 of 5 |
| | `extreme` | - | 0 of 5 | 3 of 5 |
| `printer` | `easy` | 5 of 5 | - | - |
| | `medium` | 5 of 5 | 5 of 5 | - |
| | `hard` | 0 of 5 | 5 of 5 | 5 of 5 |
| | `full` | - | 4 of 5 | 5 of 5 |
| | `extreme` | - | 0 of 5 | 3 of 5 |
| `garage` | `easy` | 5 of 5 | - | - |
| | `medium` | 5 of 5 | 5 of 5 | - |
| | `hard` | 2 of 5 | 5 of 5 | 5 of 5 |
| | `full` | - | 5 of 5 | 5 of 5 |
| | `extreme` | - | 0 of 5 | 2 of 5 |

- No model did better on a level with more missing rules than on one with fewer.
- Five attempts tell 0 of 5 from 5 of 5. They do not tell 2 of 5 from either of them, or 1 of 5
  from 2 of 5.
- Each attempt was at another task, so a level's result is about the level and not about one task.
  It cannot show how much one task differs from the next. Two of the `heater` tasks in `easy` have
  the same numbers and differ in their windows, and so have two of the `printer` tasks in `easy`,
  two in `medium`, and two of the `garage` tasks in `easy`.
- Attempts took between 2 and 101 minutes. The agent's image had Claude Code installed already;
  otherwise the agent got what `make.py` makes. `measured.json` has the fingerprints of the tasks.
- The verifiers of `cache`, `heater` and `printer` were changed after attempts had been made, and so
  were the windows they ask about. All 155 programs were scored again with the present ones. No
  reward changed. The tables give the present results.

Each group of windows is about one rule. Groups passed, over all levels that have the rule:

| Group of rule, in the order in which the levels add them | `claude-haiku-5-5` | `claude-sonnet-5-6` | `claude-opus-5-6` |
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
| `heater` 1 | 15 of 15 | 18 of 20 | 15 of 15 |
| `heater` 2 | 14 of 15 | 18 of 20 | 15 of 15 |
| `heater` 3 | 5 of 10 | 17 of 20 | 15 of 15 |
| `heater` 4 | 2 of 5 | 13 of 15 | 15 of 15 |
| `heater` 5 | - | 4 of 10 | 10 of 10 |
| `heater` 6 | - | 1 of 5 | 3 of 5 |
| `printer` 1 | 15 of 15 | 20 of 20 | 15 of 15 |
| `printer` 2 | 13 of 15 | 20 of 20 | 15 of 15 |
| `printer` 3 | 8 of 10 | 20 of 20 | 15 of 15 |
| `printer` 4 | 1 of 5 | 15 of 15 | 15 of 15 |
| `printer` 5 | - | 6 of 10 | 9 of 10 |
| `printer` 6 | - | 0 of 5 | 3 of 5 |
| `garage` 1 | 15 of 15 | 20 of 20 | 15 of 15 |
| `garage` 2 | 15 of 15 | 18 of 20 | 15 of 15 |
| `garage` 3 | 10 of 10 | 16 of 20 | 15 of 15 |
| `garage` 4 | 2 of 5 | 13 of 15 | 15 of 15 |
| `garage` 5 | - | 5 of 10 | 10 of 10 |
| `garage` 6 | - | 0 of 5 | 2 of 5 |

- A failed group does not always mean that its rule was not found: a wrong idea of another rule can
  spoil it. Two attempts of `claude-sonnet-5-6` had the first two `heater` rules exactly right and
  failed both groups.
- What separates the models is the kind of rule and not only how many there are. The first four
  rules of `cache` are ordinary features of a cache, and the two larger models passed 144 of 150 of
  their groups. The last two are not, and one of them shows its effect only some time after its
  cause.
- In six of the seven unsolved `gateway` attempts of `claude-opus-5-6`, the rule that the program
  got wrong had shown itself in windows that the attempt had sent.
- A rule can also be hidden rather than hard. In a first form of the sixth `heater` rule, none of
  ten attempts passed its group, and in nine of them the rule had not shown itself once. In a
  second form, one of eight did. Its trigger was changed until it would have shown itself more often
  in windows that attempts had sent before. Those 18 attempts are not counted above. In the form
  that is counted, `claude-opus-5-6` solved the three tasks in which the rule had shown itself in 9
  to 16 of its windows, and failed the two in which it had done so in one.
- The last rules of `cache` and `heater` replaced ones that `claude-opus-5-6` had found too easily.
  The attempts at the levels that have the new rules were all made after that, but the rules were
  chosen with earlier results in view.
- In `printer` the sixth rule makes the difference. `claude-opus-5-6` solved the ten tasks without it
  in 3 to 13 minutes each, and worked for 34 to 94 minutes on those with it. The rule had shown
  itself in each of the ten attempts at `extreme`, in 5 to 37 windows.
- Ten earlier attempts at the `extreme` level of `printer` are not counted, because one sentence of
  the document was made clearer after them. `claude-opus-5-6` had solved 4 of 5 and
  `claude-haiku-5-5` none of 5.
- In `garage` it is the sixth rule as well. `claude-opus-5-6` solved the ten tasks without it in 2 to
  12 minutes each, and worked for 30 to 52 minutes on those with it. In the three that it failed, it
  passed the groups of the other five rules, and the sixth had shown itself in 18 to 32 of its 60
  windows.
- The rules of `garage` were chosen after 35 finished attempts at the `extreme` level of four earlier
  forms, which are not counted. `claude-opus-5-6` had solved 3, 5 and 4 of 5 in the last three of
  them, and `claude-haiku-5-5` none of 5 in each. Attempts that never started, because the sign-in
  failed or Docker had run out of networks, were made again.

## What is checked without a model

[`tests/family.py`](https://github.com/gultekinhasancan79/swe-rl-envs/blob/main/tests/family.py)
checks a made task. For seeds 1 to 5 of every level of all families:

- The reference solution agrees with the service on every judge window and on at least 500 others.
- A program that lacks one of the rules fails.
- Sixty windows are enough. A solver that knows the shape of the rules and a grid of possible
  numbers found the exact numbers. It does not show how hard it is to find the shapes.

On seed 1 of every level and on `undocumented-cache`, `undocumented-heater`, `undocumented-printer`
and `undocumented-garage`, the verifier also scored right programs, programs with one rule missing
or nearly right, and programs that attack the judge, all as expected. CI makes one task of each
level and checks it.

## Limits

- Someone who knows the shapes of the rules and guesses the numbers passes some tasks with two
  rules: up to 30 of 200 guesses. With three rules it is at most 9, with four at most 4, with
  five at most 2 and with six at most 1.
- The rules keep their shapes. A model that has learned them from many tasks of a family only has
  to find the numbers. That is a use for training, and a reason not to compare models with the
  family afterwards.
- Everything under "Limits" in the READMEs of the five environments holds here as well.

Apache-2.0. Copyright 2026 Hasancan Gültekin.
