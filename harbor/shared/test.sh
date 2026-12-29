#!/bin/bash
# Entry point for Harbor. Runs as root in the verifier's own container.
#
# The agent's code runs below as user 47111, which can write neither the reward nor
# the directory it is in. Docker on Windows and macOS may not enforce that on a
# mounted directory, so the verdict is also written last, when no process of that
# user is left. It starts at 0: a crash or a timeout never counts as a solution.
set -u
umask 022
REWARDS=/logs/verifier
CANDIDATE=47111

# Ends every process of the candidate's user; fails if one is still alive.
end_candidate() {
    python3 -I -B - "$CANDIDATE" <<'PY'
import os, pathlib, sys, time

uid = int(sys.argv[1])

def alive():
    for status in pathlib.Path("/proc").glob("[0-9]*/status"):
        try:
            fields = dict(line.split(":", 1) for line in status.read_text().splitlines())
            if int(fields["Uid"].split()[0]) == uid and fields["State"].split()[0] != "Z":
                return True
        except (OSError, KeyError):
            pass
    return False

# End first, look afterwards: a process that keeps forking can slip past a look.
for _ in range(100):
    child = os.fork()
    if child == 0:
        # Only the effective uid is the candidate's: enough to signal its processes, and
        # they cannot signal this one, for example to stop it.
        os.setgroups([]); os.setresgid(uid, uid, uid); os.setresuid(uid + 1, uid, uid + 1)
        try:
            os.kill(-1, 9)
        finally:
            os._exit(0)
    os.waitpid(child, 0)
    if not alive():
        sys.exit(0)
    time.sleep(0.05)
sys.exit(1)
PY
}

write_reward() {
    rm -rf "$REWARDS/reward.json" "$REWARDS/reward.txt"
    echo "$1" > "$REWARDS/reward.txt"
}

mkdir -p "$REWARDS" && chmod 755 "$REWARDS" && write_reward 0 || exit 1

# Harbor also brings along the agent's /logs/artifacts. Only /work/repo is graded, so
# a fix that lies anywhere else must be out of reach.
find /logs -mindepth 1 -maxdepth 1 ! -name verifier -exec rm -rf {} + 2>/dev/null
if [ -n "$(find /logs -mindepth 2 ! -path "$REWARDS/*" -print -quit)" ]; then
    echo "FATAL: the agent's logs could not be removed"
    exit 1
fi

# A copy that belongs to root: grading must not be able to change what it grades.
rm -rf /candidate
cp -r --no-dereference --no-preserve=ownership /work/repo /candidate || exit 1
chmod -R u=rwX,go=rX /candidate

VERDICT=0
if REPO=/candidate HELDOUT=/tests/heldout CANDIDATE_UID=$CANDIDATE bash /tests/verify.sh; then
    VERDICT=1
fi
end_candidate || VERDICT=0
write_reward "$VERDICT"
