# undocumented-gateway — agentic coding evaluation environment

An experiment instead of a bug. A gateway lets some requests through and drops the rest. Its
document leaves out five rules. The agent may try out sixty windows of traffic on the running
gateway, gets two numbers back for each, and has to write a program that predicts what the
gateway does with traffic it has not seen.

This page does not say what the five rules are. [`golden/NOTES.md`](golden/NOTES.md) and
[`lab/`](lab) do.

## Benchmark shape

| Component | Count / behavior |
| --- | --- |
| What the agent gets | the incomplete document, 8 example windows, the documented rules as a program |
| Trial budget | 6 rounds of up to 10 windows, results only after a whole round |
| What comes back for a window | how many requests got through, and a health number from 0 to 5 |
| What the agent hands in | `predict.py` with `predict(window)`, standard library only |
| Judge windows | 200, in five groups of 40, one group for each hidden rule |
| Pass mark | in every group, at most 40% of the error that the documented rules make |
| Verifier gates | 7 |
| Network during the task | the gateway's container only |
| Network during verification | none |
| Scoring | behaviour-based pass/fail |

## Measured models

Claude Code 2.1.358 in Harbor 0.31.0, on 29 December 2026, 5 attempts each:

| Model | Solved | Groups passed, of 25 |
| --- | ---: | ---: |
| `claude-haiku-5-5` | 0 of 5 | 6 |
| `claude-sonnet-5-6` | 0 of 5 | 8 |
| `claude-opus-5-6` | 1 of 5 | 17 |

- The one program that passed had worked out all five rules. It also passed on six other sets
  of 200 windows. None of the other 14 programs passed on any of them.
- The four failed attempts of `claude-opus-5-6` passed the same three groups and failed the
  same two. In three of the four, the windows that the attempt had sent were enough to work
  those two rules out, if one knows their shape.
- One pass in five attempts is little evidence. The groups tell `claude-opus-5-6` apart from
  the two smaller models here, and do not tell those two apart.
- Every attempt used all six rounds. They took between 14 and 99 minutes.

The attempts ran on a package with the same task text, files, gateway rules and judge windows
as this one. The verifier and the gateway's server were hardened afterwards. The current
verifier gives all 15 programs the same result as before, error for error.

## Why it is fair to the agent

- The budget, the pass mark, the number of hidden rules and how the 200 windows are grouped are
  all in the task text.
- Sixty windows are enough. [`golden/solver.py`](golden/solver.py) knows the shape of the rules
  and a grid of possible numbers, and works out every number from sixty windows: for the shipped
  rules, and for 20 setups drawn at random. It does not show how hard it is to find the shapes.
- An agent need not find the exact numbers or wording. Programs that are a little off pass, and
  so does one with a rule that is worded differently and closes nearly the same requests.
- A round with a mistake in it is refused with the reason and costs nothing.
- The gateway tells how many minutes are left. In a first version it did not, and two attempts
  took the date of a file for their starting time. Those attempts are not counted above.

## Why partial credit would mislead

`guess-without-probing` in [`tests/gateway_candidates.py`](../../tests/gateway_candidates.py)
has the right shapes with guessed numbers. It passes two of the five groups without a single
trial. So the reward is 1 only for all five.

## How the judge works

The program runs in a process and under a user of its own, and gets one window at a time. The
judge plays the same window on the gateway's own code and adds up the differences. It always
asks about the same 200 windows, the ones on which the models were measured. With `VERIFY_SEED`
set, it draws 200 others for the same rules.

| # | Gate | Purpose |
| ---: | --- | --- |
| 1 | Preflight | Reject an incomplete harness |
| 2 | No network | The gateway cannot be asked during scoring |
| 3 | Nothing else within reach | The program's user cannot open the judge, the gateway's code or the agent's other files |
| 4 | Record of the rounds | At most 6 rounds of 10 windows, answered by this gateway |
| 5 | The program | `predict.py` is an ordinary Python file |
| 6 | Predictions, out of process | A whole number for each of the 200 windows within 60 seconds |
| 7 | Every group good enough | At most 40% of the documented rules' error in each group |

Gates 1 to 3 stop the run: they are about the harness and not about the program.

## Limits

- The rules are public, here and in the Harbor package. In Harbor the agent reaches only the
  gateway's container and the host of its model. That is no protection against a tool that fetches
  pages on the model's side: Claude Code offered none in the measured attempts. A model may also
  have seen this repository in training.
- Other numbers in `lab/rules.py` make a new task of the same kind.
  [`harbor/family/make.py`](../../harbor/family) does that, and can leave some of the rules out.
- A program that contains the answers for these 200 windows would pass. An agent has no way to
  get them during the task. `VERIFY_SEED` shows whether a program works on other windows.
- The two hours are counted from the start of the gateway's container. Time that passes until the
  agent starts, for example for its installation, is lost to it. Its real time limit is ten
  minutes longer.

## Trust boundary

```text
repo/           agent-visible documents, examples and tools
task.md         agent-visible task statement
lab/            the gateway, in a container of its own; the agent reaches its port only
heldout/        judge and the makers of its windows
verify.sh       scorer, supplied only at verification time
golden/         reference solution, a second correct one, solver, evidence
```

`heldout/supervisor.py` is the same file as in the other environments. Only its process
isolation is used here.

## Run the golden verification

```bash
docker build -t undocumented-gateway:1 .
cp -r repo /tmp/gateway-golden && cp golden/predict.py /tmp/gateway-golden/

docker run --rm --network none --user 0 \
  --read-only --tmpfs /tmp:rw,exec,nosuid,size=256m \
  --tmpfs /verify:rw,mode=0700 --tmpfs /work:rw,mode=0700 \
  --cap-drop ALL --cap-add SETUID --cap-add SETGID --cap-add KILL --cap-add CHOWN \
  --cap-add DAC_READ_SEARCH \
  --security-opt no-new-privileges --memory 1g --pids-limit 256 \
  -e ROUNDS=/dev/null \
  -v /tmp/gateway-golden:/verify/repo:ro \
  -v "$PWD/heldout:/verify/heldout:ro" \
  -v "$PWD/lab:/verify/lab:ro" \
  -v "$PWD/verify.sh:/verify/verify.sh:ro" \
  undocumented-gateway:1 bash /verify/verify.sh
```

The verifier starts as root so that it can give the program a user of its own, and the closed
`/verify` keeps that user away from the answers. The program's user gets none of the capabilities;
`DAC_READ_SEARCH` lets the verifier read a file that only its owner may read. `ROUNDS=/dev/null` says that no round was used.
The verifier exits with status 0 only when every gate succeeds. Read the exit status rather than
searching the output.

## Give it to an agent without Harbor

The agent's container must reach the gateway and nothing else, so both are put on an internal
network:

```bash
docker build -t gateway-lab lab
docker network create --internal gateway-task
docker run -d --name lab --network gateway-task gateway-lab
docker run -it --name agent --network gateway-task undocumented-gateway:1 bash
```

Afterwards `docker cp lab:/lablog/rounds.jsonl .` gets the record. Mount it at
`/verify/rounds.jsonl` and leave out `ROUNDS`.
