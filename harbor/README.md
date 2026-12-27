# swe-rl-envs for Harbor

Two small Python bug-fix tasks, packaged for
[Harbor](https://docs.harborframework.com). Their graders were attacked before they
were published, and the attacks run in CI.

| Task | Defect |
| --- | --- |
| `gultekinhasancan79/cursor-pagination` | An API client stops at a short page and drops the rest |
| `gultekinhasancan79/runlog-rollup` | Counts leak from one input file into the next |

```bash
harbor run -d gultekinhasancan79/swe-rl-envs -a oracle
```

`oracle` applies the reference fix and should score 1.0; `-a nop` changes nothing
and should score 0.0. For a real agent, give its name and a model.

This is a sample of how the author builds and tests graders, and not a benchmark:
two tasks say little about a model, and none has been measured on them.

## Network

Harbor installs the agent with network access and then closes it. During the
agent's turn only the host of its model stays reachable. The verifier has no network
at all. The sandbox provider has to support changing the policy while it runs, as
Docker on Linux containers does; Harbor stops with an error if it does not.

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
