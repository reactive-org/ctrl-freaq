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
from tests.support.mergersandbox import REPO, MergerSandbox, epic_plan, git  # noqa: E402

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
            "story": None, "waits_on": [],
        })

    def test_named_prs_keep_the_operators_order_and_a_repeat_counts_once(self):
        for number in (1, 2, 3):
            self.approve(self.open_pr(number), T1)
        facts = self.prep("3", "1", "3")
        self.assertEqual((self.numbers(facts), facts["named"]), ([3, 1], [3, 1]))

    def test_every_named_pr_that_is_not_queued_says_why(self):
        for number in range(1, 10):
            self.open_pr(number)
        self.prs[1].draft = True
        self.approve(self.prs[1])
        self.approve(self.prs[3], merge=None, approved_at=None)
        self.approve(self.prs[4])
        self.prs[4].base = "release"
        self.prs[5].state, self.prs[6].state = "CLOSED", "MERGED"
        self.prs[7].state, self.prs[7].base = "MERGED", "release"
        self.approve(self.prs[8])
        self.approve(self.prs[9], base="release")
        facts = self.prep(*"123456789", "--target", "main")
        self.assertEqual(self.numbers(facts), [8])
        self.assertEqual(self.left(facts), [(1, "draft"), (2, "no-record"), (3, "no-approval-fields"),
                                            (4, "wrong-base"), (5, "not-open"), (6, "merged"), (7, "wrong-base"),
                                            (9, "other-base")])
        self.assertEqual({reason for _number, reason in self.left(facts)}, set(prep_merger.LEFT_OUT_REASONS))

    def test_by_default_only_an_approval_that_does_not_count_is_named(self):
        for number in (1, 2, 3, 4, 5):
            self.open_pr(number)
        self.prs[1].draft = True
        self.approve(self.prs[3], merge=None, approved_at=None)
        self.approve(self.prs[4], base=None)
        self.approve(self.prs[5], base="release")
        # A draft's conversation is never read.
        self.gh_fail = [["pr", "view", "1"]]
        self.assertEqual(self.left(self.prep()), [(3, "no-approval-fields"), (4, "no-approval-fields"), (5, "other-base")])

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


