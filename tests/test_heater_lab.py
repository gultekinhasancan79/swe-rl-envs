"""The parts of undocumented-heater that need no container: which rounds are refused, what
each rule does, and the drawn windows. test_gateway_lab.py tests the budget."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ENV = Path(__file__).resolve().parents[1] / "envs/undocumented-heater"

# The services use the same module names, and unittest runs all the files in one process.
SHARED = ("rules", "server", "traffic")
others = {name: sys.modules.pop(name) for name in SHARED if name in sys.modules}
sys.path[:0] = [str(ENV / "lab"), str(ENV / "heldout")]
from heater import DOCUMENTED, Door, Drop, Rules, Run, Spike, Tired, Wary, play
from rules import RULES
import server
import traffic
del sys.path[:2]
for name in SHARED:
    del sys.modules[name]
sys.modules.update(others)

ONE = {"at": 0, "temp": 195, "door": False}


def read(*readings):
    """Readings written as (at, temp) or (at, temp, door)."""
    return [dict(zip(("at", "temp", "door"), (*reading, False)[:3])) for reading in readings]


class Rounds(unittest.TestCase):
    def test_a_mistake_is_named(self):
        def one(**changes):
            return [[{**ONE, **changes}]]
        for windows in ([], [[ONE]] * 11, [[]], [[ONE] * 201], ["x"], [[1]], [[{"at": 0}]],
                        one(at=-1), one(at=7_201), one(at=True), one(at="1"), one(temp=-201), one(temp=601),
                        one(temp=19.5), one(temp=None), one(door=0), one(door="open"), one(extra=1),
                        [[{**ONE, "at": 5}, ONE]]):
            with self.subTest(windows=str(windows)[:60]):
                self.assertIsInstance(server.mistake({"windows": windows}), str)
        self.assertIsNone(server.mistake({"windows": [[ONE, ONE], [{**ONE, "temp": -200, "door": True}]]}))


class Behaviour(unittest.TestCase):
    """One small window for each rule, worked out by hand: 1 for a reading with the heater on."""

    def check(self, rules, window, on, documented):
        got = ["".join(str(int(state)) for state in play(window, some)[0]) for some in (rules, DOCUMENTED)]
        self.assertEqual(got, [on, documented])

    def test_documented(self):
        window = read((0, 190), (1, 189), (2, 200), (3, 210), (4, 211), (5, 190), (6, 189))
        self.check(DOCUMENTED, window, "0111001", "0111001")
        self.assertEqual((play(window, DOCUMENTED)[1], play(window[:-1], DOCUMENTED)[1]), (1, 0))

    def test_door(self):
        rules = Rules(door=Door(60))
        window = read((0, 180), (10, 180, True), (69, 180, True), (70, 180, True), (80, 180), (90, 180, True))
        self.check(rules, window, "111011", "111111")

    def test_run(self):
        rules = Rules(run=Run(120))
        self.check(rules, read((0, 189), (60, 215), (119, 215), (120, 215), (130, 189)), "11101", "10001")

    def test_drop(self):
        rules = Rules(drop=Drop(10, 60))
        self.check(rules, read((0, 205), (60, 195), (70, 200)), "011", "000")
        self.check(rules, read((0, 205), (61, 195), (70, 190)), "000", "000")

    def test_spike(self):
        rules = Rules(spike=Spike(30))
        self.check(rules, read((0, 195), (1, 165), (2, 195)), "000", "011")
        self.check(rules, read((0, 195), (1, 165), (2, 166), (3, 195), (4, 195)), "00111", "01111")

    def test_tired(self):
        rules = Rules(tired=Tired(100, 50, 2, 12))
        on = [(at, 189) for at in (0, 10, 20, 30, 40)]  # all of the first period
        self.check(rules, read(*on, (150, 200), (200, 198), (201, 199), (301, 189), (302, 199)),
                   "1111111011", "1111111111")
        self.check(rules, read(*on[1:], (150, 200), (201, 199)), "111111", "111111")  # too few readings

    def test_wary(self):
        rules = Rules(wary=Wary(10, 12))
        self.check(rules, read((0, 189), (1, 221), (2, 178), (3, 177), (4, 220), (5, 189)), "100101", "101101")
        self.check(rules, read((0, 189), (1, 211), (2, 221), (3, 189), (4, 177)), "10001", "10011")
        self.check(rules, read((0, 221), (1, 189), (2, 177)), "001", "011")


class Windows(unittest.TestCase):
    def test_the_examples_and_groups_are_the_drawn_ones(self):
        shown, groups = traffic.draw()
        for number, window in enumerate(shown, 1):
            run = json.loads((ENV / f"repo/examples/run-{number}.json").read_text())
            on, last = play(window, RULES)
            self.assertEqual(run, {"on": sum(on), "last": last, "window": window})
        self.assertEqual({name: len(windows) for name, windows in groups.items()},
                         dict.fromkeys(("door", "run", "drop", "spike", "tired", "wary"), 40))
        for windows in groups.values():  # an agent could send every one of them
            for start in range(0, 40, 10):
                self.assertIsNone(server.mistake({"windows": windows[start:start + 10]}))

    def test_sixty_windows_are_enough(self):
        run = subprocess.run([sys.executable, str(ENV / "golden/solver.py")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("left error 0", run.stdout)


if __name__ == "__main__":
    unittest.main()
