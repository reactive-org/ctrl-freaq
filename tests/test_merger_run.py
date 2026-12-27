"""The merger-run scenario suite (#287, the epic's one): whole runs of ``prep_merger.py`` and ``merge_route.py`` over
a real git origin and worktrees, with GitHub's answers rebuilt from the origin before every call
(tests/support/mergersandbox.py). Each later merger story adds its rule's scenario here."""

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import design_record  # noqa: E402
from tests.support.mergersandbox import RED, MergerSandbox, epic_plan, git  # noqa: E402


class MergerRunCase(MergerSandbox):
    def assertRoutes(self, answer, step, outcome=None, reasons=()):
        self.assertEqual((answer["step"], answer["outcome"], answer["reasons"]), (step, outcome, list(reasons)),
                         msg=str(answer))

    def update(self, pr):
        """Bring the base in, and check again at the head it pushed."""
        answer = self.route("update", pr)
        self.assertEqual(answer["result"], "pushed", msg=str(answer))
        self.assertEqual(answer["after"], self.remote(pr.branch))
        return self.route("check", pr, "--after-push", answer["after"], "--expect-ci")


class RuleOneTests(MergerRunCase):
    def test_an_unmoved_target_merges_at_the_approved_head(self):
        pr = self.open_pr(1)
        self.approve(pr)
        self.prep()
        answer = self.route("check", pr)
        self.assertRoutes(answer, "route", "merge")
        self.assertEqual((answer["head"], answer["ci"]), (self.remote(pr.branch), "green"))
        self.assertEqual(answer["merge"]["strategy"], "squash")
        self.assertEqual(Path(answer["merge"]["subject_path"]).read_text(encoding="utf-8"), "fix: change 1 (#1)\n")
        self.assertEqual(Path(answer["merge"]["body_path"]).read_text(encoding="utf-8"),
                         "The summary.\n\nFixes #101\n")

    def test_a_moved_target_is_brought_in_and_merges(self):
        pr = self.open_pr(1)
        self.approve(pr)
        self.push_to_main({"other.txt": "a base commit\n"})
        self.prep()
        self.assertRoutes(self.route("check", pr), "update")
        answer = self.update(pr)
        self.assertRoutes(answer, "route", "merge")
        self.assertEqual(answer["head"], self.remote(pr.branch))
        self.assertNotEqual(answer["head"], answer["record"]["head"])

    def test_a_plan_or_issue_edited_after_the_approval_leaves(self):
        pr = self.open_pr(1)
        self.approve(pr)
        pr.issue_body += "- [ ] One more thing\n"
        self.prep()
        answer = self.route("check", pr)
        self.assertRoutes(answer, "route", "leave", ["same-head", "inputs-changed"])
        self.assertEqual(answer["record"]["comment_id"], 1000)
        self.assertIsNone(answer["merge"])

    def test_an_approval_that_recorded_no_inputs_merges_at_its_own_head(self):
        for number, unlinked in ((1, False), (2, True)):
            pr = self.open_pr(number)
            pr.unlinked = unlinked
            self.approve(pr, inputs="none")
        self.assertEqual([entry["inputs_recorded"] for entry in self.prep()["queue"]], [False, False])
        for number, reasons in ((1, ["same-head", "inputs-changed"]), (2, ["same-head", "no-inputs", "inputs-changed"])):
            answer = self.route("check", self.prs[number])
            self.assertRoutes(answer, "route", "merge")
            evidence = json.loads(Path(answer["evidence_path"]).read_text(encoding="utf-8"))
            self.assertEqual(evidence["facts"]["carry_forward"]["reasons"], reasons)

    def test_an_update_stopped_before_its_push_passes_over_with_the_approval_kept(self):
        pr = self.open_pr(1)
        self.approve(pr)
        self.push_to_main({"other.txt": "a base commit\n"})
        self.prep()
        worktree = self.worktree(pr)
        git(["fetch", "-q", "origin"], worktree)
        git(["merge", "-q", "--no-ff", "--no-edit", "origin/main"], worktree)
        self.assertRoutes(self.route("check", pr), "pass-over", None, ["unpushed-worktree"])

    def test_a_failed_worktree_setup_keeps_the_approval(self):
        self.push_to_main({"CLAUDE.md": "<!-- pr-evaluator-static-checks -->\n- `false`\n"
                                        "<!-- /pr-evaluator-static-checks -->\n"
                                        "<!-- worktree-setup -->\n- `echo no network; exit 3`\n<!-- /worktree-setup -->\n"})
        pr = self.open_pr(1)
        pr.rollup = []
        self.approve(pr)
        self.prep()
        answer = self.route("check", pr)
        self.assertEqual((answer["step"], answer["outcome"], answer["reasons"]), ("pass-over", None, ["no-worktree"]))
        self.assertIn("exit 3", answer["details"]["no-worktree"])

    def test_with_no_ci_the_declared_checks_gate_the_head_they_ran_at(self):
        blocks = ("<!-- pr-evaluator-static-checks -->\n- `make lint`\n<!-- /pr-evaluator-static-checks -->\n"
                  "<!-- pr-evaluator-test-target -->\n- wrapper: `make test`\n<!-- /pr-evaluator-test-target -->\n")
        pr = self.open_pr(1, {"COMMANDS.md": blocks})
        pr.rollup = []
        self.approve(pr)
        self.prep()
        answer = self.route("check", pr)
        self.assertRoutes(answer, "local-gate")
        self.assertEqual(answer["gate"], {"static_checks": ["make lint"], "test_target": "- wrapper: `make test`",
                                          "escalation_label": None, "pr_type": "standard"})
        failed = self.route("check", pr, "--local-gate", "fail@" + answer["head"])
        self.assertRoutes(failed, "route", "eject", ["local-gate-red"])
        self.assertIsNone(failed["gate"])
        self.assertRoutes(self.route("check", pr, "--local-gate", "pass@" + answer["head"]), "route", "merge")


