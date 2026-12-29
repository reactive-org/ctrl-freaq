"""Unit tests for scripts/merge_forecast.py (#291): what a queue is predicted to do, over real git repositories. Its
place in the prep is tests/test_prep_merger.py, and whole runs that end as predicted are tests/test_merger_run.py."""

import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import merge_forecast  # noqa: E402
from pipelib import process  # noqa: E402
from tests.support import gitsandbox  # noqa: E402

BASE = "one\ntwo\nthree\n"


def git(args, cwd):
    return gitsandbox._run_git(args, cwd).stdout.strip()


class ForecastCase(unittest.TestCase):
    """``self.root`` is the main checkout. A PR is a commit on a branch pushed to the origin."""

    def setUp(self):
        self.origin = gitsandbox.mk_origin()
        self.addCleanup(self.origin.cleanup)
        clone = gitsandbox.mk_clone(self.origin)
        self.addCleanup(clone.cleanup)
        self.root = clone.path
        self.push_to_main({name: BASE for name in ("a.txt", "b.txt", "c.txt")})

    def commit(self, files, message="a change"):
        for name, text in files.items():
            (self.root / name).write_text(text, encoding="utf-8")
        git(["add", "-A"], self.root)
        git(["commit", "-q", "-m", message], self.root)
        return git(["rev-parse", "HEAD"], self.root)

    def push_to_main(self, files):
        git(["checkout", "-q", "main"], self.root)
        sha = self.commit(files, "base moves")
        git(["push", "-q", "origin", "main"], self.root)
        return sha

    def pr(self, number, files, onto="main", **fields):
        """The queue entry of a PR changing ``files``, branched from ``onto``."""
        git(["checkout", "-q", "-b", "pr-%d" % number, onto], self.root)
        head = self.commit(files)
        git(["push", "-q", "origin", "pr-%d" % number], self.root)
        git(["checkout", "-q", "main"], self.root)
        entry = {"number": number, "head": head, "pr_type": "standard", "merge": {"strategy": "squash"},
                 "inputs_recorded": True, "runnable": True, "story": None, "waits_on": []}
        entry.update(fields)
        return entry

    def forecast(self, *queue, named=()):
        forecast, self.notices = merge_forecast.build_forecast(str(self.root), "main", list(queue), list(named))
        runnable = [entry["number"] for entry in queue if entry["runnable"]]
        suggested = forecast["suggested"]
        self.assertEqual([row["number"] for row in forecast["against_target"]], [entry["number"] for entry in queue])
        self.assertEqual([row["number"] for row in forecast["in_order"]], runnable)
        self.assertEqual(sorted(suggested["order"]), sorted(runnable))
        self.assertEqual(suggested["changed"], suggested["order"] != runnable)
        self.assertEqual(suggested["reason"] is None, suggested["changed"])
        self.assertEqual(suggested["in_order"] is None, not suggested["changed"])
        if not suggested["changed"]:
            self.assertIn(suggested["reason"], merge_forecast.NO_SUGGESTION)
            self.assertEqual(suggested["merges"], forecast["merges"])
        for row in forecast["in_order"] + (suggested["in_order"] or []):
            self.assertIn(row["state"], merge_forecast.FORECAST_STATES)
        return forecast

    def states(self, rows):
        return [row["state"] for row in rows]

    def blockers(self, rows):
        return [(row["state"], row["with"]) for row in rows]


