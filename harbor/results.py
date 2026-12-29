#!/usr/bin/env python3
"""Summarise Harbor job directories: how often each model solved each task.

    python harbor/results.py jobs

An attempt without a reward, for example because a login or the installation of
the agent failed, says nothing about the model. It is listed and not counted.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path
import sys


def describe(trial: dict) -> tuple[str, str]:
    agent = trial.get("agent_info") or {}
    model = (agent.get("model_info") or {}).get("name") or "no model"
    task = str(trial.get("task_name", "?")).rsplit("/", 1)[-1]
    return task, f"{agent.get('name', '?')} {agent.get('version', '')} / {model}"


def main() -> int:
    folders = [Path(name) for name in sys.argv[1:]]
    if not folders or not all(folder.is_dir() for folder in folders):
        print(__doc__)
        return 2
    solved, scored, lost = Counter(), Counter(), defaultdict(list)
    paths = {path for folder in folders for path in folder.glob("**/*__*/result.json")}
    for path in sorted(paths):
        trial = json.loads(path.read_text(encoding="utf-8"))
        if "trial_name" not in trial:
            continue  # the summary of a whole job
        key = describe(trial)
        reward = ((trial.get("verifier_result") or {}).get("rewards") or {}).get("reward")
        if reward is None:
            error = trial.get("exception_info") or {}
            lost[key].append(error.get("exception_type") or "no reward")
            continue
        scored[key] += 1
        solved[key] += reward == 1
    print("| Task | Agent and model | Solved | Attempts without a result |\n| --- | --- | ---: | --- |")
    for key in sorted(set(scored) | set(lost)):
        why = ", ".join(f"{count} {kind}" for kind, count in Counter(lost[key]).items()) or "none"
        print(f"| {key[0]} | {key[1]} | {solved[key]} of {scored[key]} | {why} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