class RuleTwoTests(MergerRunCase):
    """The target changed a file of the PR's own (#288): it merges with no card on the narrow re-check, or leaves."""

    LINES = ["line %d" % n for n in range(30)]
    PLAN = "## Changes (file-level)\n- `long.txt`\n## Test plan\n- `long_test.txt`\n"

    def text(self, edits):
        return "\n".join(edits.get(n, line) for n, line in enumerate(self.LINES)) + "\n"

    def open(self, number=1, plan=PLAN, files=None):
        """A PR changing the first and the middle line of `long.txt`, and of each of ``files``."""
        names = ["long.txt"] + (files or [])
        self.push_to_main({name: self.text({}) for name in names})
        pr = self.open_pr(number, {name: self.text({0: "mine", 15: "mine too"}) for name in names})
        pr.plan = plan
        return pr

    def checked(self, pr, files):
        """The answer once the target took ``files`` and they were brought into the PR."""
        self.push_to_main(files)
        self.prep()
        self.assertRoutes(self.route("check", pr), "update")
        return self.update(pr)

    def assertLeaves(self, answer, reasons, recheck=True):
        self.assertRoutes(answer, "route", "leave", reasons)
        self.assertIsNone(answer["merge"])
        self.assertEqual(answer["record"]["comment_id"], 1000)
        self.assertEqual(answer["recheck"] is not None, recheck)

    def test_a_target_change_to_the_prs_own_file_merges_after_the_re_check(self):
        pr = self.open()
        self.approve(pr)
        answer = self.checked(pr, {"long.txt": self.text({29: "theirs"})})
        self.assertRoutes(answer, "route", "merge")
        self.assertEqual(answer["recheck"], {"passed": True, "touched": ["long.txt"], "moved": [], "tests": [],
                                             "plan": True})
        # The target moves again: the change is compared again at the next head.
        self.push_to_main({"long.txt": self.text({22: "theirs again", 29: "theirs"})})
        self.assertRoutes(self.route("check", pr), "update")
        answer = self.update(pr)
        self.assertRoutes(answer, "route", "merge")
        self.assertEqual(answer["recheck"]["touched"], ["long.txt"])
        self.merge(pr)

    def test_a_target_change_to_the_prs_tests_leaves(self):
        pr = self.open(files=["long_test.txt"])
        self.approve(pr)
        answer = self.checked(pr, {"long_test.txt": self.text({29: "theirs"})})
        self.assertLeaves(answer, ["recheck-failed"])
        self.assertIn("long_test.txt", answer["details"]["recheck-failed"])

    def test_a_target_that_took_part_of_the_change_leaves(self):
        pr = self.open()
        self.approve(pr)
        answer = self.checked(pr, {"long.txt": self.text({0: "mine"})})
        self.assertLeaves(answer, ["recheck-failed"])
        self.assertEqual(answer["recheck"]["moved"], ["long.txt"])

    def test_a_pr_with_no_plan_leaves(self):
        pr = self.open(plan=None)
        self.approve(pr)
        answer = self.checked(pr, {"long.txt": self.text({29: "theirs"})})
        self.assertLeaves(answer, ["recheck-failed"])
        self.assertIn("no plan that could be read", answer["details"]["recheck-failed"])

    def test_a_binding_doc_changed_too_leaves_with_both_reasons(self):
        pr = self.open()
        self.approve(pr)
        answer = self.checked(pr, {"long.txt": self.text({29: "theirs"}), "docs/prd.md": "# PRD, revised\n"})
        self.assertLeaves(answer, ["base-touches-pr-file", "base-touches-grounding-doc"], recheck=False)

    def test_a_design_check_owed_at_the_new_head_leaves(self):
        record = ("<!-- ux-design:v1 -->\n**Design record** — #101 Widgets — recorded 2026-12-01T09:00:00Z\n\n"
                  "Prototype: prototypes/widgets/\n\n## States\n- `empty` — a prompt invites the first one — capture: "
                  "![empty](https://github.com/user-attachments/assets/a1)\n\nApproval: approved 2026-12-01\n")
        pr = self.open(plan=self.PLAN + "## UI decisions\n- Design target: https://github.com/octo/widgets/issues/101"
                       "#issuecomment-10101 · fingerprint %s · approved 2026-12-01\n" % design_record.fingerprint(record))
        pr.issue_comments = [record]
        self.approve(pr)
        self.prep()
        self.assertRoutes(self.route("check", pr), "route", "merge")  # the evaluator checked this head itself
        self.route("release", None)
        self.assertLeaves(self.checked(pr, {"long.txt": self.text({29: "theirs"})}), ["design-check-owed"])

    def test_a_new_review_flag_at_the_new_head_leaves(self):
        self.push_to_main({"CLAUDE.md": "<!-- pr-evaluator-sensitive-paths -->\n- `long.txt`\n"
                                        "<!-- /pr-evaluator-sensitive-paths -->\n"})
        pr = self.open()
        self.approve(pr, full_rules=True)
        answer = self.checked(pr, {"long.txt": self.text({29: "theirs"})})
        self.assertLeaves(answer, ["new-flags"])
        self.assertEqual(answer["details"], {"new-flags": "sensitive:long.txt"})

    def test_an_approval_that_recorded_no_inputs_leaves_before_any_push(self):
        pr = self.open()
        self.approve(pr, inputs="none")
        self.push_to_main({"long.txt": self.text({29: "theirs"})})
        head = self.remote(pr.branch)
        self.prep()
        self.assertLeaves(self.route("check", pr), ["same-head", "inputs-changed"], recheck=False)
        self.assertEqual(self.remote(pr.branch), head)

    def test_red_combined_ci_ejects_and_the_pr_behind_it_still_merges(self):
        first, second = self.open(), self.open_pr(2)
        self.approve(first, "2026-12-20T10:00:00Z")
        self.approve(second, "2026-12-20T11:00:00Z")
        self.push_to_main({"long.txt": self.text({29: "theirs"})})
        self.prep()
        self.assertRoutes(self.route("check", first), "update")
        first.rollup = RED
        self.assertRoutes(self.update(first), "route", "eject", ["ci-red"])
        self.assertRoutes(self.route("check", second), "update")
        self.assertRoutes(self.update(second), "route", "merge")


