# Drafts

Three candidate tasks. They are not environments yet: `hidden/check.py` runs on the
host and has none of the protection that `envs/*/verify.sh` and the judge have.

| Draft | Defect | Lines in `src/` | Blind attempts solved |
| --- | --- | ---: | ---: |
| `stream-decoder` | Two places track the rest of a rejected message and drift apart | 791 | 2 of 2 |
| `late-events-rollup` | The page a late sale is on is derived again instead of recorded | 780 | 2 of 2 |
| `journal-recovery` | New records are numbered without looking at the snapshot | 863 | 2 of 2 |

The attempts were made by a small current model in a plain folder, not with Harbor.
Each result was checked with `hidden/check.py` and at least two seeds. One defect with
a precise README is therefore not hard enough, even when it spans several modules.

The rules of `late-events-rollup` were also tried as a feature to build from nothing, this
time in Harbor. `claude-haiku-5-5` built it in 4 of 5 attempts. The fifth was rejected for
refusing `keep_days: 0`, which the document of that trial did not mention, so it does not
count against the model. Many precise rules are not hard enough either. What came out of
this is [`session-pool`](../envs/session-pool), whose rules meet in time.

Each draft holds:

```text
repo/              the package with the defect, 30 visible tests of which 1 fails
task.md            the ticket
hidden/check.py    python hidden/check.py REPO --seed TEXT; exits 0 or 1
fix.patch          the reference fix; apply it inside repo/
other-fix.patch    a second correct design that has to pass as well
wrong/             plausible wrong repairs that have to fail
```
