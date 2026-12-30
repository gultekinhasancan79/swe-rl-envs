#!/usr/bin/env python3
"""Build the Harbor packages in harbor/dist from the environments in envs/.

    python harbor/build.py
    harbor run -p harbor/dist/cursor-pagination -a oracle

The environments stay the only source: task text, repository, tests, verifier and
reference fix are copied from envs/, and what Harbor needs on top comes from
harbor/shared and harbor/tasks. Needs Python 3.10+ and Git.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DIST = HERE / "dist"
IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".git")
DATASET = '''schema_version = "1.0"

[dataset]
name = "gultekinhasancan79/swe-rl-envs"
version = "0.1.0"
description = "Small Python tasks whose graders were attacked before they were published."
authors = [{ name = "Hasancan Gültekin" }]
keywords = ["python", "bug-fix", "coding-agents", "reward-hacking", "verifier"]
'''


def fixed_files(repo: Path, patch: Path, target: Path) -> None:
    """The files the reference patch changes, as they are after it."""
    with tempfile.TemporaryDirectory() as scratch:
        solved = Path(scratch) / "repo"
        shutil.copytree(repo, solved, ignore=IGNORED)
        subprocess.run(["git", "init", "--quiet"], cwd=solved, check=True)
        # Git on Windows may be set to write CRLF, which would change the package.
        subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "apply",
                        "--whitespace=nowarn", str(patch)], cwd=solved, check=True)
        for path in sorted(solved.rglob("*")):
            relative = path.relative_to(solved)
            if path.is_file() and relative.parts[0] != ".git" and (
                    path.read_bytes() != (repo / relative).read_bytes()):
                (target / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target / relative)
    if not any(target.rglob("*.py")):
        raise SystemExit(f"{patch} changes nothing")


def instruction(task: Path) -> str:
    """The task text, with the one thing a Harbor agent cannot know: where it is."""
    title, _, body = task.read_text(encoding="utf-8").partition("\n")
    return f"{title}\n\nThe repository is in `/work/repo`. Fix it in place.\n{body}"


def build(name: str, out: Path) -> Path:
    env, extra = ROOT / "envs" / name, HERE / "tasks" / name
    for folder in ("environment", "tests/heldout", "solution"):
        (out / folder).mkdir(parents=True)
    shutil.copyfile(extra / "task.toml", out / "task.toml")
    shutil.copyfile(extra / "README.md", out / "README.md")

    shutil.copyfile(env / "Dockerfile", out / "environment/Dockerfile")
    shutil.copytree(env / "repo", out / "environment/repo", ignore=IGNORED)

    shutil.copy(HERE / "shared/test.sh", out / "tests/test.sh")
    shutil.copyfile(env / "verify.sh", out / "tests/verify.sh")
    shutil.copytree(env / "heldout", out / "tests/heldout", ignore=IGNORED, dirs_exist_ok=True)

    shutil.copy(HERE / "shared/solve.sh", out / "solution/solve.sh")
    (repair if (env / "golden/fix.patch").exists() else experiment)(env, extra, out)
    for script in (out / "tests/test.sh", out / "solution/solve.sh"):
        script.chmod(0o755)
    return out


def repair(env: Path, extra: Path, out: Path) -> None:
    """A repository to change, graded by pytest suites and a judge."""
    (out / "instruction.md").write_text(instruction(env / "task.md"), encoding="utf-8", newline="\n")
    shutil.copyfile(env / "requirements.txt", out / "environment/requirements.txt")
    shutil.copyfile(env / "requirements.txt", out / "tests/requirements.txt")
    shutil.copyfile(HERE / "shared/verifier.Dockerfile", out / "tests/Dockerfile")
    fixed_files(env / "repo", env / "golden/fix.patch", out / "solution/files")


def experiment(env: Path, extra: Path, out: Path) -> None:
    """A program to write about a service, which runs in a container of its own."""
    shutil.copyfile(env / "task.md", out / "instruction.md")
    shutil.copyfile(extra / "docker-compose.yaml", out / "environment/docker-compose.yaml")
    shutil.copytree(env / "lab", out / "environment/lab", ignore=IGNORED)
    shutil.copytree(env / "lab", out / "tests/lab", ignore=IGNORED)
    shutil.copyfile(extra / "verifier.Dockerfile", out / "tests/Dockerfile")
    (out / "solution/files").mkdir()
    shutil.copyfile(env / "golden/predict.py", out / "solution/files/predict.py")


def digest(task: Path) -> str:
    """Harbor's content hash of a task: the hash of all its paths and file hashes."""
    outer = hashlib.sha256()
    files = sorted(path.relative_to(task).as_posix() for path in task.rglob("*") if path.is_file())
    for name in files:
        content = hashlib.sha256((task / name).read_bytes()).hexdigest()
        outer.update(f"{name}\0{content}\n".encode())
    return f"sha256:{outer.hexdigest()}"


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()
    manifest = DATASET
    for folder in sorted((HERE / "tasks").iterdir()):
        task = build(folder.name, DIST / folder.name)
        config = (task / "task.toml").read_text(encoding="utf-8")
        name = re.search(r'^name = "(.+)"$', config, re.MULTILINE)[1]
        manifest += f'\n[[tasks]]\nname = "{name}"\ndigest = "{digest(task)}"\n'
        print(f"{name}\n  {task.relative_to(ROOT)}\n  {digest(task)}")
    (DIST / "dataset.toml").write_text(manifest, encoding="utf-8", newline="\n")
    shutil.copyfile(HERE / "README.md", DIST / "README.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
