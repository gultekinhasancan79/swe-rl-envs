#!/usr/bin/env python3
"""Make new tasks of a family: other rules, other numbers, another difficulty.

    python harbor/family/make.py gateway medium 1 2 3     # harbor/dist-family/gateway-medium-1 to -3
    python harbor/family/make.py cache hard 1
    harbor run -p harbor/dist-family -a oracle

``undocumented-gateway``, ``undocumented-cache``, ``undocumented-heater``, ``undocumented-printer``
and ``undocumented-garage`` stay the only sources. A task of a family
is such a package with fewer hidden rules, or as many with other numbers. The level says
which rules there are, and the seed draws their numbers, the judge's windows and the examples.
The same family, level and seed always give the same task. Needs Python 3.10+ and Git.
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
OUT = ROOT / "harbor/dist-family"
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "harbor")]

from build import build  # noqa: E402

# From the rule that the models found most often in the first measurements to the rarest one.
ORDER = {
    "gateway": ("urgent", "idle", "slow", "shed", "mix"),
    "cache": ("large", "expire", "share", "loyal", "flip", "echo"),
    "heater": ("door", "run", "drop", "spike", "tired", "wary"),
    "printer": ("limit", "hurry", "setup", "rest", "crowd", "echo"),
    "garage": ("long", "size", "keep", "exit", "clean", "echo"),
}
# What the service says about a window: a count, and a second number.
FIELDS = {"gateway": ("accepted", "health"), "cache": ("hits", "fill"), "heater": ("on", "last"),
          "printer": ("printed", "backlog"), "garage": ("parked", "level")}
LEVELS = {"easy": 2, "medium": 3, "hard": 4, "full": 5, "extreme": 6}  # how many rules
WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}

DRAW = """
import json, sys
sys.path[:0] = sys.argv[2:]
from importlib import import_module
import traffic
from rules import RULES
play = import_module(sys.argv[1]).play
shown, groups = traffic.draw()
runs = [(window, *play(window, RULES)) for window in shown]
print(json.dumps([[[window, sum(counted), state] for window, counted, state in runs], groups]))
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


def heater_reference(path: Path, rules) -> None:
    door, run, drop, spike, tired, wary = (getattr(rules, name) for name in ORDER["heater"])
    change(
        path,
        ("opened is not None and at - opened >= 60", f"opened is not None and at - opened >= {door.s}"),
        ("at - started < 240", f"at - started < {run.s}"),
        ("if abs(temp - believed) >= 40 and (doubted is None or abs(temp - doubted) >= 40)",
         f"if abs(temp - believed) >= {spike.tenths} and (doubted is None or abs(temp - doubted) >= {spike.tenths})"
         if spike else "if False"),
        ("any(at - then <= 90 and warmer - temp >= 10 for then, warmer in counted)",
         f"any(at - then <= {drop.s} and warmer - temp >= {drop.tenths} for then, warmer in counted)"
         if drop else "False"),
        ("len(before) >= 5 and sum(before) * 100 >= len(before) * 60",
         f"len(before) >= 5 and sum(before) * 100 >= len(before) * {tired.pct}" if tired else "False"),
        ("hottest > 210 + 3", f"hottest > 210 + {wary.over}" if wary else "False"),
        ("190 - 16 if cautious", f"190 - {wary.under if wary else 0} if cautious"))
    if tired:
        change(path, ("210 - 12 if weary", f"210 - {tired.tenths} if weary"),
               ("periods.get(at // 900 - 2, [])", f"periods.get(at // {tired.period} - {tired.delay}, [])"),
               ("periods.setdefault(at // 900, [])", f"periods.setdefault(at // {tired.period}, [])"))


def printer_reference(path: Path, rules) -> None:
    limit, hurry, setup, rest, crowd, echo = (getattr(rules, name) for name in ORDER["printer"])
    change(
        path,
        ('job["pages"] <= 40:', f'job["pages"] <= {limit.pages}:'),
        ("(min(longest, 20) if", f"(min(longest, {hurry.s}) if"),
        ("free += 5\n", f"free += {setup.s}\n" if setup else "pass\n"),
        ("if in_a_row >= 18:", f"if in_a_row >= {rest.jobs}:" if rest else "if False:"),
        ("free += 20\n", f"free += {rest.s if rest else 0}\n"),
        ("if len(line) > 4 else", f"if len(line) > {crowd.more} else" if crowd else "if False else"),
        ("begun.get(free // 120 - 2, 0) * 100 >= 120 * 75",
         f"begun.get(free // {echo.period} - {echo.delay}, 0) * 100 >= {echo.period * echo.pct}"
         if echo else "False"),
        ("longest = 30 if tight else 60", f"longest = {echo.s if echo else 60} if tight else 60"))
    if echo:
        change(path, ("begun[free // 120] = begun.get(free // 120, 0)",
                      f"begun[free // {echo.period}] = begun.get(free // {echo.period}, 0)"))


