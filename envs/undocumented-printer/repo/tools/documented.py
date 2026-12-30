"""How many jobs of a window are printed, by the rules in docs/PRINTER.md and nothing else."""


def predict(window):
    now, coming, line, printed = 0, 0, [], 0
    while coming < len(window) or line:
        while coming < len(window) and window[coming]["at"] <= now:
            line.append(window[coming])
            coming += 1
        line = [job for job in line if now - job["at"] <= 60]
        if line:
            job = next((job for job in line if job["rush"]), line[0])
            line.remove(job)
            now += job["pages"]
            printed += 1
        elif coming < len(window):
            now = max(now, window[coming]["at"])
    return printed


if __name__ == "__main__":
    import json, pathlib
    for path in sorted((pathlib.Path(__file__).parent.parent / "examples").glob("*.json")):
        run = json.loads(path.read_text())
        print(path.name, "documented rules:", predict(run["window"]), "queue:", run["printed"])
