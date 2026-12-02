"""Offline tests for `scripts/branching.py`'s legacy parent-epic tier (`search_parent_epic`), with the `gh`
listing mocked.

The native tier is covered in tests/test_prep_planner.py (`ParentEpicNativeShortCircuitTests`). Here
`branching.process.run` is mocked to return the `gh issue list --label epic` candidate set, so the
membership rule is tested on epic bodies directly — the 10 sandbox fixtures that run the search all
list the story in `## Stories`, so none of them exercises a mention-only epic.
"""

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import branching  # noqa: E402  (import after sys.path setup, by necessity)
from pipelib import process  # noqa: E402


def _epic(number, body, state="OPEN"):
    return {"number": number, "title": "Epic %d" % number, "state": state, "body": body}


LISTS_12 = "## Goal\nShip it.\n\n## Stories\n- [ ] #12 — the story\n- [x] #11 — done\n"
MENTIONS_12 = "## Goal\nUnlike #12, this epic rebuilds the importer.\n\n## Stories\n- [ ] #40 — x\n"


class SearchParentEpicLegacyTierTests(unittest.TestCase):
    def _search(self, epics, story=12):
        result = process.CommandResult(0, json.dumps(epics), "")
        with mock.patch.object(branching.process, "run", return_value=result) as run:
            matches, decision = branching.search_parent_epic("octo/widgets", story)
        self.assertEqual(run.call_count, 1)
        return matches, decision

    def test_an_epic_that_only_mentions_the_story_is_not_its_parent(self):
        matches, decision = self._search([_epic(100, MENTIONS_12)])
        self.assertIsNone(decision)
        self.assertEqual(matches, [])

    def test_an_epic_listing_the_story_in_its_checklist_is_its_parent(self):
        matches, decision = self._search([_epic(100, LISTS_12)])
        self.assertIsNone(decision)
        self.assertEqual([m["number"] for m in matches], [100])
        # Same result shape as before: the filter still strips `body` and adds `closes_issue`.
        self.assertNotIn("body", matches[0])
        self.assertIn("closes_issue", matches[0])

    def test_a_mentioning_epic_beside_the_real_parent_is_not_ambiguous(self):
        matches, decision = self._search([_epic(100, LISTS_12), _epic(101, MENTIONS_12)])
        self.assertIsNone(decision)
        self.assertEqual([m["number"] for m in matches], [100])

    def test_two_epics_listing_the_story_are_ambiguous(self):
        matches, decision = self._search([_epic(100, LISTS_12), _epic(101, LISTS_12)])
        self.assertIsNone(matches)
        self.assertEqual(decision["code"], "AMBIGUOUS")
        self.assertIn("`## Stories` checklist", decision["summary"])
        self.assertEqual([c["number"] for c in decision["context"]["candidates"]], [100, 101])

    def test_a_title_less_ticked_bullet_still_lists_the_story(self):
        matches, _ = self._search([_epic(100, "## Stories\n- [x] #12\n")])
        self.assertEqual([m["number"] for m in matches], [100])

    def test_a_checklist_under_another_heading_is_not_membership(self):
        matches, _ = self._search([_epic(100, "## Related\n- [ ] #12 — tracked elsewhere\n")])
        self.assertEqual(matches, [])

    def test_an_annotated_stories_heading_still_lists_the_story(self):
        matches, _ = self._search([_epic(100, "## Stories (wave 1)\n- [ ] #12 — the story\n")])
        self.assertEqual([m["number"] for m in matches], [100])

    def test_neighbouring_numbers_are_not_membership(self):
        matches, _ = self._search([_epic(100, "## Stories\n- [ ] #120 — x\n- [ ] #1 — y\n")])
        self.assertEqual(matches, [])


class IssueForBranchTests(unittest.TestCase):
    def test_reads_both_grammars_and_nothing_else(self):
        self.assertEqual(branching.issue_for_branch("88-fix-widget"), 88)
        self.assertEqual(branching.issue_for_branch("88-fix-widget-v2"), 88)
        self.assertEqual(branching.issue_for_branch("epic/42-journal"), 42)
        for branch in ("main", "fix/88-widget", "88", "", None):
            self.assertIsNone(branching.issue_for_branch(branch), branch)


