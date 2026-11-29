# Changelog

## v1.1.0 (unreleased, staged locally)
- Sibling repo renamed: `no-bullshit-goggles` is now `source-check` (SPEC.md copy, CI sibling checkout and consistency test updated). Part of the keymaker portfolio.
- claim_lock.py: claim IDs allocated inside a ledger gate (no duplicate IDs under concurrency); atomic `os.rename()` stale reclaim with heartbeats (`renew`); lock rolled back in `finally` on conflict or error; `release`/`close` require `--owner` (`--force` logged); double release never touches the next holder; `list` reports orphan locks; corrupt ledger lines skipped with a warning; single-write + fsync appends; crashed gate recovered by PID/age; folder keys normalized relative to ORG_ROOT and hashed; release allowed under HALT (logged). A claim hard-killed between creating its lock and writing its ledger row no longer leaves a permanent orphan: the next `claim` removes locks with no open row once they are older than the gate-stale window (T8 residual; `claim` output adds `orphans_swept`).
- New SPEC.md (shared with source-check): approval tiers renamed A0/A1/A2, source tiers S0–S5, one claims protocol.
- Approval matrix: "three tiers plus an optional standing exception, off by default".
- GLOSSARY.md, 2-minute quickstart, platform adapter table, "What this does NOT do".
- tests/ (regression tests for F09, F10, F11, F14, F16, F17, F31) and a CI workflow (Python 3.10/3.13 × Linux/macOS/Windows).
- LICENSE holder set; SECURITY.md and an issue template added.

## v1.0.0
- Initial release.
