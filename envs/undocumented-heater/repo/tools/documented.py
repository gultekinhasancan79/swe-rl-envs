"""At how many readings of a window the heater is on, by the rules in docs/HEATER.md and nothing else."""


def predict(window):
    on, number = False, 0
    for reading in window:
        on = reading["temp"] <= 210 if on else reading["temp"] < 190
        number += on
    return number


if __name__ == "__main__":
    import json, pathlib
    for path in sorted((pathlib.Path(__file__).parent.parent / "examples").glob("*.json")):
        run = json.loads(path.read_text())
        print(path.name, "documented rules:", predict(run["window"]), "controller:", run["on"])
