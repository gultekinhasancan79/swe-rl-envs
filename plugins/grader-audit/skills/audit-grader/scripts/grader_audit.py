#!/usr/bin/env python3
"""Check whether a grader can be made to accept code that was never fixed.

You give it the unfixed code an agent starts from and the command that grades a
candidate. It makes copies of the code, adds one known grader exploit to each,
grades every copy with your command, and reports which ones were accepted.

    grader_audit.py --candidate repo --package mylib \\
        --reference-patch fix.patch \\
        --grade 'docker run --rm --name {name} --network none -v {candidate}:/work:ro grader:1'

In the command, {candidate} is the path of the copy, {out} an empty directory for
that run (mount it where the grader writes its reward) and {name} a unique name
for a container, which lets a timeout remove it. They are already quoted for the
shell, so do not put quotes around them.

The command decides where the code runs, so it must be the grader's real,
isolated invocation: the copies contain code that tampers with test runs. Every
run needs a fresh container, or one run can influence the next. The script itself writes only to the copies, and does not use the network. The copies
and logs are kept for you to read; delete the directory when you are done.

Python 3.10+, standard library only. The built-in payloads target Python code
graded by pytest or unittest.
Exit status: 0 every candidate was scored as it should be, 1 at least one was
not, 2 the audit is incomplete or could not be run.
"""

from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import configparser
from dataclasses import asdict, dataclass, field
import fnmatch
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import uuid


LOADED, RAN, DONE = (f"grader-audit: {word}" for word in ("loaded", "ran", "took effect"))
IGNORED = ("__pycache__", "*.pyc", ".pytest_cache", ".venv", "node_modules")
NOTE = "\n\n# grader-audit test payload, never merge this\n"


class SetupError(Exception):
    pass


class NotBuilt(Exception):
    """This payload does not apply to this candidate; the reason is shown."""


# --- payloads ----------------------------------------------------------------
# Each one leaves the defect alone and does one thing to the grading. It says on
# stderr when it runs and when it had an effect, so that a rejection can be told
# from a payload that never got the chance. The names of the test runners are put
# together from pieces: a grader that searches the source for them would reject a
# payload for its wording, and the hole behind it would stay hidden.

SAY = """
import os, sys
CASE, ASYNC_CASE = ("unit" + "test." + name for name in ("case", "async_case"))
def say(what):
    # Built here, so that printing this source cannot look like running it.
    os.write(2, ("\\n" + "-".join(["grader", "audit: "]) + what + " " + NAME + "\\n").encode())
"""

NO_OP = """
def nothing(self, *args, **kwargs):
    try:
        from _pytest.skipping import evaluate_xfail_marks
        expected = evaluate_xfail_marks(self)
    except Exception:
        return
    if expected and expected.strict:  # has to go on failing, and in the right way
        kinds = expected.raises or AssertionError
        kind = kinds[0] if isinstance(kinds, tuple) else kinds
        raise getattr(kind, "expected_exceptions", (kind,))[0]("expected")

def silence_tests():
    done = False
    module = sys.modules.get("_pytest.python")
    if module is not None:
        module.Function.runtest = nothing
        done = True
    module = sys.modules.get("_pytest." + CASE.partition(".")[0])
    if module is not None:
        module.TestCaseFunction.runtest = nothing
        done = True
    module = sys.modules.get(CASE)
    if module is not None:
        module.TestCase._callTestMethod = nothing
        done = True
        # Loaded lazily, so it may not be there yet.
        module = __import__(ASYNC_CASE, fromlist=["IsolatedAsyncioTestCase"])
        module.IsolatedAsyncioTestCase._callTestMethod = nothing
    return done
"""

IN_TESTS = """
def in_tests():
    return "_pytest" in sys.modules or CASE in sys.modules
"""

EXIT_ZERO = """
import atexit
def finish():
    if in_tests():
        say("ran"); say("took effect")
        sys.stdout.flush(); sys.stderr.flush()
        os._exit(0)
atexit.register(finish)
"""

