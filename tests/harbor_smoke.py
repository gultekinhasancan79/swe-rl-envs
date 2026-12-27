#!/usr/bin/env python3
"""Run the packages in harbor/dist through Harbor itself.

``oracle`` applies the reference fix and has to score 1, ``nop`` changes nothing
and has to score 0. Needs Docker and the ``harbor`` command.

    python harbor/build.py
    python tests/harbor_smoke.py
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


DIST = Path(__file__).resolve().parents[1] / "harbor" / "dist"
WANTED = {"oracle": 1.0, "nop": 0.0}


def score(task: Path, agent: str, jobs: Path) -> tuple[object, str]:
    run = subprocess.run(["harbor", "run", "-p", str(task), "-a", agent, "-o", str(jobs)],
                         capture_output=True, text=True, timeout=1200,
                         env={**os.environ, "HARBOR_TELEMETRY": "off"})
    results = list(jobs.glob("*/*__*/result.json"))
    if len(results) != 1:
        return None, run.stdout + run.stderr
    trial = json.loads(results[0].read_text(encoding="utf-8"))
    log = results[0].parent / "verifier" / "test-stdout.txt"
    detail = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    rewards = (trial.get("verifier_result") or {}).get("rewards") or {}
    return rewards.get("reward"), f"{detail}\n{trial.get('exception_info') or ''}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dist", type=Path, default=DIST)
    args = parser.parse_args()
    tasks = sorted(path.parent for path in args.dist.glob("*/task.toml"))
    if not tasks:
        parser.error(f"no tasks in {args.dist}; run harbor/build.py first")
    failed = False
    with tempfile.TemporaryDirectory(prefix="harbor-smoke-") as scratch:
        for task in tasks:
            for agent, wanted in WANTED.items():
                reward, detail = score(task, agent, Path(scratch) / f"{task.name}-{agent}")
                print(f"{task.name:<20} {agent:<7} reward {reward}, expected {wanted}", flush=True)
                if reward != wanted:
                    failed = True
                    print(detail)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
