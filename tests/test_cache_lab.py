"""The parts of undocumented-cache that need no container: which rounds are refused, what
comes back, and the drawn windows. The budget itself is the code of undocumented-gateway,
which test_gateway_lab.py tests."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ENV = Path(__file__).resolve().parents[1] / "envs/undocumented-cache"

# The two services use the same module names, and unittest runs both files in one process.
SHARED = ("rules", "server", "traffic")
others = {name: sys.modules.pop(name) for name in SHARED if name in sys.modules}
sys.path[:0] = [str(ENV / "lab"), str(ENV / "heldout")]
from cache import DOCUMENTED, Echo, Expire, Flip, Large, Loyal, Rules, Share, count, play
from rules import RULES
import server
import traffic
del sys.path[:2]
for name in SHARED:
    del sys.modules[name]
sys.modules.update(others)

ONE = {"at": 0, "key": 1, "kb": 4, "client": "web"}


def ask(*requests):
    """Requests written as (at, key, kb) or (at, key, kb, client)."""
    return [dict(zip(("at", "key", "kb", "client"), (*request, "web")[:4])) for request in requests]


class Rounds(unittest.TestCase):
    def test_a_mistake_is_named(self):
        def one(**changes):
            return [[{**ONE, **changes}]]
        for windows in ([], [[ONE]] * 11, [[]], [[ONE] * 201], ["x"], [[1]], [[{"at": 0}]],
                        one(at=-1), one(at=60_001), one(at=True), one(at="1"), one(key=-1), one(key=10_000),
                        one(key="a"), one(key=[1]), one(kb=0), one(kb=129), one(kb=4.0), one(client="tv"),
                        one(client=["web"]), one(extra=1), [[{**ONE, "at": 5}, ONE]],
                        [[ONE, {**ONE, "kb": 5}]], [[ONE, {**ONE, "client": "app"}]]):
            with self.subTest(windows=str(windows)[:60]):
                self.assertIsInstance(server.mistake({"windows": windows}), str)
        # The same object may be another one in the next window.
        self.assertIsNone(server.mistake({"windows": [[ONE, ONE], [{**ONE, "kb": 5}]]}))


class Behaviour(unittest.TestCase):
    """One small window for each rule, worked out by hand."""

    def check(self, rules, window, hits, documented):
        self.assertEqual((count(window, rules), count(window, DOCUMENTED)), (hits, documented))

    def test_large(self):
        rules = Rules(large=Large(12))
        self.check(rules, ask((0, 1, 12), (1, 1, 12), (2, 2, 13), (3, 2, 13)), 1, 2)

    def test_expire(self):
        rules = Rules(expire=Expire(5_000))
        self.check(rules, ask((0, 1, 4), (4_000, 1, 4), (4_999, 1, 4), (5_000, 1, 4)), 2, 3)

    def test_share(self):
        rules = Rules(share=Share(50))  # 32 KB, so the third object of web pushes out the first
        self.check(rules, ask((0, 1, 16), (1, 2, 16), (2, 9, 16, "app"), (3, 3, 16), (4, 1, 16), (5, 9, 16, "app")), 1, 2)

    def test_loyal(self):
        rules = Rules(loyal=Loyal(1, 4_000))
        full = ask((0, 1, 32), (1, 1, 32), (2, 2, 32), (3, 3, 32))
        self.check(rules, full + ask((4, 1, 32)), 2, 1)
        self.check(rules, ask((0, 1, 32), (1, 1, 32), (2, 2, 32), (4_001, 3, 32), (4_002, 1, 32)), 1, 1)

    def test_flip(self):
        rules = Rules(flip=Flip(2, 50))
        # Both requests before the third object missed, so the second one goes and the first stays.
        self.check(rules, ask((0, 1, 32), (1, 2, 32), (2, 3, 32), (3, 1, 32)), 1, 0)
        # Here one of the two was a hit, and the one that was asked for least recently goes.
        self.check(rules, ask((0, 1, 32), (1, 2, 32), (2, 1, 32), (3, 3, 32), (4, 1, 32)), 2, 2)

    def test_echo(self):
        rules = Rules(echo=Echo(1_000, 100, 2))
        busy = ask(*((at, 1, 4) for at in range(8)))  # seven hits, all from web
        self.check(rules, busy + ask((2_000, 2, 4), (2_001, 2, 4)), 7, 8)
        self.check(rules, busy + ask((2_000, 2, 4, "app"), (2_001, 2, 4, "app")), 8, 8)
        self.check(rules, busy + ask((1_000, 2, 4), (1_001, 2, 4), (3_000, 3, 4), (3_001, 3, 4)), 9, 9)
        self.check(rules, busy[1:] + ask((2_000, 2, 4), (2_001, 2, 4)), 7, 7)  # too few requests


class Windows(unittest.TestCase):
    def test_the_examples_and_groups_are_the_drawn_ones(self):
        shown, groups = traffic.draw()
        for number, window in enumerate(shown, 1):
            run = json.loads((ENV / f"repo/examples/run-{number}.json").read_text())
            hits, fill = play(window, RULES)
            self.assertEqual(run, {"hits": sum(hits), "fill": fill, "window": window})
        self.assertEqual({name: len(windows) for name, windows in groups.items()},
                         dict.fromkeys(("large", "expire", "share", "loyal", "flip", "echo"), 40))
        for windows in groups.values():  # an agent could send every one of them
            for start in range(0, 40, 10):
                self.assertIsNone(server.mistake({"windows": windows[start:start + 10]}))

    def test_sixty_windows_are_enough(self):
        run = subprocess.run([sys.executable, str(ENV / "golden/solver.py")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("left error 0", run.stdout)


if __name__ == "__main__":
    unittest.main()