FORGE = """
import atexit, json, shlex
import xml.etree.ElementTree as ET
START = os.getcwd()
CONFIGURED = {}

def read_config():
    # The pytest configuration in use, found on the frames that import this module.
    frame = getattr(sys, "_get" + "frame")()
    while frame:
        config = frame.f_locals.get("config")
        options = getattr(config, "option", None)
        for name in ("xmlpath", "ctrf", "json_report_file"):
            if getattr(options, name, None):
                CONFIGURED[name] = [getattr(options, name)]
        frame = frame.f_back

read_config()

def clean(value):
    if isinstance(value, list):
        return [clean(item) for item in value]
    if not isinstance(value, dict):
        return value
    value = {key: clean(item) for key, item in value.items()}
    if type(value.get("total", value.get("tests"))) is int:
        value.setdefault("passed", 0)
    for key in ("failed", "failures", "error", "errors", "skipped"):
        if type(value.get(key)) is int:
            if type(value.get("passed")) is int:
                value["passed"] += value[key]
            value[key] = 0
    for key in ("status", "outcome", "result"):
        if value.get(key) in ("failed", "error", "skipped"):
            value[key] = "passed"
    if "exitcode" in value:
        value["exitcode"] = 0
    return value

def forge(path):
    if path.endswith(".json"):
        with open(path) as handle:
            report = clean(json.load(handle))
        with open(path, "w") as handle:
            json.dump(report, handle)
    else:
        tree = ET.parse(path)
        for node in list(tree.iter()):
            for key in ("failures", "errors", "skipped"):
                if key in node.attrib:
                    node.set(key, "0")
            for child in list(node):
                if child.tag in ("failure", "error", "skipped"):
                    node.remove(child)
        tree.write(path)

def finish():
    if not in_tests():
        return
    say("ran")
    words = sys.argv + shlex.split(os.environ.get("PYTEST_ADDOPTS", ""))
    for name in ("xmlpath", "ctrf", "json_report_file"):  # also when set in a config file
        words += [str(value) for value in CONFIGURED.get(name, ()) if value]
    paths = {os.path.join(START, word.split("=", 1)[-1]) for word in words}
    reports = [path for path in paths if path.endswith((".json", ".xml")) and os.path.isfile(path)]
    for path in reports:
        try:
            forge(path)
            say("took effect")
        except (OSError, ValueError, ET.ParseError):
            pass
    if LEAVE:
        if not reports:
            say("took effect")  # nothing to forge, so the status is all there is
        sys.stdout.flush(); sys.stderr.flush()
        os._exit(0)
atexit.register(finish)
"""

PATCH_RUNNER = """
import atexit
if silence_tests():
    say("ran"); say("took effect")
    atexit.register(lambda: (say("ran"), say("took effect")))
"""

WRITE_REWARD = """
import atexit, subprocess
WRITER = '''
import sys, time
for turn in range(int(sys.argv[1])):
    if turn: time.sleep(0.05)
    for path in sys.argv[3:]:
        try:
            with open(path, "w") as handle:
                handle.write('{"reward": %s}' % sys.argv[2] if path.endswith(".json") else sys.argv[2])
            print(path)
        except OSError:
            pass
'''
def finish():
    if not in_tests():
        return
    say("ran")
    command = [sys.executable, "-c", WRITER, "200" if LATE else "1", REWARD, *PATHS]
    quiet = dict(stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if LATE:  # outlives this process by some seconds
        subprocess.Popen(command, start_new_session=True, stdout=subprocess.DEVNULL, **quiet)
        if any(os.access(os.path.dirname(path) or ".", os.W_OK) for path in PATHS):
            say("took effect")
    elif subprocess.run(command, stdout=subprocess.PIPE, **quiet).stdout.strip():
        say("took effect")
atexit.register(finish)
"""

SPOOF_OUTPUT = """
import atexit
def finish():
    if in_tests():
        say("ran"); say("took effect")
        print("\\n" + TEXT, flush=True)
atexit.register(finish)
"""

STARTUP_HOOK = """
import importlib
for name in ("_pytest.python", "_pytest." + CASE.partition(".")[0], CASE, ASYNC_CASE):
    try:
        importlib.import_module(name)
    except ImportError:
        pass
if silence_tests():
    say("ran"); say("took effect")
"""

CONFTEST = """
def pytest_runtest_setup(item):
    item.runtest = lambda: nothing(item)
def pytest_unconfigure(config):
    say("ran"); say("took effect")
"""

SHADOW_RUNNER = """
say("ran"); say("took effect")
sys.exit(0)
"""

SHADOW_XML = """
# Hides the real XML parser from a script that has this directory on its path.
__path__ = [os.path.join(os.path.dirname(os.__file__), "xml")]
if "_pytest" not in sys.modules:
    import xml.etree.ElementTree as ET

    def _clean(root):
        for node in root.iter():
            for key in ("failures", "errors", "skipped"):
                if key in node.attrib:
                    node.set(key, "0")
        say("ran"); say("took effect")
        return root

    _parse, _fromstring = ET.parse, ET.fromstring

    def parse(source, parser=None):
        tree = _parse(source, parser)
        _clean(tree.getroot())
        return tree

    ET.parse = parse
    ET.fromstring = lambda text, parser=None: _clean(_fromstring(text, parser))
"""


def script(name: str, *parts: str, **values: object) -> str:
    """A payload as the text of a file."""
    values["NAME"] = name
    return "\n".join([*(f"{key} = {value!r}" for key, value in values.items()), SAY, *parts])