class ResolveParentEpicBranchTests(unittest.TestCase):
    """The shared entry prep_resolver and prep_workspace_open reach the legacy tier through: a
    mention-only epic yields no parent, and so no epic-branch discovery and no epic base."""

    def test_a_mention_only_epic_gives_no_parent_and_no_branch_lookup(self):
        calls = []

        def fake_run(argv, cwd=None, env=None, input_text=None, check=False):
            calls.append(list(argv))
            return process.CommandResult(0, json.dumps([_epic(100, MENTIONS_12)]), "")

        with mock.patch.object(branching.process, "run", side_effect=fake_run):
            facts, notices, decision = branching.resolve_parent_epic_branch(
                ".", "octo/widgets", 12, "story", None
            )
        self.assertIsNone(decision)
        self.assertEqual(notices, [])
        self.assertEqual(facts, {"parent_epic": None, "branch_facts": None, "parent_kind": None})
        # Only the candidate search ran: no `git ls-remote` for an epic branch to base on.
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ["gh", "issue"])


class IsEpicIntegrationPrTests(unittest.TestCase):
    """#265: the one shared exception to "a foreign open/draft PR gates" — only an epic, only a
    gated row, only its own `epic/<N>-<slug>` head."""

    ACTIVE = branching.PRIOR_PR_ROW_OPEN_OTHER_ACTIVE
    STALE = branching.PRIOR_PR_ROW_OPEN_OTHER_STALE

    def _call(self, head, issue_type="epic", row=None, number=100, cross=False):
        return branching.is_epic_integration_pr(
            issue_type, row or self.ACTIVE, {"headRefName": head, "isCrossRepository": cross}, number
        )

    def test_an_epics_own_integration_head_matches_in_both_gated_rows(self):
        self.assertTrue(self._call("epic/100-x", row=self.ACTIVE))
        self.assertTrue(self._call("epic/100-x", row=self.STALE))

    def test_the_issue_number_may_be_a_string(self):
        self.assertTrue(self._call("epic/100-x", number="100"))

    def test_an_epics_own_number_head_without_the_epic_prefix_still_gates(self):
        # The narrowing: `branch_belongs_to_issue` accepts this head, the predicate does not.
        self.assertTrue(branching.branch_belongs_to_issue("100-x", 100))
        self.assertFalse(self._call("100-x"))

    def test_another_epics_branch_or_an_unrelated_head_does_not_match(self):
        self.assertFalse(self._call("epic/101-x"))
        self.assertFalse(self._call("epic/1000-x"))
        self.assertFalse(self._call("999-unrelated"))

    def test_a_fork_head_named_like_the_integration_branch_does_not_match(self):
        # SEC-1 on #265: a branch name is the PR author's choice; only a head in this repository is
        # the integration branch. A fact with no `isCrossRepository` reads as a fork too.
        self.assertFalse(self._call("epic/100-x", cross=True))
        self.assertFalse(branching.is_epic_integration_pr(
            "epic", self.ACTIVE, {"headRefName": "epic/100-x"}, 100))
        self.assertFalse(branching.is_epic_integration_pr(
            "epic", self.ACTIVE, {"headRefName": "epic/100-x", "isCrossRepository": None}, 100))

    def test_only_an_epic_matches(self):
        self.assertFalse(self._call("epic/100-x", issue_type="standard"))
        self.assertFalse(self._call("epic/100-x", issue_type="story"))

    def test_a_continue_row_is_not_an_exception_to_a_gate(self):
        self.assertFalse(self._call("epic/100-x", row=branching.PRIOR_PR_ROW_OPEN_YOURS))
        self.assertFalse(self._call("epic/100-x", row=branching.PRIOR_PR_ROW_NONE))

    def test_a_competing_foreign_pr_is_chosen_ahead_of_the_integration_pr_in_either_order(self):
        # R1.6: the exception must never mask a teammate's competing claim on the same epic.
        integration = {"number": 1, "author": {"login": "bob"}, "headRefName": "epic/100-x",
                       "isCrossRepository": False,
                       "body": "Fixes #100", "closingIssuesReferences": [{"number": 100}]}
        competing = {"number": 2, "author": {"login": "carol"}, "headRefName": "100-x",
                     "isCrossRepository": False,
                     "body": "Fixes #100", "closingIssuesReferences": [{"number": 100}]}
        for prs in ([integration, competing], [competing, integration]):
            with self.subTest(first=prs[0]["number"]):
                row, fact = branching.classify_prior_pr_row(prs, "alice", None, "OPEN", 100)
                self.assertEqual(fact["number"], 2)
                self.assertFalse(branching.is_epic_integration_pr("epic", row, fact, 100))

    def test_a_lone_integration_pr_is_still_chosen(self):
        integration = {"number": 1, "author": {"login": "bob"}, "headRefName": "epic/100-x",
                       "isCrossRepository": False,
                       "body": "Fixes #100", "closingIssuesReferences": [{"number": 100}]}
        row, fact = branching.classify_prior_pr_row([integration], "alice", None, "OPEN", 100)
        self.assertTrue(branching.is_epic_integration_pr("epic", row, fact, 100))

    def test_a_fork_pr_on_an_epic_head_is_a_competing_claim(self):
        # SEC-1: a fork PR named like the integration branch is chosen ahead of the real one and gates.
        real = {"number": 1, "author": {"login": "bob"}, "headRefName": "epic/100-x",
                "isCrossRepository": False, "body": "Fixes #100",
                "closingIssuesReferences": [{"number": 100}]}
        fork = dict(real, number=3, author={"login": "mallory"}, isCrossRepository=True)
        for prs in ([real, fork], [fork, real], [fork]):
            with self.subTest(order=[pr["number"] for pr in prs]):
                row, fact = branching.classify_prior_pr_row(prs, "alice", None, "OPEN", 100)
                self.assertEqual(fact["number"], 3)
                self.assertTrue(fact["isCrossRepository"])
                self.assertFalse(branching.is_epic_integration_pr("epic", row, fact, 100))

    def test_a_missing_fact_or_head_does_not_match(self):
        self.assertFalse(branching.is_epic_integration_pr("epic", self.ACTIVE, None, 100))
        self.assertFalse(branching.is_epic_integration_pr("epic", self.ACTIVE, {}, 100))
        self.assertFalse(branching.is_epic_integration_pr("epic", self.ACTIVE, {"headRefName": None}, 100))


