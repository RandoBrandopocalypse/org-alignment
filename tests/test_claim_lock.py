"""Regression tests for templates/claim_lock.py.

Each test maps to a Consultant Brief finding (F09, F10, F11, F16, F17, F31) and
to test plan section D. Run: python -m unittest discover -s tests -v
Standard library only; works on Linux, macOS and Windows.
"""
from __future__ import annotations

import datetime as dt
import json
import multiprocessing as mp
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = Path(os.environ.get("CLAIM_LOCK_SCRIPT", HERE.parent / "templates" / "claim_lock.py")).resolve()
sys.path.insert(0, str(SCRIPT.parent))
import claim_lock as cl  # noqa: E402


def _stale_worker(ledger: str, i: int, q) -> None:
    import contextlib
    import io
    orig = cl.is_stale_file

    def slow(*a, **k):
        r = orig(*a, **k)
        time.sleep(0.2)  # widen the read-then-reclaim window (brief t_stale_det.py)
        return r

    cl.is_stale_file = slow
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = cl.main(["--ledger", ledger, "--halt-file", ledger + ".HALT", "claim", "--topic", f"s{i}",
                      "--owner", f"b{i}", "--done-when", "x", "--folder", "work/s"])
    q.put(rc)


def _stalled_gate_worker(ledger: str, q) -> None:
    orig = cl.socket.gethostname

    def stall():
        cl.socket.gethostname = orig
        time.sleep(1.5)  # a holder descheduled while taking the gate (seen on loaded macOS runners)
        return orig()

    cl.socket.gethostname = stall
    cl.GATE_EMPTY_GRACE_SECONDS = 0.5
    q.put("go")
    with cl.LedgerGate(Path(ledger)):
        t_in = time.time()
        time.sleep(0.5)
        t_out = time.time()
    q.put((t_in, t_out))


