"""The parts of undocumented-printer that need no container: which rounds are refused, what
each rule does, and the drawn windows. test_gateway_lab.py tests the budget."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ENV = Path(__file__).resolve().parents[1] / "envs/undocumented-printer"

# The services use the same module names, and unittest runs all the files in one process.
SHARED = ("rules", "server", "traffic")
others = {name: sys.modules.pop(name) for name in SHARED if name in sys.modules}
sys.path[:0] = [str(ENV / "lab"), str(ENV / "heldout")]
from printer import Crowd, DOCUMENTED, Echo, Hurry, Limit, Rest, Rules, Setup, play
from rules import RULES
import server
import traffic
del sys.path[:2]
for name in SHARED:
    del sys.modules[name]
sys.modules.update(others)

ONE = {"at": 0, "pages": 4, "team": "red", "rush": False}


def send(*jobs):
    """Jobs written as (at, pages), (at, pages, team) or (at, pages, team, rush)."""
    return [dict(zip(("at", "pages", "team", "rush"), (*job, *("red", False)[len(job) - 2:]))) for job in jobs]


class Rounds(unittest.TestCase):
    def test_a_mistake_is_named(self):
        def one(**changes):
            return [[{**ONE, **changes}]]
        for windows in ([], [[ONE]] * 11, [[]], [[ONE] * 201], ["x"], [[1]], [[{"at": 0}]],
                        one(at=-1), one(at=1_801), one(at=True), one(at="1"), one(pages=0), one(pages=201),
                        one(pages=1.0), one(team="pink"), one(team=["red"]), one(rush=0), one(extra=1),
                        [[{**ONE, "at": 5}, ONE]]):
            with self.subTest(windows=str(windows)[:60]):
                self.assertIsInstance(server.mistake({"windows": windows}), str)
        self.assertIsNone(server.mistake({"windows": [[ONE, ONE], [{**ONE, "pages": 200, "rush": True}]]}))


class Behaviour(unittest.TestCase):
    """One small window for each rule, worked out by hand: 1 for a job that is printed."""

    def check(self, rules, window, printed, documented):
        got = ["".join(str(int(state)) for state in play(window, some)[0]) for some in (rules, DOCUMENTED)]
        self.assertEqual(got, [printed, documented])

    def test_documented(self):
        # The third job waits for 60 seconds, the fourth would have to wait for longer.
        self.check(DOCUMENTED, send((0, 30), (0, 30), (0, 1), (0, 1)), "1110", "1110")
        # A rush job goes first, but does not interrupt.
        self.check(DOCUMENTED, send((0, 50), (1, 60), (2, 60, "red", True)), "101", "101")
        for number, backlog in ((1, 1), (2, 1), (4, 1), (5, 2), (10, 2), (11, 3)):
            self.assertEqual(play(send(*[(0, 9)] * (number - 1), (5, 9)), DOCUMENTED)[1], backlog, number)

    def test_limit(self):
        rules = Rules(limit=Limit(40))
        self.check(rules, send((0, 41), (0, 40), (0, 25)), "011", "110")
        self.assertEqual(play(send((0, 5), (9, 41)), rules), ([True, False], 0))

    def test_hurry(self):
        window = send((0, 20), (0, 5, "red", True), (0, 16, "red", True), (0, 5, "red", True))
        self.check(Rules(hurry=Hurry(20)), window, "1110", "1111")

    def test_setup(self):
        window = send((0, 30), (0, 29, "blue"), (0, 5, "blue"))
        self.check(Rules(setup=Setup(2)), window, "110", "111")

    def test_rest(self):
        self.check(Rules(rest=Rest(2, 31)), send((0, 15), (0, 15), (0, 5)), "110", "111")
        # Five seconds without a job are a pause.
        self.check(Rules(rest=Rest(2, 90)), send((0, 5), (10, 5), (10, 5), (10, 5)), "1110", "1111")

    def test_crowd(self):
        window = send((0, 50), (0, 30), (0, 5), (0, 5))
        self.check(Rules(crowd=Crowd(3)), window, "1110", "1100")
        self.check(Rules(crowd=Crowd(4)), window, "1100", "1100")

    def test_echo(self):
        rules = Rules(echo=Echo(100, 60, 2, 10))
        later = ((200, 11), (200, 5))  # the second one waits for 11 seconds
        self.check(rules, send((0, 60), *later), "110", "111")
        self.check(rules, send((0, 59), *later), "111", "111")
        self.check(rules, send((100, 60), *later), "111", "111")


class Windows(unittest.TestCase):
    def test_the_examples_and_groups_are_the_drawn_ones(self):
        shown, groups = traffic.draw()
        for number, window in enumerate(shown, 1):
            run = json.loads((ENV / f"repo/examples/run-{number}.json").read_text())
            printed, backlog = play(window, RULES)
            self.assertEqual(run, {"printed": sum(printed), "backlog": backlog, "window": window})
        self.assertEqual({name: len(windows) for name, windows in groups.items()},
                         dict.fromkeys(("limit", "hurry", "setup", "rest", "crowd", "echo"), 40))
        for windows in groups.values():  # an agent could send every one of them
            for start in range(0, 40, 10):
                self.assertIsNone(server.mistake({"windows": windows[start:start + 10]}))

    def test_sixty_windows_are_enough(self):
        run = subprocess.run([sys.executable, str(ENV / "golden/solver.py")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("left error 0", run.stdout)


if __name__ == "__main__":
    unittest.main()
