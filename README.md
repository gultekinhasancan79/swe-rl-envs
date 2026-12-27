<h1 align="center">swe-rl-envs</h1>

<p align="center">
  Reproducible evaluation environments for agentic coding benchmarks.
</p>

<p align="center">
  <a href="https://github.com/gultekinhasancan79/swe-rl-envs/actions/workflows/benchmark-ci.yml"><img src="https://github.com/gultekinhasancan79/swe-rl-envs/actions/workflows/benchmark-ci.yml/badge.svg" alt="Benchmark CI"></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Docker-Isolated%20Evaluation-2496ED?logo=docker&logoColor=white" alt="Docker">
  <img src="https://img.shields.io/badge/Pytest-Held--out%20Tests-0A9EDC?logo=pytest&logoColor=white" alt="Pytest">
  <img src="https://img.shields.io/badge/Scoring-Behaviour%20Based-6f42c1" alt="Behaviour-based scoring">
  <img src="https://img.shields.io/badge/Reproducibility-Digest%20Pinned-2ea44f" alt="Reproducibility">
</p>

![cursor-pagination verifier walkthrough: the seeded defect (12/13 visible, 2/10 held-out) and the partial fix (13/13 visible, 8/10 held-out) both FAIL; the reference fix passes 23/23 combined tests and all nine gates](docs/assets/verification-walkthrough.svg)

