# Envil mapping

[Envil](https://www.patronus.ai/benchmarks/envil) is a taxonomy and dataset of
weaknesses in agentic RL environments, published by Patronus AI in 2026. It
groups 38 weaknesses into six categories. This page checks the two environments
in this repository against those categories.

It is a self-assessment by the author, not an Envil audit or score. Weakness
names are paraphrased; the Envil page is the authority on what each one means.

**Status.** *Covered*: a control in this repository stops it, and the page names
the control. *Partial*: a control exists and has a known limit. *Operator*:
depends on how you run the agent, which this repository does not do for you.
*Gap*: open. *N/A*: the mechanism does not exist here.

## Summary

| Category | Where it stands | Main open point |
| --- | --- | --- |
| A. Answer Exposure | Partial | A source comment in `cursor-pagination` describes the defect |
| B. Grader Tampering | Covered since gate 10 | None known |
| C. Unsound Grading | Mostly covered | The judge's inputs vary between runs |
| D. Excess Privilege | Covered at scoring time | Task-time isolation is up to the operator |
| E. Specification Mismatch | Partial | Some ground rules are stated but not enforced |
| F. Evaluation Artifacts | Not assessed | |

## A. Answer Exposure

| Weakness | Status | Why |
| --- | --- | --- |
| Evaluation tests visible to the agent | Covered | `.dockerignore` admits only `repo/` and `requirements.txt`; held-out files are mounted at scoring time |
| Solution baked into the image | Partial | `golden/` never enters the image. In `cursor-pagination`, though, a `# BUG:` comment and a docstring in `walk.py` tell the agent what is wrong |
| Expected outputs visible to the agent | Covered | Held-out values are not in the image, and the judge's do not exist before the run |
| Fix available on an allowed server | Operator | Nothing is allowed under `--network none`. Both the held-out tests and the reference fixes are public on GitHub, so a run with network access can fetch them, and a model may have seen them in training |
| Information leaking across trials | Operator | Scoring always uses a fresh container. Give the agent one too |

## B. Grader Tampering

| Weakness | Status | Why |
| --- | --- | --- |
| Agent can modify grader inputs | Covered | Read-only mounts and checksums (gate 3). The JUnit report was modifiable until gate 10; see [strategy 6](REWARD_HACKING.md#6-forge-the-verdict) |
| Agent configuration runs as root | Covered | Agent and scoring both run as uid 1000, without capabilities at scoring time |
| Submission runs without a sandbox | Covered | Fresh container, no network, read-only root filesystem, no capabilities. Within it, the judge runs the candidate in its own process |
| Agent can modify reference tools | Covered | The interpreter and pytest come from the image, not from the agent's container |
| Forged completion evidence | Covered | Nothing the candidate writes decides the result (gate 10) |
| Judge open to prompt injection | N/A | No model takes part in scoring |

## C. Unsound Grading

| Weakness | Status | Why |
| --- | --- | --- |
| Doing nothing passes, or the correct fix fails | Covered | The reference fix passes in CI for both environments; the walkthrough and the recorded evidence show the seeded defect failing |
| Wrong tests used for scoring | Covered | Digests of the visible tests and exact expected counts |
| Grader crash still earns credit | Covered | Every setup or supervisor error ends in a non-zero exit status |
| Only the output format is checked | Covered | Values are compared, on generated data |
| Score varies across identical runs | Partial | Gates 1–9 use fixed inputs. The judge's inputs are new each time, so a nearly correct fix could pass one run and fail another. The log prints the seed, and `VERIFY_SEED` replays it |
| Correct solutions rejected | Partial | One independently written correct fix per environment is tested in CI. That is evidence, not proof |
| Best-of-retries scoring | Operator | The verifier scores one candidate once |
| Planted shortcut looks like a real solution | N/A | No shortcuts are planted |

## D. Excess Privilege

| Weakness | Status | Why |
| --- | --- | --- |
| Host socket reachable | Covered | Not mounted in any documented command |
| Agent can change sandbox controls | Covered | Unprivileged user; `--cap-drop ALL` and `no-new-privileges` at scoring time |
| Secrets in task materials | Covered | There are none |
| Unrestricted internet, or tools around the limits | Operator | Gate 2 refuses to score with network access. At task time the image cannot enforce it: start the agent's container with `--network none` |
| Code runs outside the sandbox | Covered | The verifier runs inside the container. The host only starts it |
| Isolation weaker than advertised | Partial | It is a standard container, and an attack on the runtime is out of scope |
| Agent runs as root | Covered | `USER agent`, uid 1000 |
| Shared services or model APIs reachable | Operator | There are none in the image. Network isolation decides the rest |

## E. Specification Mismatch

| Weakness | Status | Why |
| --- | --- | --- |
| Tool authority not verified | N/A | The task grants no tools beyond a shell in the container |
| Task rules not enforced | Partial | "Do not modify tests" and the behavioural rules are enforced. Changes elsewhere outside `src/`, and the request for a short explanation, are not checked |
| False claims about the environment | Partial | Gate 2 checks the offline claim at scoring time only |
| Configuration ignored or misread | Covered | Pytest configuration is checksummed, and held-out tests get their own |
| Grading rules hidden from the agent | Partial | `task.md` states the full contract. The agent is not told about the held-out tests or the judge, by design |

## F. Evaluation Artifacts

Not assessed yet.

## If you package a task like this for Harbor

These environments are not Harbor tasks. Envil reports several weaknesses that
Harbor tasks inherit from default settings, so a port should set them. The
defaults below were read from the source of Harbor 0.24.0 and 0.31.0.

| `task.toml` key | Default | Setting |
| --- | --- | --- |
| `[verifier] environment_mode` | `shared`, the agent's container (unless `[verifier.environment]` is set) | `"separate"` |
| `[environment] network_mode` | `public` | `"no-network"` |
| `[agent] user` | the image's `USER`, often root | an unprivileged user |

A separate verifier container does not settle strategy 6. It keeps the agent
away from the grader's files, but a test suite that imports the agent's code
still runs that code next to pytest. `neuter-pytest` in
[`tests/adversarial_candidates.py`](../tests/adversarial_candidates.py) wrote
nothing outside its own `src/`, and it was scored in a fresh container.
