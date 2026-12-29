"""Untrusted half of the judge: the process in which the agent's program runs.

It gets one window at a time and passes on what ``predict`` returns. The right answers
stay with the judge, and later windows have not been sent yet, so nothing here is worth
tampering with. It starts under ``python -I``; its only argument is the folder that holds
a copy of ``predict.py``.
"""

from __future__ import annotations

import importlib.util
import json
import os
import resource
import sys

LARGEST_FILE = 64 << 20  # of whatever the program writes, its error output included


def main() -> None:
    questions = os.fdopen(os.dup(0), "r", encoding="utf-8")
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
    # A program that prints or reads must not get in between.
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
    os.dup2(2, 1)
    resource.setrlimit(resource.RLIMIT_FSIZE, (LARGEST_FILE, LARGEST_FILE))

    sys.path.append(sys.argv[1])  # a process that the program starts may import it by name
    path = os.path.join(sys.argv[1], "predict.py")
    sys.argv = [path]
    spec = importlib.util.spec_from_file_location("predict", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["predict"] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)

    for line in questions:
        try:
            answer = {"accepted": module.predict(json.loads(line)["window"])}
            text = json.dumps(answer)
        except Exception as error:
            text = json.dumps({"error": f"{type(error).__name__}: {error}"[:500]})
        replies.write(text + "\n")
        replies.flush()


if __name__ == "__main__":
    main()
