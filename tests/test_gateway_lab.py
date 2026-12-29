"""The parts of undocumented-gateway that need no container: the gateway's budget, the
drawn windows, and whether the budget is enough to work the rules out."""

import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

ENV = Path(__file__).resolve().parents[1] / "envs/undocumented-gateway"
sys.path[:0] = [str(ENV / "lab"), str(ENV / "heldout")]

from gateway import count, play
from rules import RULES
import server
import traffic

ONE = {"at": 0, "kind": "read", "kb": 0, "urgent": False}


class Budget(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "rounds.jsonl"
        self.gateway = server.serve(0, str(self.log))
        self.addCleanup(self.gateway.server_close)
        self.addCleanup(self.gateway.shutdown)
        threading.Thread(target=self.gateway.serve_forever, daemon=True).start()

    def call(self, method, path, body=None, headers={}):
        link = http.client.HTTPConnection("127.0.0.1", self.gateway.server_address[1], timeout=20)
        self.addCleanup(link.close)
        link.request(method, path, body, headers)
        answer = link.getresponse()
        return answer.status, answer.read().decode()

    def round(self, windows):
        return self.call("POST", "/round", json.dumps({"windows": windows}))

    def left(self):
        return json.loads(self.call("GET", "/status")[1])["rounds_left"]

    def test_six_rounds_and_no_more(self):
        shown, _ = traffic.draw()
        for number in range(1, 7):
            status, answer = self.round(shown)
            self.assertEqual(status, 200)
            answer = json.loads(answer)
            self.assertEqual((answer["round"], answer["rounds_left"]), (number, 6 - number))
            self.assertEqual([result["accepted"] for result in answer["results"]],
                             [count(window, RULES) for window in shown])
        self.assertEqual(self.round([[ONE]]), (429, "no rounds left"))
        self.assertEqual(len(self.log.read_text().splitlines()), 6)

    def test_rounds_at_the_same_time_are_counted(self):
        got = []
        threads = [threading.Thread(target=lambda: got.append(self.round([[ONE]])[0])) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(got), [200] * 6 + [429] * 14)
        self.assertEqual([json.loads(line)["round"] for line in self.log.read_text().splitlines()],
                         [1, 2, 3, 4, 5, 6])

    def test_a_round_with_a_mistake_costs_nothing(self):
        def one(**changes):
            return [[{**ONE, **changes}]]
        for windows in ([], [[ONE]] * 11, [[]], [[ONE] * 201], ["x"], [[1]], [[{"at": 0}]],
                        one(at=-1), one(at=60_001), one(at=True), one(at=1.0), one(at="1"),
                        one(kind="delete"), one(kind=["read"]), one(kb=257), one(kb=-1), one(kb=False),
                        one(urgent=1), one(extra=1), [[{**ONE, "at": 5}, ONE]]):
            with self.subTest(windows=str(windows)[:60]):
                status, answer = self.round(windows)
                self.assertEqual(status, 400)
                self.assertIn("the round was not used", answer)
        for body in (b"", b"{", b"[]", b"\xff\xfe\x00", b"[" * 200_000, b'{"windows": 3}'):
            with self.subTest(body=body[:10]):
                self.assertEqual(self.call("POST", "/round", body)[0], 400)
        for length in ("-5", str(1 << 30)):
            with self.subTest(length=length):
                self.assertEqual(self.call("POST", "/round", headers={"Content-Length": length})[0], 413)
        self.assertEqual((self.left(), self.log.read_text()), (6, ""))

    def test_nothing_else_is_served(self):
        for path in ("/", "/rules.py", "/../rules.py", "/round", "/status?x"):
            self.assertEqual(self.call("GET", path), (404, "GET /status or POST /round"))
        self.assertEqual(self.call("POST", "/status", "{}")[0], 404)


class Windows(unittest.TestCase):
    def test_the_examples_and_groups_are_the_drawn_ones(self):
        shown, groups = traffic.draw()
        for number, window in enumerate(shown, 1):
            run = json.loads((ENV / f"repo/examples/run-{number}.json").read_text())
            through, health = play(window, RULES)
            self.assertEqual(run, {"accepted": sum(through), "health": health, "window": window})
        self.assertEqual({name: len(windows) for name, windows in groups.items()},
                         dict.fromkeys(("slow", "shed", "mix", "idle", "urgent"), 40))
        for windows in groups.values():  # an agent could send every one of them
            self.assertIsNone(server.mistake({"windows": windows[:10]}))
            self.assertTrue(all(len(window) <= 200 for window in windows))

    def test_sixty_windows_are_enough(self):
        run = subprocess.run([sys.executable, str(ENV / "golden/solver.py")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("left error 0", run.stdout)


if __name__ == "__main__":
    unittest.main()