def garage_reference(path: Path, rules) -> None:
    long, size, keep, exit, clean, echo = (getattr(rules, name) for name in ORDER["garage"])
    change(
        path,
        ("stay > 300:", f"stay > {long.min}:"),
        ('vehicle["member"] else 4)', f'vehicle["member"] else {keep.spaces if keep else 0})'),
        ('2 if kind == "van" else 1', f'{size.spaces} if kind == "{size.kind}" else 1'),
        ("gone + 2) <= at", f"gone + {exit.min if exit else 0}) <= at"),
        ("max(wants, gone + 2)", f"max(wants, gone + {exit.min if exit else 0})"),
        ("if stayed >= 150:", f"if stayed >= {clean.stay}:" if clean else "if False:"),
        ("gone + 20, spaces", f"gone + {clean.min if clean else 0}, spaces"),
        ("entered.get(at // 90 - 2, [])", f"entered.get(at // {echo.period} - {echo.delay}, [])" if echo else "[]"),
        ("len(before) * 70:", f"len(before) * {echo.pct if echo else 0}:"),
        ("needs += 1\n", f"needs += {echo.more if echo else 0}\n"),
        ("entered.setdefault(at // 90,", f"entered.setdefault(at // {echo.period if echo else 90},"))


def load_solver(family: str):
    """The solver of the environment. It also puts the service and its windows on the path."""
    sys.path[:0] = [str(ROOT / f"envs/undocumented-{family}/golden")]
    import solver
    return solver


def draw(family: str, solver, folders: list[Path], tests: Path, names: tuple[str, ...], rng: random.Random):
    """Numbers for the rules, then the windows. Some numbers leave a rule without windows in
    which it alone matters; those are drawn again."""
    while True:
        rules = solver.Rules(**{name: rng.choice(solver.GRID[name]) for name in names})
        kinds = ", ".join(sorted(["Rules", *(name.capitalize() for name in ORDER[family])]))
        for folder in folders:
            (folder / "rules.py").write_text(
                '"""The setup of this task. Nothing here is ever shown to the agent."""\n\n'
                f"from {family} import {kinds}\n\nRULES = {rules!r}\n",
                encoding="utf-8", newline="\n")
        run = subprocess.run([sys.executable, "-B", "-c", DRAW, family, str(tests / "lab"), str(tests / "heldout")],
                             capture_output=True, text=True, encoding="utf-8")
        if run.returncode == 0:
            return rules, *json.loads(run.stdout)
        if "quiet windows" not in run.stderr:
            raise SystemExit(run.stderr)


def gateway_reference(path: Path, rules) -> None:
    """The reference solution with these numbers. A rule that is not there is switched off."""
    urgent, idle, slow, shed, mix = (getattr(rules, name) for name in ORDER["gateway"])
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


def cache_reference(path: Path, rules) -> None:
    large, expire, share, loyal, flip, echo = (getattr(rules, name) for name in ORDER["cache"])
    change(
        path,
        ('at - item["stored"] < 12_000', f'at - item["stored"] < {expire.ms}'),
        ("kb > 12:", f"kb > {large.kb}:"),
        ("+ kb > 44", f"+ kb > {64 * share.pct // 100 if share else 'ROOM'}"),
        ('item["hits"] < 3 or at - item["asked"] >= 10_000',
         f'item["hits"] < {loyal.hits} or at - item["asked"] >= {loyal.rest}' if loyal else "True"),
        ("last = was_hit[-15:]", f"last = was_hit[-{flip.last if flip else 1}:]"),
        ("len(last) == 15 and sum(last) * 100 < 15 * 30",
         f"len(last) == {flip.last} and sum(last) * 100 < {flip.last * flip.pct}" if flip else "False"),
        ("before.total() >= 8 and before[client] * 100 >= before.total() * 70",
         f"before.total() >= 8 and before[client] * 100 >= before.total() * {echo.share_pct}" if echo else "False"))
    if echo:
        change(path, ("at // 5_000", f"at // {echo.period}"),
               ("asked.get(period - 2,", f"asked.get(period - {echo.delay},"))


def fingerprint(task: Path) -> str:
    """Hash of what decides a result: the task text, the agent's files, the service, the judge.

    measured.json has it for the tasks that models were tried on, so that a change in the
    source cannot quietly turn them into other tasks.
    """
    outer = hashlib.sha256()
    for part in ("instruction.md", "environment/repo", "environment/lab", "tests/lab",
                 "tests/heldout/judge.py", "tests/heldout/traffic.py"):
        path = task / part
        # Not in the order of the paths themselves: Windows sorts those without regard to case.
        for file in sorted(path.rglob("*"), key=lambda file: file.as_posix()) if path.is_dir() else [path]:
            if file.is_file():
                content = hashlib.sha256(file.read_bytes()).hexdigest()
                outer.update(f"{file.relative_to(task).as_posix()} {content}\n".encode())
    return outer.hexdigest()


