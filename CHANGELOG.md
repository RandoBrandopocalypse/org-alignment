# Changelog

## Unreleased
- Raised the minimum Python to 3.12, matching virgil-gate (Python 3.10 reached end of life Oct 1, 2026). `tests/test_python_floor.py` fails if the README, skills, code docstrings or CI matrix name a different minimum than `PYTHON_FLOOR` in that test.
- Fixed: parallel claims could rarely get the same claim ID (seen on loaded macOS CI runners). A claim that was paused after creating the ledger gate file but before writing its process ID into it left an empty gate, and after 2 seconds other claims treated that as a crashed gate, removed it, and entered too. The gate file now appears with its owner already written (hard link of a finished temp file), a claim only deletes a gate carrying its own token, and stale-gate recovery puts back a live gate it moved by mistake. On a filesystem without hard links the old create-then-write path is still used.

## v1.1.1 (2026-11-29)
- Fixed: the claim lock now treats a folder the same way however you name it on macOS and Windows. On macOS the temp folder `/var/...` is really `/private/var/...`, and on Windows a short name like `RUNNER~1` is the same folder as its long name; an absolute path could get a different lock than the relative path, so two claims on one folder could both succeed. Folder paths are now resolved the same way as the org root (and compared case-insensitively on Windows).
- Fixed: on Windows, parallel claims could fail when the ledger gate file was briefly held open or being deleted by another claim (Windows reports this as "permission denied"). The gate now waits and retries instead of crashing.
- Tests: new symlinked-root regression test; failing parallel runs now show the error output. CI is green on Linux, macOS and Windows with Python 3.10 and 3.13.

## v1.1.0 (2026-11-29)
- Sibling repo renamed: the earlier working name of the sibling repo is now `source-check` (SPEC.md copy, CI sibling checkout and consistency test updated). Part of the keymaker portfolio.
- claim_lock.py: claim IDs allocated inside a ledger gate (no duplicate IDs under concurrency); atomic `os.rename()` stale reclaim with heartbeats (`renew`); lock rolled back in `finally` on conflict or error; `release`/`close` require `--owner` (`--force` logged); double release never touches the next holder; `list` reports orphan locks; corrupt ledger lines skipped with a warning; single-write + fsync appends; crashed gate recovered by PID/age; folder keys normalized relative to ORG_ROOT and hashed; release allowed under HALT (logged). A claim hard-killed between creating its lock and writing its ledger row no longer leaves a permanent orphan: the next `claim` removes locks with no open row once they are older than the gate-stale window (T8 residual; `claim` output adds `orphans_swept`).
- New SPEC.md (shared with source-check): approval tiers renamed A0/A1/A2, source tiers S0–S5, one claims protocol.
- Approval matrix: "three tiers plus an optional standing exception, off by default".
- GLOSSARY.md, 2-minute quickstart, platform adapter table, "What this does NOT do".
- tests/ (regression tests for F09, F10, F11, F14, F16, F17, F31) and a CI workflow (Python 3.10/3.13 × Linux/macOS/Windows).
- LICENSE holder set; SECURITY.md and an issue template added.

## v1.0.0
- Initial release.
