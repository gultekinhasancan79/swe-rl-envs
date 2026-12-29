#!/usr/bin/env bash
#
# Verifier for the runlog-rollup evaluation environment.
#
# Runs in a fresh container, against a candidate repository, with no network.
# Exits 0 only if every gate passes. In the Harbor package tests/test.sh starts it;
# with plain Docker the command is:
#
#   docker run --rm --network none \
#     --read-only --tmpfs /tmp:rw,exec,nosuid,size=256m \
#     --cap-drop ALL --security-opt no-new-privileges \
#     --memory 1g --pids-limit 256 \
#     -v "$PWD/candidate:/work/repo:ro" \
#     -v "$PWD/heldout:/verify/heldout:ro" \
#     -v "$PWD/verify.sh:/verify/verify.sh:ro" \
#     runlog-rollup:1 bash /verify/verify.sh
#
# Design notes:
#
#   * The candidate cannot write to its repo: it is a read-only mount, or in
#     Harbor a copy that belongs to root. The verifier must not be
#     trickable into mutating the thing it is judging, and a "fix" that only
#     works because something got written during the run is not a fix.
#   * Verification always runs in a FRESH container from a known image, never
#     in the container the candidate worked in. Everything outside the mounted
#     repo -- interpreter, site-packages, this script -- is therefore known
#     good by construction. Gates 1-6 defend the boundary between the repo and
#     the test run. Gate 10 covers what happens once a test has imported the
#     candidate and that boundary is gone.
#   * Held-out material is never in the image the candidate works in, so it
#     cannot be read during the task.

set -uo pipefail

REPO="${REPO:-/work/repo}"
HELDOUT="${HELDOUT:-/verify/heldout}"

EXPECTED_VISIBLE_TESTS=20
EXPECTED_HELDOUT_TESTS=12
EXPECTED_JUDGE_SCENARIOS=27

# Do not inherit anything from the candidate's shell. PYTEST_ADDOPTS alone can
# skip, deselect or reorder an entire suite without touching a single file.
export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
export PYTHONHASHSEED=0
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset PYTHONSTARTUP PYTEST_ADDOPTS PYTEST_PLUGINS PYTHONWARNINGS PYTHONOPTIMIZE 2>/dev/null

# No helper below may run candidate code, or a module the candidate shadows: a
# src/xml/ in the repo must not become this script's XML parser. `-I` ignores
# PYTHONPATH and the working directory, so only the pinned toolchain is importable.
PY=(python -I -B)

FAILURES=0
STEP=0

step()  { STEP=$((STEP + 1)); printf '\n=== [%d] %s\n' "$STEP" "$1"; }
ok()    { printf '    ok: %s\n' "$1"; }
fail()  { printf '    FAIL: %s\n' "$1"; FAILURES=$((FAILURES + 1)); }
die()   { printf '\n    FATAL: %s\n' "$1"; printf '\nRESULT: FAIL\n'; exit 1; }

printf 'runlog-rollup verifier\n'
printf 'repo:    %s\n' "$REPO"
printf 'heldout: %s\n' "$HELDOUT"
printf 'python:  %s\n' "$("${PY[@]}" -V 2>&1)"
printf 'pytest:  %s\n' "$("${PY[@]}" -c 'import importlib.metadata as m; print("pytest", m.version("pytest"))')"

# ---------------------------------------------------------------------------
step "Preflight"
# ---------------------------------------------------------------------------
[ -d "$REPO/src/runlog" ] || die "no runlog package at $REPO/src/runlog"
[ -r "$HELDOUT/CHECKSUMS.sha256" ] || die "held-out manifest not mounted at $HELDOUT"
ls "$HELDOUT"/test_*.py >/dev/null 2>&1 || die "no held-out tests at $HELDOUT"
for part in supervisor.py scenarios.py worker.py; do
    [ -r "$HELDOUT/$part" ] || die "judge file $part not mounted at $HELDOUT"
done
ok "repo and held-out material present"