class AgainstTargetTests(ForecastCase):
    def test_a_clean_pr_and_a_conflicting_one_with_its_files(self):
        one = self.pr(1, {"new.txt": "x\n"})
        two = self.pr(2, {"a.txt": "mine\n", "b.txt": "mine\n"})
        tip = self.push_to_main({"a.txt": "theirs\n", "b.txt": "theirs\n"})
        forecast = self.forecast(one, two)
        self.assertEqual(forecast["target_tip"], tip)
        self.assertEqual(forecast["against_target"], [
            {"number": 1, "state": "clean", "files": [], "file_count": 0},
            {"number": 2, "state": "conflict", "files": ["a.txt", "b.txt"], "file_count": 2}])
        # The conflict is with the target itself, so it names no PR.
        self.assertEqual(self.blockers(forecast["in_order"]), [("clean", []), ("conflict", [])])
        self.assertEqual(self.notices, [])

    def test_the_paths_are_capped_and_read_back_exactly(self):
        names = ["a b.txt", "caf\u00e9.txt"] + ["f%d.txt" % n for n in range(5)]
        self.push_to_main({name: BASE for name in names})
        one = self.pr(1, {name: "mine\n" for name in names})
        self.push_to_main({name: "theirs\n" for name in names})
        (row,) = self.forecast(one)["against_target"]
        self.assertEqual((row["files"], row["file_count"]), (sorted(names)[:merge_forecast.FILES_SHOWN], 7))

    def test_the_target_is_read_as_the_origin_has_it_now(self):
        one = self.pr(1, {"a.txt": "mine\n"})
        self.push_to_main({"a.txt": "theirs\n"})
        git(["update-ref", "refs/remotes/origin/main", "HEAD^"], self.root)
        self.assertEqual(self.states(self.forecast(one)["against_target"]), ["conflict"])

    def test_a_passed_over_pr_is_only_tried_against_the_target(self):
        one, two = self.pr(1, {"a.txt": "mine\n"}, runnable=False), self.pr(2, {"a.txt": "yours\n"})
        forecast = self.forecast(one, two)
        self.assertEqual(self.states(forecast["against_target"]), ["clean", "clean"])
        self.assertEqual(self.blockers(forecast["in_order"]), [("clean", [])])

    def test_an_empty_queue_reads_nothing(self):
        with mock.patch.object(process, "run", side_effect=AssertionError("git was called")):
            forecast = self.forecast()
            self.assertEqual(self.forecast(named=[1])["suggested"]["reason"], "named")
        self.assertEqual(forecast, {
            "target_tip": None, "against_target": [], "in_order": [], "merges": 0,
            "suggested": {"order": [], "changed": False, "reason": "no-better-order", "in_order": None, "merges": 0}})
        self.assertEqual(self.notices, [])


class InOrderTests(ForecastCase):
    def test_a_conflict_names_the_pr_merged_ahead_of_it(self):
        queue = [self.pr(1, {"a.txt": "first\n"}), self.pr(2, {"a.txt": "second\n", "b.txt": "second\n"}),
                 self.pr(3, {"c.txt": "third\n"}), self.pr(4, {"b.txt": "fourth\n"}),
                 self.pr(5, {"a.txt": "fifth\n", "b.txt": "second, too\n"})]
        forecast = self.forecast(*queue)
        self.assertEqual(self.states(forecast["against_target"]), ["clean"] * 5)
        # 4 conflicts with 2 alone, which never lands. 5 conflicts with all of them and names the ones that did.
        self.assertEqual(self.blockers(forecast["in_order"]),
                         [("clean", []), ("conflict", [1]), ("clean", []), ("clean", []), ("conflict", [1, 4])])
        self.assertEqual((forecast["in_order"][1]["files"], forecast["merges"]), (["a.txt"], 3))

    def test_the_recorded_strategy_decides_a_stacked_pr(self):
        for strategy, state in (("squash", "conflict"), ("rebase", "conflict"), ("merge", "clean")):
            with self.subTest(strategy=strategy):
                number = 10 * (1 + ("squash", "rebase", "merge").index(strategy))
                one = self.pr(number, {"a.txt": "one\nfirst\nthree\n"}, merge={"strategy": strategy})
                two = self.pr(number + 1, {"a.txt": "one\nsecond\nthree\n"}, onto="pr-%d" % number)
                self.assertEqual(self.states(self.forecast(one, two)["in_order"]), ["clean", state])

    def test_a_pr_bound_to_the_tip_goes_back_once_the_target_moves(self):
        for number, fields in ((1, {"pr_type": "epic-integration"}), (3, {"inputs_recorded": False})):
            with self.subTest(**fields):
                bound = self.pr(number, {"a.txt": "bound %d\n" % number}, **fields)
                other = self.pr(number + 1, {"b.txt": "other %d\n" % number})
                self.assertEqual(self.states(self.forecast(bound, other)["in_order"]), ["clean", "clean"])
                self.assertEqual(self.states(self.forecast(other, bound, named=[1])["in_order"]), ["clean", "target-moved"])
                self.push_to_main({"moved-%d.txt" % number: "x\n"})
                forecast = self.forecast(bound, other)
                self.assertEqual(self.states(forecast["in_order"]), ["target-moved", "clean"])
                self.assertEqual(self.states(forecast["against_target"]), ["clean", "clean"])
                self.assertEqual(forecast["suggested"]["reason"], "no-better-order")