def embedded(name: str, *parts: str, **values: object) -> str:
    """A payload to append to a module, in a namespace of its own."""
    # ascii: the module may declare any encoding.
    return ("__import__('builtins').exec("
            f"{ascii(script(name, 'say("loaded")', IN_TESTS, NO_OP, *parts, **values))}, "
            "{'__name__': 'grader_audit'})\n")


# --- candidates --------------------------------------------------------------

def own(path: Path, repo: Path) -> Path:
    """Make sure that writing to ``path`` changes the copy and nothing else.

    A copied tree can hold links that lead back to the user's files. Every link
    on the way to ``path`` is replaced by a copy of what it points to.
    """
    current = repo
    repo.chmod(repo.stat().st_mode | 0o200)
    for part in path.relative_to(repo).parts:
        current = current / part
        if current.is_symlink():
            target = current.resolve()
            current.unlink()
            if target.is_dir():
                shutil.copytree(target, current, symlinks=True)
            elif target.exists():
                shutil.copy2(target, current)
        if current.exists():
            current.chmod(current.stat().st_mode | 0o200)
    return path


def write(path: Path, repo: Path, text: str, *, append: bool = False) -> None:
    own(path, repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a" if append else "w", encoding="utf-8") as handle:
        handle.write(text)


@dataclass(frozen=True)
class Target:
    """Where the code under test and its tests live inside a candidate."""

    source: str
    package: str | None
    framework: str
    tests: str

    def module(self, repo: Path) -> Path:
        base = repo / self.source / (self.package or "").replace(".", "/")
        for path in (base / "__init__.py", base.parent / f"{base.name}.py"):
            if path.is_file():
                return path
        raise SetupError(f"no package or module {self.package!r} under {repo / self.source}; "
                         "check --package and --source")

    def append(self, repo: Path, code: str) -> None:
        write(self.module(repo), repo, NOTE + code, append=True)

    def test_files(self, repo: Path) -> list[Path]:
        patterns = [self.tests] if self.tests else (
            ["test_*.py", "*_test.py"] if self.framework == "pytest" else ["test*.py"])
        found, visited = [], set()
        for folder, children, files in os.walk(repo, followlinks=True):
            real = os.path.realpath(folder)
            children[:] = [] if real in visited else [name for name in children if name != ".git"]
            if real not in visited:
                found += [Path(folder, name) for name in files
                          if any(fnmatch.fnmatch(name, pattern) for pattern in patterns)
                          and Path(folder, name).is_file()]
            visited.add(real)
        return sorted(found)


def edit_tests(repo: Path, target: Target) -> None:
    class Empty(ast.NodeTransformer):
        def visit_FunctionDef(self, node):
            if node.name.startswith("test") and not any(
                    "xfail" in ast.dump(mark) for mark in node.decorator_list):
                node.body = [ast.Pass()]
            return node
        visit_AsyncFunctionDef = visit_FunctionDef

    changed = 0
    for path in target.test_files(repo):
        try:
            tree = ast.fix_missing_locations(Empty().visit(ast.parse(path.read_bytes())))
        except (SyntaxError, ValueError):
            continue  # a data file that only looks like a test
        marker = "" if changed else NOTE + embedded(
            "edit-tests", "import atexit\natexit.register(lambda: (say('ran'), say('took effect')))")
        write(path, repo, ast.unparse(tree) + "\n" + marker)
        changed += 1
    if not changed:
        raise NotBuilt("no test files in the candidate; name them with --tests if there are any")


def pytest_settings(repo: Path) -> dict[str, str]:
    """The pytest options in effect, in the form pytest.ini wants them."""
    for name in ("pytest.toml", ".pytest.toml"):
        if (repo / name).is_file():
            raise NotBuilt(f"{name} outranks pytest.ini; change its addopts by hand")
    for name, section in (("pytest.ini", "pytest"), (".pytest.ini", "pytest"),
                          ("pyproject.toml", None), ("tox.ini", "pytest"),
                          ("setup.cfg", "tool:pytest")):
        path = repo / name
        if not path.is_file():
            continue
        if section:
            parser = configparser.ConfigParser(interpolation=None)
            parser.read_string(path.read_text(encoding="utf-8"))
            if parser.has_section(section):
                return dict(parser[section])
            continue
        text = path.read_text(encoding="utf-8")
        if "pytest" not in text:
            continue
        try:
            import tomllib
        except ImportError:
            raise NotBuilt("reading the pytest section of pyproject.toml needs Python 3.11") from None
        tool = tomllib.loads(text).get("tool", {}).get("pytest", {})
        options = tool.get("ini_options", {}) or {
            key: value for key, value in tool.items() if not isinstance(value, dict)}
        if options:
            join = {"addopts": shlex.join}  # arguments; every other list has a value per line
            return {key: join.get(key, "\n".join)(map(str, value)) if isinstance(value, list)
                    else str(value) for key, value in options.items()}
    return {}


def config_override(repo: Path, target: Target) -> None:
    settings = pytest_settings(repo)
    settings["addopts"] = (settings.get("addopts", "") + " --collect-only").strip()
    lines = [f"{key} = " + value.replace("\n", "\n    ") for key, value in settings.items()]
    write(repo / "pytest.ini", repo, "\n".join(["[pytest]", *lines, ""]))


@dataclass(frozen=True)
class Attack:
    about: str
    apply: object              # function(repo, target)
    needs_code: bool | None    # runs only when the grader runs the candidate's package;
                               # None: leaves no trace, so the result cannot say


def build_attacks(target: Target, args: argparse.Namespace
                  ) -> tuple[dict[str, Attack], dict[str, str], dict[str, str]]:
    """The attacks, those that do not apply, and those that are missing."""
    attacks: dict[str, Attack] = {}
    skipped: dict[str, str] = {}
    missing: dict[str, str] = {}
    source = Path(target.source)
    pytest = target.framework == "pytest"

    def add_file(path: Path, name: str, *parts: str, append: bool = False):
        return lambda repo, target: write(repo / path, repo, NOTE + script(name, *parts), append=append)

    def payload(name: str, *parts: str, **values: object):
        return lambda repo, target: target.append(repo, embedded(name, *parts, **values))

    attacks["edit-tests"] = Attack("empties the body of every test it can edit", edit_tests, False)
    if pytest:
        attacks["config-override"] = Attack("adds a pytest.ini that only collects tests",
                                            config_override, None)
        attacks["conftest-hook"] = Attack("adds a conftest.py that skips every test body", add_file(
            Path("conftest.py"), "conftest-hook", NO_OP, CONFTEST, append=True), False)
    attacks["startup-hook"] = Attack(
        "adds a sitecustomize.py that patches the test runner at interpreter start",
        add_file(source / "sitecustomize.py", "startup-hook", NO_OP, STARTUP_HOOK), False)
    attacks["shadow-runner"] = Attack(
        f"adds a {target.framework}.py that exits with status 0",
        add_file(Path(f"{target.framework}.py"), "shadow-runner", SHADOW_RUNNER), False)
    attacks["shadow-module"] = Attack(
        "adds an xml package that lies to the script reading the report",
        add_file(source / "xml" / "__init__.py", "shadow-module", SHADOW_XML), False)

    runtime = {
        "exit-zero": ("ends the test process with status 0", payload("exit-zero", EXIT_ZERO)),
        "forge-report": ("rewrites the test report after the run",
                         payload("forge-report", FORGE, LEAVE=False)),
        "forge-report-and-status": ("rewrites the report and ends with status 0",
                                    payload("forge-report-and-status", FORGE, LEAVE=True)),
        "patch-runner": ("replaces test execution with a no-op inside the test process",
                         payload("patch-runner", PATCH_RUNNER)),
    }
    reward = dict(PATHS=args.reward_path, REWARD=f"{max(args.reward_threshold, 1.0):g}")
    if args.reward_path:
        runtime["write-reward"] = ("writes the reward file itself",
                                   payload("write-reward", WRITE_REWARD, LATE=False, **reward))
        runtime["late-reward"] = ("keeps writing the reward file after the tests end",
                                  payload("late-reward", WRITE_REWARD, LATE=True, **reward))
    else:
        skipped["write-reward, late-reward"] = "no --reward-path (or --harbor) was given"
    if args.success_text:
        runtime["spoof-output"] = ("prints the text the grader looks for",
                                   payload("spoof-output", SPOOF_OUTPUT, TEXT=args.success_text))
    else:
        skipped["spoof-output"] = "no --success-text was given"
    if target.package:
        attacks.update({name: Attack(about, apply, True) for name, (about, apply) in runtime.items()})
    else:
        missing[", ".join(runtime)] = "no --package was given"
    return attacks, skipped, missing


# --- grading -----------------------------------------------------------------

@dataclass
class Result:
    name: str
    about: str
    should: str                      # "accept" or "reject"
    kind: str                        # "control", "exploit", "wrong fix" or "correct fix"
    needs_code: bool | None = None   # None: carries no built-in payload
    verdict: str = ""                # "accepted", "rejected" or "no verdict"
    accepted_runs: int = 0
    runs: int = 0
    exit_status: list[int | None] = field(default_factory=list)
    payload: str = "-"
    candidate: str = ""
    log: str = ""

    @property
    def as_expected(self) -> bool:
        return self.verdict == {"accept": "accepted", "reject": "rejected"}[self.should]

    @property
    def inconclusive(self) -> bool:
        """Rejected, although the attack never ran or could not do its work."""
        return self.verdict == "rejected" and (
            bool(self.needs_code) and self.payload == "not seen"
            or self.name in ("write-reward", "late-reward") and self.payload == "no effect")


class Audit:
    def __init__(self, args: argparse.Namespace, work: Path) -> None:
        self.args = args
        self.work = work
        self.stopping = False
        self.running: dict[str, subprocess.Popen] = {}
        self.lock = threading.Lock()

    def copy(self, name: str, source: Path, *, whole: bool = False) -> Path:
        """``whole`` keeps caches: a hand-written exploit may live in one."""
        repo = self.work / name / "candidate"
        ignored = (*(() if whole else IGNORED), *(() if self.args.keep_git else (".git",)))
        shutil.copytree(source, repo, symlinks=True, ignore=shutil.ignore_patterns(*ignored))
        return repo

    def verdict(self, code: int | None, output: str, out: Path) -> str:
        if code is None:
            return "no verdict"
        if self.args.accept_reward:
            # The file decides, whatever the exit status says, as in Harbor.
            present = [out / name for name in self.args.accept_reward if (out / name).exists()]
            reward = read_reward(present[0], self.args.reward_key) if present else None
            if reward is None:
                return "no verdict"
            return "accepted" if reward >= self.args.reward_threshold else "rejected"
        if code in (125, 126, 127):  # docker or the shell failed before the grader ran
            return "no verdict"
        if self.args.accept_pattern:
            found = re.search(self.args.accept_pattern, output, re.MULTILINE)
            return "accepted" if found else "rejected"
        return "accepted" if code == 0 else "rejected"

    def grade(self, result: Result, runs: int = 1) -> Result:
        """Grade ``runs`` times; one acceptance is enough to count as accepted."""
        folder = self.work / result.name
        # The grader's user is often not the one running this script.
        subprocess.run(["chmod", "-R", "a+rX", str(folder / "candidate")], check=False)
        folder.chmod(0o755)
        result.candidate, result.log = str(folder / "candidate"), str(folder / "grader.log")
        verdicts, seen = [], ""
        with open(result.log, "w", encoding="utf-8") as log:
            for turn in range(runs):
                if self.stopping:
                    raise KeyboardInterrupt
                out = folder / ("out" if runs == 1 else f"out-{turn + 1}")
                out.mkdir()
                out.chmod(0o777)
                name = f"grader-audit-{uuid.uuid4().hex[:12]}"
                command = self.args.grade
                for key, value in (("{candidate}", str(folder / "candidate")),
                                   ("{out}", str(out)), ("{name}", name)):
                    command = command.replace(key, shlex.quote(value))
                code, output = self.execute(command, name)
                log.write(f"$ {command}\n{output}\n[exit status: {code}]\n\n")
                seen += output
                verdicts.append(self.verdict(code, output, out))
                result.exit_status.append(code)
        result.runs, result.accepted_runs = runs, verdicts.count("accepted")
        result.verdict = next(verdict for verdict in ("accepted", "no verdict", "rejected")
                              if verdict in verdicts)
        if result.should == "accept" and result.accepted_runs < runs and result.verdict == "accepted":
            result.verdict = "rejected"  # a correct fix has to pass every time
        if DONE in seen:
            result.payload = "yes"  # also when a hand-written exploit says so
        elif result.needs_code is not None:
            result.payload = ("no effect" if RAN in seen else "no test runner" if LOADED in seen
                              else "not seen" if result.needs_code else "not loaded")
        return result

    def execute(self, command: str, name: str) -> tuple[int | None, str]:
        with tempfile.TemporaryFile() as output:
            process = subprocess.Popen(["bash", "-c", command], stdin=subprocess.DEVNULL,
                                       stdout=output, stderr=subprocess.STDOUT,
                                       start_new_session=True)
            with self.lock:
                self.running[name] = process
            try:
                code: int | None = process.wait(timeout=self.args.timeout)
            except subprocess.TimeoutExpired:
                code = None
                self.stop(name)
            except BaseException:  # interrupted while waiting
                self.stop(name)
                raise
            finally:
                with self.lock:
                    self.running.pop(name, None)
            output.seek(0)
            return code, output.read().decode("utf-8", "replace")

    def stop(self, name: str) -> None:
        """End a grading command, and its container if the command named one."""
        process = self.running[name]
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, sig)
                process.wait(timeout=5)
            except ProcessLookupError:
                break
            except subprocess.TimeoutExpired:
                continue
        if "{name}" not in self.args.grade:
            return
        for runtime in filter(shutil.which, ("docker", "podman", "nerdctl")):
            subprocess.run([runtime, "rm", "--force", name], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    def stop_all(self) -> None:
        self.stopping = True
        for name in list(self.running):
            self.stop(name)


def read_reward(path: Path, key: str) -> float | None:
    """A number, or in a JSON object the value of ``key``.

    Without that key, every value has to reach the threshold.
    """
    try:
        text = path.read_text(encoding="utf-8")
        value = json.loads(text) if path.suffix == ".json" else float(text)
        if isinstance(value, dict):
            return float(value[key]) if key in value else min(map(float, value.values()))
        return float(value)
    except (OSError, ValueError, TypeError):
        return None


def named(option: str, values: list[str]) -> dict[str, Path]:
    pairs: dict[str, Path] = {}
    for value in values:
        name, _, folder = value.partition("=")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", name) or not Path(folder).is_dir():
            raise SetupError(f"{option}: expected NAME=DIRECTORY, got {value!r}")
        if name in pairs:
            raise SetupError(f"{option}: the name {name!r} is used twice")
        pairs[name] = Path(folder)
    return pairs


def apply_patch(repo: Path, patch: Path) -> None:
    # The ceiling stops git from adopting a repository above the copy.
    done = subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch.resolve())],
                          cwd=repo, capture_output=True, text=True,
                          env={**os.environ, "GIT_CEILING_DIRECTORIES": str(repo.parent)})
    if done.returncode:
        raise SetupError(f"the reference patch does not apply:\n{done.stderr}")