class ClaimLockTests(unittest.TestCase):
    def setUp(self):
        # The README quickstart exports ORG_ROOT; these tests build their own root, so ignore it.
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("ORG_ROOT", None)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.desk = self.root / "desk"
        self.desk.mkdir()
        self.ledger = self.desk / "claims.jsonl"
        self.halt = self.desk / "HALT"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cl(self, *args, timeout=60):
        cmd = [sys.executable, str(SCRIPT), "--ledger", str(self.ledger), "--halt-file", str(self.halt), *args]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = p.stdout.strip() or p.stderr.strip()
        try:
            data = json.loads(out) if out else {}
        except json.JSONDecodeError:
            data = {"raw": out}
        return p.returncode, data, p.stderr

    def claim(self, topic, owner, folder=""):
        args = ["claim", "--topic", topic, "--owner", owner, "--done-when", "x"]
        if folder:
            args += ["--folder", folder]
        return self.run_cl(*args)

    def rows(self):
        return [json.loads(l) for l in self.ledger.read_text().splitlines() if l.strip().startswith("{") and l.strip().endswith("}")]

    def parallel(self, argsets):
        procs = [subprocess.Popen([sys.executable, str(SCRIPT), "--ledger", str(self.ledger), "--halt-file",
                                   str(self.halt), *a], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for a in argsets]
        out = []
        for p in procs:
            so, se = p.communicate(timeout=120)
            out.append((p.returncode, so if p.returncode == 0 else so + se))  # keep stderr for failures
        return out

    def test_self_test(self):
        p = subprocess.run([sys.executable, str(SCRIPT), "--self-test"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    # D: 30 parallel claims on the same folder -> exactly 1 winner (already correct upstream)
    def test_same_folder_one_winner(self):
        res = self.parallel([["claim", "--topic", f"t{i}", "--owner", f"b{i}", "--done-when", "x", "--folder", "work/a"]
                             for i in range(30)])
        self.assertEqual(sum(1 for rc, _ in res if rc == 0), 1)
        self.assertEqual(sum(1 for r in self.rows() if r["state"] == "open"), 1)

    # F09: different folders -> all IDs unique, list count == locks held
    def test_F09_parallel_ids_unique(self):
        res = self.parallel([["claim", "--topic", f"job{i}", "--owner", f"b{i}", "--done-when", "x", "--folder", f"work/f{i}"]
                             for i in range(30)])
        self.assertTrue(all(rc == 0 for rc, _ in res), res)
        ids = Counter(r["id"] for r in self.rows())
        self.assertEqual(len(ids), 30, f"duplicate ids: {[k for k, v in ids.items() if v > 1]}")
        rc, data, _ = self.run_cl("list")
        self.assertEqual(data["count"], 30)
        self.assertEqual(len(list((self.desk / "locks").glob("*.lock"))), 30)

    # F10: natural stale-reclaim race -> exactly one winner
    def test_F10_stale_reclaim_race_natural(self):
        self.assertEqual(self.claim("old", "zz", "work/s")[0], 0)
        lp = next((self.desk / "locks").glob("*.lock"))
        d = json.loads(lp.read_text())
        old = (dt.datetime.now().astimezone() - dt.timedelta(hours=30)).isoformat()
        d["started"] = d["heartbeat"] = old
        lp.write_text(json.dumps(d))
        res = self.parallel([["claim", "--topic", f"s{i}", "--owner", f"b{i}", "--done-when", "x", "--folder", "work/s"]
                             for i in range(30)])
        self.assertEqual(sum(1 for rc, _ in res if rc == 0), 1)

    # F10: deterministic widened-window race (brief t_stale_det.py) -> exactly one winner
    def test_F10_stale_reclaim_race_deterministic(self):
        (self.desk / "locks").mkdir()
        old = (dt.datetime.now().astimezone() - dt.timedelta(hours=30)).isoformat()
        row = {"id": "CLM-001", "started": old, "folder": "work/s", "state": "open", "topic": "o", "owner": "zz"}
        lp = cl.lock_path(self.ledger, "work/s", "o")
        lp.write_text(json.dumps(row))
        self.ledger.write_text(json.dumps(row) + "\n")
        ctx = mp.get_context("fork" if os.name != "nt" else "spawn")
        q = ctx.Queue()
        ps = [ctx.Process(target=_stale_worker, args=(str(self.ledger), i, q)) for i in range(2)]
        [p.start() for p in ps]
        [p.join(60) for p in ps]
        rcs = sorted(q.get(timeout=5) for _ in ps)
        self.assertEqual(rcs, [0, 2])
        opened = [r["owner"] for r in cl.load_latest_claims(self.ledger).values() if r["state"] == "open"]
        self.assertEqual(len(opened), 1, opened)

    # F10: heartbeat keeps a live 25h job from being taken
    def test_F10_heartbeat_renew(self):
        self.claim("long job", "alice", "work/long")
        lp = next((self.desk / "locks").glob("*.lock"))
        d = json.loads(lp.read_text())
        d["started"] = d["heartbeat"] = (dt.datetime.now().astimezone() - dt.timedelta(hours=25)).isoformat()
        lp.write_text(json.dumps(d))
        self.assertEqual(self.run_cl("renew", "--id", "CLM-001", "--owner", "alice")[0], 0)
        self.assertEqual(self.claim("steal", "bob", "work/long")[0], 2)
        self.assertEqual(self.run_cl("renew", "--id", "CLM-001", "--owner", "bob")[0], 4)

    # F11a: topic-overlap CONFLICT leaves no lock; retry after release succeeds
    def test_F11a_conflict_leaves_no_lock(self):
        self.claim("billing report refresh", "a")
        rc, _, _ = self.claim("refresh billing report numbers", "b")
        self.assertEqual(rc, 2)
        self.assertEqual(len(list((self.desk / "locks").glob("*.lock"))), 1)
        self.assertEqual(self.run_cl("release", "--id", "CLM-001", "--owner", "a")[0], 0)
        self.assertEqual(self.claim("refresh billing report numbers", "b")[0], 0)

    # F11b: crash between lock create and ledger append -> list shows orphan; next claim recovers
    def test_F11b_orphan_lock_reported_and_recovered(self):
        (self.desk / "locks").mkdir()
        lp = cl.lock_path(self.ledger, "work/o", "")
        lp.write_text(json.dumps({"id": "CLM-009", "started": dt.datetime.now().astimezone().isoformat()}))
        rc, data, _ = self.run_cl("list")
        self.assertEqual(len(data["orphan_locks"]), 1)
        rc, data, _ = self.claim("z", "a", "work/o")
        self.assertEqual(rc, 0, data)
        self.assertTrue(data["stale_cleared"])

    # F11b: a failure after the lock is created rolls the lock back (finally)
    def test_F11b_rollback_on_append_failure(self):
        orig = cl.append_row

        def boom(*a, **k):
            raise OSError("disk full")
        cl.append_row = boom
        try:
            with self.assertRaises(OSError):
                cl.main(["--ledger", str(self.ledger), "--halt-file", str(self.halt), "claim", "--topic", "t",
                         "--owner", "a", "--done-when", "x", "--folder", "w/rb"])
        finally:
            cl.append_row = orig
        self.assertEqual(list((self.desk / "locks").glob("*.lock")), [])

    # F11c/d: release needs the owner; double release never touches the next holder
    def test_F11cd_owner_check_and_double_release(self):
        self.claim("a", "alice", "work/d")
        self.assertEqual(self.run_cl("release", "--id", "CLM-001", "--owner", "alice")[0], 0)
        self.claim("b", "bob", "work/d")
        self.assertNotEqual(self.run_cl("release", "--id", "CLM-001", "--owner", "alice")[0], 0)
        self.assertTrue(cl.lock_path(self.ledger, "work/d", "").exists(), "bob's lock must survive")
        self.assertEqual(self.run_cl("release", "--id", "CLM-002", "--owner", "mallory")[0], 4)
        self.assertEqual(cl.load_latest_claims(self.ledger)["CLM-002"]["state"], "open")
        rc, data, _ = self.run_cl("release", "--id", "CLM-002", "--owner", "admin", "--force")
        self.assertEqual(rc, 0)
        self.assertTrue(data["claim"]["forced"])

    # F16: torn ledger line -> warning, not a crash
    def test_F16_torn_line(self):
        self.claim("a", "a", "w/1")
        with open(self.ledger, "a") as fh:
            fh.write('{"id": "CLM-00')
        rc, data, err = self.run_cl("list")
        self.assertEqual(rc, 0)
        self.assertIn("corrupt", err)
        rc, data, _ = self.claim("b", "b", "w/2")
        self.assertEqual(rc, 0, data)
        self.assertEqual(data["claim"]["id"], "CLM-002")

    # F16: crashed gate file -> recovered quickly, no orphan lock left
    def test_F16_crashed_gate(self):
        gate = Path(str(self.ledger) + ".gate")
        gate.touch()
        old = time.time() - 5
        os.utime(gate, (old, old))
        t0 = time.time()
        rc, data, _ = self.claim("a", "a", "w/g")
        self.assertEqual(rc, 0, data)
        self.assertLess(time.time() - t0, 5)
        self.assertFalse(gate.exists())

    # F09 on macOS CI: a holder stalled between creating the gate and writing its pid left an empty
    # gate that waiters took as crashed after GATE_EMPTY_GRACE_SECONDS, so two claims shared one id.
    def test_F09_stalled_gate_holder_is_not_overlapped(self):
        ctx = mp.get_context("fork" if os.name != "nt" else "spawn")
        q = ctx.Queue()
        child = ctx.Process(target=_stalled_gate_worker, args=(str(self.ledger), q))
        child.start()
        self.assertEqual(q.get(timeout=60), "go")
        time.sleep(0.1)
        with mock.patch.object(cl, "GATE_EMPTY_GRACE_SECONDS", 0.5), cl.LedgerGate(self.ledger):
            p_in = time.time()
            time.sleep(2.0)
            p_out = time.time()
        c_in, c_out = q.get(timeout=60)
        child.join(60)
        self.assertTrue(c_in >= p_out or c_out <= p_in,
                        f"two gate holders overlapped: parent {p_in:.2f}-{p_out:.2f}, child {c_in:.2f}-{c_out:.2f}")

    def test_F09_gate_release_keeps_a_gate_it_does_not_own(self):
        gate = Path(str(self.ledger) + ".gate")
        with cl.LedgerGate(self.ledger):
            gate.unlink()
            gate.write_text(json.dumps({"pid": os.getpid(), "host": "elsewhere", "token": "other"}))
        self.assertTrue(gate.exists(), "releasing must not delete another holder's gate")

    def test_F09_gate_recovery_keeps_a_gate_that_replaced_the_stale_one(self):
        gate = Path(str(self.ledger) + ".gate")
        real_rename = os.rename
        orig_is_stale = cl._gate_is_stale
        moved_live = []

        def make_live():
            gate.unlink()
            gate.write_text(json.dumps({"pid": os.getpid(), "host": cl.socket.gethostname(), "token": "live"}))

        def no_hard_links(*a, **k):
            raise OSError(95, "hard links not supported")

        for hard_links in (True, False):
            for when in ("after check", "during rename"):
                def replaced_after_check(g):
                    r = orig_is_stale(g)
                    if r and when == "after check":
                        make_live()
                    return r

                def rename(src, dst):
                    if ".stale." in str(dst):
                        if when == "during rename" and json.loads(gate.read_text())["token"] == "dead":
                            make_live()
                        moved_live.append(json.loads(gate.read_text())["token"] == "live")
                    real_rename(src, dst)

                moved_live.clear()
                with self.subTest(hard_links=hard_links, replaced=when), \
                        mock.patch.object(cl.os, "link", os.link if hard_links else no_hard_links), \
                        mock.patch.object(cl.os, "rename", rename), \
                        mock.patch.object(cl, "_gate_is_stale", replaced_after_check):
                    gate.write_text(json.dumps({"pid": 1, "host": "elsewhere", "token": "dead"}))
                    old = time.time() - (cl.GATE_STALE_SECONDS + 5)
                    os.utime(gate, (old, old))
                    with self.assertRaises(TimeoutError):
                        with cl.LedgerGate(self.ledger, wait=0.3):
                            pass
                    self.assertEqual(json.loads(gate.read_text())["token"], "live")
                    if when == "after check":
                        self.assertNotIn(True, moved_live, "a gate replaced after the stale check must not be moved")
                    gate.unlink()

    # T8 residual (2026-11-28): a claim hard-killed (SIGKILL, so no `finally`) after its lock was
    # created but before its ledger row was written leaves a lock with no open row. Before the fix
    # it stayed on disk forever unless someone claimed that exact folder again. Now any later claim
    # sweeps such locks (under the gate, only when older than the gate-stale window).
    def test_T8_orphan_lock_from_hard_kill_is_swept(self):
        (self.desk / "locks").mkdir()
        orphan = cl.lock_path(self.ledger, "w/q", "")
        orphan.write_text(json.dumps({"id": "CLM-042", "owner": "q"}))
        old = time.time() - (cl.GATE_STALE_SECONDS + 5)
        os.utime(orphan, (old, old))
        fresh = cl.lock_path(self.ledger, "w/fresh", "")  # could belong to an in-flight claim: keep it
        fresh.write_text(json.dumps({"id": "CLM-043", "owner": "f"}))
        rc, data, err = self.claim("zz", "z", "w/zz")
        self.assertEqual(rc, 0, data)
        self.assertFalse(orphan.exists(), "orphan lock with no open ledger row must be swept")
        self.assertTrue(fresh.exists(), "a lock younger than the gate-stale window is never swept")
        self.assertIn("orphan lock", err)
        rc, data, _ = self.run_cl("list")
        self.assertEqual([o["id"] for o in data["orphan_locks"]], ["CLM-043"])
        self.assertTrue(cl.lock_path(self.ledger, "w/zz", "").exists(), "the new claim keeps its own lock")
        self.assertEqual(list((self.desk / "locks").glob("*.stale.*")), [])

    # T8 as first reported: the brief's harness touched the pre-hardening gate name
    # (claims.jsonl.lock). The lock it then saw was the new open claim's own lock, not an orphan.
    def test_T8_harness_case_leaves_no_orphan(self):
        Path(str(self.ledger) + ".lock").touch()
        rc, data, _ = self.claim("a", "a", "w/g")
        self.assertEqual(rc, 0, data)
        rc, data, _ = self.run_cl("list")
        self.assertEqual(data["orphan_locks"], [])
        self.assertEqual(data["claims"][0]["lock_file"], str(cl.lock_path(self.ledger, "w/g", "")))
        self.assertEqual(self.run_cl("release", "--id", "CLM-001", "--owner", "a")[0], 0)
        self.assertEqual(list((self.desk / "locks").glob("*.lock")), [])

    # F17: path normalization
    def test_F17_key_normalization(self):
        self.claim("a", "a", "work/a")
        self.assertEqual(self.claim("b", "b", "work_a")[0], 0, "work/a and work_a must not collide")
        self.assertEqual(self.claim("c", "c", "./work/a")[0], 2)
        self.assertEqual(self.claim("d", "d", str(self.root / "work" / "a"))[0], 2)
        long_a, long_b = "x" * 130 + "a", "x" * 130 + "b"
        self.assertEqual(self.claim(long_a, "e")[0], 0)
        self.assertEqual(self.claim(long_b, "f")[0], 0, "long topics must not truncate-collide")

    # F17b: a ledger reached through a symlink (macOS /var -> /private/var) must give the
    # same key for the folder's absolute path as for its relative form.
    def test_F17b_symlinked_root_same_key(self):
        link = Path(tempfile.mkdtemp()) / "link"
        try:
            os.symlink(self.root, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        ledger = link / "desk" / "claims.jsonl"
        base = [sys.executable, str(SCRIPT), "--ledger", str(ledger), "--halt-file", str(self.halt), "claim",
                "--done-when", "x"]
        first = subprocess.run(base + ["--topic", "a", "--owner", "a", "--folder", "work/a"], capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        again = subprocess.run(base + ["--topic", "b", "--owner", "b", "--folder", str(link / "work" / "a")],
                               capture_output=True, text=True)
        self.assertEqual(again.returncode, 2, again.stdout + again.stderr)
        os.unlink(link)
        os.rmdir(link.parent)

    # F31: HALT blocks claim, but release still works (logged)
    def test_F31_release_under_halt(self):
        self.claim("a", "a", "w/h")
        self.halt.write_text("STOP")
        self.assertEqual(self.claim("b", "b", "w/x")[0], 3)
        rc, data, _ = self.run_cl("release", "--id", "CLM-001", "--owner", "a")
        self.assertEqual(rc, 0)
        self.assertTrue(data["claim"]["under_halt"])


if __name__ == "__main__":
    unittest.main()
