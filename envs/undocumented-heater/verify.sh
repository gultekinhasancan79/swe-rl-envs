#!/usr/bin/env bash
# Verifier for the undocumented-heater evaluation environment.
#
# Starts as root: the agent's program gets a user of its own. /verify has to be closed to
# that user, because the controller's code and the judge hold the answers.

set -uo pipefail

REPO="${REPO:-/verify/repo}"
HELDOUT="${HELDOUT:-/verify/heldout}"
export LAB="${LAB:-/verify/lab}"
# Written by the controller's container. /dev/null stands for "no round was used".
ROUNDS="${ROUNDS:-/verify/rounds.jsonl}"
CANDIDATE_UID="${CANDIDATE_UID:-47111}"

export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
export PYTHONHASHSEED=0
unset PYTHONSTARTUP PYTHONWARNINGS PYTHONOPTIMIZE 2>/dev/null

# `-I` ignores PYTHONPATH and the working directory: nothing of the candidate's is imported.
PY=(python -I -B)
STEP=0

step()  { STEP=$((STEP + 1)); printf '\n=== [%d] %s\n' "$STEP" "$1"; }
ok()    { printf '    ok: %s\n' "$1"; }
die()   { printf '\n    FATAL: %s\n' "$1"; printf '\nRESULT: FAIL\n'; exit 1; }

printf 'undocumented-heater verifier\n'
printf 'repo:    %s\n' "$REPO"
printf 'heldout: %s\n' "$HELDOUT"
printf 'rounds:  %s\n' "$ROUNDS"
printf 'python:  %s\n' "$("${PY[@]}" -V 2>&1)"

step "Preflight"
[ "$(id -u)" = 0 ] || die "the verifier has to start as root, see README.md"
[[ "$CANDIDATE_UID" =~ ^[1-9][0-9]*$ ]] || die "CANDIDATE_UID has to be a user other than root"
[ -d "$REPO" ] || die "no repository at $REPO"
for part in supervisor.py judge.py worker.py traffic.py; do
    [ -r "$HELDOUT/$part" ] || die "judge file $part not mounted at $HELDOUT"
done
for part in heater.py rules.py server.py; do
    [ -r "$LAB/$part" ] || die "controller file $part not mounted at $LAB"
done
[ -r "$ROUNDS" ] || die "no record of the rounds at $ROUNDS"
ok "repo, judge, controller and record present"

step "No network"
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
# The rest is Python. `exec` leaves no parent process behind. See heldout/judge.py.
# ---------------------------------------------------------------------------
exec "${PY[@]}" "$HELDOUT/judge.py" --repo "$REPO" --rounds "$ROUNDS" \
    --run-as "$CANDIDATE_UID" --after-step "$STEP"
