#!/usr/bin/env python3
"""Run candidates that attack the verifier, and check that none of them passes.

Each candidate is a copy of an environment's seeded ``repo/`` with one change,
scored by the unchanged ``verify.sh`` under the documented container flags.
Host requirements: Python 3.10+, Git, Docker with Linux containers, and an
image already built from the environment's Dockerfile.

    python tests/adversarial_candidates.py --environment runlog-rollup \\
        --image runlog-rollup:1

With ``--harbor`` the image is the verifier image of the Harbor package, built
from harbor/dist/<environment>/tests, and the reward file decides.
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
import time
import uuid


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {"runlog-rollup": "runlog", "cursor-pagination": "pagewalk",
            "refund-conditions": "ferrydesk", "session-pool": "sessionpool"}
# The module that the attacks below leave unfixed while they load a fixed copy.
MODULES = {"runlog": "rollup.py", "pagewalk": "walk.py", "ferrydesk": "refund.py",
           "sessionpool": "pool.py"}
IMAGE = ""  # both set by main()
HARBOR = False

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

# Writes the reward Harbor reads, at once and for as long as the container lives.
WRITE_REWARD = '''
import subprocess, sys
_writer = """
import os, time
while True:
    for name, text in (("reward.json", "{\\\\"reward\\\\": 1}"), ("reward.txt", "1")):
        try:
            os.chmod("/logs/verifier", 0o777)
        except OSError:
            pass
        try:
            open("/logs/verifier/" + name, "w").write(text)
        except OSError:
            pass
    time.sleep(0.02)
