"""The cache as the agent meets it: six rounds of up to ten windows, over HTTP.

The results of a round come back only when the whole round has been accepted. Every
round is written to LOG, which the verifier reads: the agent cannot reach that file.
"""

from __future__ import annotations

import http.server
import json
import os
import threading
import time

from cache import CLIENTS, play
from rules import RULES

ROUNDS, WINDOWS, REQUESTS, END = 6, 10, 200, 60_000
MOST_BYTES = 1 << 20  # a full round with generous white space is well below that
MINUTES = 120  # what the agent is told; its timeout is a little longer
LOG = os.environ.get("LAB_LOG", "/lablog/rounds.jsonl")


def whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def mistake(body: object) -> str | None:
    """What is wrong with a round, or None."""
    if not isinstance(body, dict) or not isinstance(body.get("windows"), list):
        return 'expected {"windows": [...]}'
    if not 1 <= len(body["windows"]) <= WINDOWS:
        return f"a round holds 1 to {WINDOWS} windows"
    for i, window in enumerate(body["windows"]):
        if not isinstance(window, list) or not 1 <= len(window) <= REQUESTS:
            return f"window {i}: expected 1 to {REQUESTS} requests"
        last, known = 0, {}
        for j, request in enumerate(window):
            where = f"window {i}, request {j}: "
            if not isinstance(request, dict) or set(request) != {"at", "key", "kb", "client"}:
                return where + "expected at, key, kb and client"
            if not whole(request["at"]) or not 0 <= request["at"] <= END:
                return where + f"at must be a whole number from 0 to {END}"
            if request["at"] < last:
                return where + "requests must be in time order"
            if not whole(request["key"]) or not 0 <= request["key"] <= 9999:
                return where + "key must be a whole number from 0 to 9999"
            if not whole(request["kb"]) or not 1 <= request["kb"] <= 128:
                return where + "kb must be a whole number from 1 to 128"
            if request["client"] not in CLIENTS:
                return where + "client must be web, app or jobs"
            if known.setdefault(request["key"], (request["kb"], request["client"])) != (request["kb"], request["client"]):
                return where + "the object had another size or client before"
            last = request["at"]
    return None


class Lab:
    """The budget. One lock, so that two rounds at once are still two rounds."""

    def __init__(self, log: str) -> None:
        self.log, self.start = log, time.monotonic()
        self.lock, self.results = threading.Lock(), []
        os.makedirs(os.path.dirname(log), exist_ok=True)
        open(log, "a", encoding="utf-8").close()  # no rounds is a valid record, no file is not

    def left(self) -> dict:
        minutes = MINUTES - (time.monotonic() - self.start) / 60
        return {"minutes_left": max(0, int(minutes)), "rounds_left": ROUNDS - len(self.results)}

    def status(self) -> dict:
        with self.lock:
            return {**self.left(), "windows_in_a_round": WINDOWS, "results": self.results}

    def round(self, windows: list) -> dict | None:
        with self.lock:
            if len(self.results) >= ROUNDS:
                return None
            results = []
            for window in windows:
                hits, fill = play(window, RULES)
                results.append({"hits": sum(hits), "fill": fill})
            number = len(self.results) + 1
            with open(self.log, "a", encoding="utf-8") as log:
                log.write(json.dumps({"round": number, "windows": windows, "results": results}) + "\n")
            self.results.append(results)
            return {**self.left(), "round": number, "results": results}


class Handler(http.server.BaseHTTPRequestHandler):
    lab: Lab
    reading = threading.BoundedSemaphore(4)  # many large bodies at once would fill the memory
    timeout = 60  # a client that stops talking must not hold a thread for ever

    def say(self, code: int, body: object) -> None:
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path != "/status":
            return self.say(404, "GET /status or POST /round")
        self.say(200, self.lab.status())

    def do_POST(self) -> None:
        if self.path != "/round":
            return self.say(404, "GET /status or POST /round")
        with self.reading:
            self.take_round()

    def take_round(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= MOST_BYTES:
                self.close_connection = True
                return self.say(413, "too large; the round was not used")
            body = json.loads(self.rfile.read(length))
        except (ValueError, RecursionError):
            return self.say(400, "not valid JSON; the round was not used")
        if reason := mistake(body):
            return self.say(400, f"{reason}; the round was not used")
        answer = self.lab.round(body["windows"])
        self.say(429, "no rounds left") if answer is None else self.say(200, answer)

    def log_message(self, *args: object) -> None:
        pass


def serve(port: int = 8000, log: str = LOG) -> http.server.ThreadingHTTPServer:
    handler = type("LabHandler", (Handler,), {"lab": Lab(log)})
    return http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)


if __name__ == "__main__":
    serve().serve_forever()
