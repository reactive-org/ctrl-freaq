"""Tests for scripts/merger_lock.py (#287): the one-merger-per-target lock. Every test uses its own lock directory, so
nothing here touches the real one under /tmp."""

import json
import os
import re
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import merger_lock  # noqa: E402

REPO = "octo/widgets"
UNREADABLE = {"ok": False, "token": None, "holder": None, "reason": "unreadable"}


class MergerLockTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "locks"
        self.path = merger_lock.lock_path(REPO, "main", self.base)

    def acquire(self, target="main", repo=REPO):
        return merger_lock.acquire(repo, target, self.base)

    def on_disk(self):
        return json.loads(self.path.read_text(encoding="utf-8"))


class HoldingTests(MergerLockTestCase):
    def test_the_default_path_is_the_users_own_directory_under_tmp(self):
        path = str(merger_lock.lock_path(REPO, "main"))
        self.assertRegex(path, r"^/tmp/gh-merger-locks-%d/[0-9a-f]{16}\.json$" % os.getuid())

    def test_acquire_takes_a_free_target_and_records_the_run(self):
        got = self.acquire()
        self.assertEqual((got["ok"], got["reason"]), (True, None))
        self.assertRegex(got["token"], r"^[0-9a-f]{32}$")
        self.assertEqual(got["holder"], {"token": got["token"], "started_at": got["holder"]["started_at"], "pr": None})
        self.assertTrue(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", got["holder"]["started_at"]))
        self.assertEqual(self.on_disk(), dict(got["holder"], repo=REPO, target="main"))
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.base.stat().st_mode), 0o700)
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), [self.path.stem + ".guard", self.path.name])

    def test_a_second_acquire_is_held_with_the_holders_facts(self):
        first = self.acquire()
        merger_lock.note_pr(REPO, "main", first["token"], 41, self.base)
        self.assertEqual(self.acquire(), {"ok": False, "token": None, "reason": "held",
                                          "holder": dict(first["holder"], pr=41)})

    def test_another_spelling_of_the_repo_meets_the_same_lock(self):
        self.acquire()
        self.assertEqual(self.acquire(repo="Octo/Widgets")["reason"], "held")

    def test_two_targets_and_two_repos_lock_independently(self):
        tokens = {self.acquire()["token"], self.acquire("Main")["token"], self.acquire(repo="octo/other")["token"]}
        self.assertEqual(len(tokens - {None}), 3)

    def test_holds_only_for_the_holder(self):
        got = self.acquire()
        self.assertEqual(merger_lock.holds(REPO, "main", got["token"], self.base), got)
        self.assertEqual(merger_lock.holds(REPO, "main", "0" * 32, self.base),
                         {"ok": False, "token": None, "holder": got["holder"], "reason": "not-holder"})
        self.assertEqual(merger_lock.holds(REPO, "other", got["token"], self.base)["reason"], "not-holder")

    def test_note_pr_is_the_holders_and_clears(self):
        token = self.acquire()["token"]
        self.assertEqual(merger_lock.note_pr(REPO, "main", token, 41, self.base)["holder"]["pr"], 41)
        self.assertEqual(merger_lock.note_pr(REPO, "main", "0" * 32, 42, self.base)["reason"], "not-holder")
        self.assertEqual(self.on_disk()["pr"], 41)
        self.assertIsNone(merger_lock.note_pr(REPO, "main", token, None, self.base)["holder"]["pr"])

    def test_note_pr_never_writes_a_pr_the_lock_cannot_be_read_back_with(self):
        token = self.acquire()["token"]
        self.assertEqual(merger_lock.note_pr(REPO, "main", token, "41", self.base)["holder"]["pr"], 41)
        before = self.path.read_bytes()
        for bad in ("#42", "", [41], float("inf"), 4.9, True, 0, -1):
            with self.subTest(bad), self.assertRaises(ValueError):
                merger_lock.note_pr(REPO, "main", token, bad, self.base)
            self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(merger_lock.holds(REPO, "main", token, self.base)["holder"]["pr"], 41)

    def test_release_frees_the_target_for_the_holder_only(self):
        token = self.acquire()["token"]
        self.assertEqual(merger_lock.release(REPO, "main", "0" * 32, self.base)["reason"], "not-holder")
        self.assertEqual(self.on_disk()["token"], token)
        self.assertEqual(merger_lock.release(REPO, "main", token, self.base),
                         {"ok": True, "token": None, "holder": None, "reason": None})
        self.assertFalse(self.path.exists())
        self.assertEqual(merger_lock.release(REPO, "main", token, self.base)["reason"], "not-holder")
        self.assertTrue(self.acquire()["ok"])


    def test_a_target_that_names_no_lock_raises_before_anything_is_touched(self):
        target, token = "\udc80", "0" * 32
        for call in (lambda: merger_lock.acquire(REPO, target, self.base),
                     lambda: merger_lock.holds(REPO, target, token, self.base),
                     lambda: merger_lock.take_over(REPO, target, token, self.base),
                     lambda: merger_lock.note_pr(REPO, target, token, 1, self.base),
                     lambda: merger_lock.release(REPO, target, token, self.base)):
            self.assertRaises(ValueError, call)
        self.assertFalse(self.base.exists())


