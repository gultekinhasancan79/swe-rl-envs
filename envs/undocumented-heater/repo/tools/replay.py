"""Send a round of windows to the controller, or ask what is left. See docs/REPLAY.md."""
import json, sys, urllib.error, urllib.request

HEATER = "http://lab:8000"


def call(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(HEATER + path, data=data), timeout=60) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        sys.exit(f"refused: {error.read().decode()}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if sys.argv[1] == "--status":
        print(json.dumps(call("/status"), indent=1))
    else:
        with open(sys.argv[1]) as f:
            print(json.dumps(call("/round", json.load(f)), indent=1))
