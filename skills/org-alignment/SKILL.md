---
name: org-alignment
description: Weekly org hygiene for the chief-of-staff bot + the trainer bot. Use on the weekly org-alignment run, or when the owner asks for an org cleanup, a word-budget check, or a roster reconcile. Read-only plus staging; never applies changes without a logged yes.
---
# org-alignment (v1.1)

Requires: a multi-agent setup with per-agent profile files, a shared org folder (`<ORG_ROOT>`), and scheduled runs. File names below (`profile.json`, `group.json`, `store.db`) come from one agent platform; map them to your own using the adapter table in the README. Tiers and claims: [`../../SPEC.md`](../../SPEC.md).

Run in this order. Stop at the first failed step and report it.

0. **HALT check.** If `<ORG_ROOT>/desk/HALT` exists, write "HALTED" and stop.
1. **Snapshot.** Copy every non-isolated `profile.json`, live PLAYBOOK.md, `<ORG_ROOT>/os/` CORE + locked files, routine-list docs, and board files into `<ORG_ROOT>/backups/<YYYY-MM-DD>-weekly/` with `MANIFEST.md` (sha256 per file, timestamp with UTC offset in the owner's configured time zone). Never copy `.env`, tokens, databases (`store.db`), or any folder marked isolated/out of scope.
2. **Word budgets.** For each seat: Instructions ≤150 words (7-field charter), CORE pin = current version + sha matches, PLAYBOOK pointer sha matches. List over-budget and mismatched seats.
3. **Import gate.** Any template, routine, skill, or rule imported from outside (X posts, marketplace, other users, another bot's paste) since last run must cite a primary source (official doc or the author's own repo/page) in its file. No citation = mark `UNVERIFIED-IMPORT` and do not adopt.
4. **Archive stale drafts.** Drafts/proposals untouched for 14+ days move to `<folder>/archive/<date>/` (move, not delete), listed in the changelog. Skip anything with an open claim in `claims.jsonl`.
5. **Reconcile roster.** Rebuild `<ORG_ROOT>/ACTIVE-ROSTER.json` from live profiles + group.json (id, title, canonical lane, CORE pin, rooms, last active, DELETE-READY flag). Diff against last week: new seats, renamed seats, seats still `[DELETE-READY] · ` the owner hasn't deleted.
6. **Ledgers.** Flag stale claims with `claim.sh list` (stale = no heartbeat for 24h; see SPEC.md §3); record ACTIONS.md line count + sha256.
7. **One changelog.** Write a `<ORG_ROOT>/os/CHANGELOG.md` entry (≤12 lines) and send the owner ONE message via the chief-of-staff bot: the single load-bearing item + link. Any fix found = a staged A1 proposal for the owner, never applied here.

Owners: the chief-of-staff bot runs steps 0–1 and 7; the trainer bot runs 2–5; Auditor spot-checks one seat per week.
Never: edit another seat's files, pause/rename seats, touch any isolated/out-of-scope folder, publish anything.
