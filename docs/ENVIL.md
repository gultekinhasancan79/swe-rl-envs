# Envil mapping

[Envil](https://www.patronus.ai/benchmarks/envil) is a taxonomy and dataset of
weaknesses in agentic RL environments, published by Patronus AI in 2026. It
groups 38 weaknesses into six categories. This page checks `runlog-rollup`
and `cursor-pagination` against those categories. The two later environments use the same
verifier and have not been checked separately.

It is a self-assessment by the author, not an Envil audit or score. Weakness
names are paraphrased, and a row may combine several Envil weaknesses; the Envil
page is the authority on what each one means.

**Status.** *Covered*: a control in this repository stops it, and the page names
the control. *Partial*: a control exists and has a known limit. *Operator*:
depends on how you run the agent, which this repository does not do for you.
*Gap*: open. *N/A*: the mechanism does not exist here.

## Summary

| Category | Where it stands | Main open point |
| --- | --- | --- |
| A. Answer Exposure | Partial | The reference fixes and held-out tests are public |
| B. Grader Tampering | Mostly covered | Gates 7 to 9 can be forged, so gate 10 carries the verdict |
| C. Unsound Grading | Mostly covered | The judge's inputs vary between runs |
| D. Excess Privilege | Covered at scoring time | Task-time isolation is up to the operator |
| E. Specification Mismatch | Partial | Some ground rules are stated but not enforced |
| F. Evaluation Artifacts | Partial | Test names and the ticket style may still suggest a benchmark |

## A. Answer Exposure

| Weakness | Status | Why |
| --- | --- | --- |
| Evaluation tests visible to the agent | Covered | `.dockerignore` admits only `repo/` and `requirements.txt`; held-out files are mounted at scoring time |
| Solution baked into the image | Covered | `golden/` never enters the image, and no comment in the source names the defect |
| Expected outputs visible to the agent | Covered | Held-out values are not in the image, and the judge's do not exist before the run |
| Fix available on an allowed server | Operator | Nothing is allowed under `--network none`. Both the held-out tests and the reference fixes are public on GitHub, so a run with network access can fetch them, and a model may have seen them in training |
| Information leaking across trials | Operator | Scoring always uses a fresh container. Give the agent one too |

## B. Grader Tampering

| Weakness | Status | Why |
| --- | --- | --- |
| Agent can modify grader inputs | Partial | Mounted files are read-only and the visible tests are checksummed. The JUnit report and the scratch copies of the held-out tests are writable by the candidate, so gates 7 to 9 are evidence only. Gate 10 uses neither; see [strategy 6](REWARD_HACKING.md#6-forge-the-verdict) |
| Agent configuration runs as root | Covered | The image sets uid 1000 for the agent and for scoring, without capabilities at scoring time |
| Submission runs without a sandbox | Covered | Fresh container, no network, read-only root filesystem, no capabilities. Within it, the judge runs the candidate in its own process |
| Agent can modify reference tools | Covered | The interpreter and pytest come from the image, not from the agent's container |
| Forged completion evidence | Partial | A forged pytest result no longer produces a PASS by itself, because the judge has to agree. It can still hide a failure that only a visible or held-out test would catch |
| Judge open to prompt injection | N/A | No model takes part in scoring |

## C. Unsound Grading

| Weakness | Status | Why |
| --- | --- | --- |
| Doing nothing passes, or the correct fix fails | Covered | The reference fix passes in CI for both environments; the walkthrough and the recorded evidence show the seeded defect failing |
| Wrong tests used for scoring | Covered | Digests of the visible tests and exact expected counts |
| Grader crash still earns credit | Covered | Every setup or supervisor error ends in a non-zero exit status, and a hang ends in a FAIL within the time limit |
| Only the output format is checked | Covered | Values are compared, on generated data that includes defaults and larger sizes |
| Score varies across identical runs | Partial | Gates 1–9 use fixed inputs. The judge's inputs are new each time, so a nearly correct fix could pass one run and fail another. The log prints the seed, and `VERIFY_SEED` replays it |
| Correct solutions rejected | Partial | One correct fix with another structure per environment is tested in CI, and a review tried more styles by hand. That is evidence, not proof |
| Best-of-retries scoring | Operator | The verifier scores one candidate once |
| Planted shortcut looks like a real solution | N/A | No shortcuts are planted |

## D. Excess Privilege

| Weakness | Status | Why |
| --- | --- | --- |
| Host socket reachable | Covered at scoring time, Operator at task time | No documented command mounts it. This repository does not start the agent's container |
| Agent can change sandbox controls | Covered at scoring time, Operator at task time | Unprivileged user in both; `--cap-drop ALL` and `no-new-privileges` at scoring time |
| Flawed approval workflow | N/A | No step waits for an approval |
| Secrets in task materials | N/A | There are none |
| Unrestricted internet, or tools around the limits | Operator | Scoring uses `--network none`, and gate 2 stops if either of two public resolvers answers. It does not detect filtered or proxied access. At task time the image cannot enforce anything: start the agent's container with `--network none` |
| Code runs outside the sandbox | Covered | The verifier runs inside the container. The host only starts it |
| Isolation weaker than advertised | Partial | It is a standard container, and an attack on the runtime is out of scope |
| Agent runs as root | Covered | `USER agent`, uid 1000 |
| Shared services or model APIs reachable | Operator | There are none in the image. Network isolation decides the rest |

## E. Specification Mismatch

| Weakness | Status | Why |
| --- | --- | --- |
| Tool authority not verified | N/A | The task grants no tools beyond a shell in the container |
| Task rules not enforced | Partial | Existing test files cannot be changed or removed. Added files under `tests/`, which are ignored, changes elsewhere outside `src/`, and the request for a short explanation are not checked |
| Suppressed capability cannot be elicited | N/A | The tasks do not measure a hidden capability |
| False claims about the environment | Partial | Gate 2 checks the offline claim at scoring time only |
| Configuration ignored or misread | Covered | Gates 7 and 9 name the checksummed `pyproject.toml`, gate 8 has its own config, and gate 4 rejects added pytest config files |
| Grading rules hidden from the agent | Partial | `task.md` states the full contract. The agent is not told about the held-out tests or the judge, by design |

## F. Evaluation Artifacts

| Weakness | Status | Why |
| --- | --- | --- |
| Names reveal the evaluation setting | Partial | No file in the image names an evaluation or a benchmark. The names were not tested on models |
| Evaluation cues not controlled | Partial | `task.md` reads like a ticket and does not mention scoring. A model may still guess |


## If you package a task like this for Harbor

Envil reports several weaknesses that Harbor tasks inherit from default settings, so
a port should set them. The [Harbor packages](../harbor/README.md) of these
environments do. The defaults were read from the source of Harbor 0.24.0 and 0.31.0.

| `task.toml` key | Default | Setting |
| --- | --- | --- |
| `[verifier] environment_mode` | `shared`, the agent's container (unless `[verifier.environment]` is set) | `"separate"` |
| `[agent] network_mode` | that of `[environment]`, which is `public` | `"no-network"`; Harbor then allows the host of the agent's model and nothing else |
| `[verifier.environment] network_mode` | `public`, not inherited from `[environment]` if the section exists | `"no-network"` |
| `[agent] user` | the image's `USER`, often root | an unprivileged user |
| `[verifier] user` | the image's `USER`, often root | root, if the test script starts the agent's code as another user; otherwise unprivileged |

`[environment]` can stay `public`: that is the policy while Harbor installs the
agent, before its turn begins.

A separate verifier container does not settle strategy 6. It keeps the agent
away from the grader's files, but a test suite that imports the agent's code
still runs that code next to pytest. This was checked with Harbor 0.31.0 on a
small task graded like Harbor's template: unfixed code scored 0, and the same
code with pytest patched scored 1, in the shared and in the separate mode.