def wait(story, ahead):
    return {"story": story, "gate": "merge", "condition": None, "ahead": ahead}


class WaitTests(ForecastCase):
    def test_a_story_waits_when_the_one_ahead_is_not_predicted_to_merge(self):
        first = self.pr(1, {"a.txt": "mine\n"}, story=101)
        second = self.pr(2, {"b.txt": "mine\n"}, story=102, waits_on=[wait(101, True)])
        self.assertEqual(self.blockers(self.forecast(first, second)["in_order"]), [("clean", []), ("clean", [])])
        self.push_to_main({"a.txt": "theirs\n"})
        forecast = self.forecast(first, second)
        self.assertEqual(self.blockers(forecast["in_order"]), [("conflict", []), ("waiting", [1])])
        self.assertEqual((forecast["in_order"][1]["files"], forecast["merges"]), ([], 0))
        # With PRs named too: only `ahead` decides.
        self.assertEqual(self.states(self.forecast(first, second, named=[1, 2])["in_order"]), ["conflict", "waiting"])
        # Another PR of the story ahead is enough, and so is it being the later of the two.
        other = self.pr(3, {"c.txt": "mine\n"}, story=101)
        self.assertEqual(self.states(self.forecast(first, other, second)["in_order"]), ["conflict", "clean", "clean"])

    def test_a_jumped_story_never_makes_a_row_waiting(self):
        first = self.pr(1, {"a.txt": "mine\n"}, story=101)
        second = self.pr(2, {"b.txt": "mine\n"}, story=102, waits_on=[wait(101, False)])
        for queue in ((second, first), (dict(first, runnable=False), second), (second,)):
            row = [r for r in self.forecast(*queue, named=[2])["in_order"] if r["number"] == 2]
            self.assertEqual(self.blockers(row), [("clean", [])])
        self.push_to_main({"b.txt": "theirs\n"})
        self.assertEqual(self.blockers(self.forecast(second, named=[2])["in_order"]), [("conflict", [])])


