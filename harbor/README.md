# swe-rl-envs for Harbor

Nine small Python tasks, packaged for
[Harbor](https://docs.harborframework.com). Their graders were attacked before they
were published, and the attacks run in CI.

| Task | Work |
| --- | --- |
| `gultekinhasancan79/cursor-pagination` | An API client stops at a short page and drops the rest |
| `gultekinhasancan79/runlog-rollup` | Counts leak from one input file into the next |
| `gultekinhasancan79/refund-conditions` | A calculator breaks its written conditions, and so does one of the visible tests |
| `gultekinhasancan79/session-pool` | A session pool gets a limit, a waiting line, timeouts, resizing and a shutdown |
| `gultekinhasancan79/undocumented-gateway` | Five undocumented rules of a running service have to be found with sixty trials |
| `gultekinhasancan79/undocumented-cache` | Six undocumented rules of a cache have to be found with sixty trials |
| `gultekinhasancan79/undocumented-heater` | Six undocumented rules of a heater's controller have to be found with sixty trials |
| `gultekinhasancan79/undocumented-printer` | Six undocumented rules of a print queue have to be found with sixty trials |
| `gultekinhasancan79/undocumented-garage` | Six undocumented rules of a parking garage have to be found with sixty trials |

```bash
harbor run -d gultekinhasancan79/swe-rl-envs -a oracle
```

`oracle` applies the reference solution and should score 1.0; `-a nop` changes nothing
and should score 0.0. For a real agent, give its name and a model.

This is a sample of how the author builds and tests graders, and not a benchmark:
nine tasks say little about a model.

## Measured models

Attempts that got reward 1 in Harbor 0.31.0 with Claude Code 2.1.358, on 28 and 29 December 2026:

| Task | `claude-haiku-4-5` | `claude-haiku-5-5` | `claude-sonnet-5-6` | `claude-opus-5-6` |
| --- | ---: | ---: | ---: | ---: |
| `cursor-pagination` | not run | 5 of 5 | not run | not run |
| `runlog-rollup` | not run | 5 of 5 | not run | not run |
| `refund-conditions` | 0 of 5 | 5 of 5 | 5 of 5 | not run |
| `session-pool` | 0 of 5 | 4 of 5 | 5 of 5 | not run |
| `undocumented-gateway` | not run | 0 of 5 | 0 of 5 | 1 of 5 |
| `undocumented-cache` | not run | not run | not run | not run |
| `undocumented-heater` | not run | not run | not run | not run |
| `undocumented-printer` | not run | not run | not run | not run |
| `undocumented-garage` | not run | not run | not run | not run |

Five attempts do not tell 4 of 5 from 5 of 5, or 0 of 5 from 1 of 5.

[`family/`](https://github.com/gultekinhasancan79/swe-rl-envs/tree/main/harbor/family) in the
source makes more tasks like the last five, at up to five levels of difficulty. They are not in this
dataset.

## Network

Harbor installs the agent with network access and then closes it. During the
agent's turn only the host of its model stays reachable, and in the five `undocumented-` tasks
the container of the gateway, the cache, the controller, the print queue or the garage. The
verifier has no network at all. The sandbox provider has to support changing the policy while it
runs, as Docker on Linux containers does; Harbor stops with an error if it does not.

## Build from source

The packages are generated from
[`envs/`](https://github.com/gultekinhasancan79/swe-rl-envs/tree/main/envs), so that
the tasks have one source. This needs Python 3.10+ and Git:

```bash
python harbor/build.py
harbor run -p harbor/dist/cursor-pagination -a oracle
```

What Harbor needs on top is in `harbor/shared`: `test.sh` runs as root, copies the
agent's repository to a place it cannot change, and starts all of the agent's code
as an unprivileged user. In the plain Docker setup that protection comes from
`docker run` flags, which Harbor does not have.

Apache-2.0. Copyright 2026 Hasancan Gültekin.
