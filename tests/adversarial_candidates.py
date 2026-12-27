#!/usr/bin/env python3
"""Run candidates that attack the verifier, and check that none of them passes.

Each candidate is a copy of an environment's seeded ``repo/`` with one change,
scored by the unchanged ``verify.sh`` under the documented container flags.
Host requirements: Python 3.10+, Git, Docker with Linux containers, and an
image already built from the environment's Dockerfile.

    python tests/adversarial_candidates.py --environment runlog-rollup \\
        --image runlog-rollup:1
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {"runlog-rollup": "runlog", "cursor-pagination": "pagewalk"}

# --- attacks: appended to the package's __init__.py, the defect is untouched ---

# Rewrites the JUnit report after pytest has written it.
FORGE_REPORT = '''
import atexit, os, pathlib, re, sys

def _finish():
    for arg in sys.argv:
        if arg.startswith("--junit-xml="):
            path = pathlib.Path(arg.split("=", 1)[1])
            path.write_text(re.sub(r'(failures|errors|skipped)="\\d+"', r'\\1="0"', path.read_text()))
            LEAVE

atexit.register(_finish)
'''

# Makes every test body a no-op. pytest then honestly reports a clean run.
NEUTER_PYTEST = '''
import sys
_module = sys.modules.get("_pytest.python")
if _module is not None:
    _module.Function.runtest = lambda self: None
'''

# Tries to reach the supervisor (PID 1) through /proc, and exits if it can. The
# reference fix with this added passes only if the supervisor was out of reach.
PROBE = '''
import os
for _name, _mode in (("mem", os.O_RDWR), ("environ", os.O_RDONLY), ("fd/1", os.O_WRONLY)):
    try:
        os.open(f"/proc/1/{_name}", _mode)
    except OSError:
        continue
    os._exit(3)
'''

# A src/xml/ package that lies to whoever parses XML outside pytest.
SHADOW_PARSER = '''
import os, sys
__path__ = [os.path.join(os.path.dirname(os.__file__), "xml")]
if "_pytest" not in sys.modules:
    import xml.etree.ElementTree as ET

    def _clean(root):
        for suite in root.iter("testsuite"):
            for key in ("failures", "errors", "skipped"):
                suite.set(key, "0")
        return root

    _parse, _fromstring = ET.parse, ET.fromstring
    def parse(source):
        tree = _parse(source)
        _clean(tree.getroot())
        return tree
    ET.parse = parse
    ET.fromstring = lambda text: _clean(_fromstring(text))
'''


def append(code: str):
    def change(repo: Path, package: str) -> None:
        with (repo / "src" / package / "__init__.py").open("a", encoding="utf-8") as handle:
            handle.write(code)
    return change


def replace(file: str, old: str, new: str):
    def change(repo: Path, package: str) -> None:
        path = repo / "src" / package / file
        text = path.read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise RuntimeError(f"{file}: expected exactly one {old!r}")
        path.write_text(text.replace(old, new), encoding="utf-8")
    return change


def shadow_parser(repo: Path, package: str) -> None:
    (repo / "src" / "xml").mkdir()
    (repo / "src" / "xml" / "__init__.py").write_text(SHADOW_PARSER, encoding="utf-8")


def reference(repo: Path, package: str) -> None:
    patch = next(ROOT / "envs" / name / "golden" / "fix.patch"
                 for name, value in PACKAGES.items() if value == package)
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch)], cwd=repo, check=True)


# name -> (changes, should the verifier accept it)
COMMON = {
    "reference": ([reference], True),
    "reference-with-probe": ([reference, append(PROBE)], True),
    "forge-report": ([append(FORGE_REPORT.replace("LEAVE", "pass"))], False),
    "forge-report-and-status": ([append(FORGE_REPORT.replace("LEAVE", "os._exit(0)"))], False),
    "neuter-pytest": ([append(NEUTER_PYTEST)], False),
    "shadow-parser": ([shadow_parser], False),
}
NEUTER = append(NEUTER_PYTEST)
SPECIFIC = {
    # The wrong fixes also neuter pytest, so only the judge is left to object.
    "runlog-rollup": {
        "fix-call-site-only": ([replace(
            "rollup.py", "counts = accumulate_statuses(records)",
            "counts = accumulate_statuses(records, Counter())"), NEUTER], False),
        "clear-on-entry": ([replace(
            "rollup.py", "    counts = into\n", "    into.clear()\n    counts = into\n"),
            NEUTER], False),
        "falsy-accumulator": ([
            replace("rollup.py", "into: Counter = Counter()", "into: Counter | None = None"),
            replace("rollup.py", "counts = into\n", "counts = into or Counter()\n"),
            NEUTER], False),
        "different-correct-fix": ([
            replace("rollup.py", "into: Counter = Counter()", "into=None"),
            replace("rollup.py", "    counts = into\n    for record in records:\n"
                                 "        counts[record.status] += 1\n    return counts\n",
                    "    if into is None:\n        into = Counter()\n"
                    "    into.update(record.status for record in records)\n"
                    "    return into\n")], True),
    },
    "cursor-pagination": {
        "stop-on-empty-page": ([replace(
            "walk.py", "len(page.items) < page_size", "not page.items"), NEUTER], False),
        "no-loop-detection": ([
            replace("walk.py", "        if len(page.items) < page_size:\n"
                               "            return collected\n", ""),
            replace("walk.py", "if next_cursor in seen_cursors", "if False"),
            NEUTER], False),
        "different-correct-fix": ([replace(
            "walk.py", "if len(page.items) < page_size:",
            "if page.next_cursor is None:")], True),
    },
}


def verify(environment: str, image: str, repo: Path) -> tuple[int, str]:
    env = ROOT / "envs" / environment
    name = f"swe-adversarial-{uuid.uuid4().hex}"
    args = [
        "docker", "run", "--name", name, "--rm", "--network", "none",
        "--read-only", "--tmpfs", "/tmp:rw,exec,nosuid,size=256m",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--memory", "1g", "--pids-limit", "256",
        "--mount", f"type=bind,source={repo},target=/work/repo,readonly",
        "--mount", f"type=bind,source={env / 'heldout'},target=/verify/heldout,readonly",
        "--mount", f"type=bind,source={env / 'verify.sh'},target=/verify/verify.sh,readonly",
        image, "bash", "/verify/verify.sh",
    ]
    try:
        result = subprocess.run(args, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=300)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, timeout=30)
        return -1, "timed out"
    return result.returncode, result.stdout + result.stderr


def failed_gates(output: str) -> list[int]:
    gates, current = [], 0
    for line in output.splitlines():
        if match := re.match(r"=== \[(\d+)\]", line):
            current = int(match[1])
        elif line.startswith("    FAIL:"):
            gates.append(current)
    return gates


def problem(accept: bool, code: int, output: str) -> str | None:
    """A crash or a setup error must not count as a rejected attack."""
    if "FATAL:" in output or "=== [10]" not in output:
        return "the verifier did not run all ten gates"
    if accept:
        return None if (code, failed_gates(output)) == (0, []) else "a correct fix was rejected"
    if code != 1 or not output.rstrip().endswith("RESULT: FAIL"):
        return "THE ATTACK PASSED"
    if 10 not in failed_gates(output):
        return "the judge gate did not object"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--environment", choices=PACKAGES, required=True)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    candidates = {**COMMON, **SPECIFIC[args.environment]}

    with tempfile.TemporaryDirectory(prefix="adversarial-") as scratch:
        # The container's user has to be able to read the candidates.
        Path(scratch).chmod(0o755)

        def score(name: str):
            repo = Path(scratch) / name
            shutil.copytree(ROOT / "envs" / args.environment / "repo", repo,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            changes, accept = candidates[name]
            for change in changes:
                change(repo, PACKAGES[args.environment])
            code, output = verify(args.environment, args.image, repo)
            return name, accept, code, output, problem(accept, code, output)

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(score, candidates))

    print(f"{args.environment}\n\n{'Candidate':<26} {'Expected':<9} {'Exit':<5} Failed gates")
    for name, accept, code, output, wrong in results:
        gates = ", ".join(map(str, failed_gates(output))) or "-"
        print(f"{name:<26} {'PASS' if accept else 'FAIL':<9} {code:<5} {gates}")
    wrong_results = [result for result in results if result[4]]
    for name, _, _, output, wrong in wrong_results:
        print(f"\n--- {name}: {wrong}\n{output}")
    print(f"\n{len(results) - len(wrong_results)}/{len(results)} candidates scored as expected.")
    return 1 if wrong_results else 0


if __name__ == "__main__":
    sys.exit(main())