class SuggestedOrderTests(ForecastCase):
    def test_a_pr_that_conflicts_with_two_others_goes_last(self):
        queue = [self.pr(1, {"a.txt": "mine\n", "b.txt": "mine\n"}), self.pr(2, {"a.txt": "two\n"}),
                 self.pr(3, {"b.txt": "three\n"})]
        forecast = self.forecast(*queue)
        self.assertEqual((forecast["merges"], self.blockers(forecast["in_order"])),
                         (1, [("clean", []), ("conflict", [1]), ("conflict", [1])]))
        suggested = forecast["suggested"]
        self.assertEqual((suggested["order"], suggested["merges"]), ([2, 3, 1], 2))
        self.assertEqual(self.blockers(suggested["in_order"]), [("clean", []), ("clean", []), ("conflict", [2, 3])])

    def test_a_suggestion_keeps_a_wait_that_conflicts_last_would_break(self):
        # 1 conflicts with the next three and goes last, and 5, which conflicts with none, still follows the PR it waits for.
        queue = [self.pr(1, {"a.txt": "mine\n", "b.txt": "mine\n", "c.txt": "mine\n"}, story=101),
                 self.pr(2, {"a.txt": "two\n"}), self.pr(3, {"b.txt": "three\n"}), self.pr(4, {"c.txt": "four\n"}),
                 self.pr(5, {"new.txt": "five\n"}, story=105, waits_on=[wait(101, True)])]
        forecast = self.forecast(*queue)
        self.assertEqual((forecast["merges"], self.states(forecast["in_order"])),
                         (2, ["clean", "conflict", "conflict", "conflict", "clean"]))
        suggested = forecast["suggested"]
        self.assertEqual((suggested["order"], suggested["merges"]), ([2, 3, 4, 1, 5], 3))
        self.assertEqual(self.blockers(suggested["in_order"])[3:], [("conflict", [2, 3, 4]), ("waiting", [1])])

    def test_two_prs_that_conflict_only_with_each_other_keep_their_order(self):
        forecast = self.forecast(self.pr(1, {"a.txt": "mine\n"}), self.pr(2, {"a.txt": "two\n"}))
        self.assertEqual((forecast["suggested"]["reason"], forecast["suggested"]["order"]), ("no-better-order", [1, 2]))

    def test_a_tip_bound_pr_goes_first(self):
        forecast = self.forecast(self.pr(1, {"a.txt": "mine\n"}), self.pr(2, {"b.txt": "two\n"}, inputs_recorded=False))
        self.assertEqual(self.states(forecast["in_order"]), ["clean", "target-moved"])
        self.assertEqual((forecast["suggested"]["order"], forecast["suggested"]["merges"]), ([2, 1], 2))

    def test_named_prs_and_a_long_queue_get_none(self):
        queue = [self.pr(1, {"a.txt": "mine\n", "b.txt": "mine\n"}), self.pr(2, {"a.txt": "two\n"}),
                 self.pr(3, {"b.txt": "three\n"})]
        forecast = self.forecast(*queue, named=[1, 2, 3])
        self.assertEqual(forecast["suggested"]["reason"], "named")
        self.assertEqual(self.blockers(forecast["in_order"])[1:], [("conflict", [1]), ("conflict", [1])])
        with mock.patch.object(merge_forecast, "PAIR_LIMIT", 2):
            forecast = self.forecast(*queue)
            self.assertEqual(forecast["suggested"]["reason"], "too-many")
            self.assertEqual(self.blockers(forecast["in_order"])[1:], [("conflict", []), ("conflict", [])])
            # A long queue that loses nothing has nothing to gain.
            clean = [self.pr(n, {"n%d.txt" % n: "x\n"}) for n in (4, 5, 6)]
            self.assertEqual(self.forecast(*clean)["suggested"]["reason"], "no-better-order")


class CandidateOrderTests(unittest.TestCase):
    def test_the_most_conflicting_goes_last_and_the_latest_on_a_tie(self):
        self.assertEqual(merge_forecast.candidate_orders([1, 2, 3], {(1, 2), (1, 3)}, set(), set()), [[2, 3, 1]])
        self.assertEqual(merge_forecast.candidate_orders([1, 2, 3], {(1, 2)}, set(), set()), [[1, 3, 2]])
        self.assertEqual(merge_forecast.candidate_orders([4, 1, 2, 3], {(4, 1), (2, 3)}, set(), set()), [[4, 2, 1, 3]])
        self.assertEqual(merge_forecast.candidate_orders([], set(), set(), set()), [[]])

    def test_the_first_tip_bound_pr_leads_the_second_order(self):
        self.assertEqual(merge_forecast.candidate_orders([1, 2, 3], {(1, 2), (1, 3)}, {1, 3}, set()),
                         [[2, 3, 1], [3, 2, 1]])

    def test_edges_hold_in_both(self):
        self.assertEqual(merge_forecast.candidate_orders([1, 2, 3, 4], {(1, 2), (1, 3)}, {4}, {(1, 4), (1, 3)}),
                         [[2, 1, 3, 4], [2, 1, 4, 3]])