class TakeOverTests(MergerLockTestCase):
    def test_it_replaces_the_holder_it_was_told_of(self):
        old = self.acquire()["token"]
        merger_lock.note_pr(REPO, "main", old, 41, self.base)
        new = merger_lock.take_over(REPO, "main", old, self.base)
        self.assertTrue(new["ok"])
        self.assertNotEqual(new["token"], old)
        self.assertIsNone(new["holder"]["pr"])
        self.assertEqual(merger_lock.holds(REPO, "main", old, self.base)["reason"], "not-holder")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_it_is_refused_once_the_holder_changed_or_left(self):
        old = self.acquire()["token"]
        new = merger_lock.take_over(REPO, "main", old, self.base)
        self.assertEqual(merger_lock.take_over(REPO, "main", old, self.base),
                         {"ok": False, "token": None, "holder": new["holder"], "reason": "changed"})
        merger_lock.release(REPO, "main", new["token"], self.base)
        self.assertEqual(merger_lock.take_over(REPO, "main", new["token"], self.base),
                         {"ok": False, "token": None, "holder": None, "reason": "changed"})
        self.assertFalse(self.path.exists())

    def _race(self, step):
        """Eight callers through `step` at once, each held between its read and its write long enough to overlap."""
        read, barrier, results = merger_lock._read, threading.Barrier(8), []

        def slow_read(*args):
            record = read(*args)
            threading.Event().wait(0.01)
            return record

        def run():
            barrier.wait()
            results.append(step())

        with mock.patch.object(merger_lock, "_read", slow_read):
            threads = [threading.Thread(target=run) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        winners = [r for r in results if r["ok"]]
        self.assertEqual((len(results), len(winners)), (8, 1))
        self.assertEqual(self.on_disk()["token"], winners[0]["token"])
        return {r["reason"] for r in results if not r["ok"]}

    def test_exactly_one_of_several_concurrent_take_overs_wins(self):
        old = self.acquire()["token"]
        self.assertEqual(self._race(lambda: merger_lock.take_over(REPO, "main", old, self.base)), {"changed"})

    def test_exactly_one_of_several_concurrent_acquires_wins(self):
        self.assertEqual(self._race(self.acquire), {"held"})


class UntrustedPathTests(MergerLockTestCase):
    def _every_call(self):
        token = "0" * 32
        return (
            merger_lock.acquire(REPO, "main", self.base),
            merger_lock.holds(REPO, "main", token, self.base),
            merger_lock.take_over(REPO, "main", token, self.base),
            merger_lock.note_pr(REPO, "main", token, 1, self.base),
            merger_lock.release(REPO, "main", token, self.base),
        )

    def assertUnreadable(self):
        for got in self._every_call():
            self.assertEqual(got, UNREADABLE)

    def test_another_users_directory_or_file(self):
        self.acquire()
        other = os.getuid() + 1
        with mock.patch.object(merger_lock.os, "getuid", return_value=other):
            self.assertUnreadable()
        # The file alone: the directory and the guard still read as this user's.
        real, inode = os.fstat, self.path.stat().st_ino

        def foreign_file(fd):
            st = real(fd)
            return os.stat_result(st[:4] + (other,) + st[5:]) if st.st_ino == inode else st

        with mock.patch.object(merger_lock.os, "fstat", foreign_file):
            self.assertUnreadable()

    def test_a_symlinked_directory_file_or_guard(self):
        elsewhere = self.base.parent / "elsewhere"
        elsewhere.mkdir(mode=0o700)
        self.base.symlink_to(elsewhere)
        self.assertUnreadable()
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.base.unlink()
        target = elsewhere / "planted.json"
        self.base.mkdir(mode=0o700)
        for name in (self.path.stem + ".guard", self.path.name):
            with self.subTest(name):
                (self.base / name).symlink_to(target)
                self.assertUnreadable()
                self.assertFalse(target.exists())
                (self.base / name).unlink()

    def test_a_directory_others_can_write_to(self):
        self.base.mkdir()
        self.base.chmod(0o777)
        self.assertUnreadable()

    def test_a_file_that_is_not_this_locks_record_is_never_a_free_target(self):
        token = self.acquire()["token"]
        good = self.on_disk()
        bad = ["", "{not json", "[]", "[" * 100000, json.dumps(dict(good, extra=1)), json.dumps(dict(good, target="other")),
               json.dumps(dict(good, repo="octo/other")), json.dumps(dict(good, token="short")),
               json.dumps(dict(good, started_at="now")), json.dumps(dict(good, pr=True)), json.dumps(dict(good, pr="9"))]
        for text in bad:
            with self.subTest(text[:80]):
                self.path.write_text(text, encoding="utf-8")
                self.assertUnreadable()
                self.assertEqual(self.path.read_text(encoding="utf-8"), text)
        self.path.write_text(json.dumps(good), encoding="utf-8")
        self.assertTrue(merger_lock.holds(REPO, "main", token, self.base)["ok"])

    def test_a_failed_write_takes_no_lock_and_leaves_no_file(self):
        with mock.patch.object(merger_lock.json, "dump", side_effect=OSError("disk full")):
            self.assertEqual(self.acquire(), UNREADABLE)
        self.assertEqual([p.name for p in self.base.iterdir()], [self.path.stem + ".guard"])
        self.assertTrue(self.acquire()["ok"])


if __name__ == "__main__":
    unittest.main()