class EpicQueueTests(MergerSandbox):
    """The order of an epic branch's stories (#290): story ``100 + N`` is PR ``N``'s."""

    def setUp(self):
        super().setUp()
        self.open_epic()

    def stories(self, *numbers):
        """Open and approve these PRs, in this order of approval."""
        for hour, number in enumerate(numbers, 10):
            self.approve(self.open_story(number), "2026-12-20T%d:00:00Z" % hour)

    def order(self, facts):
        return [(e["number"], e["runnable"], [(w["story"], w["ahead"]) for w in e["waits_on"]]) for e in facts["queue"]]

    def test_an_edge_outranks_an_earlier_approval_and_nothing_else_moves(self):
        self.stories(3, 2, 1, 4)
        self.epic.plans = [epic_plan([101, 102, 103, 104], (103, 101, "merge order", "merge"))]
        facts = self.prep("--target", self.epic.branch)
        self.assertEqual(self.order(facts), [(2, True, []), (1, True, []), (3, True, [(101, True)]), (4, True, [])])
        self.assertEqual((facts["target"], facts["attention"]), (self.epic.branch, []))
        self.assertEqual({entry["pr_type"] for entry in facts["queue"]}, {"story"})
        self.assertEqual([entry["story"] for entry in facts["queue"]], [102, 101, 103, 104])

    def test_a_story_whose_wait_will_not_merge_in_this_run_is_passed_over_with_those_behind_it(self):
        self.stories(3, 2, 1)
        self.epic.plans = [epic_plan([101, 102, 103], (102, 101, "merge order", "merge"),
                                     (103, 102, "merge order", "merge"))]
        self.write(self.worktree(self.prs[1]), {"dirty.txt": "x\n"})
        facts = self.prep("--target", self.epic.branch)
        self.assertEqual(self.order(facts), [(1, False, []), (2, False, [(101, False)]), (3, False, [(102, False)])])
        self.assertEqual([e["pass_reason"] for e in facts["queue"]], ["dirty-worktree", "waits-on", "waits-on"])

    def test_named_prs_take_their_own_base_and_keep_the_operators_order(self):
        self.stories(1, 2)
        self.epic.plans = [epic_plan([101, 102], (102, 101, "merge order", "merge", "it ships"))]
        facts = self.prep("2", "1")
        self.assertEqual(facts["target"], self.epic.branch)
        self.assertEqual(self.order(facts), [(2, True, [(101, False)]), (1, True, [])])
        self.assertEqual(facts["queue"][0]["waits_on"][0]["condition"], "it ships")
        self.route("release", None)
        self.assertEqual(self.order(self.prep("1", "2")), [(1, True, []), (2, True, [(101, True)])])

    def test_a_pr_no_order_applies_to_is_said_and_still_runs(self):
        self.stories(1)
        self.approve(self.open_pr(2, branch="fix", base=self.epic.branch))
        self.epic.plans = [epic_plan([102])]
        facts = self.prep("--target", self.epic.branch)
        self.assertEqual([entry["runnable"] for entry in facts["queue"]], [True, True])
        self.assertEqual(len(facts["attention"]), 2)
        self.assertIn("#1 delivers story #101, which epic #9's plan does not list", "\n".join(facts["attention"]))
        self.assertIn("#2 names none of epic #9's stories", "\n".join(facts["attention"]))

    def test_an_epic_that_cannot_be_read_stops_the_run_and_gives_the_lock_back(self):
        self.stories(1)
        self.epic.plans = [epic_plan([101])] * 2
        for self.gh_fail, said in (((), "more than one plan"), ([["issue", "view", "9"]], "could not be read")):
            result = self.prep_result("1")
            self.assertEqual((result.returncode, result.stdout), (1, ""))
            self.assertIn("epic #9", result.stderr)
            self.assertIn(said, result.stderr)
            self.assertFalse(merger_lock.lock_path(REPO, self.epic.branch, self.locks).exists())


    def test_a_sign_in_failure_on_the_epic_is_the_decision_and_gives_the_lock_back(self):
        self.stories(1)
        self.auth_fail = [["issue", "view", "9"]]
        answer = self.envelope(self.prep_result("1"))
        self.assertEqual((answer["status"], answer["decision"]["code"]), ("needs_decision", "AUTH_REQUIRED"))
        self.assertFalse(merger_lock.lock_path(REPO, self.epic.branch, self.locks).exists())

    def test_a_branch_no_open_pr_is_into_is_said(self):
        self.stories(1)
        self.prs[1].state = "MERGED"
        self.assertEqual(self.prep("--target", self.epic.branch)["attention"],
                         ["no open PR is into epic/9-widgets: check the branch's name if you expected some"])
        self.route("release", None)
        # Nobody typed the default branch, and a named PR says which branch it is into.
        self.assertEqual(self.prep()["attention"], [])
        named = self.prep("1")
        self.assertEqual((named["attention"], [entry["reason"] for entry in named["left_out"]]), ([], ["merged"]))

    def test_an_epic_with_no_plan_that_counts_says_no_order_was_applied(self):
        self.stories(2, 1)
        said = ["epic #9 has no plan that counts, so no order was applied to its stories"]
        facts = self.prep("--target", self.epic.branch)
        self.assertEqual(self.order(facts), [(2, True, []), (1, True, [])])
        self.assertEqual((facts["attention"], facts["notices"]), (said, []))
        self.route("release", None)
        self.epic.outsiders = [epic_plan([101, 102], (102, 101, "merge order", "merge"))]
        facts = self.prep("--target", self.epic.branch)
        self.assertEqual(facts["attention"], said)
        self.assertEqual(len(facts["notices"]), 1)
        self.assertIn("MARKER_UNTRUSTED", facts["notices"][0])
        self.assertIn("epic #9", facts["notices"][0])


