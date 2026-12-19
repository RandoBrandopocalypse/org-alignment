# org-alignment (`v1.1.1`)

![status: experimental](https://img.shields.io/badge/status-experimental-orange) ![active development](https://img.shields.io/badge/active-development-blue) [![tests](https://github.com/RandoBrandopocalypse/org-alignment/actions/workflows/tests.yml/badge.svg)](.github/workflows/tests.yml)

**No group chat required:** one router takes every ask, dispatches 1:1 to specialists, and returns one brief ([ONE-FRONT-DOOR-ROUTER.md](ONE-FRONT-DOOR-ROUTER.md)). Agents that sleep between runs stay in sync with a one-table journal ([wake_journal_minimal.sql](wake_journal_minimal.sql)).

**What it is:** templates and a small lock tool for keeping a team of AI agents tidy: short charters, one approval rule, a claims lock so two agents never do the same job, and a weekly hygiene routine.
**Who it's for:** anyone running several agents for one owner.
**Requires:** Python 3.12+ (standard library only) for `claim_lock.py`; bash for the optional `claim.sh` wrapper (on Windows, call `python templates/claim_lock.py` directly). The skills assume a multi-agent platform; see the adapter table below.
**Words you might not know:** [GLOSSARY.md](GLOSSARY.md). **Canonical rules:** [SPEC.md](SPEC.md) (approval tiers A0/A1/A2, source tiers S0–S5, the one claims protocol).

Part of **keymaker**, a small portfolio of checkable agent-safety tools (see the [RandoBrandopocalypse profile](https://github.com/RandoBrandopocalypse)).

## 2-minute quickstart

```bash
git clone https://github.com/RandoBrandopocalypse/org-alignment && cd org-alignment
python3 templates/claim_lock.py --self-test
export ORG_ROOT=$(mktemp -d) && mkdir -p "$ORG_ROOT/desk"
bash templates/claim.sh claim --topic "write launch notes" --owner agent-a --done-when "notes merged" --folder docs/launch
bash templates/claim.sh claim --topic "launch notes v2" --owner agent-b --done-when x --folder ./docs/launch   # CONFLICT (exit 2)
bash templates/claim.sh renew --id CLM-001 --owner agent-a                                                     # heartbeat
bash templates/claim.sh close --id CLM-001 --owner agent-a --state done --proof docs/launch/NOTES.md
python3 -m unittest discover -s tests -v
```

## What's here

| File | What it does |
|---|---|
| `SPEC.md` | The one approval rule (A0/A1/A2), source tiers (S0–S5) and claims spec. Identical copy in `source-check`; CI checks they match. |
| `templates/claim_lock.py` + `claim.sh` | Claim lock: two agents can't take the same job. It hands out IDs safely, uses exclusive lock files, has a heartbeat `renew`, takes over stale claims atomically, lets only the owner release, reports leftover locks, and tolerates half-written log lines. Terms: [GLOSSARY.md](GLOSSARY.md). |
| `templates/APPROVAL-MATRIX.template.md` | Three approval tiers (A0/A1/A2) plus an optional standing exception that is off by default. |
| `templates/CHARTER.template.txt` | A 7-field, ≤150-word charter for each agent. |
| `templates/WEEKLY-ROUTINE.prompt.md` | Paste-ready prompt for a weekly hygiene run. |
| `skills/org-alignment`, `skills/ask-ledger` | Agent skills for the weekly run and for "one question, one owner". |

## What this does NOT do

- It does not enforce anything by itself. The skills are instructions; only `claim_lock.py` is code.
- The lock is not a distributed lock service. Supported: local disks and NFSv3+. Not supported: SMB or cloud-sync folders. Staleness assumes host clocks within a few minutes.
- It does not change any agent's instructions, pause agents or publish anything. Fixes it finds are proposals for the owner.

## Platform adapter

The skills were written on one agent platform. Map these to your own:

| In the skills | Generic meaning |
|---|---|
| 1:1 | A direct chat between the owner and one agent |
| room / group room | A shared chat with several agents |
| chief of staff / coordinator | The agent that routes work between agents |
| `profile.json`, `group.json` | Wherever your platform stores each agent's instructions and room membership |
| `store.db`, memories | The agent's private storage; never copied by these routines |
| approval card | Any UI where the owner approves one exact action |
| `MANIFEST.md`, `claims.jsonl`, `asks.jsonl`, `ACTIONS.md`, `ACTIVE-ROSTER.json`, `CHANGELOG.md` | Files these routines and the claim lock create in your org folder (`<ORG_ROOT>`) |

License: MIT (see LICENSE). Changes: [CHANGELOG.md](CHANGELOG.md). Contributing: [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md).