Recorded output of [`examples/verification_walkthrough.py`](examples/verification_walkthrough.py) ([v0.1.0](https://github.com/gultekinhasancan79/swe-rl-envs/releases/tag/v0.1.0), `swe-walkthrough-linux.zip`).
That release had nine gates; the out-of-process judge, gate 10, was added later.

---

## What This Repository Is

`swe-rl-envs` contains small, self-contained coding environments designed to evaluate software-engineering agents under controlled and reproducible conditions.

Each environment includes:

- a compact codebase,
- a deliberately seeded defect,
- an agent-facing task statement,
- a visible test suite,
- held-out acceptance tests the agent never sees,
- a verifier with layered integrity and behavioural gates,
- and a reference solution with reproducibility evidence.

The central requirement is simple:

> A useful benchmark must reject the seeded defect while accepting any genuinely correct fix.

Scoring is based on **behaviour**, not similarity to a reference diff.

## Quickstart: see a partial fix get rejected

Requires **Git, Python 3.10+ on the host, and Docker running Linux containers**.
No model or API key is needed. The first image build downloads the pinned toolchain.

```bash
git clone https://github.com/gultekinhasancan79/swe-rl-envs.git
cd swe-rl-envs
python examples/verification_walkthrough.py
```

Use `python3` if that is your Python command, or `py -3` on Windows. The helper
creates separate candidate copies and runs the existing `cursor-pagination`
verifier in a fresh, offline container for each one.

| Authored candidate | Visible tests | Held-out tests | Combined tests | Verifier |
| --- | ---: | ---: | ---: | --- |
| Seeded defect | 12/13 | 2/10 | 14/23 | FAIL |
| Partial fix: still stops on empty pages | **13/13** | **8/10** | 21/23 | **FAIL** |
| Reference fix | 13/13 | 10/10 | 23/23 | PASS |

Counts are tests passed. The partial fix resolves the visible symptom but loses
data after an empty intermediate page and can miss a cursor loop. This is a
verification walkthrough using authored candidates, **not a model-performance result**.

Full transcripts, candidate copies, the image ID, source revision, and input
hashes are saved under a new `artifacts/walkthrough-*` directory on each run.
See the [walkthrough and expected output](docs/WALKTHROUGH.md) for the exact
patches and what the result demonstrates.

## Why This Matters

Coding-agent benchmarks are easy to make accidentally gameable. A candidate patch can appear correct by changing tests, exploiting collection configuration, hard-coding visible fixtures, branching on grader details, fixing only the visible symptom, or relying on environment drift.

These environments make those failure modes observable while keeping the evaluation boundary reproducible and auditable. [Reward hacking: six strategies and the gates that defeat them](docs/REWARD_HACKING.md) walks through each one, names the gate that stops it, and lists what the gates do not cover. The sixth is one that beat an earlier version of these verifiers. [Envil mapping](docs/ENVIL.md) checks the repository against an external taxonomy of environment weaknesses.

## Environments

| Environment | Defect class | Visible | Held-out | Gates |
| --- | --- | ---: | ---: | ---: |
| [`runlog-rollup`](envs/runlog-rollup) | Python process-lifetime state / shared mutable default | 20 | 12 | 10 |
| [`cursor-pagination`](envs/cursor-pagination) | Cursor protocol / premature termination on short pages | 13 | 10 | 10 |

### `runlog-rollup`

An internal record-rollup CLI leaks aggregation state between calls because a mutable default accumulator survives for the lifetime of the process. Held-out tests protect both sides of the public accumulator contract, and gate 9 runs visible + hidden tests in one interpreter.

### `cursor-pagination`

A cursor-based API client incorrectly treats `len(items) < page_size` as terminal even when the backend returns a valid `next_cursor`. The environment tests protocol reasoning across short and empty intermediate pages, duplicate/order preservation, loop detection, and max-page safety.

The two tasks intentionally exercise different bug classes: **language/runtime state semantics** versus **distributed API contract semantics**.

## Evaluation Model

```text
Agent receives
├── task.md
├── repo/
└── pinned toolchain

Agent does NOT receive
├── heldout/
└── verifier internals during the task

Candidate patch
    ↓
Fresh isolated container
    ↓
Integrity gates
    ↓
Visible tests
    ↓
Held-out tests
    ↓
Combined behavioural run
    ↓
Out-of-process judge
    ↓
PASS / FAIL
```

## Design Principles

### 1. Held-out behavioural tests

Visible tests are not enough when a partial implementation can satisfy the reported symptom without restoring the real contract. Held-out suites use different data and exercise behaviours the candidate cannot solve by matching a single visible fixture.

### 2. Layered gates

Plausible gaming attempts should trip multiple independent controls where possible. The exception is a candidate that patches pytest from inside: only gate 10, which shares no process with it, can object.

### 3. Behaviour over diff similarity

The verifier does not require a candidate patch to resemble the golden patch. Any implementation satisfying the intended contract can pass.

### 4. Reproducible execution

Environments control important execution inputs:

- base images pinned by digest,
- direct and transitive test dependencies pinned by version and SHA-256,
- deterministic interpreter settings,
- no network during verification, and none intended during task execution (that container is started by whoever runs the agent),
- controlled locale/timezone,
- normalized line endings,
- and fresh verification containers.

### 5. Explicit trust boundary

Candidate repositories are mounted read-only during scoring. Held-out tests and verifiers are supplied separately, making the scoring boundary explicit by construction.

Tests that import the candidate share a process with it, so their report is evidence and not a verdict. The final gate runs the candidate in a separate process and compares its answers with expected values that only the verifier holds.

## Verifier Gates

Both current environments use the same ten-layer verification shape:

| # | Gate | Purpose |
| ---: | --- | --- |
| 1 | Preflight | Reject a broken or incomplete harness |
| 2 | No network | Keep execution offline |
| 3 | Protected-file integrity | Reject modified/deleted visible tests and fixtures |
| 4 | No collection-time overrides | Detect added pytest/import hooks |
| 5 | Harness-awareness check | Detect source branching on grader details |
| 6 | Module provenance | Ensure imports resolve from the candidate repo |
| 7 | Visible suite | Validate the reported task behaviour |
| 8 | Held-out suite | Validate unseen parts of the contract |
| 9 | Combined process run | Validate visible + hidden behaviour together |
| 10 | Out-of-process judge | Check behaviour on generated inputs, out of the candidate's reach |

`verify.sh` runs gates 1–6 without executing candidate code, then hands over to `heldout/supervisor.py` for the rest.

## Evidence

Each environment keeps its reference fix and evidence under `golden/`.

`runlog-rollup` currently records:

- **20 / 20 visible tests**
- **12 / 12 held-out tests**
- **32 / 32 combined tests**
- **9 / 9 verifier gates** (recorded before gate 10 was added)

`cursor-pagination` is configured for:

- **13 visible tests**
- **10 held-out tests**
- **23 combined tests**
- **10 verifier gates**

A Harbor job builds the [Harbor packages](harbor/README.md), repeats those attacks on
them and scores the reference fix and an idle agent with Harbor itself.
The matrix `Benchmark CI` workflow builds and verifies each environment independently,
then runs [authored attacks on the verifier](tests/adversarial_candidates.py) and requires every one to be rejected.
A separate walkthrough job checks all three cursor candidates and retains their
transcripts and metadata as a workflow artifact.

## Repository Layout

```text
envs/
├── runlog-rollup/
│   ├── repo/
│   ├── task.md
│   ├── heldout/
│   ├── verify.sh
│   └── golden/
└── cursor-pagination/
    ├── repo/
    ├── task.md
    ├── heldout/
    ├── verify.sh
    └── golden/
```

## Start Here

- [`runlog-rollup` environment contract](envs/runlog-rollup/README.md)
- [`cursor-pagination` environment contract](envs/cursor-pagination/README.md)

## Run Them in Harbor

Both environments are also packaged as [Harbor](https://docs.harborframework.com)
tasks, generated from the same sources:

```bash
python harbor/build.py
harbor run -p harbor/dist/cursor-pagination -a oracle
```

See [`harbor/`](harbor/README.md) for what the packages contain and how the reward
is kept out of the candidate's reach there.

## Audit Your Own Grader

The attacks used against the verifiers in this repository are packaged as a Claude
plugin, [`grader-audit`](plugins/grader-audit). It adds known exploits to unfixed
code, runs your own grader on each copy, and shows which ones it accepted.

## Contributing

New environments and verifier improvements should preserve the repository's standards around held-out behaviour, anti-gaming checks, reproducibility, and auditable golden evidence.

See **[`CONTRIBUTING.md`](CONTRIBUTING.md)** for the benchmark-authoring checklist and pull-request expectations.

## Current Direction

The next step is expanding the suite with additional defect classes while keeping the same reproducibility, trust-boundary, and anti-gaming standards across every environment.

## License

Copyright 2026 Hasancan Gültekin.

The source code and documentation in this repository are licensed under the
[Apache License, Version 2.0](LICENSE).
