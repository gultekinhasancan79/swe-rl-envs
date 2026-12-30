#!/usr/bin/env python3
"""Make a new task of the gateway family: other rules, other numbers, another difficulty.

    python harbor/family/make.py medium 1 2 3      # harbor/dist-family/gateway-medium-1 to -3
    harbor run -p harbor/dist-family -a oracle

``undocumented-gateway`` stays the only source. A task of the family is its package with
fewer hidden rules, or the same five with other numbers. The level says which rules there
are, and the seed draws their numbers, the judge's windows and the examples. The same
level and seed always give the same task. Needs Python 3.10+ and Git.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ENV = ROOT / "envs/undocumented-gateway"
OUT = ROOT / "harbor/dist-family"
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "harbor"), str(ENV / "golden")]

from build import build  # noqa: E402
import solver  # noqa: E402  (also puts the gateway and its windows on the path)

# From the rule that the models found most often in the first measurements to the rarest one.
ORDER = ("urgent", "idle", "slow", "shed", "mix")
LEVELS = {"easy": 2, "medium": 3, "hard": 4, "full": 5}
WORDS = {2: "two", 3: "three", 4: "four", 5: "five"}
DIFFICULTY = {"easy": "easy", "medium": "medium", "hard": "hard", "full": "hard"}

DRAW = """
import json, sys
sys.path[:0] = sys.argv[1:]
import traffic
from gateway import play
from rules import RULES
shown, groups = traffic.draw()
runs = [(window, *play(window, RULES)) for window in shown]
print(json.dumps([[[window, sum(through), health] for window, through, health in runs], groups]))
"""


def change(path: Path, *pairs: tuple[str, str]) -> None:
    """Replace text that has to be there exactly once, so that a changed source is noticed."""
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        if text.count(old) != 1:
            raise SystemExit(f"{path.name}: expected exactly one {old!r}")
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, value: object, **options: object) -> None:
    path.write_text(json.dumps(value, **options), encoding="utf-8", newline="\n")


def draw(folders: list[Path], tests: Path, names: tuple[str, ...], rng: random.Random):
    """Numbers for the rules, then the windows. Some numbers leave a rule without windows in
    which it alone matters; those are drawn again."""
    while True:
        rules = solver.Rules(**{name: rng.choice(solver.GRID[name]) for name in names})
        for folder in folders:
            (folder / "rules.py").write_text(
                '"""The setup of this task. Nothing here is ever shown to the agent."""\n\n'
                f"from gateway import Idle, Mix, Rules, Shed, Slow, Urgent\n\nRULES = {rules!r}\n",
                encoding="utf-8", newline="\n")
        run = subprocess.run([sys.executable, "-B", "-c", DRAW, str(tests / "lab"), str(tests / "heldout")],
                             capture_output=True, text=True, encoding="utf-8")
        if run.returncode == 0:
            return rules, *json.loads(run.stdout)
        if "quiet windows" not in run.stderr:
            raise SystemExit(run.stderr)


def reference(path: Path, rules: solver.Rules) -> None:
    """The reference solution with these numbers. A rule that is not there is switched off."""
    urgent, idle, slow, shed, mix = (getattr(rules, name) for name in ORDER)
    change(
        path,
        ('cost = cost // 2 if request["kb"] <= 24 else cost * 2',
         f'cost = cost * ({urgent.small_pct} if request["kb"] <= {urgent.limit_kb} '
         f"else {urgent.large_pct}) // 100"),
        ("at - last >= 4_000", f"at - last >= {idle.gap}"),
        ("min(have, 6_000)", f"min(have, {idle.units * 1000})"),
        ("(2 if slow else 8)", f"({slow.rate} if slow else 8)" if slow else "8"),
        ("slow = spent > 30_000 if slow else spent >= 80_000",
         f"slow = spent > {slow.leave * 1000} if slow else spent >= {slow.enter * 1000}" if slow else "pass"),
        ("recent[0][0] <= at - 1_000", f"recent[0][0] <= at - {shed.span if shed else 1000}"),
        ('kind == "write" and len(recent) >= 8 and dropped * 100 >= len(recent) * 40',
         f'kind == "write" and len(recent) >= {shed.rush} and '
         f"dropped * 100 >= len(recent) * {shed.dropped_pct}" if shed else "False"),
        ("            cost *= 2\n", f"            cost = cost * {mix.pct} // 100\n" if mix else "            pass\n"))
    if mix:
        change(path, ("period = at // 6_000", f"period = at // {mix.period}"),
               ("kinds.get(period - 2, Counter())", f"kinds.get(period - {mix.delay}, Counter())"),
               ("before.total() * 70", f"before.total() * {mix.share_pct}"))
    # The comments give the numbers of the shipped task.
    text = re.sub(r"\n +#[^\n]*|  +# [^\n]*", "", path.read_text(encoding="utf-8"))
    path.write_text(text, encoding="utf-8", newline="\n")


def fingerprint(task: Path) -> str:
    """Hash of what decides a result: the task text, the agent's files, the gateway, the judge.

    measured.json has it for the tasks that models were tried on, so that a change in the
    source cannot quietly turn them into other tasks.
    """
    outer = hashlib.sha256()
    for part in ("instruction.md", "environment/repo", "environment/lab", "tests/lab",
                 "tests/heldout/judge.py", "tests/heldout/traffic.py"):
        path = task / part
        for file in sorted(path.rglob("*")) if path.is_dir() else [path]:
            if file.is_file():
                content = hashlib.sha256(file.read_bytes()).hexdigest()
                outer.update(f"{file.relative_to(task).as_posix()} {content}\n".encode())
    return outer.hexdigest()


def make(level: str, seed: int, out: Path = OUT) -> Path:
    names = ORDER[:LEVELS[level]]
    number, word, slow = len(names), WORDS[len(names)], "slow" in names
    task = out / f"gateway-{level}-{seed}"
    if task.exists():
        shutil.rmtree(task)
    build("undocumented-gateway", task)
    lab, tests, repo = task / "environment/lab", task / "tests", task / "environment/repo"

    if not slow:  # nothing slows the refill, so the health number is the allowance alone
        for folder in (lab, tests / "lab"):
            change(folder / "gateway.py", ("have * 3 // CAP + (0 if slowed else 2)", "have * 3 // CAP"))
    change(tests / "heldout/traffic.py",
           ("KINDS, NAMES, count", "KINDS, count"),
           ("from rules import RULES\n", f"from rules import RULES\n\nNAMES = {names!r}\n"),
           ("SEED = 20_261_228", f"SEED = {seed}"))
    rules, shown, groups = draw([lab, tests / "lab"], tests, names, random.Random(f"{level}-{seed}"))
    digest = hashlib.sha256(json.dumps(groups).encode()).hexdigest()
    judge = tests / "heldout/judge.py"
    change(judge, (re.search(r'DIGEST = "(\w+)"', judge.read_text(encoding="utf-8"))[1], digest))
    for i, (window, through, health) in enumerate(shown, 1):
        write_json(repo / f"examples/run-{i}.json",
                   {"accepted": through, "health": health, "window": window}, indent=0)

    change(repo / "docs/GATEWAY.md",
           ("**five more things**", f"**{word} more things**"),
           ("there are five because", f"there are {word} because"),
           *([] if slow else [("from 0 (bad) to 5 (good). More than one thing\ngoes into it.",
                               "from 0 (bad) to 3 (good).")]))
    change(task / "instruction.md",
           ("leaves out five things", f"leaves out {word} things"),
           ("on 200 windows that you have not seen, in five groups of 40, one group for each of the five",
            f"on {40 * number} windows that you have not seen, in {word} groups of 40, "
            f"one group for each of the {word}"),
           ("every one of the five groups", f"every one of the {word} groups"),
           ("All 200 windows together", f"All {40 * number} windows together"),
           ("each of the five rules", f"each of the {word} rules"))
    config = task / "task.toml"
    text = config.read_text(encoding="utf-8")
    text = re.sub(r'^difficulty = .*$', f'difficulty = "{DIFFICULTY[level]}"', text, flags=re.MULTILINE)
    text = re.sub(r'^difficulty_note = .*$', 'difficulty_note = "One of a family of generated tasks. '
                  'The results by level are in harbor/family/README.md of the source."', text, flags=re.MULTILINE)
    config.write_text(text, encoding="utf-8", newline="\n")
    change(config, ('gultekinhasancan79/undocumented-gateway"', f'gultekinhasancan79/{task.name}"'),
           ("Find five undocumented rules", f"Find {word} undocumented rules"))
    reference(task / "solution/files/predict.py", rules)
    shutil.copyfile(HERE / "README.md", task / "README.md")
    return task


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("level", choices=LEVELS)
    parser.add_argument("seed", type=int, nargs="+")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    for seed in args.seed:
        print(make(args.level, seed, args.out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
