"""Unit tests for scripts/prep_merger.py (#287): the queue and its order, what is left out and passed over, and the
lock around the read. Whole runs are tests/test_merger_run.py."""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import merger_lock  # noqa: E402
import prep_merger  # noqa: E402
from tests.support import gitsandbox  # noqa: E402
from tests.support.mergersandbox import REPO, MergerSandbox, git  # noqa: E402

T1, T2 = "2026-12-20T10:00:00Z", "2026-12-20T11:00:00Z"


class QueueTests(MergerSandbox):
    def numbers(self, facts):
        return [entry["number"] for entry in facts["queue"]]

    def left(self, facts):
        return [(entry["number"], entry["reason"]) for entry in facts["left_out"]]

    def test_the_earliest_approval_goes_first_and_ties_by_number(self):
        for number, at in ((3, T1), (1, T2), (2, T1)):
            self.approve(self.open_pr(number), at)
        facts = self.prep()
        self.assertEqual(self.numbers(facts), [2, 3, 1])
        self.assertEqual((facts["target"], facts["named"], facts["current_user"]), ("main", [], "reviewer-bot"))
        entry = facts["queue"][0]
        self.assertEqual(entry, {
            "number": 2, "title": "fix: change 2", "url": "https://github.com/octo/widgets/pull/2",
            "head": self.remote("2-change"), "branch": "2-change", "pr_type": "standard", "approved_at": T1,
            "merge": {"strategy": "squash", "subject": "fix: change 2 (#2)"},
            "record": {"comment_id": 2000, "url": "https://github.com/octo/widgets/pull/2#issuecomment-2000",
                       "head": self.remote("2-change"), "rigor": "full", "full_rules": False},
            "inputs_recorded": True, "worktree": str(self.worktree(self.prs[2])), "runnable": True, "pass_reason": None,
        })

    def test_named_prs_keep_the_operators_order_and_a_repeat_counts_once(self):
        for number in (1, 2, 3):
            self.approve(self.open_pr(number), T1)
        facts = self.prep("3", "1", "3")
        self.assertEqual((self.numbers(facts), facts["named"]), ([3, 1], [3, 1]))

    def test_every_named_pr_that_is_not_queued_says_why(self):
        for number in range(1, 9):
            self.open_pr(number)
        self.prs[1].draft = True
        self.approve(self.prs[1])
        self.approve(self.prs[3], merge=None, approved_at=None)
        self.approve(self.prs[4])
        self.prs[4].base = "release"
        self.prs[5].state, self.prs[6].state = "CLOSED", "MERGED"
        self.prs[7].state, self.prs[7].base = "MERGED", "release"
        self.approve(self.prs[8])
        facts = self.prep(*"12345678")
        self.assertEqual(self.numbers(facts), [8])
        self.assertEqual(self.left(facts), [(1, "draft"), (2, "no-record"), (3, "no-approval-fields"),
                                            (4, "wrong-base"), (5, "not-open"), (6, "merged"), (7, "wrong-base")])
        self.assertEqual({reason for _number, reason in self.left(facts)}, set(prep_merger.LEFT_OUT_REASONS))

    def test_by_default_only_an_approval_with_no_merge_recorded_is_named(self):
        for number in (1, 2, 3):
            self.open_pr(number)
        self.prs[1].draft = True
        self.approve(self.prs[3], merge=None, approved_at=None)
        # A draft's conversation is never read.
        self.gh_fail = [["pr", "view", "1"]]
        self.assertEqual(self.left(self.prep()), [(3, "no-approval-fields")])

    def test_a_pr_that_moved_since_the_list_is_judged_as_it_is_now(self):
        self.approve(self.open_pr(1))
        real = self._answers

        def answers():
            for argv, answer in real():
                yield argv, dict(answer, isDraft=True) if argv[:3] == ["pr", "view", "1"] else answer

        self._answers = answers
        facts = self.prep("1")
        self.assertEqual((facts["queue"], self.left(facts)), ([], [(1, "draft")]))

    def test_an_approved_pr_the_run_cannot_act_on_stays_queued_with_its_reason(self):
        for number in range(1, 7):
            self.approve(self.open_pr(number))
        self.prs[1].cross = True
        self.write(self.worktree(self.prs[2]), {"dirty.txt": "x\n"})
        self.commit(self.worktree(self.prs[3]), {"local.txt": "x\n"})
        self.prs[4].review_decision = "REVIEW_REQUIRED"
        # Another clone pushed: this one's worktree is behind a head it has never fetched.
        elsewhere = gitsandbox.mk_clone(self.origin)
        self.addCleanup(elsewhere.cleanup)
        git(["checkout", "-q", "5-change"], elsewhere.path)
        self.commit(elsewhere.path, {"theirs.txt": "x\n"})
        git(["push", "-q", "origin", "5-change"], elsewhere.path)
        git(["worktree", "remove", "--force", str(self.worktree(self.prs[6]))], self.root)
        facts = self.prep()
        self.assertEqual({e["number"]: (e["runnable"], e["pass_reason"]) for e in facts["queue"]}, {
            1: (False, "fork"), 2: (False, "dirty-worktree"), 3: (False, "unpushed-worktree"),
            4: (False, "review-required"), 5: (False, "stale-worktree"), 6: (False, "no-worktree")})


