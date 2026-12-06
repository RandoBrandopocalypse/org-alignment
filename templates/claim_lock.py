#!/usr/bin/env python3
"""Zero-dependency claim lock for shared folders (Python 3.10+ standard library only).

Usage (claim.sh wraps this; on Windows call it with `python claim_lock.py ...`):
  python3 claim_lock.py --ledger LEDGER --halt-file HALT [globals] COMMAND ...

Commands: list, check, claim, renew, release, close.

Guarantees (each has a regression test in ../tests/):
- Every write command runs inside one ledger *gate* (an O_EXCL file next to the
  ledger). Claim IDs are allocated inside the gate, so parallel claims never
  share an ID (F09).
- A claim's lock file is created with O_CREAT|O_EXCL and stores the claim ID.
  If anything fails after the lock is created, the lock is rolled back in a
  `finally` block, so a CONFLICT or crash-path never leaks a lock (F11a/b).
- Staleness is computed from the lock's last heartbeat (`renew`), not only its
  start time. A stale lock is reclaimed with an atomic os.rename() to a
  `.stale.<pid>` name, so exactly one process wins (F10).
- `release`/`close` require --owner matching the claim owner (or --force,
  which is logged). A lock is only unlinked when its stored claim ID matches,
  so a stale double-release never deletes the next holder's lock (F11c/d).
- A torn or corrupt ledger line is skipped with a warning, never a crash.
  Appends are one write() + fsync. A crashed gate file is detected by its PID
  or age and recovered (F16).
- Folder keys are resolved relative to ORG_ROOT and hashed, so `work/a`,
  `./work/a` and `<ORG_ROOT>/work/a` are the same key and `work_a` is not (F17).
- HALT blocks claim/renew, but release/close still run (logged) so agents can
  clean up during an emergency stop.
- A claim hard-killed between creating its lock and writing its ledger row
  leaves a lock with no open row. `list` reports it, and the next `claim`
  removes it under the gate once it is older than the gate-stale window (T8).

Supported filesystems: local disks and NFSv3+ (O_EXCL and rename are atomic
there). Not supported: SMB/cloud-sync folders. Timestamps carry a UTC offset;
staleness across hosts assumes clocks within a few minutes of each other.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import socket
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

STOPWORDS = {
    "a", "an", "and", "build", "check", "draft", "for", "in", "of",
    "on", "or", "pass", "research", "run", "task", "the", "to", "with",
}
GATE_WAIT_SECONDS = 10.0
GATE_STALE_SECONDS = 30.0
GATE_EMPTY_GRACE_SECONDS = 2.0

EXIT_OK, EXIT_ERR, EXIT_CONFLICT, EXIT_HALTED, EXIT_NOT_OWNER, EXIT_GATE = 0, 1, 2, 3, 4, 5

_WARNINGS: list[str] = []


def warn(msg: str) -> None:
    _WARNINGS.append(msg)
    print(json.dumps({"warning": msg}), file=sys.stderr)


def now_local() -> datetime:
    return datetime.now().astimezone()


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def parse_ts(raw: str, ref: datetime) -> datetime | None:
    raw = str(raw or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ref.tzinfo)
    return dt


def tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


# ---------------------------------------------------------------- keys / paths

def org_root_for(ledger: Path, explicit: str = "") -> Path:
    root = explicit or os.environ.get("ORG_ROOT", "")
    if root:
        return Path(root).resolve()
    # Default layout: <ORG_ROOT>/desk/claims.jsonl
    return ledger.resolve().parent.parent


def _canonical(p: Path) -> str:
    """Absolute, symlink-resolved, case-folded (Windows only) form of a path.

    org_root is resolved, so the folder must be too: on macOS the temp dir
    /var/... is really /private/var/..., and on Windows a short 8.3 name such
    as RUNNER~1 expands to the long name. Without this, the same folder given
    as an absolute path got a different key than its relative form.
    """
    s = os.path.normpath(str(p))
    try:
        s = str(Path(s).resolve())
    except OSError:
        s = os.path.abspath(s)
    return os.path.normcase(s)


def normalize_folder(folder: str, org_root: Path) -> str:
    folder = (folder or "").strip()
    if not folder:
        return ""
    p = Path(folder)
    if not p.is_absolute():
        p = org_root / p
    full, root = _canonical(p), _canonical(org_root)
    if full == root:
        return "."
    prefix = root if root.endswith(os.sep) else root + os.sep
    if full.startswith(prefix):
        return PurePosixPath(*Path(full[len(prefix):]).parts).as_posix() or "."
    return PurePosixPath(*Path(full).parts).as_posix()


# Windows reports a file that another process has open, or is deleting, as
# PermissionError (not FileExistsError / FileNotFoundError). Treat it as busy.
_BUSY = (FileExistsError, PermissionError) if os.name == "nt" else (FileExistsError,)


def _unlink_retry(path: Path, tries: int = 200) -> None:
    for _ in range(tries):
        try:
            os.unlink(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if os.name != "nt":
                raise
            time.sleep(0.01)
    os.unlink(path)


def lock_key(norm_folder: str, topic: str) -> str:
    if norm_folder:
        basis = "folder:" + norm_folder
        readable = norm_folder
    else:
        norm_topic = " ".join(topic.lower().split())
        basis = "topic:" + norm_topic
        readable = "topic-" + norm_topic
    prefix = re.sub(r"[^A-Za-z0-9._-]+", "_", readable).strip("_")[:48] or "default"
    return f"{prefix}-{hashlib.sha256(basis.encode('utf-8')).hexdigest()[:16]}"


def lock_dir_for(ledger: Path) -> Path:
    return ledger.parent / "locks"


def lock_path(ledger: Path, norm_folder: str, topic: str) -> Path:
    return lock_dir_for(ledger) / (lock_key(norm_folder, topic) + ".lock")


def read_json_file(path: Path) -> dict | None:
    try:
        txt = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        return {"raw": "unreadable"}
    try:
        data = json.loads(txt)
        return data if isinstance(data, dict) else {"raw": "unreadable"}
    except json.JSONDecodeError:
        return {"raw": "unreadable"}


def last_beat(payload: dict | None, path: Path, ref: datetime) -> datetime | None:
    payload = payload or {}
    for key in ("heartbeat", "started"):
        dt = parse_ts(payload.get(key, ""), ref)
        if dt is not None:
            return dt
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=ref.tzinfo)
    except FileNotFoundError:
        return None


def is_stale_file(path: Path, payload: dict | None, stale_hours: float, ref: datetime) -> bool:
    beat = last_beat(payload, path, ref)
    if beat is None:
        return False
    return (ref - beat) >= timedelta(hours=stale_hours)


def write_atomic(path: Path, payload: dict) -> None:
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


# ---------------------------------------------------------------- ledger gate

def _pid_alive(pid: int) -> bool:
    if os.name == "nt":  # os.kill(pid, 0) terminates processes on Windows; rely on age.
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _gate_is_stale(gate: Path) -> dict | None:
    """The gate's contents if it is stale, else None."""
    try:
        age = time.time() - gate.stat().st_mtime
    except OSError:  # gone, or (Windows) being deleted right now
        return None
    info = read_json_file(gate) or {}
    if age > GATE_STALE_SECONDS:
        return info
    pid = info.get("pid")
    if isinstance(pid, int) and info.get("host") == socket.gethostname():
        return None if _pid_alive(pid) else info
    # Empty/unreadable gate: only the no-hard-link fallback can leave one (crashed between create and write).
    return info if "pid" not in info and age > GATE_EMPTY_GRACE_SECONDS else None


