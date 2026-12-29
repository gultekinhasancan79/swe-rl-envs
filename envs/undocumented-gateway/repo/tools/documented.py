"""How many requests of a window get through, by the rules in docs/GATEWAY.md and nothing else."""


def predict(window):
    have, last, through = 20_000, 0, 0          # in thousandths of a unit
    for request in window:
        have = min(20_000, have + 8 * (request["at"] - last))
        last = request["at"]
        cost = 1000 * (1 + request["kb"] // 16)
        if cost <= have:
            have -= cost
            through += 1
    return through


if __name__ == "__main__":
    import json, pathlib
    for path in sorted((pathlib.Path(__file__).parent.parent / "examples").glob("*.json")):
        run = json.loads(path.read_text())
        print(path.name, "documented rules:", predict(run["window"]), "gateway:", run["accepted"])
