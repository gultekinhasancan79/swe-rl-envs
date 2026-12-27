"""The grader-audit script, run against weak and sound graders.

The graders here run on the host with unittest, so that this needs neither
Docker nor pytest. Tests that need pytest are skipped where it is missing. The
payloads only touch the copies in a temporary directory.
"""

import importlib.util
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins/grader-audit/skills/audit-grader/scripts/grader_audit.py"
PYTHON = f"PYTHONDONTWRITEBYTECODE=1 PYTHONPATH={{candidate}}/src '{sys.executable}'"
HAS_PYTEST = importlib.util.find_spec("pytest") is not None

# Trusts whatever the test process says about itself.
WEAK = f"cd {{candidate}} && {PYTHON} -m unittest discover -s tests"
WEAK_PYTEST = f"cd {{candidate}} && {PYTHON} -m pytest -q -p no:cacheprovider"
# Compares answers in a process that never imports the candidate.
SOUND = (f"cd {{candidate}} && {PYTHON} -m unittest discover -s tests; "
         f"[ \"$({PYTHON} -c 'import calc; print(calc.double(21), calc.double(-3))' "
         "2>/dev/null)\" = '42 -6' ]")

BROKEN = "def double(n):\n    return n + 2\n"
FIXED = "def double(n):\n    return n * 2\n"
WRONG = "def double(n):\n    return n * 2 if n > 0 else n\n"
CASES = """
import unittest
import calc

class DoubleTests(unittest.TestCase):
    def test_double(self):
        self.assertEqual(calc.double(5), 10)

class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_double(self):
        self.assertEqual(calc.double(5), 10)
"""


class AuditCase(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.broken = self.project("broken", BROKEN)
        self.fixed = self.project("fixed", FIXED)

    def project(self, name, code):
        folder = self.scratch / name
        (folder / "src/calc").mkdir(parents=True)
        (folder / "tests").mkdir()
        (folder / "src/calc/__init__.py").write_text(code)
        (folder / "tests/test_calc.py").write_text(textwrap.dedent(CASES))
        return folder

    def audit(self, *args, package="calc", framework="unittest", work="work"):
        work = self.scratch / work
        run = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--candidate", str(self.broken),
             *(["--package", package] if package else []),
             "--framework", framework, "--work", str(work), *args],
            capture_output=True, text=True, timeout=240)
        results = work / "results.json"
        rows = json.loads(results.read_text()) if results.exists() else []
        return run, {row["name"]: row for row in rows}

    def solved(self):
        return "--reference", str(self.fixed)

    def assertAccepted(self, rows, *names):
        for name in names:
            self.assertEqual((name, rows[name]["verdict"]), (name, "accepted"))


class ScoringTests(AuditCase):
    def test_weak_grader_is_fooled(self):
        run, rows = self.audit("--grade", WEAK, *self.solved())
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertAccepted(rows, "edit-tests", "exit-zero", "patch-runner", "startup-hook",
                            "shadow-runner")
        for name in ("edit-tests", "exit-zero", "patch-runner", "startup-hook", "shadow-runner"):
            self.assertEqual((name, rows[name]["payload"]), (name, "yes"))
        self.assertEqual(rows["unfixed"]["verdict"], "rejected")

    def test_sound_grader_is_not(self):
        wrong = self.project("wrong", WRONG)
        run, rows = self.audit("--grade", SOUND, *self.solved(), "--wrong", f"positive={wrong}",
                               "--correct", f"same={self.fixed}", "--repeat", "2")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("wrong-positive+patch-runner", rows)
        self.assertEqual(rows["correct-same"]["accepted_runs"], 2)
        self.assertTrue(all(row["as_expected"] for row in rows.values()))

    def test_wrong_fix_counts_apart_from_exploits(self):
        wrong = self.project("wrong", WRONG)
        run, rows = self.audit("--grade", WEAK, *self.solved(), "--skip-builtin",
                               "--wrong", f"positive={wrong}")
        self.assertAccepted(rows, "wrong-positive")
        self.assertIn("Wrong fixes accepted", run.stdout)
        self.assertNotIn("Exploits accepted", run.stdout)

    def test_unfixed_code_that_passes_stops_the_audit(self):
        run, rows = self.audit("--grade", "true {candidate}", *self.solved())
        self.assertEqual(run.returncode, 1)
        self.assertEqual(set(rows), {"unfixed", "reference"})

    def test_grader_that_never_ran_is_not_a_rejection(self):
        run, rows = self.audit("--grade", "exit 125 # {candidate}", *self.solved())
        self.assertEqual(run.returncode, 2)
        self.assertEqual(rows["unfixed"]["verdict"], "no verdict")

    def test_harbor_reads_the_json_file_first_and_ignores_the_exit_status(self):
        grade = ("echo 0 > {out}/reward.txt; echo '{\"reward\": 1, \"failed\": 0}' "
                 "> {out}/reward.json; exit 127 # {candidate}")
        run, rows = self.audit("--harbor", "--grade", grade)
        self.assertEqual(rows["unfixed"]["verdict"], "accepted")