def make(family: str, level: str, seed: int, out: Path = OUT) -> Path:
    solver, names = load_solver(family), ORDER[family][:LEVELS[level]]
    if len(names) < LEVELS[level]:
        raise SystemExit(f"the {family} family has only {len(names)} rules")
    number, word = len(names), WORDS[len(names)]
    before = WORDS[len(ORDER[family])]  # as the shipped task says it
    task = out / f"{family}-{level}-{seed}"
    if task.exists():
        shutil.rmtree(task)
    build(f"undocumented-{family}", task)
    lab, tests, repo = task / "environment/lab", task / "tests", task / "environment/repo"

    if family == "gateway" and "slow" not in names:
        # Nothing slows the refill, so the health number is the allowance alone.
        for folder in (lab, tests / "lab"):
            change(folder / "gateway.py", ("have * 3 // CAP + (0 if slowed else 2)", "have * 3 // CAP"))
        change(repo / "docs/GATEWAY.md", ("from 0 (bad) to 5 (good). More than one thing\ngoes into it.",
                                          "from 0 (bad) to 3 (good)."))
    shipped = f"SEED = {solver.traffic.SEED:_}"
    change(tests / "heldout/traffic.py",
           ("NAMES, count", "count"),
           ("from rules import RULES\n", f"from rules import RULES\n\nNAMES = {names!r}\n"),
           (shipped, f"SEED = {seed}"))
    # The gateway family was there first, and its tasks were measured under these seeds.
    rng = random.Random(f"{level}-{seed}" if family == "gateway" else f"{family}-{level}-{seed}")
    rules, shown, groups = draw(family, solver, [lab, tests / "lab"], tests, names, rng)
    digest = hashlib.sha256(json.dumps(groups).encode()).hexdigest()
    judge = tests / "heldout/judge.py"
    change(judge, (re.search(r'DIGEST = "(\w+)"', judge.read_text(encoding="utf-8"))[1], digest))
    first, second = FIELDS[family]
    if family != "gateway":
        write_json(tests / "heldout/windows.json", groups)
    for i, (window, counted, state) in enumerate(shown, 1):
        write_json(repo / f"examples/run-{i}.json",
                   {first: counted, second: state, "window": window}, indent=0)

    change(repo / f"docs/{family.upper()}.md",
           (f"**{before} more things**", f"**{word} more things**"),
           (f"there are {before} because", f"there are {word} because"))
    change(task / "instruction.md",
           (f"leaves out {before} things", f"leaves out {word} things"),
           (f"on {40 * len(ORDER[family])} windows that you have not seen, in {before} groups of 40, "
            f"one group for each of the {before}",
            f"on {40 * number} windows that you have not seen, in {word} groups of 40, "
            f"one group for each of the {word}"),
           (f"every one of the {before} groups", f"every one of the {word} groups"),
           (f"All {40 * len(ORDER[family])} windows together", f"All {40 * number} windows together"),
           (f"each of the {before} rules", f"each of the {word} rules"))
    config = task / "task.toml"
    text = config.read_text(encoding="utf-8")
    text = re.sub(r'^difficulty = .*$', f'difficulty = "{level if number < 5 else "hard"}"', text, flags=re.MULTILINE)
    text = re.sub(r'^difficulty_note = .*$', 'difficulty_note = "One of a family of generated tasks. '
                  'The results by level are in harbor/family/README.md of the source."', text, flags=re.MULTILINE)
    config.write_text(text, encoding="utf-8", newline="\n")
    change(config, (f'gultekinhasancan79/undocumented-{family}"', f'gultekinhasancan79/{task.name}"'),
           (f"Find {before} undocumented rules", f"Find {word} undocumented rules"))
    solution = task / "solution/files/predict.py"
    {"gateway": gateway_reference, "cache": cache_reference, "heater": heater_reference,
     "printer": printer_reference, "garage": garage_reference}[family](solution, rules)
    # The comments give the numbers of the shipped task.
    text = re.sub(r"\n +#[^\n]*|  +# [^\n]*", "", solution.read_text(encoding="utf-8"))
    solution.write_text(text, encoding="utf-8", newline="\n")
    shutil.copyfile(HERE / "README.md", task / "README.md")
    return task


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("family", choices=ORDER)
    parser.add_argument("level", choices=LEVELS)
    parser.add_argument("seed", type=int, nargs="+")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    for seed in args.seed:
        print(make(args.family, args.level, seed, args.out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