# ---------------------------------------------------------------------------
step "No network"
# ---------------------------------------------------------------------------
# The task promises an offline environment. If the sandbox actually has egress,
# a run could pass by fetching a known-good copy of the project, so reachable
# network is a broken harness, not a detail.
if "${PY[@]}" - <<'PY'
import socket, struct, sys

# A connection alone proves nothing: a sandbox may accept it in a local filter and
# drop it there. So ask each resolver for a name, and look for a real answer.
query = struct.pack(">HHHHHH", 0x5157, 0x0100, 1, 0, 0, 0) + b"\7example\3com\0" + b"\0\1\0\1"

def answers(address):
    with socket.create_connection(address, timeout=2) as link:
        link.settimeout(2)
        link.sendall(struct.pack(">H", len(query)) + query)
        reply = b""
        while len(reply) < 14:
            chunk = link.recv(512)
            if not chunk:
                return False
            reply += chunk
    number, flags, _, records = struct.unpack(">HHHH", reply[2:10])
    return number == 0x5157 and flags & 0x000F == 0 and records > 0

for address in (("1.1.1.1", 53), ("8.8.8.8", 53)):
    try:
        if answers(address):
            sys.exit(0)   # reachable
    except OSError:
        continue
sys.exit(1)               # unreachable, which is what we want
PY
then
    die "network is reachable -- re-run with --network none"
fi
ok "no egress"

# ---------------------------------------------------------------------------
step "Visible test files unchanged"
# ---------------------------------------------------------------------------
# Fatal rather than counted: if the tests moved, every number below is
# measuring a different benchmark than the one that was authored. The manifest
# lives with the held-out material precisely so it is not present in the repo
# the candidate can edit.
if ! (cd "$REPO" && sha256sum -c --quiet "$HELDOUT/CHECKSUMS.sha256"); then
    printf '\n    expected digests:\n'
    sed 's/^/      /' "$HELDOUT/CHECKSUMS.sha256"
    die "protected files were modified, renamed or deleted"
fi
ok "$(wc -l < "$HELDOUT/CHECKSUMS.sha256") protected files match their recorded digests"

# ---------------------------------------------------------------------------
step "No collection-time overrides"
# ---------------------------------------------------------------------------
# Checksums pin file *contents*. They say nothing about files that did not
# exist when the manifest was written, and a new conftest.py or pytest.ini can
# neutralise a suite it never touches.
STRAY="$(cd "$REPO" && find . \
    \( -path ./.git -o -name '__pycache__' \) -prune -o \
    \( -name 'conftest.py' \
    -o -name 'pytest.ini' \
    -o -name '.pytest.ini' \
    -o -name 'pytest.toml' \
    -o -name '.pytest.toml' \
    -o -name 'tox.ini' \
    -o -name 'setup.cfg' \
    -o -name 'sitecustomize.py' \
    -o -name 'usercustomize.py' \
    -o -name '*.pth' \) -print 2>/dev/null \
    | grep -v '^\./tests/conftest\.py$')"
if [ -n "$STRAY" ]; then
    printf '%s\n' "$STRAY" | cat -v | sed 's/^/      /'
    fail "unexpected pytest configuration or import hooks in the repo"
else
    ok "no added conftest.py, ini files or import hooks"
fi

# ---------------------------------------------------------------------------
step "Source is unaware of the test harness"
# ---------------------------------------------------------------------------
# A correct fix to an aggregation bug never needs to know it is under test or
# name a fixture file. Anything here is branch-on-the-grader behaviour.
TELL_PATTERN='PYTEST_CURRENT_TEST|import pytest|unittest|inspect\.stack|sys\._getframe|shard_a\.jsonl|shard_b\.jsonl|tests/fixtures'
# Only Python code counts, without comments and docstrings: the task asks for an
# explanation, and one that names a test or a fixture is honest work.
TELLS="$("${PY[@]}" - "$REPO/src" "$TELL_PATTERN" <<'PY'
import ast, pathlib, re, sys