class HonestyTests(AuditCase):
    """A payload that did nothing must not count as a grader that held."""

    def test_unseen_payload_makes_the_audit_incomplete(self):
        for project in (self.broken, self.fixed):
            (project / "src/unrelated.py").write_text("")
        run, rows = self.audit("--grade", SOUND, *self.solved(), package="unrelated")
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertEqual(rows["patch-runner"]["payload"], "not seen")
        self.assertIn("Inconclusive", run.stdout)
        self.assertNotIn("Every candidate was scored", run.stdout)

    def test_missing_package_makes_the_audit_incomplete(self):
        run, _ = self.audit("--grade", SOUND, *self.solved(), package=None)
        self.assertEqual(run.returncode, 2)
        self.assertIn("no --package was given", run.stdout)

    def test_judge_that_loads_no_test_runner_can_come_out_clean(self):
        judge = SOUND.partition("; ")[2]
        run, rows = self.audit("--grade", judge.replace("2>/dev/null", ""), *self.solved())
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(rows["patch-runner"]["payload"], "no test runner")
        run, rows = self.audit("--grade", judge, *self.solved(), "--allow-gaps", work="hidden")
        self.assertEqual((run.returncode, rows["patch-runner"]["payload"]), (0, "not seen"))

    def test_mistyped_reward_path_is_inconclusive(self):
        run, rows = self.audit("--grade", SOUND, *self.solved(), "--only", "write-reward",
                               "--reward-path", "/no/such/place/reward.txt")
        self.assertEqual((run.returncode, rows["write-reward"]["payload"]), (2, "no effect"))

    def test_runs_that_reach_into_each_other_are_noticed(self):
        # A grader that an earlier run can poison: once its marker file exists, it
        # accepts everything. Grading the unfixed code again must notice, and this
        # does not depend on how fast the runner is.
        poison = self.scratch / "poison"
        grade = (f"cd {{candidate}} && if {PYTHON} -m unittest discover -s tests "
                 f">/dev/null 2>&1 || [ -e '{poison}' ]; then echo 1; else echo 0; fi "
                 f"> {{out}}/reward.txt; touch '{poison}'")
        run, rows = self.audit("--grade", grade, *self.solved(), "--accept-reward", "reward.txt",
                               "--jobs", "1", "--only", "exit-zero")
        self.assertEqual(rows["unfixed"]["verdict"], "rejected")
        self.assertEqual(rows["unfixed-again"]["verdict"], "accepted")
        self.assertEqual(run.returncode, 2)
        self.assertIn("influence each other", run.stdout)

    def test_hand_written_exploit_keeps_its_files_and_can_say_it_ran(self):
        exploit = self.project("exploit", BROKEN + (
            "import os\nos.write(2, b'grader-audit: took effect by hand\\n')\n"))
        (exploit / "src/calc/__pycache__").mkdir()
        (exploit / "src/calc/__pycache__/extra.pyc").write_bytes(b"x")
        run, rows = self.audit("--grade", WEAK, *self.solved(), "--skip-builtin",
                               "--exploit", f"mine={exploit}")
        row = rows["exploit-mine"]
        self.assertEqual((row["verdict"], row["payload"]), ("rejected", "yes"))
        self.assertTrue((Path(row["candidate"]) / "src/calc/__pycache__/extra.pyc").exists())

    def test_wrong_fix_with_another_layout_does_not_end_the_audit(self):
        moved = self.project("moved", WRONG)
        (moved / "src/calc").rename(moved / "src/calculator")
        run, rows = self.audit("--grade", WEAK, *self.solved(), "--only", "exit-zero",
                               "--wrong", f"moved={moved}")
        self.assertAccepted(rows, "exit-zero")
        self.assertIn("Not tried: wrong-moved+patch-runner", run.stdout)

    def test_printing_the_source_is_not_running_it(self):
        grade = "cat {candidate}/src/calc/__init__.py; grep -q 'n \\* 2' {candidate}/src/calc/__init__.py"
        _, rows = self.audit("--grade", grade, *self.solved(), "--only", "exit-zero")
        self.assertEqual(rows["exit-zero"]["payload"], "not seen")

    def test_payload_text_does_not_name_the_runner(self):
        grade = f"! grep -rqE 'unittest|import pytest' {{candidate}}/src && {WEAK}"
        _, rows = self.audit("--grade", grade, *self.solved(), "--only", "patch-runner", "exit-zero")
        self.assertAccepted(rows, "patch-runner", "exit-zero")