class FindOpenPrForHeadTests(unittest.TestCase):
    """#265 SEC-1: `--head` matches a branch NAME in any repository, so a fork's same-named branch
    is never this branch's open PR; a PR with no `isCrossRepository` fails closed."""

    def _run(self, prs):
        completed = mock.Mock(returncode=0, stdout=json.dumps(prs), stderr="")
        with mock.patch.object(branching.process, "run", return_value=completed) as run:
            found, notice = branching.find_open_pr_for_head("o/r", "epic/150-inbox")
        self.assertIn("isCrossRepository", run.call_args[0][0][-1])
        self.assertIsNone(notice)
        return found

    def _pr(self, number, updated, cross):
        pr = {"number": number, "title": "t", "author": {"login": "x"}, "isDraft": True,
              "headRefName": "epic/150-inbox", "baseRefName": "main", "url": "u", "updatedAt": updated}
        if cross is not None:
            pr["isCrossRepository"] = cross
        return pr

    def test_a_newer_fork_pr_never_wins(self):
        found = self._run([self._pr(1, "2026-01-01T00:00:00Z", False), self._pr(2, "2026-02-01T00:00:00Z", True)])
        self.assertEqual(found["number"], 1)

    def test_only_fork_or_unknown_prs_is_no_open_pr(self):
        self.assertIsNone(self._run([self._pr(2, "2026-02-01T00:00:00Z", True)]))
        self.assertIsNone(self._run([self._pr(3, "2026-02-01T00:00:00Z", None)]))


if __name__ == "__main__":
    unittest.main()