class LedgerGate:
    """Exclusive gate for every read-modify-write of the ledger.

    The gate file appears with its owner already written (hard link of a finished temp file), so a
    live holder's gate is never empty, and each holder deletes only a gate carrying its own token."""

    def __init__(self, ledger: Path, wait: float = GATE_WAIT_SECONDS):
        self.gate = Path(str(ledger) + ".gate")
        self.wait = wait
        self.token = f"{os.getpid()}.{time.time_ns()}"

    def _place(self, src: Path) -> None:
        """Create the gate with src's contents. Never replaces an existing gate."""
        try:
            os.link(src, self.gate)
            return
        except _BUSY:
            raise
        except OSError:  # filesystem without hard links
            pass
        body = src.read_bytes()
        fd = os.open(str(self.gate), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        try:
            os.write(fd, body)
        finally:
            os.close(fd)

    def _recover(self, stale: dict) -> None:
        if (read_json_file(self.gate) or {}).get("token") != stale.get("token"):
            return  # replaced since we looked (a waiter can be paused between reading the gate and deciding)
        stale_name = self.gate.with_name(self.gate.name + f".stale.{os.getpid()}.{time.time_ns()}")
        try:
            os.rename(self.gate, stale_name)  # atomic: one recoverer wins
        except (FileNotFoundError, PermissionError):
            return
        if (read_json_file(stale_name) or {}).get("token") != stale.get("token"):
            try:  # a new holder's gate replaced the stale one after we looked: put it back
                self._place(stale_name)
            except OSError:
                pass
        else:
            warn(f"recovered stale ledger gate {self.gate.name}")
        _unlink_retry(stale_name)

    def __enter__(self) -> "LedgerGate":
        self.gate.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "at": iso(now_local()),
                           "token": self.token}).encode("utf-8")
        tmp = self.gate.with_name(self.gate.name + f".new.{self.token}")
        tmp.write_bytes(body)
        deadline = time.time() + self.wait
        try:
            while True:
                try:
                    self._place(tmp)
                    return self
                except _BUSY:
                    stale = _gate_is_stale(self.gate)
                    if stale is not None:
                        self._recover(stale)
                        continue
                    if time.time() > deadline:
                        raise TimeoutError(f"Timed out waiting for ledger gate {self.gate}")
                    time.sleep(0.02)
        finally:
            _unlink_retry(tmp)

    def __exit__(self, *exc) -> None:
        if (read_json_file(self.gate) or {}).get("token") == self.token:
            _unlink_retry(self.gate)