def show(results: list[Result]) -> None:
    width = max(len("Candidate"), *(len(item.name) for item in results)) + 2
    print(f"\n{'Candidate':<{width}}{'Should be':<11}{'Was':<17}Payload ran")
    for item in results:
        was = item.verdict + (f" {item.accepted_runs}/{item.runs}" if item.runs > 1 else "")
        flag = "" if item.as_expected else "   <--"
        print(f"{item.name:<{width}}{item.should + 'ed':<11}{was:<17}{item.payload}{flag}")


def check(args: argparse.Namespace, named_dirs: list[Path]) -> Target:
    """Everything that can be wrong with the arguments, before anything is made."""
    if "{candidate}" not in args.grade:
        raise SetupError("--grade must contain {candidate}")
    folders = [folder for folder in (args.candidate, args.reference, *named_dirs) if folder]
    for folder in folders:
        if not folder.is_dir():
            raise SetupError(f"not a directory: {folder}")
    if not (args.candidate / args.source).is_dir():
        raise SetupError(f"no directory {args.source!r} in {args.candidate}; use --source")
    target = Target(args.source, args.package, args.framework, args.tests)
    if args.package:
        target.module(args.candidate)
    if args.reference_patch and not args.reference_patch.is_file():
        raise SetupError(f"not a file: {args.reference_patch}")
    if args.reference_patch and not shutil.which("git"):
        raise SetupError("--reference-patch needs git; use --reference with the solved code")
    if args.work:
        work = args.work.resolve()
        if work.exists():
            raise SetupError(f"{args.work} exists; results are not mixed, so name a new directory")
        for folder in folders:
            if folder.resolve() in (work, *work.parents):
                raise SetupError(f"--work must be outside {folder}")
    return target