class ForecastTests(MergerSandbox):
    """The `forecast` fact in the prep (#291). What it predicts is tests/test_merge_forecast.py."""

    def rows(self, facts, view):
        return [(row["number"], row["state"]) for row in facts["forecast"][view]]

    def break_origin(self):
        git(["remote", "set-url", "origin", str(self.tmp / "gone")], self.root)

    def test_an_empty_queue_fetches_nothing(self):
        self.break_origin()  # any fetch would be a notice
        facts = self.prep()
        self.assertEqual((facts["forecast"]["target_tip"], facts["forecast"]["against_target"],
                          facts["forecast"]["in_order"], facts["notices"]), (None, [], [], []))

    def test_a_default_and_a_named_queue_are_both_predicted(self):
        self.approve(self.open_pr(1, {"shared.txt": "one\nmine\nthree\n"}), T2)
        self.approve(self.open_pr(2, {"shared.txt": "one\nyours\nthree\n"}), T1)
        facts = self.prep()
        self.assertEqual(facts["forecast"]["target_tip"], self.remote("main"))
        self.assertEqual(self.rows(facts, "in_order"), [(2, "clean"), (1, "conflict")])
        self.assertEqual(facts["forecast"]["suggested"]["reason"], "no-better-order")
        self.write(self.worktree(self.prs[2]), {"dirty.txt": "x\n"})
        # A re-read under the lock predicts again, for the queue as it now is.
        facts = self.prep("--token", self.token)
        self.assertEqual(self.rows(facts, "against_target"), [(2, "clean"), (1, "clean")])
        self.assertEqual(self.rows(facts, "in_order"), [(1, "clean")])
        facts = self.prep("1", "--token", self.token)
        self.assertEqual((self.rows(facts, "in_order"), facts["forecast"]["suggested"]["reason"]), ([(1, "clean")], "named"))

    def test_a_story_behind_a_passed_over_one_is_predicted_only_once_named(self):
        self.open_epic()
        self.epic.plans = [epic_plan([101, 102], (102, 101, "merge order", "merge"))]
        for number in (1, 2):
            self.approve(self.open_story(number), T1)
        self.write(self.worktree(self.prs[1]), {"dirty.txt": "x\n"})
        facts = self.prep("--target", self.epic.branch)
        self.assertEqual((self.rows(facts, "against_target"), self.rows(facts, "in_order")),
                         ([(1, "clean"), (2, "clean")], []))
        self.assertEqual(self.rows(self.prep("2", "--token", self.token), "in_order"), [(2, "clean")])

    def test_a_failed_prediction_keeps_the_queue_and_the_lock(self):
        self.approve(self.open_pr(1), T1)
        self.break_origin()
        facts = self.prep()
        self.assertEqual([entry["runnable"] for entry in facts["queue"]], [True])
        self.assertEqual(self.rows(facts, "in_order"), [(1, "unread")])
        self.assertEqual(facts["notices"], ["CONFLICT_FORECAST_UNREAD: the tip of main"])
        self.assertTrue(merger_lock.lock_path(REPO, "main", self.locks).exists())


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
        self.open_pr(2).base = "release"
        self.open_pr(3)
        decision = self.decision("1", "2", "3")
        self.assertEqual((decision["code"], decision["context"]),
                         ("AMBIGUOUS", {"targets": {"main": [1, 3], "release": [2]}}))
        self.assertEqual(decision["options"], ["re-run with #1, #3 alone, into main", "re-run with #2 alone, into release"])
        self.assertFalse(list(self.locks.glob("*")) if self.locks.exists() else [])
        self.prs[2].base = "$(touch x)"
        result = self.prep_result("1", "2")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", "MERGER_TARGET_UNSAFE: 2\n"))
        for args in (["0"], ["x"], ["--token", "a", "--take-over", "b"], ["--target", "$(touch x)"], ["--target", "-x"],
                     ["--target", "main\n"]):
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