class LockTests(MergerSandbox):
    def setUp(self):
        super().setUp()
        self.approve(self.open_pr(1))

    def held(self):
        return merger_lock.lock_path(REPO, "main", self.locks).exists()

    def decision(self, *args):
        answer = self.envelope(self.prep_result(*args))
        self.assertEqual(answer["status"], "needs_decision", msg=str(answer))
        return answer["decision"]

    def test_a_held_target_is_refused_before_the_queue_is_read(self):
        self.prep()
        self.gh_fail = [["pr"]]
        decision = self.decision()
        self.assertEqual(decision["code"], "TARGET_LOCKED")
        self.assertEqual(decision["context"]["holder_token"], self.token)
        self.assertEqual(len(decision["options"]), 2)

    def test_the_token_rereads_the_queue_and_a_take_over_replaces_the_run(self):
        first = self.prep()
        self.assertEqual(self.prep("--token", self.token)["lock"], first["lock"])
        second = self.prep("--take-over", self.token)
        self.assertNotEqual(second["lock"]["token"], first["lock"]["token"])
        for flag in ("--token", "--take-over"):
            decision = self.decision(flag, first["lock"]["token"])
            self.assertEqual((decision["code"], decision["context"]["holder_token"]),
                             ("TARGET_LOCKED", second["lock"]["token"]))

    def test_a_failed_read_gives_back_the_lock_this_call_took(self):
        for name in ("gh_fail", "auth_fail"):
            setattr(self, name, [["pr", "view"]])
            result = self.prep_result()
            self.assertEqual(result.returncode, 1 if name == "gh_fail" else 0, msg=result.stderr)
            self.assertFalse(self.held())
            setattr(self, name, ())
        self.prep()
        self.auth_fail = [["pr", "list"]]
        self.assertEqual(self.decision("--token", self.token)["code"], "AUTH_REQUIRED")
        self.assertTrue(self.held())  # the run already held it, and still does
        self.assertEqual(self.decision("--take-over", self.token)["code"], "AUTH_REQUIRED")
        self.assertFalse(self.held())

    def test_nothing_is_locked_for_a_run_that_cannot_start(self):
        decision = self.decision("--target", "epic/9-x")
        self.assertEqual((decision["code"], decision["context"]),
                         ("AMBIGUOUS", {"target": "epic/9-x", "default_branch": "main"}))
        for args in (["0"], ["x"], ["--token", "a", "--take-over", "b"]):
            result = self.prep_result(*args)
            self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.scratch.mkdir()
        self.scratch.chmod(0o777)
        result = self.prep_result()
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn(str(self.scratch), result.stderr)
        self.assertFalse(self.held())

    def test_an_untrusted_lock_path_is_a_hard_failure_that_reads_nothing(self):
        self.locks.mkdir(mode=0o777)
        self.locks.chmod(0o777)
        self.gh_fail = [["pr"]]
        result = self.prep_result()
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn(str(self.locks), result.stderr)


class DefaultScratchTests(unittest.TestCase):
    def test_the_path_names_the_repo_and_the_target(self):
        self.assertEqual(prep_merger.default_scratch("octo/widgets", "epic/9-x"), "/tmp/gh-merger-octo-widgets-epic-9-x")


if __name__ == "__main__":
    unittest.main()