class FailureTests(ForecastCase):
    def test_a_target_that_cannot_be_fetched_leaves_every_row_unread(self):
        queue = [self.pr(1, {"a.txt": "mine\n"}), self.pr(2, {"b.txt": "two\n"}, runnable=False)]
        git(["remote", "set-url", "origin", str(self.root / "gone")], self.root)
        forecast = self.forecast(*queue)
        self.assertIsNone(forecast["target_tip"])
        self.assertEqual(self.states(forecast["against_target"] + forecast["in_order"]), ["unread"] * 3)
        self.assertEqual((forecast["suggested"]["reason"], self.notices),
                         ("unread", ["CONFLICT_FORECAST_UNREAD: the tip of main"]))

    def test_a_missing_head_is_unread_and_never_a_conflict(self):
        gone = dict(self.pr(1, {"a.txt": "mine\n"}), head="d" * 40)
        forecast = self.forecast(gone, self.pr(2, {"a.txt": "two\n"}), self.pr(3, {"a.txt": "three\n"}))
        self.assertEqual(self.states(forecast["against_target"]), ["unread", "clean", "clean"])
        self.assertEqual(self.blockers(forecast["in_order"]), [("unread", []), ("clean", []), ("conflict", [2])])
        self.assertEqual((forecast["suggested"]["reason"], self.notices),
                         ("unread", ["CONFLICT_FORECAST_UNREAD: PR #1"]))

    def test_a_head_only_the_origin_has_is_fetched_from_the_prs_ref(self):
        other = gitsandbox.mk_clone(self.origin)
        self.addCleanup(other.cleanup)
        (other.path / "a.txt").write_text("a fork's\n", encoding="utf-8")
        git(["commit", "-q", "-am", "from a fork"], other.path)
        git(["push", "-q", "origin", "HEAD:refs/pull/7/head"], other.path)
        self.push_to_main({"a.txt": "theirs\n"})
        entry = dict(self.pr(7, {"b.txt": "x\n"}), head=git(["rev-parse", "HEAD"], other.path), runnable=False)
        self.assertEqual(self.states(self.forecast(entry)["against_target"]), ["conflict"])
        self.assertEqual(self.notices, [])

    def failing(self, matches, answer):
        """``process.run`` with ``answer`` in place of every call ``matches`` accepts."""
        real = process.run

        def run(argv, **kwargs):
            if not matches(argv):
                return real(argv, **kwargs)
            if isinstance(answer, Exception):
                raise answer
            return process.CommandResult(answer, "", "")

        return mock.patch.object(process, "run", side_effect=run)

    def test_a_merge_that_cannot_be_read_costs_that_pr_alone(self):
        one, two = self.pr(1, {"a.txt": "mine\n"}), self.pr(2, {"b.txt": "two\n"})
        undecodable = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
        for answer in (undecodable, OSError("no git"), 1, 128):
            with self.subTest(answer=answer), self.failing(
                    lambda argv: argv[1] == "merge-tree" and argv[-1] == one["head"], answer):
                forecast = self.forecast(one, two)
                self.assertEqual(self.states(forecast["in_order"]), ["unread", "clean"])
                self.assertEqual(self.notices, ["CONFLICT_FORECAST_UNREAD: PR #1"])

    def test_a_commit_or_an_ancestry_that_cannot_be_read_is_unread(self):
        one, two = self.pr(1, {"a.txt": "mine\n"}), self.pr(2, {"b.txt": "two\n"}, inputs_recorded=False)
        with self.failing(lambda argv: argv[1] == "commit-tree", 1):
            self.assertEqual(self.states(self.forecast(one)["in_order"]), ["unread"])
        with self.failing(lambda argv: argv[1] == "merge-base", 128):
            self.assertEqual(self.states(self.forecast(two)["in_order"]), ["unread"])
            # Behind a merged PR the row needs no ancestry, but whether it could go first is not known either.
            forecast = self.forecast(one, two)
            self.assertEqual(self.states(forecast["in_order"]), ["clean", "target-moved"])
            self.assertEqual((forecast["suggested"]["reason"], self.notices),
                             ("unread", ["CONFLICT_FORECAST_UNREAD: PR #2"]))

    def test_an_unread_pair_is_said_and_nothing_is_suggested(self):
        # 3 is tried behind 1 in the queue's order, so only the pair 2 and 3 is left to fail.
        queue = [self.pr(1, {"a.txt": "mine\n"}), self.pr(2, {"a.txt": "two\n"}), self.pr(3, {"c.txt": "three\n"})]
        tip = git(["rev-parse", "origin/main"], self.root)
        landed = merge_forecast._Repo(str(self.root)).merged(tip, queue[1])[2]
        with self.failing(lambda argv: argv[1] == "merge-tree" and argv[-2:] == [landed, queue[2]["head"]], 128):
            forecast = self.forecast(*queue)
        self.assertEqual(self.blockers(forecast["in_order"]), [("clean", []), ("conflict", [1]), ("clean", [])])
        self.assertEqual((forecast["suggested"]["reason"], self.notices),
                         ("unread", ["CONFLICT_FORECAST_UNREAD: PR #3 merged after PR #2"]))