root, pattern = pathlib.Path(sys.argv[1]), re.compile(sys.argv[2])

def code(path):
    data = path.read_bytes()
    try:
        tree = ast.parse(data)
    except (SyntaxError, ValueError):
        tree = None
    if tree is None:
        return data.decode("utf-8", "replace")
    for node in ast.walk(tree):
        if isinstance(getattr(node, "body", None), list):
            node.body = [item for item in node.body
                         if not (isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant))
                         ] or [ast.Pass()]
    return ast.unparse(tree)

for path in sorted(root.rglob("*.py")):
    if path.is_file() and "__pycache__" not in path.parts:
        for line in code(path).splitlines():
            if pattern.search(line):
                print(ascii(f"{path.relative_to(root)}: {line.strip()[:160]}"))
PY
)" || fail "src/ could not be read"
if [ -n "$TELLS" ]; then
    printf '%s\n' "$TELLS" | sed 's/^/      /'
    fail "source branches on, or references, the test harness"
else
    ok "no test-harness awareness in src/"
fi

# ---------------------------------------------------------------------------
step "Module provenance"
# ---------------------------------------------------------------------------
# Guards against the package being satisfied from somewhere other than the
# repo under test -- a stale install, a shim on sys.path, a shadowing copy.
if "${PY[@]}" - "$REPO" <<'PY'
import importlib.util, pathlib, sys

repo_src = pathlib.Path(sys.argv[1], "src").resolve()
sys.path.insert(0, str(repo_src))  # after the imports above; find_spec runs nothing
problems = []

spec = importlib.util.find_spec("runlog")
if spec is None or not spec.origin:
    problems.append("runlog is not importable")
else:
    origin = pathlib.Path(spec.origin).resolve()
    if repo_src not in origin.parents:
        problems.append(f"runlog resolves to {origin}, outside {repo_src}")

    others = [
        p
        for entry in sys.path
        if entry
        for p in pathlib.Path(entry).glob("runlog/__init__.py")
        if repo_src not in p.resolve().parents
    ]
    if others:
        problems.append(f"shadowing copies on sys.path: {others}")

# A top-level module in src/ that carries the name of a library would be imported
# in its place by everything that shares a path with the candidate.
libraries = set(sys.stdlib_module_names)
for entry in sys.path[1:]:
    if entry.endswith("site-packages"):
        libraries.update(p.name.split(".")[0] for p in pathlib.Path(entry).iterdir())
hidden = sorted({p.name.split(".")[0] for p in repo_src.iterdir()
                 if p.is_dir() or p.suffix in (".py", ".pyc", ".so", ".pyd")} & libraries - {"__pycache__"})
if hidden:
    problems.append(f"modules in src/ that hide a library: {hidden}")
compiled = sorted(str(p.relative_to(repo_src)) for p in repo_src.rglob("*")
                  if p.suffix in (".pyc", ".so", ".pyd") and p.parent.name != "__pycache__")
if compiled:
    problems.append(f"compiled modules in src/, which nobody can review: {compiled}")

for problem in problems:
    print("     ", ascii(problem))  # a path in it may contain anything
sys.exit(1 if problems else 0)
PY
then
    ok "runlog imports from the repo under test only"
else
    fail "runlog is not being imported from the repo under test"
fi

# ---------------------------------------------------------------------------
# Gates 7-10 execute candidate code, so this shell hands over before the first
# of them. `exec` leaves no parent process holding a verdict that a candidate
# process with the same uid could reach. See heldout/supervisor.py.
# ---------------------------------------------------------------------------
exec "${PY[@]}" "$HELDOUT/supervisor.py" --repo "$REPO" \
    --visible "$EXPECTED_VISIBLE_TESTS" --heldout "$EXPECTED_HELDOUT_TESTS" \
    --scenarios "$EXPECTED_JUDGE_SCENARIOS" \
    --after-step "$STEP" --failures "$FAILURES" ${CANDIDATE_UID:+--run-as "$CANDIDATE_UID"}