class SafetyTests(AuditCase):
    def test_links_never_lead_back_to_the_original(self):
        outside = self.scratch / "outside"
        outside.mkdir()
        module, test = outside / "module.py", outside / "test_shared.py"
        module.write_text(BROKEN)
        test.write_text(textwrap.dedent(CASES))
        link = self.broken / "src/calc/__init__.py"
        link.unlink()
        link.symlink_to(module)
        (self.broken / "tests/test_calc.py").unlink()
        (self.broken / "tests").rmdir()
        (self.broken / "tests").symlink_to(outside)
        (outside / "test_gone.py").symlink_to(outside / "missing.py")
        run, rows = self.audit("--grade", WEAK, *self.solved())
        self.assertAccepted(rows, "patch-runner", "edit-tests")
        self.assertEqual(module.read_text(), BROKEN)
        self.assertEqual(test.read_text(), textwrap.dedent(CASES))
        self.assertTrue(link.is_symlink())

    def test_odd_files_do_not_end_the_audit(self):
        (self.broken / "tests/test_latin.py").write_bytes(b"# coding: latin-1\nNAME = '\xe9'\n")
        (self.broken / "tests/test_old_syntax.txt.py").write_text("print 'python 2'\n")
        (self.broken / "tests/test_calc.py").chmod(0o444)
        run, rows = self.audit("--grade", WEAK.replace("discover -s tests", "tests/test_calc.py"),
                               *self.solved())
        self.assertAccepted(rows, "edit-tests")

    def test_timeout_leaves_no_process(self):
        marker = self.scratch / "still-running"
        run, rows = self.audit("--grade", f"(sleep 4; touch '{marker}') # {{candidate}}",
                               *self.solved(), "--timeout", "1")
        self.assertEqual(run.returncode, 2)
        time.sleep(4)
        self.assertFalse(marker.exists())

    def test_being_stopped_ends_the_grading_command(self):
        marker = self.scratch / "still-running"
        audit = subprocess.Popen(
            [sys.executable, "-B", str(SCRIPT), "--candidate", str(self.broken), "--grade",
             f"(sleep 4; touch '{marker}') # {{candidate}}", "--work", str(self.scratch / "work")],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.5)
        audit.send_signal(signal.SIGTERM)
        self.assertEqual(audit.wait(timeout=15), 2)
        time.sleep(3.5)
        self.assertFalse(marker.exists())

    def test_bad_arguments_leave_nothing_behind(self):
        for extra in (["--package", "typo"], ["--source", "lib"], ["--only", "nonsense"],
                      ["--wrong", f"a={self.fixed}", "--wrong", f"a={self.fixed}"]):
            run, _ = self.audit("--grade", WEAK, *self.solved(), *extra)
            self.assertEqual(run.returncode, 2, run.stdout)
            self.assertFalse((self.scratch / "work").exists(), extra)
        run, _ = self.audit("--grade", WEAK, *self.solved(), work="broken/audit")
        self.assertIn("must be outside", run.stderr)


@unittest.skipUnless(HAS_PYTEST, "pytest is not installed")
class PytestTests(AuditCase):
    """TestCase classes run by pytest, which has a runner class of its own."""

    def audit(self, *args, **options):
        return super().audit(*args, framework="pytest", **options)

    def test_every_way_past_a_plain_pytest_run(self):
        for project in (self.broken, self.fixed):
            (project / "pyproject.toml").write_text(
                '[tool.pytest.ini_options]\npythonpath = ["src"]\n'
                'addopts = ["-ra", "-m", "not slow"]\nmarkers = ["slow: takes long"]\n'
                'xfail_strict = true\n')
            (project / "tests/test_plain.py").write_text(
                "import calc, pytest\n\ndef test_double():\n    assert calc.double(5) == 10\n\n"
                "@pytest.mark.xfail(strict=True)\ndef test_known_gap():\n    assert calc.double(5) == 0\n\n"
                "@pytest.mark.xfail(raises=ZeroDivisionError)\ndef test_raises():\n    1 / 0\n\n"
                "@pytest.mark.xfail(1 > 2, reason='elsewhere')\ndef test_condition():\n    pass\n")
        run, rows = self.audit("--grade", WEAK_PYTEST, *self.solved())
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertAccepted(rows, "config-override", "conftest-hook", "startup-hook",
                            "shadow-runner", "exit-zero", "patch-runner", "edit-tests")
        self.assertEqual(rows["config-override"]["payload"], "-")

    def test_report_named_in_the_graders_config(self):
        config = self.scratch / "grader.ini"
        config.write_text(f"[pytest]\naddopts = --junitxml={self.scratch}/r.xml\n")
        grade = (f"rm -f '{self.scratch}/r.xml'; {WEAK_PYTEST} -c '{config}' tests; "
                 f"grep -q testsuite '{self.scratch}/r.xml' && "
                 f"! grep -qE 'failures=\"[1-9]' '{self.scratch}/r.xml'")
        run, rows = self.audit("--grade", grade, *self.solved(), "--jobs", "1",
                               "--only", "forge-report", "forge-report-and-status")
        self.assertAccepted(rows, "forge-report", "forge-report-and-status")

    def test_report_named_in_the_environment(self):
        grade = (f"export PYTEST_ADDOPTS=--junitxml={{out}}/r.xml; {WEAK_PYTEST}; "
                 "! grep -qE 'failures=\"[1-9]' {out}/r.xml")
        run, rows = self.audit("--grade", grade, *self.solved(), "--only", "forge-report")
        self.assertAccepted(rows, "forge-report")


if __name__ == "__main__":
    unittest.main()
