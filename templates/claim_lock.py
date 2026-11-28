#!/usr/bin/env python3
"""Zero-dependency atomic claim lock for shared files (standard library only).

claim.sh calls this as:
  python3 claim_lock.py --ledger LEDGER --halt-file HALT [globals] COMMAND ...

A claim creates a lock file with os.open(..., O_CREAT|O_EXCL) so a second
claim on the same folder (or topic, if no folder is given) fails. Every
claim and release is also appended to the JSONL ledger. If the HALT file
exists, write commands refuse to run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

STOPWORDS = {
    "a", "an", "and", "build", "check", "draft", "for", "in", "of",
    "on", "or", "pass", "research", "run", "task", "the", "to", "with",
}


def now_local_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def lock_dir_for(ledger: Path) -> Path:
    return ledger.parent / "locks"


def lock_key(folder: str, topic: str) -> str:
    raw = folder.strip().rstrip("/") or topic.strip().lower()
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("_") or "default"
    return safe[:120]


def lock_path(ledger: Path, folder: str, topic: str) -> Path:
    return lock_dir_for(ledger) / (lock_key(folder, topic) + ".lock")


def read_lock(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"raw": "unreadable"}


def is_stale_file(path: Path, payload: dict | None, stale_hours: float, ref: datetime) -> bool:
    started_raw = str((payload or {}).get("started", "")).strip()
    if started_raw:
        try:
            started = datetime.fromisoformat(started_raw)
        except ValueError:
            started = None
        else:
            if started.tzinfo is None:
                started = started.replace(tzinfo=ref.tzinfo)
            return (ref - started) >= timedelta(hours=stale_hours)
    if not path.exists():
        return False
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=ref.tzinfo)
    return (ref - mtime) >= timedelta(hours=stale_hours)


def acquire_lock(path: Path, payload: dict, stale_hours: float, ref: datetime) -> tuple[str, dict | None]:
    """Atomically create the lock file. Returns (CLAIMED|CONFLICT|STALE_CLEARED, existing)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        existing = read_lock(path)
        if is_stale_file(path, existing, stale_hours, ref):
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
            try:
                fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                return "CONFLICT", read_lock(path)
            try:
                os.write(fd, data.encode("utf-8"))
            finally:
                os.close(fd)
            return "STALE_CLEARED", existing
        return "CONFLICT", existing
    try:
        os.write(fd, data.encode("utf-8"))
    finally:
        os.close(fd)
    return "CLAIMED", None


def release_lock(path: Path) -> bool:
    try:
        os.unlink(path)
        return True
    except FileNotFoundError:
        return False


