"""The parts of undocumented-garage that need no container: which rounds are refused, what
each rule does, and the drawn windows. test_gateway_lab.py tests the budget."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ENV = Path(__file__).resolve().parents[1] / "envs/undocumented-garage"

# The services use the same module names, and unittest runs all the files in one process.
SHARED = ("rules", "server", "traffic")
others = {name: sys.modules.pop(name) for name in SHARED if name in sys.modules}
sys.path[:0] = [str(ENV / "lab"), str(ENV / "heldout")]
from garage import Clean, DOCUMENTED, Echo, Exit, Keep, Long, Rules, Size, play
from rules import RULES
import server
import traffic
del sys.path[:2]
for name in SHARED:
    del sys.modules[name]
sys.modules.update(others)

ONE = {"at": 0, "stay": 90, "kind": "car", "member": False}


def come(*vehicles):
    """Vehicles written as (at, stay), (at, stay, kind) or (at, stay, kind, member)."""
    return [dict(zip(("at", "stay", "kind", "member"), (*one, *("car", False)[len(one) - 2:]))) for one in vehicles]


def many(number, at=0, stay=100, kinds=("car", "van", "bike"), member=True):
    """Vehicles that arrive together, the kinds one after another."""
    return come(*[(at, stay, kinds[i % len(kinds)], member) for i in range(number)])


class Rounds(unittest.TestCase):
    def test_a_mistake_is_named(self):
        def one(**changes):
            return [[{**ONE, **changes}]]
        for windows in ([], [[ONE]] * 11, [[]], [[ONE] * 201], ["x"], [[1]], [[{"at": 0}]],
                        one(at=-1), one(at=1_441), one(at=True), one(at="1"), one(stay=0), one(stay=721),
                        one(stay=1.0), one(kind="bus"), one(kind=["car"]), one(member=0), one(extra=1),
                        [[{**ONE, "at": 5}, ONE]]):
            with self.subTest(windows=str(windows)[:60]):
                self.assertIsInstance(server.mistake({"windows": windows}), str)
        self.assertIsNone(server.mistake({"windows": [[ONE, ONE], [{**ONE, "stay": 720, "member": True}]]}))


class Behaviour(unittest.TestCase):
    """One small window for each rule, worked out by hand: 1 for a vehicle that is let in."""

    def check(self, rules, window, last, documented):
        """``last`` and ``documented`` say what becomes of the last vehicles."""
        got = ["".join(str(int(state)) for state in play(window, some)[0])[-len(last):] for some in (rules, DOCUMENTED)]
        self.assertEqual(got, [last, documented])

    def test_documented(self):
        # The 21st does not fit. At minute 100 all the spaces are free again.
        self.check(DOCUMENTED, many(21) + come((99, 5), (100, 5)), "1001", "1001")
        for number, level in ((1, 0), (4, 0), (5, 1), (9, 1), (10, 2), (14, 2), (15, 3), (20, 3), (25, 3)):
            self.assertEqual(play(many(number), DOCUMENTED)[1], level, number)
        self.assertEqual(play(many(20) + come((100, 5)), DOCUMENTED)[1], 0)

    def test_long(self):
        self.check(Rules(long=Long(300)), come((0, 301), (0, 300)), "01", "11")

    def test_keep(self):
        # Sixteen are inside, and four spaces are left for members.
        window = many(15) + come((0, 9, "car", False), (0, 9, "van", False), (0, 9, "van", True))
        self.check(Rules(keep=Keep(4)), window, "101", "111")

    def test_size(self):
        # Eighteen are inside. A van takes the last two spaces, and gives them back at minute 9.
        window = many(18, kinds=("car", "bike")) + come((0, 9, "van"), (0, 9, "car"), (9, 9, "car"))
        self.check(Rules(size=Size("van", 2)), window, "101", "111")
        self.check(Rules(size=Size("van", 3)), window, "011", "111")
        self.assertEqual(play(many(2, kinds=("van",)), Rules(size=Size("van", 3)))[1], 1)

    def test_exit(self):
        # All want to leave at minute 100. They get out at minutes 100, 103, 106 and so on.
        window = many(20) + come((100, 9), (100, 9), (102, 9), (103, 9), (106, 9))
        self.check(Rules(exit=Exit(3)), window, "10011", "11111")

    def test_clean(self):
        # The first leaves at minute 50, and its space is free again at minute 60.
        window = come((0, 50)) + many(19) + come((50, 5), (59, 1), (60, 9))
        self.check(Rules(clean=Clean(50, 10)), window, "001", "111")
        self.check(Rules(clean=Clean(51, 10)), window, "111", "111")

    def test_echo(self):
        # Three of four are cars, so in the period after the next one a car takes two spaces.
        rules = Rules(echo=Echo(60, 65, 2, 1))
        before = come((0, 5), (10, 5, "van"), (50, 5), (59, 5))
        later = many(18, at=120, kinds=("van", "bike"))
        self.check(rules, before + later + come((120, 9), (120, 9, "van"), (120, 9, "bike")), "100", "110")
        self.check(rules, before + later + come((120, 9, "van"), (120, 9), (120, 9, "bike")), "101", "110")
        self.check(rules, before + come((59, 5, "van")) + later + come((120, 9), (120, 9)), "11", "11")  # three of five
        self.check(rules, before[1:] + later + come((120, 9), (120, 9)), "11", "11")  # three vehicles are too few


class Windows(unittest.TestCase):
    def test_the_examples_and_groups_are_the_drawn_ones(self):
        shown, groups = traffic.draw()
        for number, window in enumerate(shown, 1):
            run = json.loads((ENV / f"repo/examples/run-{number}.json").read_text())
            parked, level = play(window, RULES)
            self.assertEqual(run, {"parked": sum(parked), "level": level, "window": window})
        self.assertEqual({name: len(windows) for name, windows in groups.items()},
                         dict.fromkeys(("long", "keep", "size", "exit", "clean", "echo"), 40))
        for windows in groups.values():  # an agent could send every one of them
            for start in range(0, 40, 10):
                self.assertIsNone(server.mistake({"windows": windows[start:start + 10]}))

    def test_sixty_windows_are_enough(self):
        run = subprocess.run([sys.executable, str(ENV / "golden/solver.py")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("left error 0", run.stdout)


if __name__ == "__main__":
    unittest.main()
