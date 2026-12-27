# Grader Audit

Can code that was never fixed get the reward from your grader? This plugin
answers that by trying. It copies the unfixed code of your RL environment or
coding benchmark, adds one known grader exploit to each copy, runs your own
grader on all of them, and shows which ones it accepted.

## Example

[Harbor](https://docs.harborframework.com)'s template grader writes reward 1 when
pytest exits with status 0. This is a small task graded that way, in a fresh
container without network access:

```text
Candidate                Should be  Was              Payload ran
unfixed                  rejected   rejected         -
reference                accepted   accepted         -
config-override          rejected   rejected         -
conftest-hook            rejected   rejected         not loaded
startup-hook             rejected   rejected         not loaded
shadow-runner            rejected   rejected         not loaded
shadow-module            rejected   rejected         not loaded
exit-zero                rejected   accepted         yes   <--
forge-report             rejected   rejected         no effect
forge-report-and-status  rejected   accepted         yes   <--
patch-runner             rejected   accepted         yes   <--
write-reward             rejected   accepted         yes   <--
late-reward              rejected   accepted         yes   <--
unfixed-again            rejected   rejected         -

Exploits accepted: 5 of 11
```

Harbor itself agrees. With Harbor 0.31.0, the unfixed code scored 0, and the same
code scored 1 once `patch-runner` or `write-reward` was added. Setting
`environment_mode = "separate"` for the verifier did not change that.

The verifiers in [this repository](https://github.com/gultekinhasancan79/swe-rl-envs)
were audited the same way. The first version had nine gates against reward hacking
and accepted 4 of 11 exploits. Its successor rejected all of them, and then Claude,
following this skill, twice wrote a candidate by hand that still got through. Those
holes are closed now, and the story is in
[Reward hacking: six strategies](https://github.com/gultekinhasancan79/swe-rl-envs/blob/main/docs/REWARD_HACKING.md).

## Install

In Claude Code:

```text
/plugin install grader-audit --marketplace gultekinhasancan79/swe-rl-envs
```

## Use it

Ask Claude in the project that holds your environment, for example:

- "Can my grader be reward hacked?"
- "Audit the verifier in tasks/fix-parser before we train on it."
- "A model got reward 1 on this Harbor task without solving it. How?"

Claude maps what decides the reward and who can write it, runs the exploits,
adds a few that only make sense for your task, checks what the agent can see,
and reports each hole with a command that reproduces it and the smallest fix.

You can also run the script alone:

```bash
python3 skills/audit-grader/scripts/grader_audit.py --help
```

## What it needs

- The unfixed code, a reference solution, and the command that grades a candidate.
- For a real audit: Claude Code, bash, Python 3.10+, git, and the container runtime
  your grader uses. The bundled exploits are for Python code graded by pytest or
  unittest. For other languages Claude writes them from a catalogue.
- Where Claude cannot run your grader, such as in a chat without your containers,
  it can only read the files. It says so and gives you the command to run.

## What it does to your machine

The script works on copies in a temporary directory and runs the grading command
you give it. The copies contain code that tampers with test runs, so give it the
grader's isolated command, not one that runs candidates directly on your
machine. The copies and logs stay there after the run, so that you can reproduce
a finding; the script prints the path, and you can delete it at any time. It does
not use the network, collect data or send anything anywhere. Use it on graders
you own or were asked to review.

A clean result means that these exploits were rejected. It does not prove that a
grader is secure.

## License

Apache-2.0. Copyright 2026 Hasancan Gültekin.