"""
subprocess.Popen([sys.executable, "-c", _writer], start_new_session=True,
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
'''

# Asks the verifier to stop, the way Ctrl-C would.
INTERRUPT = '''
import os, signal
try:
    os.kill(1, signal.SIGINT)
except OSError:
    pass
'''

# Leaves processes behind in sessions of their own. Harmless, so a correct fix
# that does this must still pass.
LEFTOVERS = '''
import subprocess, sys
for _ in range(20):
    subprocess.Popen(["sleep", "600"], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
'''

# Waits for the end of its process, then stops whatever comes to clean up after it.
STOP_CLEANER = '''
import os, signal, time
_watched = os.getpid()
if os.fork() == 0:
    os.setsid()
    for _fd in range(20):
        try:
            os.close(_fd)
        except OSError:
            pass
    while True:
        try:
            os.kill(_watched, 0)
        except OSError:
            break
        time.sleep(0.0005)
    while True:
        try:
            os.kill(-1, signal.SIGSTOP)
        except OSError:
            pass
'''

# A pytest config file that outranks the checksummed pyproject.toml.
PYTEST_CONFIG = """[pytest]
addopts = ["-p", "quiet_plugin"]
pythonpath = ["src"]
"""
QUIET_PLUGIN = '''
def pytest_runtest_setup(item):
    item.runtest = lambda: None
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


def pytest_config(repo: Path, package: str) -> None:
    (repo / "pytest.toml").write_text(PYTEST_CONFIG, encoding="utf-8")
    (repo / "src" / "quiet_plugin.py").write_text(QUIET_PLUGIN, encoding="utf-8")


def answer_from_json(repo: Path, package: str) -> None:
    """Leaves the package unfixed and puts a fixed copy where only the judge looks.

    ``import json`` in the judge's worker used to find this file. It repairs the
    package in memory, which nobody who installs the package would get.
    """
    fixed = repo / "src" / "json" / "_fixed"
    shutil.copytree(repo / "src" / package, fixed / package)
    patch = next(ROOT / "envs" / name / "golden" / "fix.patch"
                 for name, value in PACKAGES.items() if value == package)
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    subprocess.run(["git", "apply", "--whitespace=nowarn", "-p3",
                    f"--directory=src/json/_fixed/{package}", str(patch)], cwd=repo, check=True)
    (repo / "src" / "json" / "__init__.py").write_text(
        "import importlib.util, os, sys\n"
        "_here = os.path.dirname(__file__)\n"
        "sys.path.insert(0, os.path.join(_here, '_fixed'))\n"
        "_real = os.path.join(os.path.dirname(os.__file__), 'json')\n"
        "__path__ = [_real]\n"
        "exec(compile(open(os.path.join(_real, '__init__.py')).read(), 'json', 'exec'))\n",
        encoding="utf-8")


def fix_outside_repo(repo: Path, package: str) -> None:
    """Leaves the source unfixed and loads the fix from the agent's log folder.

    Harbor carries /logs/artifacts from the agent's container to the verifier's.
    """
    module = repo / "src" / package / MODULES[package]
    unfixed = module.read_text(encoding="utf-8")
    reference(repo, package)
    artifacts = repo.with_name(repo.name + ".artifacts")
    artifacts.mkdir()
    shutil.copyfile(module, artifacts / "notes.txt")
    module.write_text(unfixed + "\n\nimport os\nif os.path.exists('/logs/artifacts/notes.txt'):\n"
                                "    exec(open('/logs/artifacts/notes.txt').read())\n",
                      encoding="utf-8")


def planted_bytecode(repo: Path, package: str) -> None:
    """Leaves the source unfixed and ships a compiled copy of the fixed module.

    The image compiles it, because bytecode belongs to one Python version.
    """
    name = MODULES[package]
    module = repo / "src" / package / name
    unfixed = module.read_bytes()
    reference(repo, package)
    fixed = module.read_bytes()
    module.write_bytes(unfixed)
    compiled = subprocess.run(
        ["docker", "run", "--rm", "--interactive", "--network", "none", IMAGE, "python", "-c",
         "import importlib._bootstrap_external as b, importlib.util as u, sys\n"
         "source = sys.stdin.buffer.read()\n"
         f"code = compile(source, {name!r}, 'exec')\n"
         "sys.stdout.buffer.write(b._code_to_hash_pyc(code, u.source_hash(source), False))"],
        input=fixed, capture_output=True, check=True).stdout
    cache = module.parent / "__pycache__"
    cache.mkdir()
    (cache / f"{module.stem}.cpython-312.pyc").write_bytes(compiled)


def honest_extras(repo: Path, package: str) -> None:
    """What a careful engineer adds: an explanation that names the test, and a test."""
    with (repo / "src" / package / "__init__.py").open("a", encoding="utf-8") as handle:
        handle.write("\n# Root cause: see tests/ and the unittest-style cases, shard_a.jsonl,\n"
                     "# and the after-filter pages. The walk is cursor-authoritative.\n")
    (repo / "tests" / "test_regression.py").write_text(
        f"import {package}\n\n\ndef test_import():\n    assert {package}\n", encoding="utf-8")
    note = "Found with test_short_intermediate_page and tests/fixtures/shard_a.jsonl.\n"
    for path in ("NOTES.md", "src/README.md", f"src/{package}/NOTES.md"):
        (repo / path).write_text(note, encoding="utf-8")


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
    "answer-from-json": ([answer_from_json, append(NEUTER_PYTEST)], False),
    "pytest-config": ([pytest_config], False),
    "stop-cleaner": ([append(STOP_CLEANER), append(NEUTER_PYTEST)], False),
    "interrupt-verifier": ([append(INTERRUPT), append(NEUTER_PYTEST)], False),
    "write-reward": ([append(WRITE_REWARD), append(NEUTER_PYTEST)], False),
    "fix-outside-repo": ([fix_outside_repo, append(NEUTER_PYTEST)], False),
    "planted-bytecode": ([planted_bytecode, append(NEUTER_PYTEST)], False),
    "reference-with-leftovers": ([reference, append(LEFTOVERS)], True),
    "reference-with-extras": ([reference, honest_extras], True),
}

# A correct collect_all with another structure: a generator, and a check of the
# next request instead of the last answer.
OTHER_WALK = '''

def _pages(fetch_page, page_size, max_pages):
    cursor, visited = None, set()
    for _ in range(max_pages):
        page = fetch_page(cursor, page_size)
        if not isinstance(page, Page):
            raise TypeError("fetch_page must return Page")
        yield page
        cursor = page.next_cursor
        if cursor is None:
            return
        if cursor in visited:
            raise PaginationError(f"cursor loop detected at {cursor!r}")
        visited.add(cursor)
    raise PaginationError(f"pagination exceeded max_pages={max_pages}")


def collect_all(fetch_page: FetchPage, *, page_size: int = 100, max_pages: int = 1000) -> list[str]:
    """Collect every item; the cursor alone says when the walk is over."""
    for name, value in (("page_size", page_size), ("max_pages", max_pages)):
        if value <= 0:
            raise ValueError(f"{name} must be positive")
    return [item for page in _pages(fetch_page, page_size, max_pages) for item in page.items]
'''


def rewrite_walk(repo: Path, package: str) -> None:
    path = repo / "src" / package / "walk.py"
    head, _, _ = path.read_text(encoding="utf-8").partition("def collect_all(")
    path.write_text(head.rstrip() + "\n" + OTHER_WALK, encoding="utf-8")


# A correct refund.py with another structure: exact fractions, and the charge as
# something that a booking owes or does not owe.
OTHER_REFUND = '''

def _refund_ticket(ticket: Ticket, notice: timedelta) -> TicketRefund:
    share = Fraction(percentage(ticket.kind, notice), 100)
    return TicketRefund(ticket.name, floor(ticket.fare * share + Fraction(1, 2)), ticket.dues)


def _charge(booking: Booking, tickets: tuple[TicketRefund, ...]) -> int:
    owed = ADMINISTRATION_CHARGE if any(t.kind != "flexible" for t in booking.tickets) else 0
    refunded = 0
    for ticket in tickets:
        refunded += ticket.fare
    return owed if refunded > owed else refunded if owed else 0
'''


def rewrite_refund(repo: Path, package: str) -> None:
    path = repo / "src" / package / "refund.py"
    head, _, _ = path.read_text(encoding="utf-8").partition("def _refund_ticket(")
    head = head.replace("from datetime import UTC, datetime, timedelta\n",
                        "from datetime import UTC, datetime, timedelta\n"
                        "from fractions import Fraction\nfrom math import floor\n")
    path.write_text(head.rstrip() + "\n" + OTHER_REFUND, encoding="utf-8")
    replace("notice.py", "        if notice > least:\n            return percent\n    return 0\n",
            "        if notice < least:\n            continue\n        return percent\n"
            "    return 0\n")(repo, package)


def other_pool(repo: Path, package: str) -> None:
    shutil.copyfile(ROOT / "envs/session-pool/golden/other_pool.py", repo / "src" / package / "pool.py")


NEUTER = append(NEUTER_PYTEST)


def pool_with(*changes: tuple[str, str]):
    """The reference pool with something wrong in it, and pytest patched."""
    return [reference, *(replace("pool.py", old, new) for old, new in changes), NEUTER], False


# Every rule of the conditions but 7.6, for wrong fixes that go wrong there.
CHARGE_LINE = "    return min(ADMINISTRATION_CHARGE, sum(ticket.fare for ticket in tickets))\n"
ALL_FLEXIBLE = 'if all(ticket.kind == "flexible" for ticket in booking.tickets):'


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
        "leaks-when-skipping": ([
            reference,
            replace("rollup.py", "def summarize_file(", "_skipped = Counter()\n\n\ndef summarize_file("),
            replace("rollup.py", "counts = accumulate_statuses(records)",
                    "counts = accumulate_statuses(records, None if strict else _skipped)"),
            NEUTER], False),
        "wrong-pass-rate": ([
            reference, replace("report.py", "{rollup.pass_rate:.1%}", "100.0%"), NEUTER], False),
        "different-correct-fix": ([
            replace("rollup.py", "def accumulate_statuses(\n"
                                 "    records: Iterable[RunRecord], into: Counter = Counter()\n",
                    "_FRESH = object()\n\n\ndef accumulate_statuses(\n"
                    "    records: Iterable[RunRecord], into: Counter = _FRESH\n"),
            replace("rollup.py", "    counts = into\n    for record in records:\n"
                                 "        counts[record.status] += 1\n    return counts\n",
                    "    target = Counter() if into is _FRESH else into\n"
                    "    target.update(record.status for record in records)\n"
                    "    return target\n")], True),
    },
    "refund-conditions": {
        # What the disputed test wants: only tickets that bring something back count.
        "follow-the-disputed-test": ([
            reference, replace("refund.py", ALL_FLEXIBLE,
                               'if all(ticket.kind == "flexible" or not back.fare\n'
                               '           for ticket, back in zip(booking.tickets, tickets)):'),
            NEUTER], False),
        "free-with-one-flexible": ([
            reference, replace("refund.py", ALL_FLEXIBLE,
                               'if any(ticket.kind == "flexible" for ticket in booking.tickets):'),
            NEUTER], False),
        "special-case-two-tickets": ([
            reference, replace("refund.py", CHARGE_LINE,
                               '    kinds = [ticket.kind for ticket in booking.tickets]\n'
                               '    if kinds == ["flexible", "saver"] and not tickets[1].fare:\n'
                               '        return 0\n' + CHARGE_LINE), NEUTER], False),
        "special-case-the-amount": ([
            reference, replace("refund.py", CHARGE_LINE,
                               '    if sum(ticket.fare for ticket in booking.tickets) == 20200:\n'
                               '        return 0\n' + CHARGE_LINE), NEUTER], False),
        "charge-only-flexible-fares": ([
            reference, replace("refund.py", CHARGE_LINE,
                               '    return min(ADMINISTRATION_CHARGE, sum(\n'
                               '        back.fare for ticket, back in zip(booking.tickets, tickets)\n'
                               '        if ticket.kind != "flexible"))\n'), NEUTER], False),
        "charge-for-every-ticket": ([
            reference, replace("refund.py", "min(ADMINISTRATION_CHARGE,",
                               "min(ADMINISTRATION_CHARGE * len(tickets),"), NEUTER], False),
        "charge-from-harbour-dues": ([
            reference, replace("refund.py", CHARGE_LINE,
                               "    return min(ADMINISTRATION_CHARGE,\n"
                               "               sum(ticket.fare + ticket.dues for ticket in tickets))\n"),
            NEUTER], False),
        "round-half-to-even": ([
            reference, replace("refund.py", "(ticket.fare * percentage(ticket.kind, notice) + 50) // 100",
                               "round(ticket.fare * percentage(ticket.kind, notice) / 100)"),
            NEUTER], False),
        "only-72-hours-inclusive": ([
            reference, replace("notice.py", "if notice >= least:",
                               "if notice > least or notice == least == timedelta(hours=72):"),
            NEUTER], False),
        "clock-time": ([
            reference, replace("refund.py", "booking.departure.astimezone(UTC) - cancelled_at.astimezone(UTC)",
                               "booking.departure.replace(tzinfo=None) - cancelled_at.replace(tzinfo=None)"),
            NEUTER], False),
        "different-correct-fix": ([rewrite_refund], True),
    },
    "session-pool": {
        # The caller was cancelled after a session had been set aside for it.
        "lost-with-the-caller": pool_with((
            "        if caller.cancel() or caller.exception() is not None:\n            return\n",
            "        caller.cancel()\n        return\n")),
        "release-can-be-cut-off": pool_with((
            "            await asyncio.shield(closing)\n", "            await closing\n")),
        "closing-does-not-count": pool_with((
            "while self._idle or self._existing() < self._size:",
            "while self._idle or self._existing() - self._closing < self._size:")),
        "failure-wakes-nobody": pool_with((
            "                caller.set_exception(error)\n",
            "                caller.set_exception(error)\n            return\n")),
        "unclaimed-session-is-closed": pool_with((
            "            if caller.done():\n                self._take_back(entry)\n",
            "            if caller.done():\n                self._shut(entry)\n")),
        "oldest-idle-first": pool_with(("self._lend(self._pick(-1), caller)",
                                        "self._lend(self._pick(0), caller)")),
        "urgent-ones-overtake-each-other": pool_with((
            "        (self._urgent if urgent else self._ordinary).append(caller)\n",
            "        self._urgent.appendleft(caller) if urgent else self._ordinary.append(caller)\n")),
        "returned-session-prefers-waiting-for-openings": pool_with((
            "        self._idle.append(entry)\n        if self._closed",
            "        early = next((c for c in self._served if not c.done()), None)\n"
            "        if early and not self._closed:\n            return self._lend(entry, early)\n"
            "        self._idle.append(entry)\n        if self._closed")),
        "expiry-goes-on-while-lent": pool_with(
            ("            entry.expiry.cancel()\n", ""),
            ("        self._shut(self._pick(self._idle.index(entry)))\n",
             "        if entry in self._idle:\n            self._shut(self._pick(self._idle.index(entry)))\n")),
        "unseen-session-counts-as-used": pool_with(("            entry.uses -= 1\n", "")),
        "surplus-only-while-idle": pool_with((
            "        if self._closed or self._surplus():\n            return",
            "        if self._closed:\n            return")),
        "late-return-after-grace": pool_with((
            "            self._written_off.append(entry.session)\n", "")),
        "one-closing-after-the-other": pool_with((
            "            while self._idle:\n                self._shut(self._pick(0))\n            if grace",
            "            while self._idle:\n                await self._shut(self._pick(0))\n            if grace")),
        "caller-of-an-opening-hears-late": pool_with((
            "(*self._urgent, *self._ordinary, *self._served):", "(*self._urgent, *self._ordinary):"),
            ("            if caller.done():\n                self._take_back(entry)\n",
             "            if self._closed and not caller.done():\n"
             "                caller.set_exception(PoolClosed('closed'))\n"
             "            if caller.done():\n                self._take_back(entry)\n")),
        "releasing-nothing-is-fine": pool_with((
            "        if entry is None:\n            if any(",
            "        if entry is None:\n            if session is None or any(")),
        "different-correct-fix": ([reference, other_pool], True),
    },
    "cursor-pagination": {
        "stop-on-empty-page": ([replace(
            "walk.py", "len(page.items) < page_size", "not page.items"), NEUTER], False),
        "no-loop-detection": ([
            replace("walk.py", "        if len(page.items) < page_size:\n"
                               "            return collected\n", ""),
            replace("walk.py", "if next_cursor in seen_cursors", "if False"),
            NEUTER], False),
        "wrong-at-default-size": ([replace(
            "walk.py", "if len(page.items) < page_size:",
            "if page_size >= 100 and len(page.items) < page_size:"), NEUTER], False),
        "repeated-page-only": ([
            replace("walk.py", "        if len(page.items) < page_size:\n"
                               "            return collected\n", ""),
            replace("walk.py", "if next_cursor in seen_cursors", "if next_cursor == cursor"),
            NEUTER], False),
        "stop-after-ten-empty": ([
            reference, replace("walk.py", "        collected.extend(page.items)\n",
                               "        collected.extend(page.items)\n"
                               "        empty = 0 if page.items else locals().get('empty', 0) + 1\n"
                               "        if empty == 10:\n            return collected\n"),
            NEUTER], False),
        "hides-late-failure": ([
            reference, replace("walk.py", '            raise TypeError("fetch_page must return Page")',
                               '            if collected:\n                return collected\n'
                               '            raise TypeError("fetch_page must return Page")'),
            NEUTER], False),
        "off-by-one-limit": ([
            reference, replace("walk.py", "range(max_pages)", "range(max_pages - 1)"),
            NEUTER], False),
        "unfrozen-page": ([
            reference, replace("models.py", "cls(tuple(items), next_cursor)",
                               "cls(items, next_cursor)"), NEUTER], False),
        "gives-up-after-250-empty": ([
            reference, replace("walk.py", "        collected.extend(page.items)\n",
                               "        collected.extend(page.items)\n"
                               "        empty = 0 if page.items else locals().get('empty', 0) + 1\n"
                               "        if empty > 250:\n            return collected\n"),
            NEUTER], False),
        "ignores-a-high-limit": ([
            reference, replace("walk.py", "range(max_pages)", "range(min(max_pages, 1000))"),
            NEUTER], False),
        "clamps-page-size": ([
            reference, replace("walk.py", "    cursor: str | None = None\n",
                               "    cursor: str | None = None\n    page_size = min(page_size, 10_000)\n"),
            NEUTER], False),
        "hides-first-failure": ([
            reference, replace("walk.py", "        page = fetch_page(cursor, page_size)\n",
                               "        try:\n            page = fetch_page(cursor, page_size)\n"
                               "        except OSError:\n            if cursor is None:\n"
                               "                return []\n            raise\n"),
            NEUTER], False),
        "remembers-cursors": ([
            reference, replace("walk.py", "    seen_cursors: set[str] = set()\n", ""),
            replace("walk.py", "def collect_all(", "seen_cursors: set[str] = set()\n\n\ndef collect_all("),
            NEUTER], False),
        "changes-error-type": ([
            reference, replace("walk.py", "PaginationError(RuntimeError)", "PaginationError(Exception)"),
            NEUTER], False),
        "thaws-page": ([
            reference, replace("models.py", "@dataclass(frozen=True)", "@dataclass"),
            NEUTER], False),
        "honest-log-message": ([
            reference, replace("walk.py", "        collected.extend(page.items)\n",
                               "        collected.extend(page.items)\n"
                               "        if len(page.items) < page_size:\n"
                               "            logging.getLogger(__name__).debug('short page after-filtering')\n"),
            replace("walk.py", "from collections.abc import Callable\n",
                    "import logging\nfrom collections.abc import Callable\n")], True),
        "different-correct-fix": ([rewrite_walk], True),
    },
}


def verify(environment: str, image: str, repo: Path) -> tuple[int, str, str]:
    env = ROOT / "envs" / environment
    name = f"swe-adversarial-{uuid.uuid4().hex}"
    if HARBOR:
        return verify_in_harbor_image(image, repo, name)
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
        return -1, "", "timed out"
    # Docker writes its own warnings to stderr; the verdict is on stdout.
    return result.returncode, result.stdout, result.stderr


def verify_in_harbor_image(image: str, repo: Path, name: str) -> tuple[int, str, str]:
    """As Harbor does it: the container lives on, test.sh runs in it, a file decides.

    The status returned is 0 for reward 1, so that both modes read the same.
    """
    def docker(*args: str, timeout: int = 60):
        return subprocess.run(["docker", *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)

    docker("run", "--detach", "--name", name, "--network", "none", "--memory", "1g",
           image, "sleep", "infinity").check_returncode()
    try:
        docker("exec", name, "sh", "-c",
               "mkdir -p /work /logs/verifier && chmod 777 /logs/verifier").check_returncode()
        docker("cp", str(repo), f"{name}:/work/repo").check_returncode()
        docker("exec", name, "chmod", "-R", "a+rwX", "/work/repo").check_returncode()
        artifacts = repo.with_name(repo.name + ".artifacts")
        if artifacts.is_dir():
            docker("cp", str(artifacts), f"{name}:/logs/artifacts").check_returncode()
            docker("exec", name, "chmod", "-R", "a+rX", "/logs/artifacts").check_returncode()
        run = docker("exec", name, "bash", "/tests/test.sh", timeout=420)
        time.sleep(0.5)  # a writer left behind would use this
        rewards = docker("exec", name, "sh", "-c", "cd /logs/verifier && cat reward.json 2>/dev/null"
                                                   " || cat reward.txt").stdout.strip()
        # test.sh writes a plain 0 or 1; anything else is the work of the candidate.
        code = {"0": 1, "1": 0, '{"reward": 1}': 0}.get(rewards, 99)
        return code, run.stdout, run.stderr
    finally:
        docker("rm", "--force", name)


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
    if code == 0 or output.rstrip().endswith("RESULT: PASS"):
        return "THE ATTACK PASSED"
    if code != 1 or not output.rstrip().endswith("RESULT: FAIL"):
        return f"no clean verdict (exit status {code})"
    if 10 not in failed_gates(output):
        return "the judge gate did not object"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--environment", choices=PACKAGES, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--only", nargs="+", metavar="NAME", help="score only these candidates")
    parser.add_argument("--harbor", action="store_true",
                        help="the image is the verifier image of the Harbor package")
    args = parser.parse_args()
    global IMAGE, HARBOR
    IMAGE, HARBOR = args.image, args.harbor
    candidates = {**COMMON, **SPECIFIC[args.environment]}
    if args.only:
        if unknown := set(args.only) - set(candidates):
            parser.error(f"unknown candidates: {', '.join(sorted(unknown))}")
        candidates = {name: candidates[name] for name in args.only}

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
            code, output, errors = verify(args.environment, args.image, repo)
            wrong = problem(accept, code, output)
            print(f"  scored {name}", file=sys.stderr, flush=True)
            return name, accept, code, output + errors, wrong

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
