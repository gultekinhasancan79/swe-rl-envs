"""How many requests of a window are hits, by the rules in docs/CACHE.md and nothing else."""


def predict(window):
    cache, hits = {}, 0                          # key -> KB, the least recently asked for first
    for request in window:
        key, kb = request["key"], request["kb"]
        if key in cache:
            hits += 1
            cache[key] = cache.pop(key)
        elif kb <= 64:
            while sum(cache.values()) + kb > 64:
                del cache[next(iter(cache))]
            cache[key] = kb
    return hits


if __name__ == "__main__":
    import json, pathlib
    for path in sorted((pathlib.Path(__file__).parent.parent / "examples").glob("*.json")):
        run = json.loads(path.read_text())
        print(path.name, "documented rules:", predict(run["window"]), "cache:", run["hits"])