def load_latest_claims(ledger: Path) -> dict[str, dict]:
    """Newest line per id wins. Corrupt lines are skipped with a warning."""
    latest: dict[str, dict] = {}
    if not ledger.exists():
        return latest
    for lineno, raw in enumerate(ledger.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            warn(f"skipped corrupt ledger line {ledger.name}:{lineno}")
            continue
        if not isinstance(row, dict):
            warn(f"skipped non-object ledger line {ledger.name}:{lineno}")
            continue
        cid = str(row.get("id", "")).strip()
        if cid:
            latest[cid] = row
    return latest


def append_row(ledger: Path, row: dict) -> None:
    """Append one JSONL row with a single write() + fsync. Caller holds the gate."""
    ledger.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(row, ensure_ascii=False) + "\n"
    with open(ledger, "a+b") as fh:
        fh.seek(0, os.SEEK_END)
        if fh.tell() > 0:
            fh.seek(-1, os.SEEK_END)
            if fh.read(1) != b"\n":  # torn previous line: start a fresh line
                data = "\n" + data
        fh.seek(0, os.SEEK_END)
        fh.write(data.encode("utf-8"))
        fh.flush()
        os.fsync(fh.fileno())


def next_claim_id(latest: dict[str, dict]) -> str:
    nums = [int(m.group(1)) for cid in latest if (m := re.fullmatch(r"CLM-(\d+)", cid))]
    return f"CLM-{(max(nums) + 1) if nums else 1:03d}"


# ---------------------------------------------------------------- conflicts

def find_conflicts(latest, topic, norm_folder, *, stale_hours, ref_time, ledger, org_root) -> list[dict]:
    req_tokens = tokenize(topic)
    conflicts = []
    for row in latest.values():
        if row.get("state") != "open":
            continue
        row_folder = normalize_folder(str(row.get("folder", "")), org_root)
        lp = lock_path(ledger, row_folder, str(row.get("topic", "")))
        lock = read_json_file(lp)
        if lock is None or lock.get("id") != row.get("id"):
            continue  # ledger says open but it holds no lock: shown by `list` as lockless
        if is_stale_file(lp, lock, stale_hours, ref_time):
            continue
        if norm_folder and row_folder and norm_folder == row_folder:
            conflicts.append(row)
            continue
        if not norm_folder:
            row_tokens = tokenize(str(row.get("topic", "")))
            if req_tokens and row_tokens:
                shared = req_tokens & row_tokens
                denom = min(len(req_tokens), len(row_tokens))
                if denom and len(shared) / denom >= 0.5:
                    conflicts.append(row)
    return conflicts


def emit(obj: dict, *, stream=sys.stdout) -> None:
    if _WARNINGS:
        obj = dict(obj, warnings=list(_WARNINGS))
    print(json.dumps(obj, indent=2), file=stream)


# ---------------------------------------------------------------- commands

def cmd_list(args, ledger, org_root, ref) -> int:
    latest = load_latest_claims(ledger)
    rows, held = [], set()
    for cid in sorted(latest):
        row = latest[cid]
        if not args.all and row.get("state") != "open":
            continue
        item = dict(row)
        if row.get("state") == "open":
            nf = normalize_folder(str(row.get("folder", "")), org_root)
            lp = lock_path(ledger, nf, str(row.get("topic", "")))
            lock = read_json_file(lp)
            item["lock_file"] = str(lp)
            item["lock_held"] = bool(lock and lock.get("id") == cid)
            item["stale"] = is_stale_file(lp, lock or row, args.stale_hours, ref)
            if item["lock_held"]:
                held.add(lp.name)
        rows.append(item)
    orphans = []
    ld = lock_dir_for(ledger)
    if ld.exists():
        for lp in sorted(ld.glob("*.lock")):
            if lp.name not in held:
                lock = read_json_file(lp) or {}
                orphans.append({"lock_file": str(lp), "id": lock.get("id"), "owner": lock.get("owner")})
    emit({"count": sum(1 for r in rows if r.get("state") == "open"), "claims": rows,
          "orphan_locks": orphans})
    return EXIT_OK


def cmd_check(args, ledger, org_root, ref) -> int:
    nf = normalize_folder(args.folder, org_root)
    conflicts = find_conflicts(load_latest_claims(ledger), args.topic, nf, stale_hours=args.stale_hours,
                               ref_time=ref, ledger=ledger, org_root=org_root)
    emit({"status": "CONFLICT" if conflicts else "FREE", "conflicts": conflicts})
    return EXIT_CONFLICT if conflicts else EXIT_OK


def _reclaim(lp: Path, latest: dict, ledger: Path, stale_hours: float, ref: datetime) -> tuple[bool, dict | None]:
    """Lock exists. Reclaim it atomically if stale or orphaned. Caller holds the gate."""
    existing = read_json_file(lp)
    if existing is None:
        return True, None
    eid = str(existing.get("id", ""))
    orphan = not eid or latest.get(eid, {}).get("state") != "open"
    if not orphan and not is_stale_file(lp, existing, stale_hours, ref):
        return False, existing
    stale_name = lp.with_name(lp.name + f".stale.{os.getpid()}.{time.time_ns()}")
    try:
        os.rename(lp, stale_name)  # atomic: exactly one reclaimer wins
    except FileNotFoundError:
        return True, None
    moved = read_json_file(stale_name) or {}
    if str(moved.get("id", "")) != eid:  # someone replaced it between read and rename: put it back
        try:
            os.link(stale_name, lp)
            os.unlink(stale_name)
        except (FileExistsError, OSError):
            pass
        return False, moved
    os.unlink(stale_name)
    return True, dict(existing, _reason="orphan lock recovered" if orphan else "stale lock reclaimed")


def _sweep_orphans(ledger: Path, latest: dict, keep: Path) -> list[str]:
    """Remove locks that have no open ledger row (T8 residual: a claim hard-killed after creating its
    lock but before appending its row). Caller holds the gate, and every lock is created under the
    gate, so a lock without an open row can only belong to a dead claim. Locks younger than
    GATE_STALE_SECONDS are kept in case a slow holder's gate was recovered as stale."""
    swept: list[str] = []
    ld = lock_dir_for(ledger)
    if not ld.exists():
        return swept
    for lp in sorted(ld.glob("*.lock")):
        if lp == keep:
            continue  # the caller's own key is handled by _reclaim
        payload = read_json_file(lp)
        eid = str((payload or {}).get("id", ""))
        if eid and latest.get(eid, {}).get("state") == "open":
            continue
        try:
            if time.time() - lp.stat().st_mtime <= GATE_STALE_SECONDS:
                continue
        except FileNotFoundError:
            continue
        stale_name = lp.with_name(lp.name + f".stale.{os.getpid()}.{time.time_ns()}")
        try:
            os.rename(lp, stale_name)
            os.unlink(stale_name)
        except FileNotFoundError:
            continue
        warn(f"removed orphan lock {lp.name} (id {eid or 'unknown'}, no open ledger row)")
        swept.append(lp.name)
    return swept


def cmd_claim(args, ledger, org_root, ref) -> int:
    nf = normalize_folder(args.folder, org_root)
    lp = lock_path(ledger, nf, args.topic)
    lp.parent.mkdir(parents=True, exist_ok=True)
    with LedgerGate(ledger):
        latest = load_latest_claims(ledger)
        swept = _sweep_orphans(ledger, latest, lp)
        conflicts = find_conflicts(latest, args.topic, nf, stale_hours=args.stale_hours,
                                   ref_time=ref, ledger=ledger, org_root=org_root)
        if conflicts:
            emit({"status": "CONFLICT", "conflicts": conflicts, "lock_file": str(lp)})
            return EXIT_CONFLICT
        reclaimed = None
        if lp.exists():
            ok, info = _reclaim(lp, latest, ledger, args.stale_hours, ref)
            if not ok:
                emit({"status": "CONFLICT", "conflicts": [info] if info else [], "lock_file": str(lp)})
                return EXIT_CONFLICT
            reclaimed = info
        cid = args.claim_id.strip() or next_claim_id(latest)
        if cid in latest and latest[cid].get("state") == "open":
            emit({"status": "ERROR", "error": f"claim id {cid} is already open"}, stream=sys.stderr)
            return EXIT_ERR
        stamp = iso(now_local())
        row = {"id": cid, "topic": args.topic.strip(), "owner": args.owner.strip(),
               "agent_id": args.agent_id.strip(), "started": stamp, "heartbeat": stamp,
               "folder": nf, "done_when": args.done_when.strip(), "state": "open", "lock_file": str(lp)}
        created = False
        ok = False
        try:
            fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            created = True
            try:
                os.write(fd, (json.dumps(row, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
                os.fsync(fd)
            finally:
                os.close(fd)
            if reclaimed:
                old_id = str(reclaimed.get("id", ""))
                if old_id in latest and latest[old_id].get("state") == "open":
                    dropped = dict(latest[old_id], state="dropped", closed_at=stamp,
                                   reason=reclaimed.get("_reason", "stale lock reclaimed"))
                    append_row(ledger, dropped)
            append_row(ledger, row)
            ok = True
        except FileExistsError:
            emit({"status": "CONFLICT", "conflicts": [read_json_file(lp) or {}], "lock_file": str(lp)})
            return EXIT_CONFLICT
        finally:
            if created and not ok:  # roll back: never leave a lock without a ledger row
                try:
                    if (read_json_file(lp) or {}).get("id") == cid:
                        os.unlink(lp)
                except FileNotFoundError:
                    pass
    emit({"status": "CLAIMED", "claim": row, "stale_cleared": bool(reclaimed), "orphans_swept": swept})
    return EXIT_OK


def _owned_lock(ledger, org_root, row) -> Path:
    return lock_path(ledger, normalize_folder(str(row.get("folder", "")), org_root), str(row.get("topic", "")))


def cmd_renew(args, ledger, org_root, ref) -> int:
    with LedgerGate(ledger):
        latest = load_latest_claims(ledger)
        row = latest.get(args.claim_id)
        if not row or row.get("state") != "open":
            emit({"status": "NOT_FOUND", "id": args.claim_id}, stream=sys.stderr)
            return EXIT_ERR
        if row.get("owner") != args.owner:
            emit({"status": "NOT_OWNER", "id": args.claim_id}, stream=sys.stderr)
            return EXIT_NOT_OWNER
        lp = _owned_lock(ledger, org_root, row)
        lock = read_json_file(lp)
        if not lock or lock.get("id") != args.claim_id:
            emit({"status": "LOCK_LOST", "id": args.claim_id}, stream=sys.stderr)
            return EXIT_CONFLICT
        lock["heartbeat"] = iso(now_local())
        write_atomic(lp, lock)
    emit({"status": "RENEWED", "id": args.claim_id, "heartbeat": lock["heartbeat"]})
    return EXIT_OK


def cmd_release(args, ledger, org_root, ref, halted: bool) -> int:
    with LedgerGate(ledger):
        latest = load_latest_claims(ledger)
        cid = (args.claim_id or "").strip()
        if not cid and args.folder:
            nf = normalize_folder(args.folder, org_root)
            for row in latest.values():
                if row.get("state") == "open" and normalize_folder(str(row.get("folder", "")), org_root) == nf:
                    cid = row["id"]
                    break
        row = latest.get(cid)
        if not row:
            emit({"status": "NOT_FOUND", "id": cid, "folder": args.folder}, stream=sys.stderr)
            return EXIT_ERR
        if row.get("state") != "open":
            emit({"status": "ALREADY_CLOSED", "id": cid, "state": row.get("state")}, stream=sys.stderr)
            return EXIT_ERR
        if row.get("owner") != args.owner and not args.force:
            emit({"status": "NOT_OWNER", "id": cid, "hint": "use --force to override (logged)"}, stream=sys.stderr)
            return EXIT_NOT_OWNER
        updated = dict(row)
        updated["state"] = args.state if args.command == "close" else "released"
        if getattr(args, "proof", ""):
            updated["proof"] = args.proof.strip()
        updated["closed_at"] = iso(now_local())
        updated["closed_by"] = args.owner
        if args.force and row.get("owner") != args.owner:
            updated["forced"] = True
        if halted:
            updated["under_halt"] = True
        if args.reason:
            updated["reason"] = args.reason.strip()
        lp = _owned_lock(ledger, org_root, row)
        lock = read_json_file(lp)
        if lock and lock.get("id") == cid:  # only ever delete our own lock
            os.unlink(lp)
        append_row(ledger, updated)
    emit({"status": "RELEASED" if args.command == "release" else "CLOSED", "claim": updated})
    return EXIT_OK


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Claim lock and append-only claim ledger (standard library only).")
    parser.add_argument("--ledger", default="./desk/claims.jsonl")
    parser.add_argument("--halt-file", default="./desk/HALT")
    parser.add_argument("--org-root", default="", help="Folder keys resolve relative to this (default: $ORG_ROOT or ledger/../..)")
    parser.add_argument("--stale-hours", type=float, default=24.0, help="Hours since last heartbeat before a lock is stale")
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("list", help="List open claims, stale flags and orphan locks")
    p.add_argument("--all", action="store_true")

    p = sub.add_parser("check")
    p.add_argument("--topic", required=True)
    p.add_argument("--folder", default="")
    p.add_argument("--owner", required=True)

    p = sub.add_parser("claim")
    p.add_argument("--id", dest="claim_id", default="")
    p.add_argument("--topic", required=True)
    p.add_argument("--owner", required=True)
    p.add_argument("--agent-id", default="unknown")
    p.add_argument("--folder", default="")
    p.add_argument("--done-when", required=True)

    p = sub.add_parser("renew", help="Heartbeat: keep a long-running claim from going stale")
    p.add_argument("--id", dest="claim_id", required=True)
    p.add_argument("--owner", required=True)

    for name in ("release", "close"):
        p = sub.add_parser(name)
        p.add_argument("--id", dest="claim_id", default="")
        p.add_argument("--folder", default="")
        p.add_argument("--owner", required=True, help="Must match the claim owner unless --force")
        p.add_argument("--force", action="store_true", help="Release someone else's claim (logged)")
        p.add_argument("--reason", default="")
        if name == "close":
            p.add_argument("--state", choices=["done", "dropped", "released"], default="done")
            p.add_argument("--proof", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    _WARNINGS.clear()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return run_self_test()
    if not args.command:
        parser.print_help()
        return EXIT_OK
    ledger = Path(args.ledger)
    org_root = org_root_for(ledger, args.org_root)
    ref = now_local()
    halted = Path(args.halt_file).exists()
    try:
        if args.command == "list":
            return cmd_list(args, ledger, org_root, ref)
        if args.command == "check":
            return cmd_check(args, ledger, org_root, ref)
        if args.command in {"release", "close"}:
            return cmd_release(args, ledger, org_root, ref, halted)
        if halted:
            emit({"status": "HALTED", "halt_file": str(args.halt_file)}, stream=sys.stderr)
            return EXIT_HALTED
        if args.command == "claim":
            return cmd_claim(args, ledger, org_root, ref)
        if args.command == "renew":
            return cmd_renew(args, ledger, org_root, ref)
    except TimeoutError as exc:
        emit({"status": "GATE_TIMEOUT", "error": str(exc)}, stream=sys.stderr)
        return EXIT_GATE
    return EXIT_ERR


def run_self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ledger, halt = root / "desk" / "claims.jsonl", root / "desk" / "HALT"
        base = ["--ledger", str(ledger), "--halt-file", str(halt)]
        halt.parent.mkdir(parents=True)
        halt.write_text("STOP\n")
        assert main(base + ["claim", "--topic", "t", "--owner", "a", "--done-when", "x", "--folder", "w/a"]) == 3
        halt.unlink()
        assert main(base + ["claim", "--topic", "t", "--owner", "a", "--done-when", "x", "--folder", "w/a"]) == 0
        assert main(base + ["claim", "--topic", "u", "--owner", "b", "--done-when", "x", "--folder", "./w/a"]) == 2
        assert main(base + ["release", "--id", "CLM-001", "--owner", "b"]) == 4
        assert main(base + ["renew", "--id", "CLM-001", "--owner", "a"]) == 0
        assert main(base + ["release", "--id", "CLM-001", "--owner", "a"]) == 0
        assert main(base + ["claim", "--topic", "u", "--owner", "b", "--done-when", "x", "--folder", "w/a"]) == 0
        assert main(base + ["release", "--id", "CLM-001", "--owner", "a"]) == 1  # double release refused
        assert lock_path(ledger, "w/a", "").exists()
    print("SELF-TEST PASS: halt-gate, claim, path-normalized conflict, owner check, renew, release, double-release refused")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