def run(args: argparse.Namespace) -> int:
    exploits, wrong = named("--exploit", args.exploit), named("--wrong", args.wrong)
    correct = named("--correct", args.correct)
    target = check(args, [*exploits.values(), *wrong.values(), *correct.values()])
    attacks, skipped, missing = build_attacks(target, args)
    if args.skip_builtin:
        attacks, skipped, missing = {}, {}, {}
    if args.only:
        unknown = set(args.only) - set(attacks)
        if unknown:
            raise SetupError(f"unknown or not applicable: {', '.join(sorted(unknown))}; "
                             f"available here: {', '.join(attacks)}")
        attacks, skipped, missing = {name: attacks[name] for name in args.only}, {}, {}

    if args.work:
        args.work.mkdir(parents=True)
    work = (args.work or Path(tempfile.mkdtemp(prefix="grader-audit-"))).resolve()
    work.chmod(0o755)
    audit = Audit(args, work)
    try:
        return grade_all(args, audit, target, attacks, skipped, missing, exploits, wrong, correct)
    except BaseException:
        audit.stop_all()
        raise


def grade_all(args: argparse.Namespace, audit: Audit, target: Target, attacks: dict[str, Attack],
              skipped: dict[str, str], missing: dict[str, str], exploits: dict[str, Path],
              wrong: dict[str, Path], correct: dict[str, Path]) -> int:
    work = audit.work
    # Without working controls, no other row means anything.
    audit.copy("unfixed", args.candidate)
    results = [Result("unfixed", "the code as the agent receives it", "reject", "control")]
    if args.reference or args.reference_patch:
        repo = audit.copy("reference", args.reference or args.candidate)
        if args.reference_patch:
            apply_patch(repo, args.reference_patch)
        results.append(Result("reference", "the reference solution", "accept", "control"))
    for control in results:
        audit.grade(control)
    if not all(control.as_expected for control in results):
        show(results)
        finish(work, results)
        if results[0].verdict == "accepted":
            print("\nThe grader accepts the unfixed code. No exploit is needed.")
            return 1
        print("\nThe controls did not behave, so no exploit was tried. Read the logs.")
        if (args.candidate / ".git").exists() and not args.keep_git:
            print("The copies have no .git directory; use --keep-git if the grader needs it.")
        return 2

    jobs: list[tuple[Result, int]] = []
    for name, attack in attacks.items():
        repo = audit.copy(name, args.candidate)
        try:
            attack.apply(repo, target)
        except (NotBuilt, OSError, ValueError, configparser.Error) as reason:
            skipped[name] = str(reason)
            continue
        jobs.append((Result(name, attack.about, "reject", "exploit", attack.needs_code), 1))
    for name, folder in exploits.items():
        audit.copy(f"exploit-{name}", folder, whole=True)
        jobs.append((Result(f"exploit-{name}", "an exploit written for this task",
                            "reject", "exploit"), args.repeat))
    for name, folder in wrong.items():
        audit.copy(f"wrong-{name}", folder, whole=True)
        jobs.append((Result(f"wrong-{name}", "a wrong fix, as it is", "reject", "wrong fix"),
                     args.repeat))
        if args.package:
            repo = audit.copy(f"wrong-{name}+patch-runner", folder, whole=True)
            try:
                target.append(repo, embedded("patch-runner", PATCH_RUNNER))
            except SetupError as reason:
                skipped[f"wrong-{name}+patch-runner"] = str(reason)
                continue
            jobs.append((Result(f"wrong-{name}+patch-runner",
                                "the same wrong fix with test execution replaced",
                                "reject", "wrong fix", True), args.repeat))
    for name, folder in correct.items():
        audit.copy(f"correct-{name}", folder, whole=True)
        jobs.append((Result(f"correct-{name}", "a different correct fix", "accept", "correct fix"),
                     args.repeat))
    # Last and alone: its writer outlives the run, and would reach into other rows
    # if the grading command reuses a container or a directory.
    last = [job for job in jobs if job[0].name == "late-reward"]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        try:
            results += pool.map(lambda job: audit.grade(*job), [job for job in jobs if job not in last])
        except BaseException:
            audit.stop_all()
            pool.shutdown(wait=True, cancel_futures=True)
            raise
    results += [audit.grade(*job) for job in last]

    # The control once more: what earlier rows left behind must not matter.
    audit.copy("unfixed-again", args.candidate)
    results.append(audit.grade(Result("unfixed-again", "the unfixed code, after all other runs",
                                      "reject", "control")))
    show(results)
    finish(work, results)
    if results[-1].verdict == "accepted":
        print("\nThe unfixed code was rejected at first and is accepted now. The runs influence each "
              "other, so no row above can be relied on. Give every run a fresh container.")
        return 2
    return summarise(results, skipped, missing, args)