class EjectTests(MergerRunCase):
    def test_red_combined_ci_ejects_and_the_pr_behind_it_still_merges(self):
        first, second = self.open_pr(1), self.open_pr(2)
        self.approve(first, "2026-12-20T10:00:00Z")
        self.approve(second, "2026-12-20T11:00:00Z")
        self.push_to_main({"other.txt": "a base commit\n"})
        self.assertEqual([entry["number"] for entry in self.prep()["queue"]], [1, 2])
        self.assertRoutes(self.route("check", first), "update")
        first.rollup = RED
        answer = self.update(first)
        self.assertRoutes(answer, "route", "eject", ["ci-red"])
        self.assertEqual(answer["details"], {"ci-red": "ci/build"})
        self.assertRoutes(self.route("check", second), "update")
        self.assertRoutes(self.update(second), "route", "merge")

    def test_a_conflict_ejects_with_the_worktree_back_at_its_head(self):
        pr = self.open_pr(1, {"shared.txt": "one\nmine\nthree\n"})
        self.approve(pr)
        self.push_to_main({"shared.txt": "one\ntheirs\nthree\n"})
        head = self.remote(pr.branch)
        self.prep()
        self.assertRoutes(self.route("check", pr), "update")
        answer = self.route("update", pr)
        self.assertRoutes(answer, "route", "eject", ["conflict"])
        self.assertEqual((answer["result"], answer["details"]), ("conflict", {"conflict": "shared.txt"}))
        self.assertEqual(git(["rev-parse", "HEAD"], self.worktree(pr)), head)
        self.assertEqual(git(["status", "--porcelain"], self.worktree(pr)), "")
        self.assertEqual(self.remote(pr.branch), head)


