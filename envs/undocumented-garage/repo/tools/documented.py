"""How many vehicles of a window are let in, by the rules in docs/GARAGE.md and nothing else."""


def predict(window):
    inside, parked = [], 0
    for vehicle in window:
        inside = [leaves for leaves in inside if leaves > vehicle["at"]]
        if len(inside) < 20:
            inside.append(vehicle["at"] + vehicle["stay"])
            parked += 1
    return parked


if __name__ == "__main__":
    import json, pathlib
    for path in sorted((pathlib.Path(__file__).parent.parent / "examples").glob("*.json")):
        run = json.loads(path.read_text())
        print(path.name, "documented rules:", predict(run["window"]), "garage:", run["parked"])
