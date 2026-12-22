"""The merger-run scenario suite (#287, the epic's one): whole runs of ``prep_merger.py`` and ``merge_route.py`` over
a real git origin and worktrees, with GitHub's answers rebuilt from the origin before every call
(tests/support/mergersandbox.py). Each later merger story adds its rule's scenario here."""

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from tests.support.mergersandbox import RED, MergerSandbox, git  # noqa: E402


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

    def test_a_base_change_to_the_prs_own_file_leaves(self):
        lines = ["line %d" % n for n in range(30)]
        self.push_to_main({"long.txt": "\n".join(lines) + "\n"})
        pr = self.open_pr(1, {"long.txt": "\n".join(["mine"] + lines[1:]) + "\n"})
        self.approve(pr)
        self.push_to_main({"long.txt": "\n".join(lines[:-1] + ["theirs"]) + "\n"})
        self.prep()
        self.assertRoutes(self.route("check", pr), "update")
        self.assertRoutes(self.update(pr), "route", "leave", ["base-touches-pr-file"])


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
        self.prep()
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


if __name__ == "__main__":
    unittest.main()