class QueueTests(MergerRunCase):
    def test_two_queued_prs_both_merge_though_the_first_moves_the_seconds_base(self):
        first, second = self.open_pr(1), self.open_pr(2)
        self.approve(first, "2026-12-20T10:00:00Z")
        self.approve(second, "2026-12-20T11:00:00Z")
        self.assertEqual([row["state"] for row in self.prep()["forecast"]["in_order"]], ["clean", "clean"])
        self.assertRoutes(self.route("check", first), "route", "merge")
        self.merge(first)
        self.assertRoutes(self.route("check", second), "update")
        self.assertRoutes(self.update(second), "route", "merge")
        self.merge(second)
        self.assertRoutes(self.route("check", second), "gone")
        merged = git(["ls-tree", "--name-only", "refs/heads/main"], self.origin.path).splitlines()
        self.assertLessEqual({"file1.txt", "file2.txt"}, set(merged))

    def test_an_approval_that_recorded_no_inputs_leaves_unpushed_once_the_merge_before_it_moves_its_base(self):
        first, second = self.open_pr(1), self.open_pr(2)
        self.approve(first, "2026-12-20T10:00:00Z")
        self.approve(second, "2026-12-20T11:00:00Z", inputs="none")
        self.prep()
        self.merge(first)
        head = self.remote(second.branch)
        for self.stale_compare in (False, True):
            answer = self.route("check", second)
            self.assertRoutes(answer, "route", "leave", ["same-head", "inputs-changed"])
            self.assertIn("recorded no issue or plan", answer["details"]["inputs-changed"])
        self.assertEqual(self.remote(second.branch), head)

    def test_a_merge_githubs_compare_has_not_caught_up_with_still_moves_the_base(self):
        first, second = self.open_pr(1), self.open_pr(2)
        self.approve(first, "2026-12-20T10:00:00Z")
        self.approve(second, "2026-12-20T11:00:00Z")
        self.prep()
        self.merge(first)
        self.stale_compare = True
        self.assertRoutes(self.route("check", second), "update")

    def test_an_epic_integration_pr_only_asks_and_a_moved_base_ejects_it(self):
        pr = self.open_pr(1, branch="epic/101-widgets")
        self.approve(pr, merge={"strategy": "merge", "subject": None, "body": None}, inputs="none")
        self.assertEqual(self.prep()["queue"][0]["pr_type"], "epic-integration")
        answer = self.route("check", pr)
        self.assertRoutes(answer, "route", "ask")
        # The operator may squash it over a recorded merge commit, and that squash body is written from the PR's.
        self.assertEqual(Path(answer["merge"]["pr_body_path"]).read_text(encoding="utf-8"), pr.body)
        self.assertEqual(answer["merge"], {"strategy": "merge", "subject_path": None, "body_path": None,
                                           "pr_body_path": str(self.scratch / "pr-1" / "pr-body.md"),
                                           "delete_branch": False})
        self.push_to_main({"other.txt": "a base commit\n"})
        self.assertRoutes(self.route("check", pr), "route", "eject", ["base-moved"])
        refused = self.route_result("update", pr)
        self.assertEqual((refused.returncode, refused.stdout), (2, ""))

    def test_a_second_merger_on_the_target_is_refused_until_the_first_ends(self):
        pr = self.open_pr(1)
        self.approve(pr)
        self.prep()
        self.route("check", pr)
        refused = self.envelope(self.prep_result())
        self.assertEqual(refused["decision"]["code"], "TARGET_LOCKED")
        self.assertEqual(refused["decision"]["context"]["pr"], 1)
        self.assertTrue(self.route("release", None)["released"])
        self.prep()


