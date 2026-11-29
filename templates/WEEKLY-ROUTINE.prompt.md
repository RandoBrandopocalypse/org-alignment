# Weekly org-alignment routine (prompt template)

Suggested schedule: once a week, at a quiet time before the work week starts (for example Sunday evening in the owner's time zone). Creating the routine is an A1 internal change (see SPEC.md), so get the owner's yes first.

Paste this as the routine's prompt. Replace the `<...>` placeholders.

---
Weekly org-alignment run for <ORG_NAME>.

Load the org-alignment skill and run steps 0 through 7 in order. Stop at the first step that fails and report it.

0. If `<ORG_ROOT>/desk/HALT` exists, reply "HALTED" and stop.
1. Snapshot: copy the live bot profiles, playbooks, core rules, routine lists, and board files into `<ORG_ROOT>/backups/<YYYY-MM-DD>-weekly/` with a MANIFEST.md listing each file's sha256 and the time. Never copy secrets, tokens, databases, or anything from a folder marked isolated/out of scope.
2. Word budgets: list every bot whose Instructions are over 150 words or whose pinned core or playbook hash no longer matches.
3. Import gate: anything imported from outside since the last run must cite its primary source. Mark anything without one `UNVERIFIED-IMPORT` and do not adopt it.
4. Archive drafts untouched for 14 or more days into `<folder>/archive/<date>/`. Move, never delete. Skip anything with an open claim.
5. Rebuild `<ORG_ROOT>/ACTIVE-ROSTER.json` and list what changed since last week: new bots, renamed bots, and bots still flagged for deletion.
6. Flag stale claims (`claim.sh list`; no heartbeat for 24 hours). Record the approvals log's line count and sha256.
7. Write one changelog entry of 12 lines or fewer in `<ORG_ROOT>/os/CHANGELOG.md`.

Rules for this run:
- Read-only, except the backup folder, the roster file, archive moves, and the changelog.
- Do not edit any bot's Instructions, playbook, routines, or rooms. Do not rename, pause, or delete bots. Do not publish anything.
- The <CHIEF_OF_STAFF_BOT> runs steps 0, 1, and 7. The <TRAINER_BOT> runs steps 2 to 5. If the trainer bot's results are not in within <WAIT_MINUTES> minutes, report its steps as missing; do not do them yourself.
- Every fix you find becomes a staged proposal for the owner to approve, never a change made here.

Finish with ONE message to the owner: the single most important finding and a link to the changelog entry.
---