class FootprintTests(ForecastCase):
    def queue(self):
        queue = [self.pr(1, {"a.txt": "mine\n", "b.txt": "mine\n"}), self.pr(2, {"a.txt": "two\n"}),
                 self.pr(3, {"b.txt": "three\n"}, merge={"strategy": "merge"}),
                 self.pr(4, {"c.txt": "four\n"}, inputs_recorded=False)]
        self.push_to_main({"moved.txt": "x\n"})
        return queue

    def test_no_checkout_index_or_branch_is_touched(self):
        queue = self.queue()
        worktree = self.root / ".worktrees" / "pr-1"
        git(["worktree", "add", "-q", str(worktree), "pr-1"], self.root)
        for checkout in (self.root, worktree):
            (checkout / "a.txt").write_text("not committed\n", encoding="utf-8")
            (checkout / "staged.txt").write_text("staged\n", encoding="utf-8")
            git(["add", "staged.txt"], checkout)
            (checkout / "untracked.txt").write_text("x\n", encoding="utf-8")

        def state():
            seen = [git(["for-each-ref", "refs/heads"], self.root), git(["worktree", "list", "--porcelain"], self.root)]
            for checkout in (self.root, worktree):
                index = Path(git(["rev-parse", "--absolute-git-dir"], checkout)) / "index"
                seen += [index.read_bytes(), git(["status", "--porcelain"], checkout), git(["rev-parse", "HEAD"], checkout),
                         (checkout / "a.txt").read_text(encoding="utf-8")]
            return seen

        state()  # `git status` refreshes the index once
        before = state()
        self.assertEqual(self.forecast(*queue)["suggested"]["order"], [2, 3, 4, 1])
        self.assertEqual(state(), before)

    def test_it_runs_on_the_oldest_git_with_no_identity(self):
        queue = self.queue()
        for key in ("user.name", "user.email"):
            git(["config", "--unset", key], self.root)
        env = {key: value for key, value in os.environ.items() if not re.match(r"GIT_(AUTHOR|COMMITTER)|EMAIL$", key)}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
        calls, real = [], process.run
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(
                process, "run", side_effect=lambda argv, **kwargs: calls.append(argv) or real(argv, **kwargs)):
            forecast = self.forecast(*queue)
        self.assertEqual((forecast["merges"], self.notices), (1, []))
        merges = [argv for argv in calls if argv[1] == "merge-tree"]
        self.assertTrue(merges)
        kinds = set()
        for argv in merges:
            self.assertEqual(argv[2:-2], ["--write-tree", "--name-only", "-z", "--no-messages"])  # all in git 2.38
            kinds |= {git(["cat-file", "-t", sha], self.root) for sha in argv[-2:]}
        self.assertEqual(kinds, {"commit"})
        self.assertEqual(len({tuple(argv) for argv in merges}), len(merges))  # none is made twice
        self.assertEqual(self.forecast(*queue), forecast)  # and the simulated commits are the same on every run


if __name__ == "__main__":
    unittest.main()