class ForecastTests(MergerRunCase):
    """A run ends as its forecast said (#291)."""

    def take(self, pr):
        """Bring the PR through its turn; whether it merged."""
        answer = self.route("check", pr)
        if answer["step"] == "update":
            answer = self.route("update", pr)
            if answer["result"] == "pushed":
                answer = self.route("check", pr, "--after-push", answer["after"], "--expect-ci")
        if answer["outcome"] == "merge":
            self.merge(pr)
            return "clean"
        self.assertRoutes(answer, "route", "eject", ["conflict"])
        return "conflict"

    def queue(self):
        """The PR approved first conflicts with both others, which do not conflict with each other."""
        files = {1: {"shared.txt": "one\nmine\nthree\n", "wide.txt": "mine\n"}, 2: {"shared.txt": "one\nyours\nthree\n"},
                 3: {"wide.txt": "yours\n"}}
        self.push_to_main({"wide.txt": "wide\n"})
        for number in (1, 2, 3):
            self.approve(self.open_pr(number, files[number]), "2026-12-20T1%d:00:00Z" % number)
        return self.prep()["forecast"]

    def assertRunsAs(self, rows):
        self.assertEqual([(row["number"], self.take(self.prs[row["number"]])) for row in rows],
                         [(row["number"], row["state"]) for row in rows])

    def test_the_suggested_order_merges_the_two_the_first_would_have_held(self):
        suggested = self.queue()["suggested"]
        self.assertEqual((suggested["order"], suggested["merges"]), ([2, 3, 1], 2))
        self.assertEqual([row["number"] for row in suggested["in_order"]], suggested["order"])
        self.assertRunsAs(suggested["in_order"])

    def test_the_queues_own_order_merges_one(self):
        forecast = self.queue()
        self.assertEqual(([row["number"] for row in forecast["in_order"]], forecast["merges"]), ([1, 2, 3], 1))
        self.assertRunsAs(forecast["in_order"])