def load_latest_claims(ledger: Path) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    if not ledger.exists():
        return latest
    for lineno, raw in enumerate(ledger.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON at {ledger}:{lineno}: {exc}") from exc
        cid = str(row.get("id", "")).strip()
        if cid:
            latest[cid] = row
    return latest


def next_claim_id(latest: dict[str, dict]) -> str:
    nums = []
    for cid in latest:
        m = re.fullmatch(r"CLM-(\d+)", cid)
        if m:
            nums.append(int(m.group(1)))
    return f"CLM-{(max(nums) + 1) if nums else 1:03d}"


def find_conflicts(
    latest: dict[str, dict],
    topic: str,
    folder: str,
    owner: str,
    overlap_threshold: float = 0.5,
    *,
    stale_hours: float | None = None,
    ref_time: datetime | None = None,
    ledger: Path | None = None,
) -> list[dict]:
    req_tokens = tokenize(topic)
    norm_folder = folder.strip().rstrip("/")
    conflicts = []
    for row in latest.values():
        if row.get("state") != "open":
            continue
        if stale_hours is not None and ref_time is not None and ledger is not None:
            lp = lock_path(ledger, str(row.get("folder", "")), str(row.get("topic", "")))
            if is_stale_file(lp, read_lock(lp) or row, stale_hours, ref_time):
                continue
        row_folder = str(row.get("folder", "")).strip().rstrip("/")
        if norm_folder and row_folder and norm_folder == row_folder:
            conflicts.append(row)
            continue
        if not norm_folder:
            row_tokens = tokenize(str(row.get("topic", "")))
            if req_tokens and row_tokens:
                shared = req_tokens & row_tokens
                denom = min(len(req_tokens), len(row_tokens))
                if denom > 0 and (len(shared) / denom) >= overlap_threshold:
                    conflicts.append(row)
    return conflicts


def append_row(ledger: Path, row: dict) -> None:
    """Append one JSONL row, taking a short O_EXCL lock on the ledger itself."""
    ledger.parent.mkdir(parents=True, exist_ok=True)
    gate = Path(str(ledger) + ".lock")
    deadline = time.time() + 5
    fd = None
    while True:
        try:
            fd = os.open(str(gate), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            break
        except FileExistsError:
            if time.time() > deadline:
                # Stale gate: if older than 30s, clear and retry once more.
                try:
                    if time.time() - gate.stat().st_mtime > 30:
                        gate.unlink()
                        continue
                except FileNotFoundError:
                    continue
                raise TimeoutError(f"Timed out waiting for {gate}")
            time.sleep(0.05)
    try:
        with ledger.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    finally:
        os.close(fd)
        try:
            os.unlink(gate)
        except FileNotFoundError:
            pass


def check_halt(halt_file: Path) -> bool:
    return halt_file.exists()


def emit(obj: dict, *, stream=sys.stdout) -> None:
    print(json.dumps(obj, indent=2), file=stream)


def run_self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ledger = root / "desk" / "claims.jsonl"
        halt = root / "desk" / "HALT"
        halt.parent.mkdir(parents=True, exist_ok=True)

        halt.write_text("STOP\n", encoding="utf-8")
        rc = main(["--ledger", str(ledger), "--halt-file", str(halt),
                   "claim", "--topic", "blocked", "--owner", "a", "--done-when", "x", "--folder", "work/a"])
        assert rc == 3, f"HALT should block claims, got {rc}"
        halt.unlink()

        rc = main(["--ledger", str(ledger), "--halt-file", str(halt),
                   "claim", "--topic", "First task", "--owner", "bot-a",
                   "--done-when", "shipped", "--folder", "work/a"])
        assert rc == 0, f"first claim should succeed, got {rc}"
        latest = load_latest_claims(ledger)
        assert "CLM-001" in latest and latest["CLM-001"]["state"] == "open"
        lp = lock_path(ledger, "work/a", "First task")
        assert lp.exists(), "lock file should exist after claim"

        rc = main(["--ledger", str(ledger), "--halt-file", str(halt),
                   "claim", "--topic", "Second task", "--owner", "bot-b",
                   "--done-when", "shipped", "--folder", "work/a"])
        assert rc == 2, f"second claim should fail, got {rc}"

        rc = main(["--ledger", str(ledger), "--halt-file", str(halt),
                   "release", "--id", "CLM-001"])
        assert rc == 0, f"release should succeed, got {rc}"
        assert not lp.exists(), "lock file should be gone after release"
        latest = load_latest_claims(ledger)
        assert latest["CLM-001"]["state"] == "released"

        rc = main(["--ledger", str(ledger), "--halt-file", str(halt),
                   "claim", "--topic", "Second task", "--owner", "bot-b",
                   "--done-when", "shipped", "--folder", "work/a"])
        assert rc == 0, f"claim after release should succeed, got {rc}"

        # stale: backdate the new lock and confirm a later claim clears it
        lp2 = lock_path(ledger, "work/a", "Second task")
        payload = json.loads(lp2.read_text(encoding="utf-8"))
        payload["started"] = (datetime.now().astimezone() - timedelta(hours=30)).isoformat(timespec="seconds")
        lp2.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        # also mark ledger row old so list flags it
        rc = main(["--ledger", str(ledger), "--halt-file", str(halt), "--stale-hours", "24",
                   "claim", "--topic", "Third", "--owner", "bot-c",
                   "--done-when", "shipped", "--folder", "work/a"])
        assert rc == 0, f"stale lock should be reclaimable, got {rc}"

    print("SELF-TEST PASS: halt-gate, claim, second-claim-fails, release, reclaim-after-release, stale-reclaim")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Atomic claim lock and append-only claim ledger (standard library only)."
    )
    parser.add_argument("--ledger", default="./desk/claims.jsonl", help="Path to append-only claims.jsonl")
    parser.add_argument("--halt-file", default="./desk/HALT", help="Path to HALT sentinel file")
    parser.add_argument("--stale-hours", type=float, default=24.0,
                        help="Hours before an open lock is treated as stale and can be reclaimed")
    parser.add_argument("--self-test", action="store_true", help="Run offline self-test suite")

    sub = parser.add_subparsers(dest="command")

    p_list = sub.add_parser("list", help="List open claims and flag stale ones")
    p_list.add_argument("--all", action="store_true", help="Include released, done, and dropped claims")

    p_check = sub.add_parser("check", help="Check whether a topic or folder is already claimed")
    p_check.add_argument("--topic", required=True)
    p_check.add_argument("--folder", default="")
    p_check.add_argument("--owner", required=True)

    p_claim = sub.add_parser("claim", help="Acquire an exclusive lock and append an open claim")
    p_claim.add_argument("--id", dest="claim_id", default="")
    p_claim.add_argument("--topic", required=True)
    p_claim.add_argument("--owner", required=True)
    p_claim.add_argument("--agent-id", default="unknown")
    p_claim.add_argument("--folder", default="")
    p_claim.add_argument("--done-when", required=True)

    p_release = sub.add_parser("release", help="Release a claim by id or folder and remove its lock file")
    p_release.add_argument("--id", dest="claim_id", default="")
    p_release.add_argument("--folder", default="")
    p_release.add_argument("--reason", default="")

    p_close = sub.add_parser("close", help="Alias of release; append a done or dropped row")
    p_close.add_argument("--id", dest="claim_id", default="")
    p_close.add_argument("--folder", default="")
    p_close.add_argument("--state", choices=["done", "dropped", "released"], default="done")
    p_close.add_argument("--proof", default="")
    p_close.add_argument("--reason", default="")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if not args.command:
        parser.print_help()
        return 0

    ledger = Path(args.ledger)
    halt_file = Path(args.halt_file)
    latest = load_latest_claims(ledger)
    ref_time = datetime.now().astimezone()

    if args.command == "list":
        rows = []
        for cid in sorted(latest):
            row = latest[cid]
            if not args.all and row.get("state") != "open":
                continue
            item = dict(row)
            lp = lock_path(ledger, str(row.get("folder", "")), str(row.get("topic", "")))
            item["stale"] = is_stale_file(lp, read_lock(lp) or row, args.stale_hours, ref_time)
            item["lock_file"] = str(lp)
            rows.append(item)
        emit({"count": len(rows), "claims": rows})
        return 0

    if args.command == "check":
        conflicts = find_conflicts(
            latest, args.topic, args.folder, args.owner,
            stale_hours=args.stale_hours, ref_time=ref_time, ledger=ledger,
        )
        status = "CONFLICT" if conflicts else "FREE"
        emit({"status": status, "conflicts": conflicts})
        return 2 if conflicts else 0

    if check_halt(halt_file):
        emit({"status": "HALTED", "halt_file": str(halt_file)}, stream=sys.stderr)
        return 3

    if args.command == "claim":
        conflicts = find_conflicts(
            latest, args.topic, args.folder, args.owner,
            stale_hours=args.stale_hours, ref_time=ref_time, ledger=ledger,
        )
        lp = lock_path(ledger, args.folder, args.topic)
        cid = args.claim_id.strip() or next_claim_id(latest)
        row = {
            "id": cid,
            "topic": args.topic.strip(),
            "owner": args.owner.strip(),
            "agent_id": args.agent_id.strip(),
            "started": now_local_iso(),
            "folder": args.folder.strip(),
            "done_when": args.done_when.strip(),
            "state": "open",
            "lock_file": str(lp),
        }
        status, existing = acquire_lock(lp, row, args.stale_hours, ref_time)
        if status == "CONFLICT" or conflicts:
            emit({
                "status": "CONFLICT",
                "conflicts": conflicts or ([existing] if existing else []),
                "lock_file": str(lp),
            })
            return 2
        if status == "STALE_CLEARED" and existing:
            stale_id = str((existing or {}).get("id", "")).strip()
            if stale_id and stale_id in latest and latest[stale_id].get("state") == "open":
                dropped = dict(latest[stale_id])
                dropped["state"] = "dropped"
                dropped["closed_at"] = now_local_iso()
                dropped["reason"] = "stale lock reclaimed"
                append_row(ledger, dropped)
        append_row(ledger, row)
        emit({"status": "CLAIMED", "claim": row, "stale_cleared": status == "STALE_CLEARED"})
        return 0

    if args.command in {"release", "close"}:
        cid = (args.claim_id or "").strip()
        folder = (args.folder or "").strip()
        if not cid and folder:
            for row in latest.values():
                if row.get("state") == "open" and str(row.get("folder", "")).strip().rstrip("/") == folder.rstrip("/"):
                    cid = row["id"]
                    break
        if not cid or cid not in latest:
            emit({"status": "NOT_FOUND", "id": cid, "folder": folder}, stream=sys.stderr)
            return 1
        updated = dict(latest[cid])
        if args.command == "close":
            updated["state"] = args.state
            if getattr(args, "proof", ""):
                updated["proof"] = args.proof.strip()
        else:
            updated["state"] = "released"
        updated["closed_at"] = now_local_iso()
        if getattr(args, "reason", ""):
            updated["reason"] = args.reason.strip()
        lp = lock_path(ledger, str(updated.get("folder", "")), str(updated.get("topic", "")))
        release_lock(lp)
        append_row(ledger, updated)
        emit({"status": "RELEASED" if args.command == "release" else "CLOSED", "claim": updated})
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