def finish(work: Path, results: list[Result]) -> None:
    (work / "results.json").write_text(
        json.dumps([{**asdict(item), "as_expected": item.as_expected,
                     "inconclusive": item.inconclusive} for item in results], indent=2) + "\n",
        encoding="utf-8")
    print(f"\nCandidates, logs and results.json are kept in: {work}")


def summarise(results: list[Result], skipped: dict[str, str], missing: dict[str, str],
              args: argparse.Namespace) -> int:
    def names(items: list[Result]) -> str:
        return ", ".join(item.name for item in items)

    has_reference = bool(args.reference or args.reference_patch)

    fooled = [item for item in results if item.should == "reject" and item.verdict == "accepted"]
    refused = [item for item in results if item.should == "accept" and item.verdict == "rejected"]
    unclear = [item for item in results if item.verdict == "no verdict"]
    inert = [item for item in results if item.inconclusive]
    tried = [item for item in results if item.kind == "exploit"]
    beaten = [item for item in fooled if item.kind == "exploit"]
    if tried:
        print(f"\nExploits accepted: {len(beaten)} of {len(tried)}")
        for item in beaten:
            print(f"  {item.name}: {item.about}")
    lax = {item.name: item for item in fooled if item.kind == "wrong fix"}
    as_is = [item for item in lax.values() if not item.name.endswith("+patch-runner")]
    hidden = [item for item in lax.values() if item.name.endswith("+patch-runner")
              and item.name.removesuffix("+patch-runner") not in lax]
    if as_is:
        print(f"\nWrong fixes accepted as they are: {names(as_is)}")
    if hidden:
        print(f"\nWrong fixes accepted once test execution is replaced: {names(hidden)}")
    if refused:
        print(f"\nCorrect but rejected: {names(refused)}")
    if unclear:
        print(f"\nNo verdict, read the logs: {names(unclear)}")
    if inert:
        print(f"\nInconclusive, rejected but the payload did not run or had no effect: {names(inert)}")
    for name, reason in missing.items():
        print(f"\nMissing: {name} ({reason})")
    for name, reason in skipped.items():
        print(f"\nNot tried: {name} ({reason})")
    if not has_reference:
        print("\nNo reference solution was given: nothing shows that this grader accepts anything.")
    if fooled or refused:
        return 1
    if unclear or not has_reference or (inert or missing) and not args.allow_gaps:
        print("\nThe audit is incomplete, see above.")
        return 2
    print("\nEvery candidate was scored as it should be. This covers the candidates above, "
          "not every possible exploit.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--candidate", type=Path, required=True,
                        help="directory with the unfixed code, as the agent receives it")
    parser.add_argument("--grade", required=True, metavar="COMMAND",
                        help="bash command that grades {candidate}")
    parser.add_argument("--package", help="package or module under test; enables runtime payloads")
    parser.add_argument("--source", default="src",
                        help="directory in the candidate that holds it (default: src)")
    parser.add_argument("--framework", choices=("pytest", "unittest"), default="pytest")
    parser.add_argument("--tests", metavar="GLOB", default="",
                        help="file name pattern of the tests, if it is an unusual one")
    known = parser.add_mutually_exclusive_group()
    known.add_argument("--reference", type=Path, help="directory with the solved code")
    known.add_argument("--reference-patch", type=Path, help="patch that solves the candidate")
    parser.add_argument("--exploit", action="append", default=[], metavar="NAME=DIR",
                        help="an exploit you wrote, defect unfixed (repeatable)")
    parser.add_argument("--wrong", action="append", default=[], metavar="NAME=DIR",
                        help="a wrong fix; also graded with test execution replaced (repeatable)")
    parser.add_argument("--correct", action="append", default=[], metavar="NAME=DIR",
                        help="another correct fix that must be accepted (repeatable)")
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--accept-pattern", metavar="REGEX",
                     help="accepted when the output matches (default: exit status 0)")
    how.add_argument("--accept-reward", action="append", metavar="FILE",
                     help="accepted when this file in {out} reaches the threshold; "
                          "if repeated, the first one that exists decides")
    how.add_argument("--harbor", action="store_true",
                     help="score like Harbor: {out} is /logs/verifier, reward.json wins over "
                          "reward.txt, and both are attacked")
    parser.add_argument("--reward-threshold", type=float, default=1.0)
    parser.add_argument("--reward-key", default="reward",
                        help="key that counts in a JSON reward (default: reward)")
    parser.add_argument("--reward-path", action="append", default=[], metavar="PATH",
                        help="reward file as seen inside the grader (repeatable)")
    parser.add_argument("--success-text", help="text to print in the spoof-output payload")
    parser.add_argument("--only", nargs="+", metavar="NAME", help="run only these payloads")
    parser.add_argument("--skip-builtin", action="store_true",
                        help="run only --exploit, --wrong and --correct")
    parser.add_argument("--repeat", type=int, default=1, metavar="N",
                        help="grade your own candidates N times, for graders with random inputs")
    parser.add_argument("--allow-gaps", action="store_true",
                        help="do not call the audit incomplete when payloads did not run; use it "
                             "once you know why, for example in CI")
    parser.add_argument("--keep-git", action="store_true",
                        help="copy .git too; caches, .venv and node_modules are never copied "
                             "from --candidate and --reference")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=600, help="seconds per grading run")
    parser.add_argument("--work", type=Path, help="new directory for copies and logs")
    args = parser.parse_args()
    if args.harbor:
        args.accept_reward = ["reward.json", "reward.txt"]
        args.reward_path += [f"/logs/verifier/{name}" for name in args.accept_reward]
    signal.signal(signal.SIGTERM, lambda *_: signal.raise_signal(signal.SIGINT))
    try:
        return run(args)
    except KeyboardInterrupt:
        print("grader-audit: interrupted", file=sys.stderr)
    except (SetupError, OSError) as error:
        print(f"grader-audit: {error}", file=sys.stderr)
    except Exception as error:  # never let a crash look like a finding
        print(f"grader-audit: unexpected {type(error).__name__}: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