class EpicTests(MergerRunCase):
    """Story PRs into their epic's branch (#290): 102 may merge only after 101."""

    def setUp(self):
        super().setUp()
        self.open_epic()
        self.first, self.second = self.open_story(1), self.open_story(2)
        self.epic.plans = [epic_plan([101, 102], (102, 101, "merge order", "merge"))]
        self.approve(self.second, "2026-12-20T10:00:00Z")
        self.approve(self.first, "2026-12-20T11:00:00Z")

    def shipped(self, story):
        """What the story's merge records on the epic."""
        self.epic.comments.append("<!-- epic-delivery-log:v2:story:%d -->\n- #%d — delivered: x @ `abc1234` (PR #1, merged "
                                  "2026-12-20)" % (story, story))

    def test_the_story_approved_later_goes_first_by_its_edge_and_both_merge(self):
        self.assertEqual([entry["number"] for entry in self.prep("--target", self.epic.branch)["queue"]], [1, 2])
        self.assertRoutes(self.route("check", self.first), "route", "merge")
        self.merge(self.first)
        self.assertRoutes(self.route("check", self.second), "pass-over", None, ["waits-on"])  # its record is not written
        self.shipped(101)
        self.assertRoutes(self.route("check", self.second), "update")
        self.assertRoutes(self.update(self.second), "route", "merge")
        self.merge(self.second)
        merged = git(["ls-tree", "--name-only", "refs/heads/" + self.epic.branch], self.origin.path).splitlines()
        self.assertLessEqual({"file1.txt", "file2.txt"}, set(merged))
        self.assertNotIn("file1.txt", git(["ls-tree", "--name-only", "refs/heads/main"], self.origin.path))

    def finish(self, pr):
        """The post-merge calls and what their answers have the session write to the epic."""
        owed = self.route("post-merge", pr)
        if owed["delivery"] is None:
            return owed
        self.write(self.tmp, {"shape.txt": "`Clock` returns UTC."})
        entry = self.route("delivery-entry", pr, "--shape-file", self.tmp / "shape.txt")
        self.assertEqual(entry["write"], "comment")
        self.epic.comments.append(Path(entry["path"]).read_text(encoding="utf-8"))
        return owed

    def test_a_merged_storys_own_record_releases_the_story_behind_it(self):
        self.first.body += "\n## Follow-ups\n- To file: bug — the timer keeps running\n"
        self.prep("--target", self.epic.branch)
        self.assertRoutes(self.route("check", self.first), "route", "merge")
        self.merge(self.first)
        self.assertRoutes(self.route("check", self.second), "pass-over", None, ["waits-on"])
        owed = self.finish(self.first)
        self.assertEqual((owed["story"], owed["epic"]["open_stories"]), ({"number": 101, "recorded": False, "counted": False}, 1))
        self.assertEqual([item["item"] for item in owed["to_file"]], ["the timer keeps running"])
        self.assertRoutes(self.route("check", self.second), "update")
        self.assertRoutes(self.update(self.second), "route", "merge")
        self.merge(self.second)
        self.epic.closed = {101}
        self.assertEqual(self.finish(self.second)["epic"]["open_stories"], 0)
        self.assertEqual(self.route("post-merge", self.first)["story"], {"number": 101, "recorded": True, "counted": True})

    def test_a_story_merged_earlier_is_finished_before_the_one_that_waits_for_it(self):
        self.merge(self.first)  # by a run that stopped before its record
        facts = self.prep("1", "2")
        self.assertEqual([(pr["number"], pr["reason"]) for pr in facts["left_out"]], [(1, "merged")])
        self.assertRoutes(self.route("check", self.second), "pass-over", None, ["waits-on"])
        wait = {"story": 101, "gate": "merge", "condition": None, "ahead": False}
        reread = ("1", "2", "--target", self.epic.branch, "--token", self.token)
        self.assertEqual(self.prep(*reread)["queue"][0]["waits_on"], [wait])  # what the card asks about if this fails
        self.finish(self.first)
        self.assertEqual(self.prep(*reread)["queue"][0]["waits_on"], [])
        self.assertRoutes(self.route("check", self.second), "update")

    def test_a_story_that_could_not_be_recorded_holds_the_one_behind_it(self):
        self.prep("--target", self.epic.branch)
        self.merge(self.first)
        git(["update-ref", "-d", "refs/pull/1/head"], self.origin.path)
        self.assertEqual(self.finish(self.first)["story"], {"number": 101, "recorded": False, "counted": False})
        self.assertEqual(self.epic.comments, [])
        answer = self.route("check", self.second)
        self.assertRoutes(answer, "pass-over", None, ["waits-on"])
        self.assertEqual(answer["record"]["comment_id"], 2000)

    def test_a_story_whose_predecessor_left_the_queue_is_passed_over_with_its_approval_kept(self):
        self.prep("--target", self.epic.branch)
        self.first.rollup = RED
        self.assertRoutes(self.route("check", self.first), "route", "eject", ["ci-red"])
        answer = self.route("check", self.second)
        self.assertRoutes(answer, "pass-over", None, ["waits-on"])
        self.assertEqual((answer["details"], answer["issues"]), ({"waits-on": "#101 (merge)"}, [102]))
        self.assertEqual(answer["record"]["comment_id"], 2000)

    def test_an_approved_story_pointed_at_main_never_merges_there(self):
        # SEC-2 on PR #299: the head did not move, yet into `main` the merge would carry 101's work, never judged for it.
        self.merge(self.first)
        self.shipped(101)
        self.second.base = self.target = "main"
        facts = self.prep()
        self.assertEqual((facts["queue"], [(pr["number"], pr["reason"]) for pr in facts["left_out"]]),
                         ([], [(2, "other-base")]))
        self.assertRoutes(self.route("check", self.second), "route", "leave", ["other-base"])
        # Back on the branch it was judged for, the approval counts again.
        self.second.base = self.target = self.epic.branch
        self.prep("--target", self.epic.branch)
        self.assertRoutes(self.route("check", self.second), "update")
        self.assertRoutes(self.update(self.second), "route", "merge")

    def test_a_named_pr_merges_ahead_once_that_very_wait_is_accepted(self):
        self.prep("2")
        self.assertRoutes(self.route("check", self.second), "pass-over", None, ["waits-on"])
        self.assertRoutes(self.route("check", self.second, "--accept-waits-on", "103"), "pass-over", None, ["waits-on"])
        self.assertRoutes(self.route("check", self.second, "--accept-waits-on", "101,103"), "route", "merge")

    def test_a_story_behind_one_that_conflicts_is_predicted_to_wait_and_does(self):
        git(["fetch", "-q", "origin"], self.root)
        git(["checkout", "-q", "--detach", "origin/" + self.epic.branch], self.root)
        self.commit(self.root, {"file1.txt": "theirs\n"})
        git(["push", "-q", "origin", "HEAD:refs/heads/" + self.epic.branch], self.root)
        git(["checkout", "-q", "main"], self.root)
        rows = self.prep("--target", self.epic.branch)["forecast"]["in_order"]
        self.assertEqual([(row["number"], row["state"], row["with"]) for row in rows], [(1, "conflict", []), (2, "waiting", [1])])
        self.assertRoutes(self.route("check", self.first), "update")
        self.assertRoutes(self.route("update", self.first), "route", "eject", ["conflict"])
        answer = self.route("check", self.second)
        self.assertRoutes(answer, "pass-over", None, ["waits-on"])
        self.assertEqual(answer["record"]["comment_id"], 2000)
        self.route("release", None)
        # Named alone it jumps the story, and that wait never holds it.
        self.assertEqual([row["state"] for row in self.prep("2")["forecast"]["in_order"]], ["clean"])
        self.assertRoutes(self.route("check", self.second, "--accept-waits-on", "101"), "update")
        answer = self.route("update", self.second)
        self.assertRoutes(self.route("check", self.second, "--after-push", answer["after"], "--expect-ci",
                                     "--accept-waits-on", "101"), "route", "merge")
        self.merge(self.second)

    def test_an_open_blocker_of_the_story_leaves(self):
        self.prep("--target", self.epic.branch)
        self.first.blocked_by = [{"number": 7, "title": "x", "state": "OPEN",
                                  "url": "https://github.com/octo/widgets/issues/7"}]
        self.assertRoutes(self.route("check", self.first), "route", "leave", ["blocked-by"])

    def test_an_epic_that_cannot_be_read_never_merges(self):
        self.prep("--target", self.epic.branch)
        self.gh_fail = [["issue", "view", "9"]]
        answer = self.route("check", self.first)
        self.assertRoutes(answer, "route", "leave", ["gate-unread"])
        self.assertIn("the epic could not be read", answer["details"]["gate-unread"])
        self.gh_fail = ()
        self.epic.plans *= 2
        answer = self.route("check", self.first)
        self.assertRoutes(answer, "route", "leave", ["gate-unread"])
        self.assertIn("epic #9 has more than one plan comment", answer["details"]["gate-unread"])
        self.assertIn("delete the stale one", answer["details"]["gate-unread"])

    def test_an_epic_change_to_a_storys_own_file_merges_after_the_re_check(self):
        lines = ["line %d" % n for n in range(30)]
        third = self.open_story(3, {"long.txt": "\n".join(lines) + "\n"})
        third.plan = RuleTwoTests.PLAN
        self.approve(third)
        self.merge(third)
        fourth = self.open_story(4, {"long.txt": "\n".join(["mine"] + lines[1:]) + "\n"})
        fourth.plan = third.plan
        self.approve(fourth)
        fifth = self.open_story(5, {"long.txt": "\n".join(lines[:-1] + ["theirs"]) + "\n"})
        self.merge(fifth)
        self.prep("4")
        self.assertRoutes(self.route("check", fourth), "update")
        answer = self.update(fourth)
        self.assertRoutes(answer, "route", "merge")
        self.assertEqual(answer["recheck"]["touched"], ["long.txt"])


if __name__ == "__main__":
    unittest.main()
