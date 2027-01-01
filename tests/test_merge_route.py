"""Unit tests for scripts/merge_route.py (#287): the route table over synthetic facts (one row per rule and reason),
and each subcommand's reads against the merger sandbox. Whole runs are tests/test_merger_run.py."""

import copy
import io
import json
import re
import sys
import tempfile
import unittest
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import carry_forward  # noqa: E402
import gh_pr_gather  # noqa: E402
import merge_route  # noqa: E402
import merger_lock  # noqa: E402
import plan_parts  # noqa: E402
import review_threads  # noqa: E402
import rigor  # noqa: E402
import workspace  # noqa: E402
from pipelib import process  # noqa: E402
from tests.support.mergersandbox import (  # noqa: E402
    GREEN, HOLD, RAISE, REPO, VIEWER, MergerSandbox, class_reply, git, issue_node, resolution_reply, security_reply)

HEAD = "a" * 40
OTHER = "b" * 40
SINCE = "2026-12-20T10:00:00Z"


def _thread(**fields):
    return dict({"f": 1, "url": "u", "state": "unreviewed", "replaced": False, "retired": None, "advisory": False},
                **fields)


def clean_facts():
    """A standard PR every rule passes, at the head it was approved at."""
    return {
        "target": {"state": "OPEN"},
        "pr_type": "standard",
        "pr": {"headRefOid": HEAD, "isDraft": False, "reviewDecision": None, "mergeStateStatus": "CLEAN"},
        "ci": {"class": "green", "fail_checks": []},
        "merge_guard": {"base_moved": False},
        "config": {"static_checks": ["make lint"], "merge_policy": {"standard": "auto"},
                   "sensitive_paths": {"forced_ask": False}},
        "carry_forward": {"holds": False, "reasons": ["same-head"]},
        "review_threads": {"available": True, "truncated": False, "threads": []},
        "highlights": {"phases": []},
        "security": {"entries": [], "unparsed": [], "dismissals_trusted": True},
        "blocked_by": {"42": []},
        "design": None,
        "workspace": {"setup": {"succeeded": True}},
        "epic": {"waits_on": []},  # read on a story alone
    }


def _set(facts, path, value):
    keys = path.split(".")
    for key in keys[:-1]:
        facts = facts[key]
    facts[keys[-1]] = value


def _drop(facts, path):
    keys = path.split(".")
    for key in keys[:-1]:
        facts = facts[key]
    del facts[keys[-1]]


MOVED = {"carry_forward": {"holds": True, "reasons": []}}
# The target changed a file of the PR's own, and the narrow re-check passed or failed (#288).
RECHECKED = {"carry_forward": {"holds": False, "reasons": ["base-touches-pr-file"]}}
PASSED = {"passed": True, "touched": ["a.py"], "moved": [], "tests": [], "plan": True, "unmeasured": [], "resolutions": []}
RESOLVED = {"carry_forward": {"holds": False, "reasons": ["resolved-conflict", "base-touches-pr-file"]}}


def asking(accepted=False, **reasons):
    """A passed re-check over one measured resolution that asks for ``reasons`` (underscores for hyphens)."""
    ask = {name.replace("_", "-"): detail for name, detail in reasons.items()}
    return dict(PASSED, resolutions=[{"merge": OTHER, "files": ["a.py"], "ask": ask, "diff_path": "d",
                                      "accepted": accepted}])


FAILED = dict(PASSED, passed=False, moved=["a.py"])
FORCED = dict(MOVED, **{"config.sensitive_paths.forced_ask": True})
RECORD = {"head": HEAD, "created_at": SINCE, "inputs": "d" * 64, "rigor": "full"}
UNRECORDED = dict(RECORD, inputs=carry_forward.NO_INPUTS)
MEDIUM = dict(RECORD, rigor="medium")
INTEGRATION = {"pr_type": "epic-integration",
               "carry_forward": {"holds": False, "reasons": ["epic-integration", "same-head"]}}


class RouteTableTests(unittest.TestCase):
    def derive(self, changes=None, **inputs):
        facts = clean_facts()
        for path, value in (changes or {}).items():
            _set(facts, path, value)
        reasons = (facts["carry_forward"] or {}).get("reasons", ["same-head"])
        moved = facts["pr_type"] != "epic-integration" and "same-head" not in reasons
        args = dict(pass_reason=None, record=RECORD, conversation=[],
                    flags={"new": [], "untriaged": []} if moved else None, updates=0, unregistered=0,
                    cache_green=False, tip_missing=False, author_trusted=True)
        args.update(inputs)
        step, outcome, reasons = merge_route.derive_route(facts, **args)
        return step, outcome, [reason for reason, _detail in reasons]

    def test_a_clean_pr_merges_at_the_approved_head_and_at_a_base_only_one(self):
        self.assertEqual(self.derive(), ("route", "merge", []))
        self.assertEqual(self.derive(MOVED), ("route", "merge", []))

    def test_a_pr_no_longer_open_is_gone(self):
        for state in ("MERGED", "CLOSED"):
            self.assertEqual(self.derive({"target.state": state, "merge_guard": None}), ("gone", None, []))

    def test_every_pass_reason_passes_over_whatever_else_fails(self):
        for reason in set(merge_route.PASS_REASONS) - {"no-checks", "waits-on"}:
            self.assertEqual(self.derive({"pr.isDraft": True}, pass_reason=reason), ("pass-over", None, [reason]))

    def test_a_story_that_waits_for_another_is_passed_over_until_that_wait_is_gone_or_accepted(self):
        waits = [{"story": 7, "gate": "merge", "condition": None}, {"story": 8, "gate": "start", "condition": "it ships"}]
        story = {"pr_type": "story", "epic.waits_on": waits}
        passed = ("pass-over", None, ["waits-on"])
        # The approval is kept whatever else fails, and the edge is no gate of any other PR type.
        self.assertEqual(self.derive(dict(story, **{"pr.isDraft": True})), passed)
        self.assertEqual(self.derive(dict(story, pr_type="standard")), ("route", "merge", []))
        self.assertEqual(self.derive(dict(story, **{"epic.waits_on": []})), ("route", "merge", []))
        self.assertEqual(self.derive(story, accepted_waits=frozenset({7})), passed)
        self.assertEqual(self.derive(story, accepted_waits=frozenset({9})), passed)
        self.assertEqual(self.derive(story, accepted_waits=frozenset({7, 8})), ("route", "merge", []))
        # Every other pass reason comes first.
        self.assertEqual(self.derive(story, pass_reason="dirty-worktree"), ("pass-over", None, ["dirty-worktree"]))
        self.assertEqual(merge_route.waits_detail(waits), "#7 (merge); #8 (start), if it ships")

    def test_a_worktree_whose_setup_failed_is_no_usable_worktree(self):
        """The evaluator's assembly runs the repo's setup commands and reports a failure as a value. A local gate or an
        update run in that worktree would cost the approval for a fault of the environment."""
        failed = {"workspace.setup": {"succeeded": False, "first_failure": {"step": 2, "command": "make deps"}}}
        passed = ("pass-over", None, ["no-worktree"])
        for name, changes, inputs in (
                ("green", {}, {}), ("no CI", {"ci.class": "none"}, {}), ("a moved base", {"merge_guard.base_moved": True}, {}),
                ("files the setup left", {}, {"pass_reason": "dirty-worktree"}), ("an integration PR", INTEGRATION, {})):
            with self.subTest(name):
                self.assertEqual(self.derive(dict(changes, **failed), **inputs), passed)
        facts = clean_facts()
        _set(facts, "workspace.setup", failed["workspace.setup"])
        args = dict(pass_reason=None, record=RECORD, conversation=[], flags=None, updates=0, unregistered=0,
                    cache_green=False, tip_missing=False, author_trusted=True)
        detail = merge_route.derive_route(facts, **args)[2][0][1]
        self.assertIn("step 2", detail)
        self.assertIn("make deps", detail)
        _set(facts, "workspace.setup", {"succeeded": False})
        self.assertEqual(merge_route.derive_route(facts, **args)[0], "pass-over")

    def test_no_checks(self):
        nothing = {"ci.class": "none", "config.static_checks": []}
        passed = ("pass-over", None, ["no-checks"])
        self.assertEqual(self.derive(nothing), passed)
        self.assertEqual(self.derive(nothing, cache_green=True), ("route", "merge", []))
        # With the base moved the update would push a head this cache says nothing about.
        moved_base = dict(nothing, **{"merge_guard.base_moved": True})
        self.assertEqual(self.derive(moved_base), passed)
        self.assertEqual(self.derive(moved_base, cache_green=True), passed)
        # A late check proves there is CI to wait for, which the updated head will be checked by.
        self.assertEqual(self.derive(moved_base, late_checks=True), ("update", None, []))
        self.assertEqual(self.derive(moved_base, late_checks=True, updates=3), ("route", "leave", ["update-bound"]))
        # An integration PR is never updated: its moved base still goes to the resolver.
        self.assertEqual(self.derive(dict(moved_base, **INTEGRATION)), ("route", "eject", ["base-moved"]))
        # It never hides a failing gate at an unmoved base.
        self.assertEqual(self.derive(dict(nothing, **{"design": {"check": "hold"}})),
                         ("route", "leave", ["design-hold"]))

    def test_an_approval_that_does_not_cover_the_pr_leaves(self):
        self.assertEqual(self.derive({"pr.isDraft": True}), ("route", "leave", ["draft"]))
        self.assertEqual(self.derive(record=None), ("route", "leave", ["no-record"]))
        for pr_type in ("standard", "epic-integration"):
            changes = {"pr_type": pr_type, "carry_forward.reasons": ["other-base", "same-head"]}
            self.assertEqual(self.derive(changes, record=None), ("route", "leave", ["other-base"]))
        for reason in carry_forward.CARRY_REASONS:
            if reason not in ("same-head",) + merge_route.RECHECK_REASONS:
                self.assertEqual(self.derive({"carry_forward.reasons": [reason]}), ("route", "leave", [reason]))
        both = ["same-head", "inputs-changed"]
        self.assertEqual(self.derive({"carry_forward.reasons": both}), ("route", "leave", both))

    def test_a_passed_re_check_covers_a_pr_whose_file_the_target_changed(self):
        self.assertEqual(self.derive(RECHECKED, recheck=PASSED), ("route", "merge", []))
        self.assertEqual(self.derive(RECHECKED, recheck=FAILED), ("route", "leave", ["recheck-failed"]))
        for unread in (None, {"unread": "why"}):
            self.assertEqual(self.derive(RECHECKED, recheck=unread), ("route", "leave", ["gate-unread"]))
        for changes, answer in (({"merge_guard.base_moved": True}, ("update", None, [])),
                                ({"ci.class": "red"}, ("route", "eject", ["ci-red"])),
                                ({"ci.class": "pending"}, ("wait-ci", None, []))):
            self.assertEqual(self.derive(dict(RECHECKED, **changes), recheck=PASSED), answer)
            # Read first, so a PR that cannot merge is never updated or waited for.
            self.assertEqual(self.derive(dict(RECHECKED, **changes), recheck=FAILED),
                             ("route", "leave", ["recheck-failed"]))

    def test_beside_any_other_reason_a_re_check_decides_nothing(self):
        for other in carry_forward.CARRY_REASONS:
            if other in merge_route.RECHECK_REASONS:
                continue
            for own in merge_route.RECHECK_REASONS:
                reasons = sorted([own, other], key=carry_forward.CARRY_REASONS.index)
                for recheck in (PASSED, FAILED, None):
                    self.assertEqual(self.derive({"carry_forward.reasons": reasons}, recheck=recheck),
                                     ("route", "leave", reasons))
        self.assertFalse(merge_route.needs_recheck([]))

    def test_a_measured_resolution_asks_for_each_reason_until_it_is_accepted(self):
        for reason in merge_route.ASK_REASONS:
            ask = {reason.replace("-", "_"): "why"}
            self.assertEqual(self.derive(RESOLVED, recheck=asking(**ask)), ("route", "ask", [reason]))
            self.assertEqual(self.derive(RESOLVED, recheck=asking(True, **ask)), ("route", "merge", []))
        self.assertEqual(self.derive(RESOLVED, recheck=asking()), ("route", "merge", []))
        both = asking(resolution_raised="r", resolution_sensitive="s")
        self.assertEqual(self.derive(RESOLVED, recheck=both)[2], ["resolution-sensitive", "resolution-raised"])
        # Asked last: whatever else decides comes first, and an update or a wait is still owed.
        for changes, answer in (({"merge_guard.base_moved": True}, "update"), ({"ci.class": "pending"}, "wait-ci"),
                                ({"ci.class": "red"}, "route"), ({"pr.mergeStateStatus": "BLOCKED"}, "route")):
            step, outcome, _reasons = self.derive(dict(RESOLVED, **changes), recheck=both)
            self.assertEqual(step, answer)
            self.assertNotEqual(outcome, "ask")

    def test_a_resolution_nobody_measured_leaves_with_every_reason(self):
        by_hand = dict(PASSED, passed=False, unmeasured=[OTHER])
        self.assertEqual(self.derive(RESOLVED, recheck=by_hand), ("route", "leave", RESOLVED["carry_forward"]["reasons"]))

    def test_a_conflict_is_resolved_unless_the_result_could_not_merge(self):
        files = {"files": ["a.py"], "refusal": None}
        refused = dict(files, refusal="no plan")
        bound = merge_route.BASE_UPDATE_BOUND
        self.assertEqual(self.derive(tip_missing=True, conflict=files), ("resolve", None, []))
        self.assertEqual(self.derive(tip_missing=True, conflict=refused), ("route", "eject", ["conflict"]))
        self.assertEqual(self.derive(tip_missing=True, conflict={"unread": "why"}), ("route", "leave", ["gate-unread"]))
        self.assertEqual(self.derive(tip_missing=True, conflict={"files": [], "refusal": None}), ("update", None, []))
        for conflict in (files, refused, {"unread": "why"}):
            self.assertEqual(self.derive(tip_missing=True, conflict=conflict, updates=bound),
                             ("route", "leave", ["update-bound"]))
            self.assertEqual(self.derive({"pr.isDraft": True}, tip_missing=True, conflict=conflict),
                             ("route", "leave", ["draft"]))
            self.assertEqual(self.derive(INTEGRATION, tip_missing=True, conflict=conflict),
                             ("route", "eject", ["base-moved"]))

    def test_what_the_operator_is_asked_about_on_the_card_holds_no_gate_and_nothing_else_is_excused(self):
        thread = dict(_thread(state="superseded"), url="u1")
        asked = {"threads": ["u1"], "keys": ["sensitive:a.py"]}
        ask = asking(resolution_sensitive="a.py")
        changes = dict(RESOLVED, **{"review_threads.threads": [thread]})
        flags = {"new": ["sensitive:a.py"], "untriaged": []}
        self.assertEqual(self.derive(changes, recheck=ask, flags=flags, asked=asked),
                         ("route", "ask", ["resolution-sensitive"]))
        self.assertEqual(self.derive(changes, recheck=ask, flags=flags), ("route", "leave", ["threads", "new-flags"]))
        more = dict(changes, **{"review_threads.threads": [thread, dict(thread, url="u2")]})
        self.assertEqual(self.derive(more, recheck=ask, flags=flags, asked=asked), ("route", "leave", ["threads"]))
        for late in ({"new": ["sensitive:b.py"], "untriaged": []}, {"new": [], "untriaged": ["a.py"]}):
            self.assertEqual(self.derive(changes, recheck=ask, flags=late, asked=asked), ("route", "leave", ["new-flags"]))

    def test_a_failed_re_check_says_which_comparison_failed_and_where(self):
        said = merge_route._recheck_detail({"moved": ["a.py", "b.py"], "tests": ["t.py"], "plan": False, "unmeasured": [], "resolutions": []})
        self.assertIn("a.py, b.py", said)
        self.assertIn("its test plan names: t.py", said)
        self.assertIn("no plan that could be read", said)
        self.assertEqual(merge_route._recheck_detail(FAILED), "this PR's own change is not the one approved in a.py")

    def test_an_approval_with_no_inputs_covers_its_own_head_only(self):
        same, changed, none = "same-head", "inputs-changed", "no-inputs"
        covered = ([same, changed], [same, none, changed])
        for reasons in covered:
            facts = {"carry_forward.reasons": reasons}
            self.assertEqual(self.derive(facts, record=UNRECORDED), ("route", "merge", []))
            # The same reasons on an approval that did record its issue: that issue changed.
            self.assertEqual(self.derive(facts), ("route", "leave", reasons))
            # Bringing the base in would make a head it can never be carried to, so nothing is pushed.
            self.assertEqual(self.derive(facts, record=UNRECORDED, tip_missing=True), ("route", "leave", reasons))
            # GitHub's compare lagging behind a head that holds the tip costs a read, not the approval.
            self.assertEqual(self.derive(dict(facts, **{"merge_guard.base_moved": True}), record=UNRECORDED),
                             ("update", None, []))
            # It covers the inputs alone: every live gate is still read.
            self.assertEqual(self.derive(dict(facts, **{"pr.reviewDecision": "CHANGES_REQUESTED"}),
                                         record=UNRECORDED), ("route", "leave", ["changes-requested"]))
        for reasons in ([changed], [none, changed], [same, changed, "rigor-raised"], [same, changed, "not-on-chain"]):
            self.assertEqual(self.derive({"carry_forward.reasons": reasons}, record=UNRECORDED),
                             ("route", "leave", reasons))

    def test_what_an_approval_with_no_inputs_says_is_not_that_an_issue_changed(self):
        facts = dict(clean_facts(), carry_forward={"holds": False, "reasons": ["same-head", "inputs-changed"]})
        args = dict(pass_reason=None, conversation=[], flags=None, updates=0, unregistered=0, cache_green=False,
                    tip_missing=True, author_trusted=True)
        details = dict(merge_route.derive_route(facts, record=UNRECORDED, **args)[2])
        self.assertIn("recorded no issue or plan", details["inputs-changed"])
        self.assertIsNone(details["same-head"])
        self.assertIsNone(dict(merge_route.derive_route(facts, record=RECORD, **args)[2])["inputs-changed"])

    def test_an_integration_pr_asks_at_its_recorded_head_only(self):
        self.assertEqual(self.derive(INTEGRATION), ("route", "ask", []))
        self.assertEqual(self.derive(INTEGRATION, record=dict(RECORD, head=OTHER)),
                         ("route", "leave", ["head-moved"]))
        self.assertEqual(self.derive(dict(INTEGRATION, **{"merge_guard.base_moved": True})),
                         ("route", "eject", ["base-moved"]))
        self.assertEqual(self.derive(dict(INTEGRATION, **{"pr.mergeStateStatus": "DIRTY"})),
                         ("route", "eject", ["conflict"]))

    def test_each_live_gate_leaves(self):
        dismissed = {"id": "SEC-1", "disposition": "dismissed"}
        phase = {"phase": 2, "thread": None, "reviewed": False, "retired": None}
        found = {"url": "c", "createdAt": "2026-12-20T10:00:01Z", "body": "### Code review\n\nFound 2 issues:\n"}
        blocker = [{"number": 7, "state": "OPEN"}]
        rows = (
            ("threads-unread", {"review_threads.available": False}, {}),
            ("threads-unread", {"review_threads.truncated": True}, {}),
            ("threads", {"review_threads.threads": [_thread()]}, {}),
            ("highlight-owed", {"highlights.phases": [phase]}, {}),
            ("highlight-owed", {"highlights.phases": [dict(phase, reviewed=True, retired="F3")]}, {}),
            ("security-open", {"security.entries": [{"id": "SEC-1", "disposition": "open"}]}, {}),
            ("security-open", {"security.unparsed": ["- SEC-2 · maybe"]}, {}),
            # An own-account PR: the body is trusted, but the thread it cites does not confirm it.
            ("security-open", {"security.entries": [dict(dismissed, thread={"url": "u", "confirmed": False})]}, {}),
            ("security-open", {"security.entries": [dict(dismissed, thread={"url": "u", "confirmed": None})]}, {}),
            ("security-open", {"security.entries": [dict(dismissed, thread=None)],
                               "security.dismissals_trusted": False}, {}),
            ("blocked-by", {"blocked_by": {"42": [], "43": blocker}}, {}),
            ("changes-requested", {"pr.reviewDecision": "CHANGES_REQUESTED"}, {}),
            ("code-review-open", {}, {"conversation": [found]}),
            ("code-review-open", {}, {"conversation": [dict(found, body="Found 1 issue:\n1. x")]}),
            ("design-hold", {"design": {"check": "hold"}}, {}),
            ("design-check-owed", dict(MOVED, design={"check": "run"}), {}),
            ("new-flags", MOVED, {"flags": {"new": ["sensitive:x"], "untriaged": []}}),
            ("new-flags", MOVED, {"flags": {"new": [], "untriaged": ["x.py"]}}),
            ("forced-ask", FORCED, {"record": MEDIUM, "author_trusted": False}),
            ("forced-ask", FORCED, {"record": dict(RECORD, rigor="light"), "author_trusted": False}),
        )
        for reason, changes, inputs in rows:
            with self.subTest(reason, changes=changes):
                self.assertEqual(self.derive(changes, **inputs), ("route", "leave", [reason]))
                # The gates are read before the base and CI: a PR that cannot merge is never told to update or wait.
                late = dict(changes, **{"merge_guard.base_moved": True, "ci.class": "red"})
                self.assertEqual(self.derive(late, **inputs), ("route", "leave", [reason]))
                if "carry_forward" not in changes:
                    continue
                # A gate owed because the head moved is owed at a re-checked head too, and at the approved one never.
                self.assertEqual(self.derive(dict(changes, **RECHECKED), recheck=PASSED, **inputs),
                                 ("route", "leave", [reason]))
                same = dict(changes, carry_forward={"holds": False, "reasons": ["same-head"]})
                self.assertEqual(self.derive(same, **inputs), ("route", "merge", []))

    def test_what_the_live_gates_let_through(self):
        phase = {"phase": 2, "thread": None, "reviewed": True, "retired": None}
        old = {"url": "c", "createdAt": "2026-12-20T09:59:59Z", "body": "Found 2 issues:\n"}
        clear = dict(old, createdAt="2026-12-20T11:00:00Z", body="No issues found. Checked for bugs.")
        quoted = dict(old, createdAt="2026-12-20T11:00:00Z", body="It said:\nFound 2 issues:\n")
        gate_free = [_thread(state="accepted"), _thread(replaced=True), _thread(retired={"at": "x"}),
                     _thread(advisory=True), _thread(advisory=True, state="superseded")]
        dismissed = {"id": "SEC-1", "disposition": "dismissed"}
        untrusted = {"record": MEDIUM, "author_trusted": False}
        rows = (
            ({"review_threads.threads": gate_free}, {}),
            ({"highlights.phases": [phase, dict(phase, thread="F2", reviewed=False)]}, {}),
            ({"security.entries": [dict(dismissed, thread={"url": "u", "confirmed": True}),
                                   dict(dismissed, thread=None), {"id": "SEC-2", "disposition": "fixed"}]}, {}),
            ({"blocked_by": {"42": [{"number": 7, "state": "CLOSED"}]}}, {}),
            ({}, {"conversation": [old, clear, quoted]}),
            ({"design": {"check": "run"}}, {}),  # at the approved head the evaluator's own check stands
            (dict(MOVED, design={"check": "none"}), {}),
            (FORCED, dict(untrusted, author_trusted=True)),
            (FORCED, dict(untrusted, record=RECORD)),
            (dict(FORCED, **{"config.merge_policy": {}}), untrusted),
            (dict(FORCED, carry_forward={"holds": False, "reasons": ["same-head"]}), untrusted),
            (MOVED, untrusted),
        )
        for changes, inputs in rows:
            with self.subTest(changes, **inputs):
                self.assertEqual(self.derive(changes, **inputs), ("route", "merge", []))

    def test_unread_flags_fail_their_own_gate_and_no_earlier_rule(self):
        unread = {"flags": {"unread": "why"}}
        self.assertEqual(self.derive(MOVED, **unread), ("route", "leave", ["gate-unread"]))
        for flags in (unread["flags"], None):
            self.assertEqual(self.derive(RECHECKED, recheck=PASSED, flags=flags), ("route", "leave", ["gate-unread"]))
        self.assertEqual(self.derive(dict(MOVED, **{"design": {"check": "hold"}}), **unread),
                         ("route", "leave", ["design-hold", "gate-unread"]))
        self.assertEqual(self.derive(dict(MOVED, **{"review_threads.available": False}), flags=None),
                         ("route", "leave", ["threads-unread"]))
        self.assertEqual(self.derive(dict(MOVED, **{"ci.class": "none", "config.static_checks": [],
                                                    "merge_guard.base_moved": True}), **unread),
                         ("pass-over", None, ["no-checks"]))

    def test_an_advisory_batch_a_person_asked_changes_on_still_holds(self):
        changes = {"review_threads.threads": [_thread(advisory=True, state="changes-requested")]}
        self.assertEqual(self.derive(changes), ("route", "leave", ["threads"]))

    def test_every_failing_gate_is_listed(self):
        changes = {"pr.reviewDecision": "CHANGES_REQUESTED", "design": {"check": "hold"}}
        self.assertEqual(self.derive(changes), ("route", "leave", ["changes-requested", "design-hold"]))

    def test_a_moved_base_is_updated_before_ci_up_to_the_bound(self):
        moved = {"merge_guard.base_moved": True, "ci.class": "red"}
        bound = merge_route.BASE_UPDATE_BOUND
        self.assertEqual(self.derive(moved, updates=bound - 1), ("update", None, []))
        self.assertEqual(self.derive(moved, updates=bound), ("route", "leave", ["update-bound"]))
        # The target's fetched tip counts where GitHub's compare has not caught up.
        self.assertEqual(self.derive(tip_missing=True), ("update", None, []))
        self.assertEqual(self.derive(INTEGRATION, tip_missing=True), ("route", "eject", ["base-moved"]))

    def test_ci(self):
        pending = {"ci.class": "pending"}
        self.assertEqual(self.derive(pending, unregistered=2), ("wait-ci", None, []))
        self.assertEqual(self.derive(pending, unregistered=3), ("route", "leave", ["ci-not-registered"]))
        self.assertEqual(self.derive({"ci.class": "red"}), ("route", "eject", ["ci-red"]))
        # A check the head before the update had is not registered yet: whatever the others say, this is no result.
        for ci in ("green", "none"):
            for gate in (None, ("pass", HEAD)):
                late = dict(late_checks=True, local_gate=gate, cache_green=True)
                self.assertEqual(self.derive({"ci.class": ci}, unregistered=2, **late), ("wait-ci", None, []))
                self.assertEqual(self.derive({"ci.class": ci}, unregistered=3, **late),
                                 ("route", "leave", ["ci-not-registered"]))
        self.assertEqual(self.derive({"ci.class": "red"}, late_checks=True), ("route", "eject", ["ci-red"]))
        # A red check ejects even where the evaluator recorded a green local gate over it.
        self.assertEqual(self.derive({"ci.class": "red"}, cache_green=True, local_gate=("pass", HEAD)),
                         ("route", "eject", ["ci-red"]))

    def test_the_local_gate_decides_only_with_no_ci_and_at_this_head(self):
        none = {"ci.class": "none"}
        self.assertEqual(self.derive(none), ("local-gate", None, []))
        self.assertEqual(self.derive(none, cache_green=True), ("route", "merge", []))
        self.assertEqual(self.derive(none, local_gate=("pass", HEAD)), ("route", "merge", []))
        self.assertEqual(self.derive(none, local_gate=("pass", OTHER)), ("local-gate", None, []))
        self.assertEqual(self.derive(none, local_gate=("fail", OTHER)), ("local-gate", None, []))
        for cache_green in (False, True):
            self.assertEqual(self.derive(none, local_gate=("fail", HEAD), cache_green=cache_green),
                             ("route", "eject", ["local-gate-red"]))

    def test_what_github_says_of_the_merge_comes_last(self):
        self.assertEqual(self.derive({"pr.mergeStateStatus": "DIRTY"}), ("route", "eject", ["conflict"]))
        self.assertEqual(self.derive({"pr.mergeStateStatus": "BLOCKED"}), ("route", "leave", ["blocked"]))
        # Unfinished checks block a merge too: that is a wait, not a lost approval.
        self.assertEqual(self.derive({"pr.mergeStateStatus": "BLOCKED", "ci.class": "pending"}),
                         ("wait-ci", None, []))

    def test_no_fact_the_table_reads_can_go_missing_and_still_merge(self):
        # At a moved head, below `full`, on a forced ask and a planned UI issue: the rows that read the most.
        full = clean_facts()
        for path, value in dict(FORCED, design={"check": "none"}, pr_type="story",
                                **{"config.merge_policy": {"story": "auto"}}).items():
            _set(full, path, value)
        args = dict(pass_reason=None, record=MEDIUM, conversation=[], flags={"new": [], "untriaged": []}, updates=0,
                    unregistered=0, cache_green=False, tip_missing=False, author_trusted=True)
        self.assertEqual(merge_route.derive_route(full, **args), ("route", "merge", []))
        paths = [
            "target", "target.state", "pr_type", "pr", "pr.headRefOid", "pr.isDraft", "pr.reviewDecision",
            "pr.mergeStateStatus", "ci", "ci.class", "merge_guard", "merge_guard.base_moved", "config",
            "config.static_checks", "config.merge_policy", "config.sensitive_paths",
            "config.sensitive_paths.forced_ask", "carry_forward", "carry_forward.reasons",
            "review_threads", "review_threads.available", "review_threads.truncated", "review_threads.threads",
            "highlights", "highlights.phases", "security", "security.entries", "blocked_by", "design", "design.check",
            "workspace", "workspace.setup", "workspace.setup.succeeded", "epic", "epic.waits_on",
        ]
        for path in paths:
            facts = copy.deepcopy(full)
            _drop(facts, path)
            with self.subTest(path):
                step, outcome, reasons = merge_route.derive_route(facts, **args)
                self.assertEqual((step, outcome, reasons[0][0]), ("route", "leave", "gate-unread"))
        missing = [("flags", None)] + [("record", {k: v for k, v in MEDIUM.items() if k != key})
                                       for key in ("created_at", "inputs", "rigor")]
        for name, value in missing:
            with self.subTest(name, value=value):
                _step, outcome, reasons = merge_route.derive_route(full, **dict(args, **{name: value}))
                self.assertEqual((outcome, reasons[0][0]), ("leave", "gate-unread"))

    def test_every_reason_is_one_the_code_gives_but_the_two_the_prompt_decides(self):
        source = (REPO_ROOT / "scripts" / "merge_route.py").read_text(encoding="utf-8")
        given = set(re.findall(r'"([a-z-]+)"', source.split("# Shared with prep_merger.py")[1]))
        reasons = merge_route.PASS_REASONS + merge_route.LEAVE_REASONS + merge_route.EJECT_REASONS
        self.assertEqual(len(set(reasons)), len(reasons))
        self.assertEqual(set(reasons) - given, {"operator", "merge-refused"})


class JudgedIssuesTests(unittest.TestCase):
    """The issues a PR was judged against, and the PR's issues as GitHub's own fields give them (#290)."""

    def test_the_branch_issue_counts_only_where_the_assembly_read_it_as_the_prs(self):
        def judged(closing, plans):
            return merge_route._judged_issues({"pr": {"closingIssuesReferences": [{"number": n} for n in closing]},
                                               "review_issue": 43, "plans": dict.fromkeys(plans, {"present": False})})

        self.assertEqual(judged([42], ["42"]), [42])
        self.assertEqual(judged([], ["43"]), [43])
        self.assertEqual(judged([], []), [])  # into the default branch: the PR names no issue

    def test_the_first_judged_issues_plan_reaches_the_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan"
            path.write_text("the plan", encoding="utf-8")
            facts = {"pr": {"closingIssuesReferences": []}, "review_issue": 43,
                     "plans": {"43": {"present": True, "body_path": str(path)}}}
            self.assertEqual(merge_route._plan_texts(facts), ("the plan", []))

    def test_an_answers_issues_fall_back_on_every_base_but_the_default_one(self):
        def issues(base, head="43-fix", closing=()):
            pr = {"baseRefName": base, "headRefName": head, "url": "https://github.com/octo/widgets/pull/1",
                  "closingIssuesReferences": [issue_node(n) for n in closing]}
            return [issue["number"] for issue in merge_route._pr_issues(pr, "main", [])]

        self.assertEqual(issues("epic/9-x"), [43])
        self.assertEqual(issues("release"), [43])
        self.assertEqual(issues("release", closing=[7]), [7])
        self.assertEqual(issues("release", head="fix"), [])
        self.assertEqual(issues("main"), [])


class CountTests(MergerSandbox):
    def test_unregistered_reads_count_per_head_and_run(self):
        self.scratch.mkdir()

        def count(head, missing, token="t"):
            return merge_route._count_unregistered(self.scratch, token, head, missing)["unregistered"]

        missing = True
        self.assertEqual([count(HEAD, missing), count(HEAD, missing)], [1, 2])
        self.assertEqual(count(OTHER, missing), 1)
        self.assertEqual(count(OTHER, missing), 2)
        self.assertEqual(count(OTHER, False), 0)
        self.assertEqual(count(OTHER, missing), 1)
        self.assertEqual(count(OTHER, missing, token="another run"), 1)

    def test_an_unreadable_state_file_reads_as_fresh_counts(self):
        self.scratch.mkdir()
        for text in ("", "[]", '{"token": "t"}',
                     '{"token": "t", "updates": "3", "unregistered_head": null, "unregistered": 0}'):
            (self.scratch / "state.json").write_text(text, encoding="utf-8")
            self.assertEqual(merge_route._read_state(self.scratch, "t")["updates"], 0)


class PassReasonTests(MergerSandbox):
    def read(self, pr, expected=None):
        return merge_route.read_pass_reason(str(self.root), self._view(pr), expected)

    def test_each_reason_is_read_from_the_worktree_and_the_pr(self):
        pr = self.open_pr(1)
        path = str(self.worktree(pr))
        self.assertEqual(self.read(pr), (path, None))
        pr.review_decision = "REVIEW_REQUIRED"
        self.assertEqual(self.read(pr), (path, "review-required"))
        pushed = self.remote(pr.branch)
        self.commit(self.worktree(pr), {"more.txt": "x\n"})
        self.assertEqual(self.read(pr), (path, "unpushed-worktree"))
        # The head this run just pushed, before GitHub reports it.
        self.assertEqual(self.read(pr, git(["rev-parse", "HEAD"], path)), (path, "review-required"))
        self.write(path, {"dirty.txt": "x\n"})
        self.assertEqual(self.read(pr), (path, "dirty-worktree"))
        (Path(path) / "dirty.txt").unlink()
        git(["reset", "-q", "--hard", pushed + "~1"], path)
        self.assertEqual(self.read(pr), (path, "stale-worktree"))
        pr.cross = True
        self.assertEqual(self.read(pr), (None, "fork"))
        pr.cross = False
        git(["worktree", "remove", "--force", path], self.root)
        self.assertEqual(self.read(pr), (None, "no-worktree"))

    def test_a_head_this_clone_has_never_fetched_is_stale(self):
        pr = self.open_pr(1)
        pr.head = "d" * 40
        self.assertEqual(self.read(pr)[1], "stale-worktree")


class GateFactTests(unittest.TestCase):
    def test_the_legacy_block_is_the_whole_gate_and_a_matched_label_is_named(self):
        facts = {"config": {"static_checks": ["make all"], "static_checks_present": False,
                            "test_target_raw": "- wrapper: `make test`", "escalation_labels": ["full-suite"]},
                 "target": {"labels": ["docs", "full-suite"]}, "pr_type": "standard"}
        self.assertEqual(merge_route._gate_fact(facts), {
            "static_checks": ["make all"], "test_target": None, "escalation_label": "full-suite",
            "pr_type": "standard"})
        facts["config"]["static_checks_present"] = True
        self.assertEqual(merge_route._gate_fact(facts)["test_target"], "- wrapper: `make test`")


class CheckCase(MergerSandbox):
    def setUp(self):
        super().setUp()
        self.pr = self.open_pr(1)
        self.approve(self.pr)
        self.prep()


class CheckTests(CheckCase):
    def test_a_passed_over_pr_costs_no_facts_and_writes_nothing(self):
        self.write(self.worktree(self.pr), {"dirty.txt": "x\n"})
        # Every read the facts would need: the check itself reads the PR and the repo's default branch alone.
        self.gh_fail = [["api", "user"], ["api", "graphql"], ["issue"]]
        answer = self.route("check", self.pr)
        self.assertEqual((answer["step"], answer["reasons"]), ("pass-over", ["dirty-worktree"]))
        self.assertIsNone(answer["evidence_path"])

    def test_a_repo_read_that_fails_costs_no_approval_the_pr_read_alone_would_keep(self):
        self.gh_fail = [["api", "repos/%s" % REPO]]
        for subcommand in ("check", "update"):
            with self.subTest(subcommand):
                answer = self.route(subcommand, self.pr)
                self.assertEqual((answer["outcome"], answer["reasons"]), ("leave", ["gate-unread"]))
                dirty = self.worktree(self.pr) / "dirty.txt"
                dirty.write_text("x\n", encoding="utf-8")
                answer = self.route(subcommand, self.pr)
                self.assertEqual((answer["step"], answer["reasons"]), ("pass-over", ["dirty-worktree"]))
                self.pr.state = "MERGED"
                self.assertEqual(self.route(subcommand, self.pr)["step"], "gone")
                self.pr.state = "OPEN"
                dirty.unlink()

    def test_a_pr_merged_closed_or_pointed_elsewhere_is_gone(self):
        self.pr.base = "release"
        answer = self.route("check", self.pr)
        self.assertEqual((answer["step"], answer["base"]), ("gone", "release"))
        self.pr.base, self.pr.state = "main", "CLOSED"
        self.assertEqual(self.route("check", self.pr)["state"], "CLOSED")

    def test_an_approval_for_another_branch_leaves_and_names_the_record_to_remove(self):
        # Judged for `release` and pointed at the target since: its head never moved.
        self.pr.comments.clear()
        number = self.approve(self.pr, base="release")
        answer = self.route("check", self.pr)
        self.assertEqual((answer["outcome"], answer["reasons"]), ("leave", ["other-base"]))
        self.assertEqual(answer["record"]["comment_id"], number)
        self.pr.comments.clear()
        self.approve(self.pr)
        self.assertEqual(self.route("check", self.pr)["outcome"], "merge")

    def test_a_pr_pointed_elsewhere_while_its_gates_are_read_is_gone(self):
        # SEC-3 on PR #299: the gates can take minutes, and the merge call pins the head, never the base.
        folder = self.scratch / "pr-1"
        real = merge_route.derive_route

        def check(derived):
            with self.in_process(), mock.patch.object(merge_route, "derive_route", side_effect=derived):
                return merge_route.build_check(REPO, 1, "main", self.token, str(self.root), folder)[0]

        def moved(**change):
            def derived(*args, **kwargs):
                answer = real(*args, **kwargs)
                view = dict(merge_route.read_pr(REPO, 1, cwd=str(self.root)), **change)
                patcher = mock.patch.object(merge_route, "read_pr", return_value=view)
                patcher.start()
                self.addCleanup(patcher.stop)
                return answer
            return derived

        self.assertEqual(check(real)["outcome"], "merge")
        answer = check(moved(baseRefName="release"))
        self.assertEqual((answer["step"], answer["outcome"], answer["base"], answer["merge"]), ("gone", None, "release", None))
        mock.patch.stopall()

        def unread(*args, **kwargs):
            answer = real(*args, **kwargs)
            patcher = mock.patch.object(merge_route, "read_pr", side_effect=SystemExit(1))
            patcher.start()
            self.addCleanup(patcher.stop)
            return answer

        answer = check(unread)
        self.assertEqual((answer["outcome"], answer["reasons"]), ("leave", ["gate-unread"]))

    def test_a_contributors_pr_merged_while_it_is_read_is_gone(self):
        self.pr.author = "someone"
        real = self._answers

        def answers():
            for argv, answer in real():
                yield argv, dict(answer, state="MERGED") if argv[-1] == gh_pr_gather._VIEW_JSON_FIELDS else answer

        self._answers = answers
        answer = self.route("check", self.pr)
        self.assertEqual((answer["step"], answer["state"]), ("gone", "MERGED"))

    def test_the_answer_is_compact_and_its_evidence_is_on_disk(self):
        result = self.route_result("check", self.pr)
        self.assertLess(len(result.stdout), 2000)
        answer = self.envelope(result)
        evidence = json.loads(Path(answer["evidence_path"]).read_text(encoding="utf-8"))
        self.assertEqual(evidence["facts"]["pr"]["headRefOid"], answer["head"])
        self.assertEqual(answer["record"], {
            "comment_id": 1000, "url": "https://github.com/octo/widgets/pull/1#issuecomment-1000",
            "head": answer["head"], "rigor": "full", "full_rules": False})
        self.assertTrue(answer["record_read"])

    def test_every_answer_names_the_closing_issues_of_this_repo(self):
        self.pr.closes_elsewhere = [issue_node(9, "octo/other")]
        self.assertEqual(self.route("check", self.pr)["issues"], [101])
        self.write(self.worktree(self.pr), {"dirty.txt": "x\n"})
        self.assertEqual(self.route("check", self.pr)["issues"], [101])

    def test_a_read_that_fails_twice_leaves_with_its_stderr_kept(self):
        real = self._answers
        self._answers = lambda: ((argv, a) for argv, a in real() if "/compare/" not in " ".join(argv))
        answer = self.route("check", self.pr)
        self.assertEqual((answer["outcome"], answer["reasons"]), ("leave", ["gate-unread"]))
        log = (self.scratch / "pr-1" / "unread.txt").read_text(encoding="utf-8")
        self.assertEqual(log.count("gh-shim: MISS"), 2)
        self.assertIn("unread.txt", answer["details"]["gate-unread"])
        # Its null record is "not read", never "none to rewrite".
        self.assertEqual((answer["record"], answer["record_read"]), (None, False))


class CheckReadTests(CheckCase):
    def test_an_auth_failure_is_the_decision_and_nothing_else(self):
        for prefix in (["pr", "view"], ["api", "user"]):
            self.auth_fail = [prefix]
            answer = self.route("check", self.pr)
            self.assertEqual((answer["status"], answer["decision"]["code"]), ("needs_decision", "AUTH_REQUIRED"))

    def test_another_decision_of_the_assembly_is_an_unread_gate_with_its_code(self):
        self.pr.issue_body = "## Definition of done\n- [x] It works (closed by magic)\n"
        answer = self.route("check", self.pr)
        self.assertEqual((answer["outcome"], answer["reasons"]), ("leave", ["gate-unread"]))
        self.assertIn("DOD_MALFORMED", answer["details"]["gate-unread"])

    def test_an_all_green_cache_at_this_head_stands_in_for_ci_and_a_trusted_red_does_not(self):
        self.pr.rollup = []
        body = "<!-- pr-evaluator-health-cache:v1 -->\n**Health checks** at `x` — %s — now\n\nSHA: %s\n"
        for state, sha, step in (("all green ✅", self.remote(self.pr.branch), "route"),
                                 ("local-green over red CI ⚠️", self.remote(self.pr.branch), "pass-over"),
                                 ("all green ✅", OTHER, "pass-over")):
            self.pr.marked_comments = [{"id": 5, "body": body % (state, sha), "user": {"login": "reviewer-bot"},
                                        "author_association": "MEMBER", "html_url": "u"}]
            with self.subTest(state, sha=sha):
                self.assertEqual(self.route("check", self.pr)["step"], step)


class AuthorTrustedTests(unittest.TestCase):
    """The author read behind the forced-ask gate, which the evaluator's assembly skips on a sensitive match."""

    def read(self, answers, self_review=False, association=None, forced_ask=True):
        facts = {"self_review": self_review, "pr": {"author_association": association},
                 "config": {"sensitive_paths": None if forced_ask is None else {"forced_ask": forced_ask}}}
        with mock.patch.object(merge_route.prep_evaluator, "_fetch_pr_author_association",
                               side_effect=answers) as fetch:
            return merge_route._author_trusted(facts, REPO, 1, "."), fetch.call_count

    def test_the_association_is_read_only_on_a_forced_ask_and_again_on_a_failure(self):
        self.assertEqual(self.read(["MEMBER"]), (True, 1))
        self.assertEqual(self.read(["CONTRIBUTOR"]), (False, 1))
        self.assertEqual(self.read([None, "OWNER"]), (True, 2))
        self.assertEqual(self.read([None, None]), (False, 2))
        self.assertEqual(self.read([], self_review=True), (True, 0))
        self.assertEqual(self.read([], association="COLLABORATOR"), (True, 0))
        self.assertEqual(self.read([], association="NONE"), (False, 0))
        self.assertEqual(self.read([], forced_ask=False), (False, 0))
        self.assertEqual(self.read([], forced_ask=None), (False, 0))


class DroppedReadTests(MergerSandbox):
    """Each read the evaluator's assembly degrades, dropped once and twice, in the real assembly."""

    def drops(self, matches, rows):
        self.push_to_main({"CLAUDE.md": "<!-- ctrl-freaq-rigor -->\n- default: medium\n- floor: medium\n"
                                        "<!-- /ctrl-freaq-rigor -->\n"})
        pr = self.open_pr(1)
        pr.author = "someone"
        self.approve(pr, rigor="medium")
        self.prep()
        real = process.run
        for failing, outcome, reasons in rows:
            seen = []

            def run(argv, *args, **kwargs):
                if matches(argv):
                    seen.append(argv)
                    if len(seen) - 1 in failing:
                        return process.CommandResult(1, "", "dropped")
                return real(argv, *args, **kwargs)

            with self.subTest(failing=failing), self.in_process(), mock.patch.object(process, "run", run):
                answer = merge_route.build_check(REPO, 1, "main", self.token, str(self.root), self.scratch / "pr-1")[0]
                self.assertEqual((answer["outcome"], answer["reasons"]), (outcome, reasons))

    RAISED = ["same-head", "rigor-raised"]

    def test_the_review_threads(self):
        self.drops(lambda argv: "reviewThreads" in argv[-1],
                   [({0}, "merge", []), ({0, 1}, "leave", ["threads-unread"])])

    def test_the_rigor_labels(self):
        query = "query=" + rigor.labels_query(REPO, 101, True)
        self.drops(lambda argv: argv[-1] == query, [({0}, "merge", []), ({0, 1}, "leave", self.RAISED)])

    def test_the_authors_association(self):
        self.drops(lambda argv: argv[-1] == ".author_association",
                   [({0}, "merge", []), ({0, 1}, "leave", self.RAISED)])

    def test_the_two_base_fetches(self):
        self.drops(lambda argv: argv[:4] == ["git", "fetch", "origin", "main"],
                   [({0}, "merge", []), ({0, 2}, "leave", self.RAISED),
                    ({1}, "merge", []), ({1, 3}, "leave", self.RAISED)])


class LostLockTests(MergerSandbox):
    def setUp(self):
        super().setUp()
        self.pr = self.open_pr(1)
        self.prep()

    def test_a_token_that_lost_the_lock_is_refused_before_any_read(self):
        old = self.token
        self.prep("--take-over", old)
        self.token, taken = old, self.token
        self.gh_fail = [["pr"], ["api"]]
        for subcommand in ("check", "update", "post-merge"):
            answer = self.route(subcommand, self.pr)
            self.assertEqual(answer["decision"]["code"], "TARGET_LOCKED")
            self.assertEqual(answer["decision"]["context"]["holder_token"], taken)
        self.token = taken
        self.route("release", None)
        self.token = old
        answer = self.route("release", None)
        self.assertIsNone(answer["decision"]["context"]["holder_token"])
        self.assertEqual(len(answer["decision"]["options"]), 1)


class LockLostMidCheckTests(CheckCase):
    def test_an_answer_reached_after_the_lock_was_taken_over_is_refused(self):
        def taken_over(*_args, **_kwargs):
            merger_lock.take_over(REPO, "main", self.token, self.locks)
            return {"step": "route", "outcome": "merge"}, []

        argv = ["check", REPO, "1", "--target", "main", "--token", self.token, "--root", str(self.root),
                "--scratch-dir", str(self.scratch), "--lock-dir", str(self.locks)]
        out = io.StringIO()
        with mock.patch.object(merge_route, "build_check", taken_over), redirect_stdout(out):
            self.assertEqual(merge_route.main(argv), 0)
        self.assertEqual(json.loads(out.getvalue())["decision"]["code"], "TARGET_LOCKED")


class LateCheckTests(MergerSandbox):
    """CI checks register on a pushed head one at a time: the fast ones alone are not a result."""

    SUITE = {"name": "suite", "workflowName": "CI", "status": "COMPLETED", "conclusion": "SUCCESS"}

    def test_a_head_missing_a_check_it_had_before_the_update_waits_up_to_the_bound(self):
        pr = self.open_pr(1)
        pr.rollup = GREEN + [self.SUITE]
        self.approve(pr)
        self.push_to_main({"other.txt": "x\n"})
        self.prep()
        self.assertEqual(self.route("check", pr)["step"], "update")
        self.assertEqual(self.route("update", pr)["result"], "pushed")
        pr.rollup = GREEN
        folder = self.scratch / "pr-1"

        def check(token=None):
            with self.in_process():
                return merge_route.build_check(REPO, 1, "main", token or self.token, str(self.root), folder)[0]

        answers = [check() for _ in range(merge_route.UNREGISTERED_BOUND)]
        self.assertEqual([(a["step"], a["reasons"]) for a in answers],
                         [("wait-ci", []), ("wait-ci", []), ("route", ["ci-not-registered"])])
        # A running rollup still grows: that is a wait, and it spends none of the bound.
        pr.rollup = [dict(GREEN[0], status="IN_PROGRESS", conclusion=None)]
        self.assertEqual([check()["step"] for _ in range(2)], ["wait-ci"] * 2)
        self.assertEqual(merge_route._read_state(folder, self.token)["unregistered"], 0)
        pr.rollup = GREEN + [self.SUITE]
        self.assertEqual(check()["outcome"], "merge")
        # A run that takes over after the push finds the same half-registered checks.
        pr.rollup = GREEN
        self.assertEqual(check("another run")["step"], "wait-ci")
        # A check that never comes back holds no approval given at this head.
        self.approve(pr, "2026-12-21T10:00:00Z")
        self.assertEqual(check()["outcome"], "merge")

    def updated_twice(self, approve_between):
        """A PR updated to H1, where the base renamed `suite` to `tests`, and to H2 once the base moved again.
        ``(pr, folder, H1)``."""
        pr = self.open_pr(1)
        pr.rollup = GREEN + [self.SUITE]
        self.approve(pr)
        self.push_to_main({"other.txt": "x\n"})
        self.prep()
        first = self.route("update", pr)["after"]
        pr.rollup = GREEN + [dict(self.SUITE, name="tests")]
        if approve_between:
            self.approve(pr, "2026-12-21T10:00:00Z")
        self.push_to_main({"other.txt": "y\n"})
        self.assertEqual(self.check_now()["step"], "update")
        folder = self.scratch / "pr-1"
        self.assertEqual((folder / "checks.json").exists(), not approve_between)
        self.assertEqual(self.route("update", pr)["result"], "pushed")
        return pr, folder, first

    def check_now(self):
        with self.in_process():
            return merge_route.build_check(REPO, 1, "main", self.token, str(self.root), self.scratch / "pr-1")[0]

    def owed(self, folder):
        return {name for _kind, _workflow, name in json.loads((folder / "checks.json").read_text("utf-8"))["names"]}

    def test_a_check_the_base_dropped_is_not_owed_past_an_approval_without_it(self):
        pr, folder, first = self.updated_twice(approve_between=True)
        self.assertEqual(self.owed(folder), {"ci/build", "tests"})
        self.assertEqual(self.check_now()["outcome"], "merge")
        pr.rollup = GREEN
        self.assertEqual(self.check_now()["step"], "wait-ci")
        # The list is the updated head's alone, so a check of an older head can neither read nor remove it.
        worktree = str(self.worktree(pr))
        self.assertEqual(merge_route._expected_checks(folder, worktree, first), set())
        self.assertEqual(len(merge_route._expected_checks(folder, worktree, self.remote(pr.branch))), 2)

    def test_a_head_never_approved_passes_on_what_it_still_owes(self):
        _pr, folder, _first = self.updated_twice(approve_between=False)
        self.assertEqual(self.owed(folder), {"ci/build", "tests", "suite"})
        self.assertEqual(self.check_now()["step"], "wait-ci")

    def test_an_update_that_moved_nothing_keeps_the_checks_the_head_owes(self):
        pr = self.open_pr(1)
        pr.rollup = GREEN + [self.SUITE]
        self.approve(pr)
        self.push_to_main({"other.txt": "x\n"})
        self.prep()
        checks = self.scratch / "pr-1" / "checks.json"
        self.assertEqual(self.route("update", pr)["result"], "pushed")
        owed = checks.read_text(encoding="utf-8")
        pr.rollup = GREEN
        self.assertEqual(self.route("update", pr)["result"], "already-current")
        self.assertEqual(checks.read_text(encoding="utf-8"), owed)
        with self.in_process():
            answer = merge_route.build_check(REPO, 1, "main", self.token, str(self.root), self.scratch / "pr-1")[0]
        self.assertEqual(answer["step"], "wait-ci")
        # With nothing owed before, nothing is owed after.
        checks.unlink()
        self.assertEqual(self.route("update", pr)["result"], "already-current")
        self.assertFalse(checks.exists())


class MismatchTests(unittest.TestCase):
    """What ``_assemble`` does with the evaluator assembly's own decisions."""

    PUSHED = {"code": "WORKSPACE_MISMATCH", "context": {"head_sha": HEAD}, "summary": "s"}

    FACTS = {"pr_type": "standard", "config": {"sensitive_paths": None}, "carry_forward": None}
    DROPPED = "REVIEW_THREADS_UNAVAILABLE: x"

    def assemble(self, answers, after_push=None):
        """``answers``: a decision, ``None`` for clean facts, or the notice of a dropped read."""
        returns = [(None, [], a) if isinstance(a, dict) else (self.FACTS, [a] if a else [], None) for a in answers]
        with mock.patch.object(merge_route.prep_evaluator, "assemble_facts", side_effect=returns) as call:
            facts, notices, decision = merge_route._assemble(REPO, 1, "r", "w", Path("s"), after_push, False)
        self.notices = notices
        return facts, decision, call.call_count

    def test_a_mismatch_naming_the_pushed_head_is_read_once_more(self):
        self.assertEqual(self.assemble([self.PUSHED, None], HEAD), (self.FACTS, None, 2))
        self.assertEqual(self.assemble([self.PUSHED, self.PUSHED], HEAD), (None, self.PUSHED, 2))
        self.assertEqual(self.assemble([self.PUSHED], None), (None, self.PUSHED, 1))
        self.assertEqual(self.assemble([self.PUSHED], OTHER), (None, self.PUSHED, 1))

    def test_facts_holding_a_dropped_read_are_assembled_once_more(self):
        self.assertEqual(self.assemble([self.DROPPED, None]), (self.FACTS, None, 2))
        self.assertEqual(self.notices, [])
        self.assertEqual(self.assemble([self.DROPPED, self.DROPPED]), (self.FACTS, None, 2))
        self.assertEqual(self.notices, [self.DROPPED])
        # A lag comes back before the other reads are made, so it does not use up their second try.
        self.assertEqual(self.assemble([self.PUSHED, self.DROPPED, None], HEAD), (self.FACTS, None, 3))
        self.assertEqual(self.assemble([self.DROPPED, self.PUSHED]), (None, self.PUSHED, 2))
        with self.assertRaises(merge_route._Decision):
            self.assemble([self.DROPPED, {"code": "AUTH_REQUIRED", "context": {}, "summary": "s"}])

    def test_which_reads_another_try_can_clear(self):
        def dropped(*notices, error=None, reasons=()):
            return merge_route._dropped_read({"pr_type": "standard", "config": {"sensitive_paths": {"error": error}},
                                              "carry_forward": {"reasons": list(reasons)}}, list(notices))

        for name in merge_route._DROPPED_READS:
            self.assertTrue(dropped("DOC_CATALOGUE_ABSENT", name + ": why"))
        self.assertTrue(dropped("RIGOR_BLOCK_CHANGED: not compared: git fetch origin main failed: x"))
        self.assertTrue(dropped(error="git fetch origin main failed: x"))
        self.assertTrue(dropped(reasons=["history-unreadable"]))
        self.assertFalse(dropped())
        self.assertFalse(merge_route._dropped_read(self.FACTS, []))
        # An epic that could not be read: its `waits_on` is null, and an empty one is an answer.
        for waits_on, again in ((None, True), ([], False)):
            story = dict(self.FACTS, pr_type="story", epic={"waits_on": waits_on})
            self.assertEqual(merge_route._dropped_read(story, []), again)
        self.assertFalse(dropped("REVIEW_THREADS_TRUNCATED: x", "RIGOR_BLOCK_CHANGED: the branch changes it",
                                 error='unreadable declaration: "x"', reasons=["same-head"]))


class MismatchAnswerTests(MergerSandbox):
    def test_a_workspace_mismatch_passes_over(self):
        pr = self.open_pr(1)
        self.scratch.mkdir()
        with mock.patch.object(merge_route, "read_pr", return_value=self._view(pr)), \
                mock.patch.object(merge_route, "read_default_branch", return_value="main"), \
                mock.patch.object(merge_route, "_assemble", return_value=(None, [], MismatchTests.PUSHED)):
            answer, _notices = merge_route.build_check(REPO, 1, "main", "t", str(self.root), self.scratch)
        self.assertEqual((answer["step"], answer["reasons"]), ("pass-over", ["stale-worktree"]))


class NewFlagTests(MergerSandbox):
    """The review threads owed at a head the approval carried to, read by the evaluator's own steps."""

    def moved(self, **record):
        self.push_to_main({"CLAUDE.md": "<!-- pr-evaluator-sensitive-paths -->\n- `infra/`\n"
                                        "<!-- /pr-evaluator-sensitive-paths -->\n"})
        pr = self.open_pr(1, {"infra/a.txt": "a\n"})
        self.approve(pr, full_rules=True, **record)
        self.push_to_main({"other.txt": "x\n"})
        self.prep()
        after = self.route("update", pr)["after"]
        return pr, self.route("check", pr, "--after-push", after)

    def test_a_flag_with_no_thread_leaves_and_posts_nothing(self):
        _pr, answer = self.moved()
        self.assertEqual((answer["outcome"], answer["reasons"]), ("leave", ["new-flags"]))
        self.assertEqual(answer["details"]["new-flags"], "sensitive:infra/a.txt")

    def test_flags_that_cannot_be_read_name_their_gate_and_keep_the_record(self):
        pr, _answer = self.moved()
        with self.in_process(), mock.patch.object(merge_route, "rerun_flags", side_effect=SystemExit(2)) as flags:
            answer, _notices = merge_route.build_check(REPO, 1, "main", self.token, str(self.root),
                                                       self.scratch / "pr-1")
        self.assertEqual((answer["reasons"], flags.call_count), (["gate-unread"], 2))
        self.assertEqual((answer["record"]["comment_id"], answer["record_read"]), (1000, True))

    def test_at_the_approved_head_the_evaluators_own_flags_stand(self):
        self.push_to_main({"CLAUDE.md": "<!-- pr-evaluator-sensitive-paths -->\n- `infra/`\n"
                                        "<!-- /pr-evaluator-sensitive-paths -->\n"})
        pr = self.open_pr(1, {"infra/a.txt": "a\n"})
        pr.author = "someone"  # so the forced ask reads who that is
        self.approve(pr, full_rules=True)
        self.prep()
        self.assertEqual(self.route("check", pr)["outcome"], "merge")


class NarrowRecheckTests(MergerSandbox):
    """`narrow_recheck` over a real worktree: PR 1 changes `src/a.py` and `tests/a_test.py`, and the target one of them."""

    LINES = ["line %d" % n for n in range(1, 21)]

    def text(self, **edits):
        lines = list(self.LINES)
        for number, line in edits.items():
            lines[int(number[1:]) - 1] = line
        return "\n".join(lines) + "\n"

    def test_a_story_pr_is_compared_by_its_branch_issues_plan(self):
        # GitHub records no closing reference on it, so the plan is the branch issue's, which the assembly lists.
        plan = "## Test plan\n- `tests/a_test.py`\n"
        self.assertTrue(self.recheck("src/a.py", plan, story=True)["passed"])

    def recheck(self, touched, *plans, story=False):
        """The re-check once the target changed ``touched``, with one closing issue per plan (``None``: it has none)."""
        return self.judge(self.updated(touched), *plans, story=story)

    def updated(self, *touched):
        """``(worktree, approved head)`` of PR 1 once the target changed ``touched`` and the PR took that in."""
        self.push_to_main({"src/a.py": self.text(), "tests/a_test.py": self.text(), "tests/other_test.py": self.text()})
        pr = self.open_pr(1, {"src/a.py": self.text(l1="mine"), "tests/a_test.py": self.text(l1="mine")})
        approved = self.remote(pr.branch)
        self.push_to_main({path: self.text(l20="theirs") for path in touched})
        worktree = self.worktree(pr)
        git(["fetch", "-q", "origin"], worktree)
        git(["merge", "-q", "--no-ff", "--no-edit", "origin/main"], worktree)
        return worktree, approved

    def judge(self, updated, *plans, story=False):
        worktree, approved = updated
        facts = {"workspace": {"path": str(worktree)}, "pr": {"baseRefName": "main", "closingIssuesReferences": []},
                 "merge_guard": {"gated_head": git(["rev-parse", "HEAD"], worktree)}, "plans": {},
                 "carry_forward": {"chain": chain(worktree, approved)},
                 "review_issue": 0}
        for number, plan in enumerate(plans):
            if not story:
                facts["pr"]["closingIssuesReferences"].append({"number": number})
            path = self.tmp / ("plan-%d.md" % number)
            path.write_text(plan or "", encoding="utf-8")
            facts["plans"][str(number)] = {"present": plan is not None, "body_path": str(path)}
        return merge_route.narrow_recheck(facts, {"head": approved})

    def test_a_target_change_to_a_file_the_plan_calls_no_test_passes(self):
        plan = "## Changes (file-level)\n- `src/a.py`\n## Test plan\n- `tests/a_test.py`\n"
        self.assertEqual(self.recheck("src/a.py", plan), {
            "passed": True, "touched": ["src/a.py"], "moved": [], "tests": [], "plan": True, "unmeasured": [], "resolutions": []})

    def test_a_target_change_to_the_prs_own_tests_fails(self):
        self.assertEqual(self.recheck("tests/a_test.py", "## Test plan\n- `tests/a_test.py`\n"), {
            "passed": False, "touched": ["tests/a_test.py"], "moved": [], "tests": ["tests/a_test.py"], "plan": True, "unmeasured": [], "resolutions": []})

    def test_a_test_folder_covers_its_files(self):
        self.assertEqual(self.recheck("tests/a_test.py", "## Test plan\n- `tests/`\n")["tests"], ["tests/a_test.py"])

    def test_a_test_the_plan_names_by_a_pattern_fails(self):
        self.assertEqual(self.recheck("tests/a_test.py", "## Test plan\n- `tests/*_test.py`\n"), {
            "passed": False, "touched": ["tests/a_test.py"], "moved": [], "tests": [], "plan": False, "unmeasured": [], "resolutions": []})

    def test_every_closing_issues_test_plan_counts(self):
        other = "## Test plan\n- `tests/other_test.py`\n"
        self.assertFalse(self.recheck("tests/a_test.py", other, "## Test plan\n- `tests/a_test.py`\n")["passed"])

    # #300's Definition of done, items 1 to 4: how a plan names the PR's test, or a folder of it.
    FORMS = {"no backticks": "- Unit, tests/a_test.py: it works", "in a command": "- `pytest tests/a_test.py -q`",
             "a #name suffix": "- `tests/a_test.py#test_x`", "a folder without its slash": "- `tests`"}

    def test_a_target_change_to_a_test_named_in_any_form_fails(self):
        updated = self.updated("tests/a_test.py")
        for name, line in self.FORMS.items():
            with self.subTest(name):
                self.assertEqual(self.judge(updated, "## Test plan\n%s\n" % line), {
                    "passed": False, "touched": ["tests/a_test.py"], "moved": [], "tests": ["tests/a_test.py"],
                    "plan": True, "unmeasured": [], "resolutions": []})

    def test_those_forms_pass_when_the_target_changed_no_test(self):
        updated = self.updated("src/a.py")
        for name, line in self.FORMS.items():
            with self.subTest(name):
                self.assertEqual(self.judge(updated, "## Test plan\n%s\n" % line), {
                    "passed": True, "touched": ["src/a.py"], "moved": [], "tests": [], "plan": True, "unmeasured": [], "resolutions": []})

    def test_a_named_test_the_pr_did_not_change_may_change(self):
        # Decided on 2026-12-24: only the PR's own tests count.
        plan = "## Test plan\n- `tests/a_test.py`\n- `tests/other_test.py`, unedited\n"
        self.assertEqual(self.judge(self.updated("src/a.py", "tests/other_test.py"), plan), {
            "passed": True, "touched": ["src/a.py"], "moved": [], "tests": [], "plan": True, "unmeasured": [], "resolutions": []})

    def test_no_readable_plan_fails(self):
        self.assertEqual(self.recheck("src/a.py", None), {
            "passed": False, "touched": ["src/a.py"], "moved": [], "tests": [], "plan": False, "unmeasured": [], "resolutions": []})


def chain(worktree, approved, base="main"):
    """``facts.carry_forward.chain`` between ``approved`` and the worktree's head."""
    return carry_forward._chain_reason(str(worktree), base, git(["rev-parse", "HEAD"], worktree), approved, set())[1]


def shell_escaped(path):
    """``path`` with a backslash before each character a shell would split at or expand."""
    return re.sub(r"([\s,\[\]])", r"\\\1", path)


class PlannedTestsTests(unittest.TestCase):
    """Which plans say what a PR's tests are: a plan read without them must not read as naming none."""

    READ = "## Test plan\n- `tests/a_test.py`\n"

    def spans(self, *plans, files=("src/a.py", "tests/a_test.py")):
        """``_planned_tests`` over one closing issue per plan: its text, ``None`` for no plan, or a facts entry."""
        with tempfile.TemporaryDirectory() as tmp:
            facts = {"pr": {"closingIssuesReferences": []}, "plans": {}, "review_issue": None}
            for number, plan in enumerate(plans):
                facts["pr"]["closingIssuesReferences"].append({"number": number})
                if not isinstance(plan, dict):
                    path = Path(tmp) / str(number)
                    path.write_text(plan or "", encoding="utf-8")
                    plan = {"present": plan is not None, "body_path": str(path)}
                facts["plans"][str(number)] = plan
            return merge_route._planned_tests(facts, list(files))

    def test_every_plan_that_was_read_counts(self):
        self.assertEqual(self.spans(self.READ), ["tests/a_test.py"])
        self.assertEqual(self.spans(None, self.READ, "## Test plan\n- By hand.\n"), ["tests/a_test.py"])
        self.assertEqual(self.spans("## Test plan\n- By hand.\n"), [])

    def test_a_plan_whose_tests_cannot_be_read_says_nothing(self):
        stub = "## Test plan\n%s\n## Risks\n- none\n"
        for name, plan in (("no plan", None), ("no test plan", "## Changes\n- `a.py`\n"), ("an empty one", stub % ""),
                           ("a missing part", stub % plan_parts.stub_line("build", "https://x/1")),
                           ("two plan comments", {"present": True, "ambiguous": True}), ("no text", {"present": True})):
            with self.subTest(name):
                self.assertIsNone(self.spans(plan))
                if name != "no plan":  # beside another issue's plan, its own tests are still unknown
                    self.assertIsNone(self.spans(self.READ, plan))

    def test_a_plan_that_points_at_shipped_phase_records_says_nothing(self):
        pointer = "- Phases 1–2 shipped on #9: entries in the shipped-phase records.\n"
        for shipped in ({"present": False}, {"present": True, "body_path": "never read"}):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "plan"
                path.write_text(self.READ + pointer, encoding="utf-8")
                self.assertIsNone(self.spans({"present": True, "body_path": str(path), "shipped": shipped}))
        self.assertEqual(self.spans("## Changes\n%s%s" % (pointer, self.READ)), ["tests/a_test.py"])

    def test_a_test_named_by_anything_but_its_path_says_nothing(self):
        for name in ("tests/*_test.py", "tests/{a,b}_test.py", "tests/<name>_test.py", "a_test.py",
                     "tests/a_test.py::test_x[a b]", "a_test.py::test_x", "*_test.py", "{a,b}_test.py"):
            for bullet in ("- `%s`\n", "- Unit, `%s`: it works\n"):
                with self.subTest(name, bullet=bullet):
                    self.assertIsNone(self.spans("## Test plan\n" + bullet % name))
                    self.assertIsNone(self.spans(self.READ, "## Test plan\n" + bullet % name))
        # A symbol or a grammar example beside the path names no test.
        self.assertEqual(self.spans("## Test plan\n- `tests/a_test.py`: `F<m>`, `[`, `Foo::Bar`, "
                                    "`threads[].design.adopted`, `facts.<key>.level`\n")[0], "tests/a_test.py")

    def test_a_test_plan_is_read_to_its_end_and_no_further(self):
        fenced = self.READ + "```\n## not a heading\n```\n- `tests/b_test.py`\n## Risks\n- `c.py`\n"
        self.assertEqual(self.spans(fenced, files=("c.py", "src/a.py", "tests/a_test.py", "tests/b_test.py")),
                         ["tests/a_test.py", "tests/b_test.py"])
        self.assertIsNone(self.spans("## Test plan\n%s\n\n_Authored by `x`._\n" % plan_parts.stub_line("build")))

    TEST = "tests/unit/test_a.py"

    def named(self, text, *more):
        """What a plan whose test plan is ``text`` names of a PR that changes ``src/a.py``, ``TEST`` and ``more``."""
        return self.spans("## Test plan\n%s\n" % text, files=("src/a.py", self.TEST) + more)

    def test_a_test_counts_however_the_plan_names_it(self):
        for text in (
                # A path, a folder and a test id: in prose, in a command, in a fenced block.
                "- Unit, tests/unit/test_a.py works", "- all of tests/unit/ stays green", "- tests/unit/test_a.py::test_x",
                "- `pytest tests/unit/test_a.py -q`", "- `pytest tests/unit/ -q`", "- `pytest tests/unit/test_a.py::test_x`",
                "```\npytest tests/unit/test_a.py\n```", "```\npytest tests/unit/\n```",
                "```\npytest tests/unit/test_a.py::T::test_x\n```",
                # A suffix, a missing slash, a leading `./`, more in front.
                "- `tests/unit/test_a.py#test_x`", "- tests/unit/test_a.py#test_x", "- `tests/unit`", "- tests/unit",
                "- `./tests/unit/test_a.py`", "- run ./tests/unit", "- `/home/me/repo/tests/unit/test_a.py`",
                "- `/home/me/repo/tests/unit`", "- `../tests/unit/test_a.py`", "- tests/unit/test_a.py:12",
                "- `cd tests && pytest unit/test_a.py`", "- tests/unit/test_a.py/CaseTests/test_x",
                # Links: by the text, by the target, by reference, to GitHub.
                "- [the test](tests/unit/test_a.py)", "- [tests/unit/test_a.py](https://x.test/1)",
                "- [`tests/unit/test_a.py`](https://x.test/1)", "- [tests/unit/test_a.py][1]", "- [t][1]\n\n[1]: tests/unit/test_a.py",
                "- [t](https://github.com/o/r/blob/main/tests/unit/test_a.py)",
                "- [t](https://github.com/o/r/blob/main/tests/unit/test_a.py?plain=1#L3)",
                # Patterns and bare names outside backticks, or inside a longer command.
                "- tests/unit/test_*.py", "- tests/**/test_a.py", "- `pytest tests/**/test_a.py`", "- tests/unit/**/test_a.py",
                "- tests/**", "- /repo/tests/unit/test_*.py", "- tests/unit/test_{a,b}.py", "- tests/unit/test_{a,{b,c}}.py",
                "- tests/unit/test_<name>.py", "- tests/unit/test_[ab].py", "- tests/unit/test_?.py", "- test_*.py",
                "- `pytest -k test_*.py`", "- test_a.py", "- `pytest test_a.py`", "- the tests stay green", "- `tests`",
                # A dotted id, and a parent of one.
                "- `python3 -m unittest tests.unit.test_a.CaseTests.test_x`", "- tests.unit.test_a", "- `tests.unit`",
                # What Markdown, prose and a shell put around a name.
                "- **tests/unit/test_a.py**", "- *tests/unit/test_a.py*.", "- _tests/unit/test_a.py_.", "- **tests/unit**.",
                '- "tests/unit/test_a.py"', "- (tests/unit/test_a.py)", "- tests/unit/test_a.py, then", "- tests/unit/test_a.py.",
                "- Unit:tests/unit/test_a.py", "- tests/unit/test\\_a.py", '- `["pytest", "tests/unit/test_a.py"]`',
                "- `[ -f tests/unit/test_a.py ]`", "- {tests/unit/test_a.py}", "- [tests/unit/test_a.py", "- tests/unit/test_a.py]",
                "- then → tests/unit/test_a.py…", "- pytest tests/unit/test_a.py\\\n  -q", "- `--path=tests/unit/test_a.py`",
                # Any other mark, script or ellipsis that touches a path, a folder or a file name.
                "- tests/unit/test_a.py--the new case", "- ~~tests/unit/test_a.py~~", "- ~~tests/unit~~", "- test_a.py--new",
                "- tests/unit/test_a.py+tests/unit/test_b.py", "- tests/unit/test_a.py@main", "- !tests/unit",
                "- tests/unit/test_a.py-based", "- tests/unit- slow", "- 运行tests/unit/test_a.py。", "- （tests/unit）",
                "- tests/.../test_a.py", "- `go test ./tests/unit/...`",
                # Alternatives in round brackets, and names joined by a slash.
                "- tests/unit/test_(a|b).py", "- tests/(unit|slow)/test_a.py", "- test_b.py/test_a.py", "- test_a.py/test_b.py",
                "- unit/test_a.py/test_b.py", "- test_a.py/CaseTests",
                # A shell variable, and a folder above.
                "- `pytest $TESTS/test_a.py`", "- `pytest $TESTS/unit -q`", "- $ROOT/tests", "- tests/unit/test_$X.py",
                "- $TESTS/test_{a,b}.py", "- $env:TESTS/test_a.py", "- `cd tests/slow && pytest ../unit/test_a.py`",
                "- `cd tests/slow && pytest ../unit`", "- ../../unit/", "- tests/slow/../unit/test_a.py", "- tests/slow/../unit",
                "- tests/unit/slow/..", "- [t](../unit/test_a.py)", "- **../unit/test_a.py**", "- $TESTS/../unit",
                "- ${TESTS}/../unit/test_a.py",
                # A backtick span that only starts with a name the check refuses alone.
                "- `test_a.py -q`", "- `tests/unit/test_*.py -q`",
                # A wildcard for the extension, and a group that holds a space.
                "- `pytest test_a.*`", "- test_a.{py,pyi}", "- `tests/unit/test_<test name>.py`", "- `tests/unit/test_{a, b}.py`",
                "- pytest tests/unit/test_{a, b}.py", "- `test_(a | b).py`",
                # A dotted id from a folder below the root, a path with no extension, and Windows separators.
                "- `python3 -m unittest test_a.CaseTests`", "- unit.test_a.CaseTests.test_x", "- unit.test_a", "- tests/unit/test_a",
                "- `pytest unit/test_a`", "- /repo/tests/unit/test_a", "- tests\\unit\\test_a.py", "- `tests\\unit\\`"):
            with self.subTest(text):
                self.assertEqual(self.named(text), [self.TEST])

    def test_a_name_written_with_character_references_counts(self):
        for text in ("- tests/unit/test&#95;a.py", "- `tests/unit/test&#95;a.py`", "- tests/unit/test&#x5F;a.py",
                     "- tests/unit/test&lowbar;a.py", "- tests.unit.test&#95;a", "- tests/unit/test_&lt;name&gt;.py",
                     "- tests/unit/test_&#42;.py", "- tests/unit/test_&#123;a,b&#125;.py",
                     "| Unit | tests/unit/test_(a&#124;b).py |"):
            with self.subTest(text):  # not beside `src/a.py`: the text as written still holds the word `a.py`
                self.assertEqual(self.spans("## Test plan\n%s\n" % text, files=("src/b.py", self.TEST)), [self.TEST])

    def test_what_only_looks_like_the_tests_name_is_not_it(self):
        self.assertEqual(self.named("- tests/unit/test_a.py"), [self.TEST])
        for text in ("- tests/unit/test_a.pyi", "- tests/unit/test_ab.py", "- tests/unit_slow/", "- tests/integration",
                     "- tests/unit/test_b.py", "- tests/slow/test_a.py", "- latests/unit/test_a.py",
                     "- latest_a.py", "- the unit cases", "- `unit`",
                     "- facts.unit.test_a", "- `tests.integration`", "- n/a", "- https://example.test/unit/page", "- F<m>",
                     "- an id `F<m>`", "- <owner>/<repo>", "- /repo/tests", "- **bold** and ____", "- By hand.",
                     "- tests/unit/test&#95;b.py", "- &lt;owner&gt;/&lt;repo&gt;", "- F&lt;m&gt;",
                     "- la&#116;ests/unit/test_a.py", "- $TESTS/test_b.py", "- $TESTS/slow", "- $TESTS", "- $unit",
                     "- $TESTS/unit_slow", "- ../slow/test_a.py", "- ../unit/test_b.py", "- tests/unit/../slow/test_a.py",
                     "- /repo/x/../tests", "- ..", "- tests/slow/...", "- ./tests/slow/...",
                     "- test_a", "- `pytest test_a*`", "- test_ab.CaseTests", "- slow.test_a", "- unit.test_ab", "- tests/unit/test_ab",
                     "- tests/slow/test_a", "- call(a, b) and list[0]"):
            with self.subTest(text):
                self.assertEqual(self.named(text), [])

    def test_only_the_files_a_plan_names_are_answered(self):
        self.assertEqual(self.named("- tests/unit/test_a.py", "docs/b.md", "tests/unit/test_c.py"), [self.TEST])
        self.assertEqual(self.named("- tests/unit", "docs/b.md", "tests/unit/test_c.py"), [self.TEST, "tests/unit/test_c.py"])
        self.assertEqual(self.named("- the src folder"), ["src/a.py"])  # the plan names it, though it is no test

    def test_a_group_that_holds_whole_paths_names_each(self):
        text = "## Test plan\n- `pytest {tests/unit/test_a,tests/slow/test_b}.py`\n"
        self.assertEqual(self.spans(text, files=("src/a.rb", self.TEST)), [self.TEST])

    def test_a_folder_in_windows_form_keeps_its_underscores(self):
        self.assertEqual(self.named("- `tests\\__snap__\\`", "tests/__snap__/a.snap"), ["tests/__snap__/a.snap"])

    def test_a_file_with_no_name_before_its_extension_is_not_its_folder(self):
        self.assertEqual(self.named("- tests/slow/test_a.py", "tests/.env"), [])

    def test_a_folder_whose_name_is_underscored_keeps_it(self):
        for text in ("- __tests__ stay green", "- `__tests__`", "- **__tests__**.", "- ___tests___"):
            with self.subTest(text):
                self.assertEqual(self.named(text, "__tests__/b.js"), ["__tests__/b.js"] + [self.TEST])

    def test_a_path_a_word_cannot_hold_counts_when_written_whole(self):
        for path in ("tests/my case.py", "app/[id]/page.test.ts", "tests/a,b.py", "tests/a&notes.py"):
            for text in ("- Unit, %s works" % path, "- `pytest '%s' -q`" % path, "- `pytest %s`" % shell_escaped(path),
                         "- [t](%s)" % urllib.parse.quote(path),
                         "- Unit, %s works" % re.sub(r"[\s,&\[\]]", lambda char: "&#%d;" % ord(char[0]), path)):
                with self.subTest(text):
                    self.assertEqual(self.spans("## Test plan\n%s\n" % text, files=("src/a.py", path)), [path])


class MovedSiteTests(MergerSandbox):
    """The approval's own `path:line` sites at a head where the target edited the same file above them (#288)."""

    LINES = ["line %d\n" % n for n in range(1, 31)]
    PLAN = "## Changes (file-level)\n- `a.py`\n## Test plan\n- `a_test.py`\n"

    def check(self, key=None, **blocks):
        """The answer once the target added six lines above both blocks the PR changed (lines 10-11 and 16). ``key``'s
        thread, resolved by this account, sits on line 16."""
        self.push_to_main({"a.py": "".join(self.LINES)})
        mine = self.LINES[:9] + ["ten\n", "eleven\n"] + self.LINES[11:15] + ["sixteen\n"] + self.LINES[16:]
        pr = self.open_pr(1, {"a.py": "".join(mine)})
        pr.plan = self.PLAN
        head = self.remote(pr.branch)
        if key:
            root = {"author": {"login": VIEWER}, "authorAssociation": "MEMBER", "createdAt": "2026-12-20T09:00:00Z",
                    "body": review_threads.stamp_root(1, head, "a.py", "line", 16, 16, [key], "Look here."),
                    "url": "https://github.com/%s/pull/1#discussion_r1" % REPO, "state": "SUBMITTED",
                    "originalCommit": {"oid": head}}
            pr.threads = [{"id": "T1", "isResolved": True, "resolvedBy": {"login": VIEWER}, "path": "a.py",
                           "subjectType": "LINE", "line": 16, "startLine": None, "originalLine": 16,
                           "originalStartLine": None, "root": {"nodes": [root]},
                           "recent": {"totalCount": 1, "nodes": [root]}}]
        self.approve(pr, blocks={name.replace("_", "-"): text for name, text in blocks.items()})
        self.push_to_main({"a.py": "added\n" * 6 + "".join(self.LINES)})
        self.prep()
        after = self.route("update", pr)["after"]
        answer = self.route("check", pr, "--after-push", after)
        evidence = json.loads(Path(answer["evidence_path"]).read_text(encoding="utf-8"))
        self.assertEqual(evidence["recheck"], answer["recheck"])
        self.assertTrue(answer["recheck"]["passed"])
        return answer, evidence["flags"]

    def test_a_judgment_site_an_accepted_thread_covers_is_no_new_flag(self):
        judgment = "## Judgment\nverdict: raise\n- seam · a.py:16 — the retry seam\n"
        answer, flags = self.check("judgment:seam:a.py", blast_radius_judgment=judgment)
        self.assertEqual((answer["outcome"], flags), ("merge", {"new": [], "untriaged": []}), msg=str(answer))

    def test_a_plan_thread_site_an_accepted_thread_covers_is_no_new_flag(self):
        answer, flags = self.check("plan:a.py", plan_threads="a.py:16 — built another way\n")
        self.assertEqual((answer["outcome"], flags), ("merge", {"new": [], "untriaged": []}), msg=str(answer))

    def test_a_carried_judgment_no_thread_answers_is_still_a_new_flag(self):
        judgment = "## Judgment\nverdict: raise\n- seam · a.py:16 — the retry seam\n"
        answer, _flags = self.check(blast_radius_judgment=judgment)
        self.assertEqual((answer["reasons"], answer["details"]), (["new-flags"], {"new-flags": "judgment:seam:a.py"}))

    def test_a_record_with_no_blocks_still_reads_its_flags(self):
        answer, flags = self.check()
        self.assertEqual((answer["outcome"], flags), ("merge", {"new": [], "untriaged": []}), msg=str(answer))

    def test_a_re_check_that_cannot_be_read_names_its_own_log(self):
        self.check()
        boom = carry_forward._GitFailure("the re-check's read")
        with self.in_process(), mock.patch.object(carry_forward, "compare_change", side_effect=boom) as compare, \
                mock.patch.object(merge_route, "rerun_flags", side_effect=RuntimeError("the flags")):
            answer = merge_route.build_check(REPO, 1, "main", self.token, str(self.root), self.scratch / "pr-1")[0]
        self.assertEqual((answer["reasons"], compare.call_count), (["gate-unread"], 2))
        self.assertIn("the re-check's read", (self.scratch / "pr-1" / "unread.txt").read_text(encoding="utf-8"))

    def test_a_site_that_cannot_be_moved_stays_as_written(self):
        record = {"head": OTHER, "blocks": {"plan-threads": "a.py:16 — built another way\nnot a site\n"}}
        staged = merge_route._carried_files(str(self.root), record, HEAD, self.tmp / "flags")
        self.assertEqual(Path(staged["plan-threads"]).read_text(encoding="utf-8"), record["blocks"]["plan-threads"])
        self.assertIsNone(staged["blast-radius-judgment"])


class UpdateTests(MergerSandbox):
    def setUp(self):
        super().setUp()
        # The tests that replace `read_pr` run with no shim; `test_an_epic_named_head…` reads the branch for real.
        patched = mock.patch.object(merge_route, "read_default_branch", return_value="main")
        patched.start()
        self.addCleanup(patched.stop)
        self.pr = self.open_pr(1)
        self.approve(self.pr)
        self.prep()

    def state(self):
        return json.loads((self.scratch / "pr-1" / "state.json").read_text(encoding="utf-8"))

    def test_every_run_counts_and_the_bound_stops_the_next(self):
        for count in range(1, merge_route.BASE_UPDATE_BOUND + 1):
            answer = self.route("update", self.pr)
            self.assertEqual((answer["step"], answer["result"], self.state()["updates"]),
                             (None, "already-current", count))
        self.assertEqual(self.route("update", self.pr)["reasons"], ["update-bound"])
        self.assertEqual(self.state()["updates"], merge_route.BASE_UPDATE_BOUND)
        self.route("release", None)
        self.prep()
        self.assertEqual(self.route("update", self.pr)["result"], "already-current")

    def test_an_epic_named_head_is_updated_unless_it_goes_into_the_default_branch(self):
        self.open_epic()
        pr = self.open_pr(2, branch="epic/102-inner", base=self.epic.branch)
        self.approve(pr)
        self.prep("--target", self.epic.branch)
        self.assertEqual(self.route("update", pr)["result"], "already-current")

    def test_a_worktree_that_became_unusable_keeps_the_approval(self):
        self.write(self.worktree(self.pr), {"dirty.txt": "x\n"})
        answer = self.route("update", self.pr)
        self.assertEqual((answer["step"], answer["reasons"]), ("pass-over", ["dirty-worktree"]))
        self.assertFalse((self.scratch / "pr-1" / "state.json").exists())

    def test_a_rejected_push_leaves_with_the_worktree_back_at_its_head(self):
        self.push_to_main({"other.txt": "x\n"})
        hook = self.origin.path / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho no pushes today >&2\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        head = self.remote(self.pr.branch)
        answer = self.route("update", self.pr)
        self.assertEqual((answer["outcome"], answer["reasons"], answer["result"]),
                         ("leave", ["update-refused"], "refused"))
        self.assertIn("no pushes today", answer["details"]["update-refused"])
        self.assertEqual(git(["rev-parse", "HEAD"], self.worktree(self.pr)), head)

    def test_a_dropped_fetch_is_tried_again_before_it_costs_the_approval(self):
        self.push_to_main({"other.txt": "x\n"})
        real, failures = workspace._git, []

        def flaky(times):
            def git_call(argv, cwd):
                if argv[0] == "fetch" and len(failures) < times:
                    failures.append(argv)
                    return mock.Mock(returncode=128, stdout="", stderr="connection dropped\n")
                return real(argv, cwd)
            return git_call

        def update(times):
            failures.clear()
            with self.in_process(), mock.patch.object(workspace, "_git", flaky(times)):
                return merge_route.build_update(REPO, 1, "main", self.token, str(self.root), self.scratch / "pr-1")

        self.assertEqual(update(2)["reasons"], ["update-refused"])
        self.assertFalse((self.scratch / "pr-1" / "state.json").exists())
        self.assertEqual(update(1)["result"], "pushed")

    def flaky_update(self, name, fails, target=workspace):
        """``update`` with the calls of ``target.name`` numbered in ``fails`` raising, or, for ``git fetch``, failing."""
        real, calls = getattr(target, name), []

        def call(*args, **kwargs):
            if name != "_git" or args[0][0] == "fetch":
                calls.append(args)
                if len(calls) - 1 in fails:
                    if name == "_git":
                        return mock.Mock(returncode=128, stdout="", stderr="connection dropped\n")
                    raise RuntimeError("connection dropped")
            return real(*args, **kwargs)

        with self.in_process(), mock.patch.object(target, name, call):
            return merge_route.build_update(REPO, 1, "main", self.token, str(self.root), self.scratch / "pr-1")

    def test_a_fetch_dropped_inside_the_base_update_is_tried_again(self):
        self.push_to_main({"other.txt": "x\n"})
        self.assertEqual(self.flaky_update("_git", {1})["result"], "pushed")
        self.assertEqual(self.state()["updates"], 1)

    def test_a_failed_read_before_the_update_counts_nothing(self):
        self.push_to_main({"other.txt": "x\n"})
        answer = self.flaky_update("_expected_checks", {0, 1}, merge_route)
        self.assertEqual((answer["outcome"], answer["reasons"]), ("leave", ["update-refused"]))
        self.assertFalse((self.scratch / "pr-1" / "state.json").exists())
        self.assertEqual(self.flaky_update("_expected_checks", {0}, merge_route)["result"], "pushed")

    def test_only_an_update_that_moved_the_head_changes_what_it_owes(self):
        folder = self.scratch / "pr-1"
        checks, head = folder / "checks.json", self.remote(self.pr.branch)

        def sync(**fields):
            return {"sync_base": dict({"after": head, "conflict": None, "already_current": False, "pushed": False,
                                       "push_error": "no"}, **fields)}, [], None

        boom = RuntimeError("boom")
        rows = (([sync(conflict={"files": ["a"]})], "conflict"), ([sync()], "refused"),
                ([sync(already_current=True)], "already-current"), ([(None, [], {"summary": "ahead"})], "refused"),
                ([boom, boom], "refused"), ([boom, (None, [], {"summary": "ahead"})], "refused"))
        for earlier in (None, '{"head": "x", "names": []}'):
            for answers, result in rows:
                checks.unlink(missing_ok=True)
                if earlier is not None:
                    checks.write_text(earlier, encoding="utf-8")
                with self.subTest(result, earlier=earlier), mock.patch.object(merge_route, "_fetch"), \
                        mock.patch.object(merge_route, "read_pr", return_value=self._view(self.pr)), \
                        mock.patch.object(workspace, "_build_sync_base", side_effect=answers):
                    answer = merge_route.build_update(REPO, 1, "main", str(answers), str(self.root), folder)
                    self.assertEqual(answer["result"], result)
                    self.assertEqual(checks.read_text("utf-8") if checks.exists() else None, earlier)
        self.assertEqual(answer["details"], {"update-refused": "ahead; boom"})
        # A push that landed under a failed first try reads as current at a new head.
        with mock.patch.object(merge_route, "_fetch"), \
                mock.patch.object(merge_route, "read_pr", return_value=self._view(self.pr)), \
                mock.patch.object(workspace, "_build_sync_base", side_effect=[boom, sync(after=OTHER, already_current=True)]):
            answer = merge_route.build_update(REPO, 1, "main", "landed", str(self.root), folder)
        self.assertEqual((answer["result"], answer["after"]), ("pushed", OTHER))
        self.assertEqual(json.loads(checks.read_text("utf-8"))["head"], head)

    def test_a_refusal_and_a_hard_exit_leave(self):
        folder = self.scratch / "pr-1"

        def hard_exit(*_args):
            sys.stderr.write("fetch failed")
            sys.exit(1)

        for core, said in ((mock.Mock(return_value=(None, [], {"summary": "no worktree"})), "no worktree"),
                           (hard_exit, "fetch failed")):
            with mock.patch.object(merge_route, "read_pr", return_value=self._view(self.pr)), \
                    mock.patch.object(merge_route, "_fetch"), \
                    mock.patch.object(workspace, "_build_sync_base", core), redirect_stderr(io.StringIO()):
                answer = merge_route.build_update(REPO, 1, "main", "t", str(self.root), folder)
            self.assertEqual((answer["outcome"], answer["reasons"], answer["details"]),
                             ("leave", ["update-refused"], {"update-refused": said}))


class ConflictCase(MergerSandbox):
    """PR 1 and the target both changed the middle line of `shared.txt` since its approval (#289)."""

    PLAN = "## Changes (file-level)\n- `shared.txt`\n- `gone.txt`\n## Test plan\n- `other_test.txt`\n"
    BOTH = {"shared.txt": "one\nmine\ntheirs\nthree\n"}

    def conflict(self, mine=None, theirs=None, plan=PLAN):
        self.pr = self.open_pr(1, dict({"shared.txt": "one\nmine\nthree\n"}, **(mine or {})))
        self.pr.plan = plan
        self.approve(self.pr)
        self.head = self.remote(self.pr.branch)
        self.tip = self.push_to_main(dict({"shared.txt": "one\ntheirs\nthree\n"}, **(theirs or {})))
        self.prep()
        return self.pr

    @property
    def folder(self):
        return self.scratch / "pr-1"

    def resolving(self):
        return json.loads((self.folder / "resolving.json").read_text(encoding="utf-8"))

    def assertUndone(self, answer, said):
        """The PR was ejected with its branch and worktree as they were."""
        self.assertEqual((answer["outcome"], answer["reasons"], answer["result"]), ("eject", ["resolution-failed"], None))
        self.assertTrue(answer["details"]["resolution-failed"].startswith("shared.txt"), answer["details"])
        self.assertIn(said, answer["details"]["resolution-failed"])
        self.assertAsItWas()

    def assertAsItWas(self):
        path = self.worktree(self.pr)
        self.assertEqual((git(["rev-parse", "HEAD"], path), git(["status", "--porcelain"], path)), (self.head, ""))
        self.assertEqual(self.remote(self.pr.branch), self.head)
        self.assertFalse((self.folder / "resolving.json").exists())

    def assertLeftAlone(self, answer, said):
        self.assertEqual((answer["step"], answer["reasons"], answer["result"]), ("pass-over", ["dirty-worktree"], None))
        self.assertIn(said, answer["details"]["dirty-worktree"])


class ResolveStartTests(ConflictCase):
    def test_check_names_the_conflict_and_what_the_sub_agents_are_given(self):
        self.conflict()
        answer = self.route("check", self.pr)
        self.assertEqual((answer["step"], answer["outcome"]), ("resolve", None), msg=str(answer))
        given = answer["conflict"]
        self.assertEqual((given["files"], given["tip"], given["phase"], given["plan_shipped_path"]),
                         (["shared.txt"], self.tip, 1, None))
        self.assertIn("## Test plan", Path(given["plan_path"]).read_text(encoding="utf-8"))
        self.assertEqual(Path(given["catalogue_path"]).read_text(encoding="utf-8"),
                         "docs/prd.md — prd — binding — What it is.\n")
        self.assertAsItWas()

    def test_it_leaves_the_merge_in_progress_and_says_whose_it_is(self):
        self.conflict()
        answer = self.route("resolve-start", self.pr)
        self.assertEqual((answer["step"], answer["result"], answer["resolution"]["files"]), (None, "started", ["shared.txt"]))
        self.assertEqual(self.resolving(), {"token": self.token, "before": self.head, "tip": self.tip,
                                            "files": ["shared.txt"], "merge": None})
        self.assertEqual(Path(answer["resolution"]["files_path"]).read_text(encoding="utf-8"), "shared.txt\n")
        sides = {side: Path(path).read_text(encoding="utf-8") for side, path in answer["resolution"]["sides"].items()}
        self.assertIn("+mine", sides["pr"])
        self.assertNotIn("theirs", sides["pr"])
        self.assertIn("+theirs", sides["target"])
        self.assertIn("<<<<<<<", (self.worktree(self.pr) / "shared.txt").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((self.folder / "state.json").read_text(encoding="utf-8"))["updates"], 1)
        # Stopped here, the next check passes the PR over: a person may have started on the conflict.
        self.assertEqual(self.route("check", self.pr)["reasons"], ["dirty-worktree"])

    def test_a_conflict_that_is_gone_is_clean(self):
        self.pr = self.open_pr(1)
        self.approve(self.pr)
        self.head = self.remote(self.pr.branch)
        self.prep()
        for files in (None, {"other.txt": "x\n"}):
            if files:
                self.push_to_main(files)
            self.assertEqual(self.route("resolve-start", self.pr)["result"], "clean")
            self.assertAsItWas()

    def test_it_counts_and_refuses_as_an_update_does(self):
        self.conflict()
        for _ in range(merge_route.BASE_UPDATE_BOUND):
            answer = self.route("update", self.pr)  # the target moved into the conflict between two calls
            self.assertEqual((answer["step"], answer["result"]), (None, "conflict"))
        self.assertEqual(self.route("resolve-start", self.pr)["reasons"], ["update-bound"])
        self.assertAsItWas()

    def test_an_earlier_resolutions_replies_are_gone_before_the_next_is_judged(self):
        self.conflict()
        self.folder.mkdir(parents=True, exist_ok=True)
        for name in merge_route.REPLY_FILES:
            (self.folder / name).write_text(security_reply(["shared.txt"]), encoding="utf-8")
        self.resolve_start(self.pr, self.BOTH)
        self.assertEqual([name for name in merge_route.REPLY_FILES if (self.folder / name).exists()], [])

    def test_a_conflicted_link_is_never_handed_to_a_sub_agent(self):
        # An edit to its path would write to whatever it points at, which the PR's author chose.
        outside = self.tmp / "outside.txt"
        outside.write_text("mine\n", encoding="utf-8")

        def link(root, to, push):
            (Path(root) / "link").unlink(missing_ok=True)
            (Path(root) / "link").symlink_to(to)
            git(["add", "-A"], root)
            git(["commit", "-q", "-m", "link"], root)
            git(["push", "-q", "origin", push], root)

        link(self.root, "docs", "HEAD:main")
        self.pr = self.open_pr(1)
        self.pr.plan = self.PLAN
        link(self.worktree(self.pr), str(outside), self.pr.branch)
        self.approve(self.pr)
        self.head = self.remote(self.pr.branch)
        link(self.root, "shared.txt", "HEAD:main")
        self.prep()
        answer = self.route("resolve-start", self.pr)
        self.assertEqual((answer["outcome"], answer["reasons"]), ("eject", ["resolution-failed"]), msg=str(answer))
        self.assertIn("a symbolic link or a submodule is not edited as a file: link", answer["details"]["resolution-failed"])
        self.assertAsItWas()

    def test_a_submodule_reads_as_a_link_whichever_side_holds_it(self):
        listed = {"100644 %s 1\ta file.py" % HEAD, "160000 %s 2\tlib" % HEAD, "100644 %s 3\tlib" % OTHER,
                  "120000 %s 3\ta link" % HEAD}
        with mock.patch.object(workspace, "_nul_list", return_value=listed):
            self.assertEqual(workspace.unmerged_links("."), ["a link", "lib"])

    def test_evidence_that_cannot_be_staged_undoes_the_merge(self):
        self.conflict()
        with self.in_process(), mock.patch.object(carry_forward, "conflict_sides", side_effect=RuntimeError("no")):
            answer = merge_route.build_resolve_start(REPO, 1, "main", self.token, str(self.root), self.folder)
        self.assertUndone(answer, "a read failed")


class ResolutionRefusalTests(ConflictCase):
    def refusal(self, **facts):
        """The refusal over the sandbox's own conflict, with these facts changed."""
        path = self.tmp / "plan.md"
        path.write_text(facts.pop("plan", self.PLAN), encoding="utf-8")
        base = {"workspace": {"path": str(self.worktree(self.pr))}, "plans": {"101": {"present": True, "body_path": str(path)}},
                "pr": {"headRefOid": self.head, "closingIssuesReferences": [{"number": 101}]}, "review_issue": None,
                "grounding_docs": [{"path": "docs/prd.md", "authority": "binding"}], "design": None,
                "review_threads": {"threads": []}}
        base.update(facts)
        git(["fetch", "-q", "origin"], self.worktree(self.pr))
        return merge_route.resolution_refusal(base, self.head, self.tip, ["shared.txt"])

    def thread(self, **fields):
        return dict({"f": 3, "url": "u", "origin": "pipeline", "subject": "file", "path": "shared.txt",
                     "flags": ["sensitive:shared.txt"], "replaced": False, "retired": None, "summary": None}, **fields)

    def test_a_result_that_could_merge_is_not_refused(self):
        self.conflict()
        self.assertIsNone(self.refusal())
        self.assertIsNone(self.refusal(design={"check": "none"}))

    def test_each_gate_the_result_would_fail_refuses(self):
        self.conflict()
        self.assertIn("no plan", self.refusal(plan="## Changes (file-level)\n- `shared.txt`\n"))
        named = self.refusal(plan="## Test plan\n- `shared.txt`\n")
        self.assertIn("files of this PR that its test plan names: shared.txt", named)
        self.assertIn("design check", self.refusal(design={"check": "run"}))

    def test_a_document_the_pr_was_judged_against_refuses(self):
        self.conflict(theirs={"docs/prd.md": "# PRD, revised\n"})
        self.assertIn("a document", self.refusal())

    def test_a_whole_file_thread_the_card_could_not_stand_in_for_refuses(self):
        self.conflict()
        for held in (self.thread(origin="operator", flags=[]), self.thread(flags=["routine:shared.txt"]),
                     self.thread(flags=["sensitive:shared.txt", "out-of-plan:t.py"]),
                     self.thread(path="a.py", flags=["out-of-plan:a.py", "out-of-plan:shared.txt"]),
                     self.thread(flags=["security:SEC-1:shared.txt"])):
            with self.subTest(held["flags"], origin=held["origin"]):
                self.assertIn("F3", self.refusal(review_threads={"threads": [held]}))
        for free in (self.thread(), self.thread(flags=[], origin="operator", path="a.py"),
                     self.thread(origin="operator", flags=[], replaced=True), self.thread(flags=["routine:shared.txt"], retired="x"),
                     self.thread(flags=["design-departure:D1"], summary="abc"), self.thread(subject="line", flags=["plan:shared.txt"])):
            self.assertIsNone(self.refusal(review_threads={"threads": [free]}))

    def test_a_story_prs_plan_is_its_branch_issues(self):
        self.open_epic()
        story = self.open_story(1, {"shared.txt": "one\nmine\nthree\n"})
        story.plan = self.PLAN
        self.approve(story)
        other = self.open_story(2, {"shared.txt": "one\ntheirs\nthree\n"})
        self.merge(other)
        self.epic.plans = ["## Story breakdown\n- #101 \"S\" — x\n- #102 \"S\" — x\n"]
        self.prep("1", "--target", self.epic.branch)
        self.assertEqual(self.route("check", story)["step"], "resolve")
        story.plan = None
        self.approve(story, "2026-12-20T12:00:00Z")
        self.assertIn("no plan", self.route("check", story)["details"]["conflict"])


class ResolveCommitTests(ConflictCase):
    def test_it_commits_locally_and_stages_the_remerge_diff(self):
        self.conflict()
        self.resolve_start(self.pr, self.BOTH)
        answer = self.resolve_commit(self.pr, self.BOTH)
        merge = git(["rev-parse", "HEAD"], self.worktree(self.pr))
        self.assertEqual((answer["step"], answer["result"], answer["resolution"]["merge"]), (None, "committed", merge))
        self.assertEqual(self.remote(self.pr.branch), self.head)  # nothing is pushed until it is judged
        self.assertEqual(self.resolving()["merge"], merge)
        self.assertEqual(git(["log", "-1", "--format=%B"], self.worktree(self.pr)),
                         "Merge remote-tracking branch 'origin/main' into 1-change\n\n"
                         "Conflicts resolved by the merge queue in shared.txt.")
        diff = Path(answer["resolution"]["diff_path"])
        self.assertEqual(diff.name, "resolution-%s.diff" % merge)
        self.assertIn("-<<<<<<<", diff.read_text(encoding="utf-8"))
        self.assertEqual(Path(answer["resolution"]["files_path"]).read_text(encoding="utf-8"), "shared.txt\n")
        # A call the host stopped after the commit runs again, and only stages the evidence.
        diff.unlink()
        again = self.resolve_commit(self.pr, self.BOTH)
        self.assertEqual((again["result"], again["resolution"]), ("committed", answer["resolution"]))
        self.assertTrue(diff.exists())

    def test_a_reply_that_does_not_say_every_file_is_resolved_ejects(self):
        self.conflict()
        rows = ((resolution_reply(["shared.txt"], "failed"), "could not resolve it: shared.txt"), ("", "could not be read"),
                (resolution_reply([]), "exactly the conflicted files"),
                (resolution_reply(["shared.txt", "other.txt"]), "exactly the conflicted files"),
                (resolution_reply(["shared.txt"]) + "I also changed the config.\n", "could not be read"))
        for reply, said in rows:
            with self.subTest(said):
                (self.folder / "state.json").unlink(missing_ok=True)
                self.resolve_start(self.pr, self.BOTH)
                self.assertUndone(self.resolve_commit(self.pr, None, reply), said)

    def test_an_edit_anywhere_else_and_a_marker_left_behind_eject(self):
        self.conflict()
        self.resolve_start(self.pr, dict(self.BOTH, **{"docs/prd.md": "# Mine\n"}))
        self.assertUndone(self.resolve_commit(self.pr, self.BOTH), "docs/prd.md")
        self.resolve_start(self.pr, {})
        self.assertUndone(self.resolve_commit(self.pr, self.BOTH), "conflict markers left")

    def test_a_resolution_that_leaves_nothing_to_judge_ejects(self):
        self.conflict()
        self.resolve_start(self.pr, self.BOTH)
        verdict = self.reply("verdict", resolution_reply(self.BOTH))
        real, reads = carry_forward.remerge_diff, []

        def emptied(*args):  # `commit_conflict_merge` reads it first, to compare the commit with git's own merge
            reads.append(args)
            return real(*args) if len(reads) == 1 else ("\n", [])

        with self.in_process(), mock.patch.object(carry_forward, "remerge_diff", emptied):
            answer = merge_route.build_resolve_commit(REPO, 1, "main", self.token, str(self.root), self.folder, str(verdict))
        self.assertUndone(answer, "nothing to judge")

    def test_a_conflict_in_a_file_the_target_renamed_ejects_before_any_push(self):
        lines = ["line %d\n" % n for n in range(40)]
        self.push_to_main({"old.txt": "".join(lines)})
        self.pr = self.open_pr(1, {"old.txt": "".join(["mine\n"] + lines[1:])})
        self.pr.plan = self.PLAN
        self.approve(self.pr)
        self.head = self.remote(self.pr.branch)
        (self.root / "old.txt").unlink()
        self.push_to_main({"new.txt": "".join(["theirs\n"] + lines[1:])})
        self.prep()
        self.assertEqual(self.route("check", self.pr)["conflict"]["files"], ["new.txt"])
        self.resolve_start(self.pr, {"new.txt": "".join(["mine\n", "theirs\n"] + lines[1:])})
        answer = self.resolve_commit(self.pr, ["new.txt"])
        self.assertEqual(answer["reasons"], ["resolution-failed"])
        self.assertIn("outside the conflicted files: old.txt", answer["details"]["resolution-failed"])
        self.assertAsItWas()


class ResolveResumeTests(ConflictCase):
    """What `resolve-commit` and `resolve-push` test before they touch a worktree a person may have been in."""

    def setUp(self):
        super().setUp()
        self.conflict()
        self.resolve_start(self.pr, self.BOTH)

    def calls(self):
        return (lambda: self.resolve_commit(self.pr, self.BOTH), lambda: self.resolve_push(self.pr, self.BOTH))

    def test_a_resolution_that_is_not_this_runs_is_left_alone(self):
        kept = self.folder / "resolving.json"
        mine = self.resolving()
        for call in self.calls():
            for text in (None, "not json", json.dumps(dict(mine, token="another"))):
                kept.unlink(missing_ok=True)
                if text is not None:
                    kept.write_text(text, encoding="utf-8")
                self.assertLeftAlone(call(), "no resolution in progress")
                self.assertEqual((self.worktree(self.pr) / "shared.txt").read_text(encoding="utf-8"), self.BOTH["shared.txt"])

    def test_a_commit_someone_made_meanwhile_is_left_alone(self):
        git(["add", "-A"], self.worktree(self.pr))
        git(["commit", "-q", "-m", "a person's own resolution"], self.worktree(self.pr))
        theirs = git(["rev-parse", "HEAD"], self.worktree(self.pr))
        for call in self.calls():
            self.assertLeftAlone(call(), "a commit this run did not record")
            self.assertEqual(git(["rev-parse", "HEAD"], self.worktree(self.pr)), theirs)

    def test_a_commit_or_an_edit_on_top_of_the_resolution_is_left_alone(self):
        self.resolve_commit(self.pr, self.BOTH)
        self.write(self.worktree(self.pr), {"note.txt": "mine\n"})
        self.assertLeftAlone(self.resolve_push(self.pr, self.BOTH), "changed after the resolution")
        top = self.commit(self.worktree(self.pr), {"note.txt": "mine\n"})
        self.assertLeftAlone(self.resolve_push(self.pr, self.BOTH), "a commit this run did not record")
        self.assertEqual(git(["rev-parse", "HEAD"], self.worktree(self.pr)), top)

    def test_a_pr_that_closed_moved_or_was_retargeted_is_undone_and_read_again(self):
        def moved():
            # `HEAD` of the worktree has not moved, so nothing of that commit is there to lose.
            tree = git(["rev-parse", "refs/heads/1-change^{tree}"], self.origin.path)
            made = git(["-c", "user.name=x", "-c", "user.email=x@y", "commit-tree", "-p", self.head, "-m", "more", tree],
                       self.origin.path)
            git(["update-ref", "refs/heads/1-change", made], self.origin.path)
            self.head, self.back = made, self.head

        def unmoved():
            git(["update-ref", "refs/heads/1-change", self.back], self.origin.path)
            self.head = self.back

        rows = ((lambda: setattr(self.pr, "state", "CLOSED"), lambda: setattr(self.pr, "state", "OPEN")),
                (lambda: setattr(self.pr, "base", "other"), lambda: setattr(self.pr, "base", "main")), (moved, unmoved))
        for index, (change, back) in enumerate(rows):
            for call, committed in zip(self.calls(), (False, True)):
                with self.subTest(index, committed=committed):
                    if not (self.folder / "resolving.json").exists():
                        (self.folder / "state.json").unlink(missing_ok=True)
                        self.resolve_start(self.pr, self.BOTH)
                    if committed:
                        self.resolve_commit(self.pr, self.BOTH)
                    change()
                    answer = call()
                    self.assertEqual((answer["step"], answer["result"]), (None, "clean"), msg=str(answer))
                    back()
                    self.assertAsItWas()

    def test_a_merge_no_longer_in_progress_ejects(self):
        git(["merge", "--abort"], self.worktree(self.pr))
        self.assertUndone(self.resolve_commit(self.pr, self.BOTH), "no longer in progress")

    def test_nothing_is_pushed_before_a_commit(self):
        self.assertUndone(self.resolve_push(self.pr, self.BOTH), "no resolution is committed")

    def test_a_pr_that_cannot_be_read_costs_neither_its_approval_nor_its_resolution(self):
        self.gh_fail = [["pr", "view"]]
        for call in self.calls():
            self.assertLeftAlone(call(), "could not be read")
        self.gh_fail = ()
        self.assertEqual(self.resolve_commit(self.pr, self.BOTH)["result"], "committed")


class ResolvePushTests(ConflictCase):
    def setUp(self):
        super().setUp()
        self.conflict()

    def ledger(self):
        return json.loads((self.folder / "resolutions.json").read_text(encoding="utf-8"))

    def test_a_judged_resolution_is_recorded_and_pushed(self):
        answer = self.resolve(self.pr, self.BOTH)
        merge = self.remote(self.pr.branch)
        self.assertEqual((answer["step"], answer["result"], answer["after"]), (None, "pushed", merge))
        self.assertEqual(self.ledger(), [{"merge": merge, "before": self.head, "tip": self.tip, "files": ["shared.txt"],
                                          "sensitive": [], "ask": {}, "diff_path": answer["resolution"]["diff_path"]}])
        self.assertFalse((self.folder / "resolving.json").exists())
        self.assertEqual(json.loads((self.folder / "checks.json").read_text(encoding="utf-8"))["head"], self.head)

    def test_a_push_that_landed_under_a_stopped_call_is_pushed(self):
        self.resolve_start(self.pr, self.BOTH)
        self.resolve_commit(self.pr, self.BOTH)
        kept = (self.folder / "resolving.json").read_text(encoding="utf-8")
        merge = self.resolve_push(self.pr, self.BOTH)["after"]
        for call in (self.resolve_push, self.resolve_commit):
            (self.folder / "resolving.json").write_text(kept, encoding="utf-8")
            answer = call(self.pr, self.BOTH)
            self.assertEqual((answer["result"], answer["after"]), ("pushed", merge))
            self.assertEqual(git(["rev-parse", "HEAD"], self.worktree(self.pr)), merge)

    def test_a_push_stopped_before_it_landed_leaves_every_check_still_owed(self):
        # The stopped call had already named this head in `checks.json`, with a check no rollup shows yet.
        self.resolve_start(self.pr, self.BOTH)
        self.resolve_commit(self.pr, self.BOTH)
        checks = self.folder / "checks.json"
        checks.write_text(json.dumps({"head": self.head, "names": [["CheckRun", None, "ci/slow"]]}), encoding="utf-8")
        merge = self.resolve_push(self.pr, self.BOTH)["after"]
        owed = merge_route._expected_checks(self.folder, str(self.worktree(self.pr)), merge)
        self.assertEqual({name for _kind, _workflow, name in owed}, {"ci/build", "ci/slow"})

    def test_an_unread_reply_is_asked_for_once_more_then_taken_strictly(self):
        self.resolve_start(self.pr, self.BOTH)
        self.resolve_commit(self.pr, self.BOTH)
        answer = self.resolve_push(self.pr, self.BOTH, judgment="")
        self.assertEqual((answer["step"], answer["result"], answer["resolution"]["unread"]), (None, "unread", ["judgment"]))
        self.assertEqual(self.remote(self.pr.branch), self.head)
        self.assertEqual(self.resolve_push(self.pr, self.BOTH, "--final", judgment="")["result"], "pushed")
        self.assertEqual(list(self.ledger()[0]["ask"]), ["resolution-raised"])

    def test_a_finding_and_a_pass_that_did_not_finish_undo_it(self):
        finding = security_reply(["shared.txt"], "shared.txt:2 — injection — high — x — y")
        self.resolve_start(self.pr, self.BOTH)
        self.resolve_commit(self.pr, self.BOTH)
        self.assertUndone(self.resolve_push(self.pr, self.BOTH, security=finding, judgment=""), "injection")
        self.resolve_start(self.pr, self.BOTH)
        self.resolve_commit(self.pr, self.BOTH)
        unfinished = security_reply([])
        self.assertEqual(self.resolve_push(self.pr, self.BOTH, security=unfinished)["resolution"]["unread"], ["security"])
        self.assertUndone(self.resolve_push(self.pr, self.BOTH, "--final", security=unfinished), "did not finish")
        self.assertFalse((self.folder / "resolutions.json").exists())

    def test_a_rejected_push_leaves_with_the_worktree_back_at_its_head(self):
        hook = self.origin.path / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho no pushes today >&2\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        answer = self.resolve(self.pr, self.BOTH)
        self.assertEqual((answer["outcome"], answer["reasons"], answer["result"]), ("leave", ["update-refused"], None))
        self.assertIn("no pushes today", answer["details"]["update-refused"])
        self.assertAsItWas()
        self.assertFalse((self.folder / "checks.json").exists())

    def test_a_second_resolution_keeps_the_firsts_evidence(self):
        first = self.resolve(self.pr, self.BOTH)
        self.push_to_main({"shared.txt": "one\ntheirs again\nthree\n"})
        self.assertEqual(self.route("check", self.pr)["step"], "resolve")
        second = self.resolve(self.pr, {"shared.txt": "one\nmine\ntheirs again\nthree\n"})
        paths = [entry["diff_path"] for entry in self.ledger()]
        self.assertEqual(paths, [first["resolution"]["diff_path"], second["resolution"]["diff_path"]])
        self.assertTrue(all(Path(path).exists() for path in paths))
        answer = self.route("check", self.pr)
        self.assertEqual((answer["outcome"], len(answer["recheck"]["resolutions"])), ("merge", 2), msg=str(answer))

    def test_a_ledger_that_is_lost_or_corrupt_sends_the_pr_back(self):
        self.resolve(self.pr, self.BOTH)
        self.assertEqual(self.route("check", self.pr)["outcome"], "merge")
        path = self.folder / "resolutions.json"
        entry = self.ledger()[0]
        for broken in ("", "{}", "[1]", json.dumps([dict(entry, ask={"other": "x"})]), json.dumps([dict(entry, files="a")]),
                       json.dumps([dict(entry, files=[1])]), json.dumps([dict(entry, more=1)])):
            path.write_text(broken, encoding="utf-8")
            self.assertEqual(merge_route._read_ledger(self.folder), [])
        answer = self.route("check", self.pr)
        self.assertEqual((answer["outcome"], answer["reasons"]), ("leave", ["resolved-conflict", "base-touches-pr-file"]))
        self.assertIn(self.remote(self.pr.branch)[:7], answer["details"]["resolved-conflict"])


class ResolveFailureTests(ConflictCase):
    """git fails where a resolve call cleans up: the PR loses its turn or its approval, and never the whole run."""

    def setUp(self):
        super().setUp()
        self.conflict()
        self.resolve_start(self.pr, self.BOTH)

    def call(self, build, *args, fail="reset"):
        real = workspace._git

        def git_call(argv, cwd):
            if argv[0] == fail:
                return mock.Mock(returncode=128, stdout="", stderr="cannot %s here\n" % fail)
            return real(argv, cwd)

        with self.in_process(), mock.patch.object(workspace, "_git", git_call):
            return merge_route._for_one_pr(build, REPO, 1, "main", self.token, str(self.root), self.folder, *args)

    def replies(self, security):
        return {"class": str(self.reply("class", class_reply({"shared.txt": "imports"}))),
                "judgment": str(self.reply("judgment", HOLD)), "security": str(self.reply("security", security))}

    def test_a_failed_undo_never_hides_what_failed_the_resolution(self):
        answer = self.call(merge_route.build_resolve_commit, str(self.reply("verdict", resolution_reply(["shared.txt"], "failed"))))
        self.assertEqual((answer["outcome"], answer["reasons"]), ("eject", ["resolution-failed"]))
        for said in ("could not resolve it", "could not be put back", "cannot reset here"):
            self.assertIn(said, answer["details"]["resolution-failed"])

    def test_a_finding_still_ejects_and_a_refused_push_still_leaves(self):
        self.resolve_commit(self.pr, self.BOTH)
        kept = (self.folder / "resolving.json").read_text(encoding="utf-8")
        found = security_reply(["shared.txt"], "shared.txt:2 — injection — high — x — y")
        answer = self.call(merge_route.build_resolve_push, self.replies(found))
        self.assertEqual((answer["outcome"], answer["reasons"]), ("eject", ["resolution-failed"]))
        self.assertIn("injection", answer["details"]["resolution-failed"])
        (self.folder / "resolving.json").write_text(kept, encoding="utf-8")
        hook = self.origin.path / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho no pushes today >&2\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        answer = self.call(merge_route.build_resolve_push, self.replies(security_reply(["shared.txt"])))
        self.assertEqual((answer["outcome"], answer["reasons"]), ("leave", ["update-refused"]))
        for said in ("no pushes today", "cannot reset here"):
            self.assertIn(said, answer["details"]["update-refused"])
        self.assertFalse((self.folder / "checks.json").exists())

    def test_a_worktree_that_cannot_be_read_passes_the_pr_over_untouched(self):
        answer = self.call(merge_route.build_resolve_commit, "x", fail="worktree")
        self.assertLeftAlone(answer, "cannot worktree here")
        self.assertEqual(self.resolving()["merge"], None)
        self.assertEqual(self.resolve_commit(self.pr, self.BOTH)["result"], "committed")

    def test_a_usage_error_still_exits(self):
        with redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit) as exit_:
            merge_route._for_one_pr(lambda *_args: (sys.stderr.write("wrong"), sys.exit(2)), REPO, 1)
        self.assertEqual((exit_.exception.code, said.getvalue()), (2, "wrong"))


class EditDeleteTests(ConflictCase):
    def test_a_file_kept_as_git_left_it_still_counts_for_the_sensitive_match(self):
        # Git's `--name-only` leaves it out, since the remerge has that content too; the diff itself holds one header line.
        self.push_to_main({"gone.txt": "a\nb\nc\n", "CLAUDE.md": "<!-- pr-evaluator-sensitive-paths -->\n- `gone.txt`\n"
                                                                 "<!-- /pr-evaluator-sensitive-paths -->\n"})
        self.pr = self.open_pr(1, {"gone.txt": "a\nmine\nc\n", "shared.txt": "one\nmine\nthree\n"})
        self.pr.plan = self.PLAN
        self.approve(self.pr, full_rules=True)
        self.head = self.remote(self.pr.branch)
        (self.root / "gone.txt").unlink()
        self.push_to_main({"shared.txt": "one\ntheirs\nthree\n"})
        self.prep()
        files = dict(self.BOTH, **{"gone.txt": "a\nmine\nc\n"})
        answer = self.resolve(self.pr, files)
        self.assertEqual((answer["result"], answer["resolution"]["sensitive"]), ("pushed", ["gone.txt"]))
        self.assertEqual(carry_forward.remerge_diff(str(self.root), answer["after"])[1], ["shared.txt"])
        self.assertEqual(Path(answer["resolution"]["files_path"]).read_text(encoding="utf-8"), "gone.txt\nshared.txt\n")
        # It has no conflict markers either, so no diff shows what was left out of it, whatever its class.
        self.assertEqual(self.route("check", self.pr)["reasons"], ["resolution-sensitive", "resolution-not-mechanical"])


class UnmarkedFileTests(ConflictCase):
    """A lockfile, classed mechanical, whose resolution leaves out one of the target's two entries."""

    def resolved(self, attributes, mine="a\nmine\n", result="a\nmine\ntheirs 1\n"):
        self.push_to_main({".gitattributes": attributes, "x.lock": "a\n"})
        self.pr = self.open_pr(1, {"x.lock": mine})
        self.pr.plan = self.PLAN.replace("`gone.txt`", "`x.lock`")
        self.approve(self.pr)
        self.push_to_main({"x.lock": "a\ntheirs 1\ntheirs 2\n"})
        self.prep()
        answer = self.resolve(self.pr, {"x.lock": result}, kinds={"x.lock": "lockfile"})
        self.assertEqual(answer["result"], "pushed", msg=str(answer))
        return self.route("check", self.pr)

    def test_a_file_git_does_not_merge_by_line_always_asks(self):
        answer = self.resolved("*.lock -merge\n")
        self.assertEqual((answer["outcome"], answer["reasons"]), ("ask", ["resolution-not-mechanical"]), msg=str(answer))
        self.assertIn("x.lock: its diff holds no conflict markers", answer["details"]["resolution-not-mechanical"])

    def test_a_marker_line_of_the_prs_own_is_not_gits(self):
        self.assertEqual(self.resolved("*.lock -merge\n", mine="a\n<<<<<<< mine\n")["reasons"], ["resolution-not-mechanical"])

    def test_a_marked_one_is_judged_by_its_class(self):
        self.assertEqual(self.resolved("")["outcome"], "merge")


class JudgedTests(unittest.TestCase):
    """The three replies read together."""

    FILES = ["a.py", "b.lock"]

    def judged(self, **replies):
        given = {"class": class_reply({"a.py": "imports", "b.lock": "lockfile"}), "judgment": HOLD,
                 "security": security_reply(self.FILES)}
        given.update({name.rstrip("_"): text for name, text in replies.items()})
        return merge_route._judged(given, self.FILES)

    def test_three_plain_answers_ask_nothing(self):
        self.assertEqual(self.judged(), ([], [], {}))
        self.assertEqual(self.judged(judgment="```\n%s```\n" % HOLD), ([], [], {}))

    def test_what_each_judge_can_make_the_operator_be_asked(self):
        _found, unread, asks = self.judged(class_=class_reply({"a.py": None, "b.lock": "lockfile"}), judgment=RAISE)
        self.assertEqual((unread, sorted(asks)), ([], ["resolution-not-mechanical", "resolution-raised"]))
        self.assertIn("a.py", asks["resolution-not-mechanical"])
        self.assertNotIn("b.lock", asks["resolution-not-mechanical"])
        self.assertIn("seam at shared.txt:2", asks["resolution-raised"])

    def test_a_reply_that_says_anything_it_was_not_asked_for_is_unread(self):
        whole = class_reply({"a.py": "imports", "b.lock": "lockfile"})
        cover = security_reply(self.FILES)
        rows = (
            ("class", "class_", ("", "code: AMBIGUOUS", class_reply({"a.py": "imports"}), whole + "One more thing.\n",
                                 class_reply({"a.py": "imports", "b.lock": "lockfile", "c.py": "imports"}))),
            ("judgment", "judgment", ("", "## Judgment\ncode: AMBIGUOUS\n", HOLD + RAISE, HOLD + "But see a.py:3.\n",
                                      "The change is risky.\n" + HOLD, "## Judgment\nverdict: maybe\n")),
            ("security", "security", ("", "## Exception\ncode: AMBIGUOUS\n", security_reply(["a.py"]),
                                      security_reply(self.FILES + ["c.py"]), cover + "Watch a.py, it is exploitable.\n")),
        )
        strict = {"class": ["resolution-not-mechanical"], "judgment": ["resolution-raised"], "security": []}
        for name, key, texts in rows:
            for text in texts:
                with self.subTest(name, text=text):
                    found, unread, asks = self.judged(**{key: text})
                    self.assertEqual((found, unread, list(asks)), ([], [name], strict[name]))

    def test_a_finding_counts_in_a_reply_that_is_otherwise_unread(self):
        found, unread, _asks = self.judged(security="## Findings\n1. a.py:2 — injection — high — x — y\n")
        self.assertEqual((len(found), unread), (1, ["security"]))


class MergeStateTests(ConflictCase):
    """GitHub's own word on a conflict, at a head that holds the target's tip (#289)."""

    def check(self, *states):
        real, reads = merge_route.read_pr, []

        def read(*args, **kwargs):
            pr = real(*args, **kwargs)
            reads.append(states[min(len(reads), len(states) - 1)])
            return dict(pr, mergeStateStatus=reads[-1])

        self.pr.merge_state = "DIRTY"  # what the facts hold, read before the waits
        with self.in_process(), mock.patch.object(merge_route, "read_pr", read):
            return merge_route.build_check(REPO, 1, "main", self.token, str(self.root), self.folder)[0]

    def test_a_dirty_left_from_before_the_push_is_waited_out(self):
        self.conflict()
        self.resolve(self.pr, self.BOTH)
        self.assertEqual(self.check("DIRTY", "DIRTY", "DIRTY", "UNKNOWN")["outcome"], "merge")
        self.assertEqual(self.check("DIRTY", "BLOCKED")["reasons"], ["blocked"])

    def test_one_that_stays_dirty_ejects_and_one_that_cannot_be_read_leaves(self):
        self.conflict()
        self.resolve(self.pr, self.BOTH)
        answer = self.check("DIRTY")
        self.assertEqual((answer["outcome"], answer["reasons"], answer["details"]), ("eject", ["conflict"], {}))
        with mock.patch.object(merge_route, "_settled_merge_state", side_effect=RuntimeError("no")):
            self.assertEqual(self.check("DIRTY")["reasons"], ["gate-unread"])


class ResolvedRecheckTests(MergerSandbox):
    """`narrow_recheck` and `asked_about` over merges since the approval, resolved and clean ones, in one worktree."""

    LINES = ["line %d" % n for n in range(1, 31)]

    def text(self, **edits):
        return "\n".join(edits.get("l%d" % n, line) for n, line in enumerate(self.LINES, 1)) + "\n"

    def setUp(self):
        super().setUp()
        self.push_to_main({"a.py": self.text(), "b.py": self.text()})
        self.pr = self.open_pr(1, {name: self.text(l1="mine", l15="mine too") for name in ("a.py", "b.py")})
        self.approved = self.remote(self.pr.branch)
        self.path = self.worktree(self.pr)
        self.ledger = []

    def take(self, target, resolved=None, files=("a.py",), sensitive=()):
        """The target takes ``target``, which is merged in: cleanly, or with ``resolved`` written and recorded as measured."""
        self.push_to_main(target)
        git(["fetch", "-q", "origin"], self.path)
        if resolved is None:
            git(["merge", "-q", "--no-ff", "--no-edit", "origin/main"], self.path)
            return
        before = git(["rev-parse", "HEAD"], self.path)
        with self.assertRaises(RuntimeError):
            git(["merge", "-q", "--no-ff", "--no-edit", "origin/main"], self.path)
        merge = self.commit(self.path, resolved, "resolved")
        self.ledger.append({"merge": merge, "before": before, "tip": self.remote("main"), "files": list(files),
                            "sensitive": list(sensitive), "ask": {"resolution-raised": "why"}, "diff_path": "d-" + merge})

    def facts(self, threads=()):
        plan = self.tmp / "plan.md"
        plan.write_text("## Test plan\n- `tests/a_test.py`\n", encoding="utf-8")
        return {"workspace": {"path": str(self.path)}, "review_issue": None,
                "pr": {"baseRefName": "main", "closingIssuesReferences": [{"number": 1}]},
                "merge_guard": {"gated_head": git(["rev-parse", "HEAD"], self.path)},
                "plans": {"1": {"present": True, "body_path": str(plan)}},
                "carry_forward": {"chain": chain(self.path, self.approved)}, "review_threads": {"threads": list(threads)}}

    def recheck(self, **args):
        return merge_route.narrow_recheck(self.facts(), {"head": self.approved}, self.ledger, **args)

    def test_a_measured_resolution_passes_and_is_reported(self):
        self.take({"a.py": self.text(l1="theirs")}, {"a.py": self.text(l1="mine\ntheirs", l15="mine too")})
        answer = self.recheck()
        merge = self.ledger[0]["merge"]
        self.assertEqual((answer["passed"], answer["touched"], answer["moved"], answer["unmeasured"]), (True, ["a.py"], [], []))
        self.assertEqual(answer["resolutions"], [{"merge": merge, "files": ["a.py"], "ask": {"resolution-raised": "why"},
                                                  "diff_path": "d-" + merge, "accepted": False}])
        self.assertTrue(self.recheck(accepted=frozenset({merge}))["resolutions"][0]["accepted"])
        entry, self.ledger = self.ledger, []
        answer = self.recheck()
        self.assertEqual((answer["passed"], answer["unmeasured"], answer["resolutions"]), (False, [merge], []))
        self.ledger = entry

    def test_a_change_a_later_clean_merge_absorbed_from_a_resolved_file_is_found(self):
        self.take({"a.py": self.text(l1="theirs")}, {"a.py": self.text(l1="mine\ntheirs", l15="mine too")})
        self.take({"a.py": self.text(l1="theirs", l15="mine too")})
        self.assertEqual(self.recheck()["moved"], ["a.py"])
        # And between two resolutions.
        self.take({"a.py": self.text(l1="theirs again", l15="mine too")},
                  {"a.py": self.text(l1="mine\ntheirs again", l15="mine too")})
        answer = self.recheck()
        self.assertEqual((answer["passed"], answer["moved"], len(answer["resolutions"])), (False, ["a.py"], 2))

    def test_a_change_absorbed_outside_the_resolved_files_is_found(self):
        self.take({"a.py": self.text(l1="theirs"), "b.py": self.text(l15="mine too")},
                  {"a.py": self.text(l1="mine\ntheirs", l15="mine too")})
        answer = self.recheck()
        self.assertEqual((answer["passed"], answer["moved"]), (False, ["b.py"]))

    def thread(self, *flags, **fields):
        return dict({"f": 1, "url": "u1", "origin": "pipeline", "subject": "file", "path": flags[0].partition(":")[2],
                     "flags": list(flags), "state": "superseded", "replaced": False, "retired": None}, **fields)

    def asked(self, *threads):
        return merge_route.asked_about(self.facts(threads), {"head": self.approved}, self.ledger)

    def test_the_card_stands_in_for_a_sensitive_files_own_thread(self):
        self.take({"a.py": self.text(l1="theirs")}, {"a.py": self.text(l1="mine\ntheirs", l15="mine too")}, sensitive=["a.py"])
        own, group = self.thread("sensitive:a.py"), self.thread("sensitive:a.py", "sensitive:b.py", url="u2")
        self.assertEqual(self.asked(own), {"threads": ["u1"], "keys": ["sensitive:a.py"]})
        self.assertEqual(self.asked(group), {"threads": ["u2"], "keys": ["sensitive:a.py", "sensitive:b.py"]})
        for other in (self.thread("sensitive:a.py", "out-of-plan:a.py"), self.thread("sensitive:a.py", state="changes-requested"),
                      self.thread("sensitive:a.py", origin="operator"), self.thread("sensitive:a.py", state="unreviewed"),
                      self.thread("routine:a.py"), self.thread("sensitive:a.py", subject="line")):
            self.assertEqual(self.asked(other), {"threads": [], "keys": ["sensitive:a.py"]})
        # The group's other member moves too, by no resolution's doing.
        self.take({"b.py": self.text(l29="theirs"), "a.py": self.text(l1="theirs")})
        self.assertEqual(self.asked(group)["threads"], [])
        self.assertEqual(self.asked(own)["threads"], ["u1"])
        # And the target changes the resolved file again: the answer no longer covers what it says.
        self.take({"a.py": self.text(l1="theirs", l29="theirs"), "b.py": self.text(l29="theirs")})
        self.assertEqual(self.asked(own), {"threads": [], "keys": []})

    def test_nothing_is_excused_without_the_resolution_on_record_as_sensitive(self):
        self.take({"a.py": self.text(l1="theirs")}, {"a.py": self.text(l1="mine\ntheirs", l15="mine too")})
        self.assertEqual(self.asked(self.thread("sensitive:a.py")), {"threads": [], "keys": []})
        self.ledger = []
        self.assertEqual(self.asked(self.thread("sensitive:a.py")), {"threads": [], "keys": []})


class AcceptedResolutionTests(ConflictCase):
    def test_an_accepted_resolution_gives_a_spent_bound_back_once(self):
        self.conflict()
        merge = self.resolve(self.pr, self.BOTH, judgment=RAISE)["after"]
        self.assertEqual(self.route("check", self.pr)["reasons"], ["resolution-raised"])
        state = self.folder / "state.json"

        def updates(count=None):
            kept = json.loads(state.read_text(encoding="utf-8"))
            if count is not None:
                state.write_text(json.dumps(dict(kept, updates=count)), encoding="utf-8")
            return kept["updates"]

        updates(merge_route.BASE_UPDATE_BOUND)
        self.push_to_main({"other.txt": "x\n"})
        self.assertEqual(self.route("check", self.pr)["reasons"], ["update-bound"])
        accepted = ("--accept-resolution", merge)
        self.assertEqual(self.route("check", self.pr, *accepted)["step"], "update")
        after = self.route("update", self.pr)["after"]
        self.assertEqual(updates(), 1)
        self.assertEqual(self.route("check", self.pr, "--after-push", after, *accepted)["outcome"], "merge")
        updates(merge_route.BASE_UPDATE_BOUND)
        self.route("check", self.pr, *accepted)
        self.assertEqual(updates(), merge_route.BASE_UPDATE_BOUND)
        # A commit that is no resolution of this PR's gives nothing back.
        self.route("check", self.pr, "--accept-resolution", self.head)
        self.assertEqual(updates(), merge_route.BASE_UPDATE_BOUND)


class PostMergeTests(MergerSandbox):
    BODY = (
        "Fixes #101\n\n## Polish\n"
        "- P1.1 · file — first — a.py / f — auto: out of scope; group: helpers\n"
        "- P1.2 · file — second — b.py / g — it reaches past this PR · group: helpers\n"
        "- P1.3 · file — third — c.py / h — group: other; narrowed: half of it\n"
        "- P1.4 · file — filed already — d.py / i — group: other\n"
        "- P1.5 · file — no group — e.py / j — out of scope\n"
        "- P1.6 · drop — dropped — f.py / k — no shown cost: none\n"
        "\n## Follow-ups\n- Filed: #300 — the other one · covers P1.4\n"
        "- To file: bug — the timer keeps running (`x.py`), see #9\n- Note: nothing\n"
    )

    def merged(self, **fields):
        pr = self.open_pr(1)
        pr.body = self.BODY
        pr.sub_issues = [{"number": 201, "title": "One", "state": "OPEN"},
                         {"number": 202, "title": "Two", "state": "CLOSED"}]
        for name, value in fields.items():
            setattr(pr, name, value)
        self.prep()
        pr.state = "MERGED"
        return pr

    def test_what_a_merged_pr_still_owes(self):
        pr = self.merged()
        owed = self.route("post-merge", pr)
        self.assertEqual((owed["merged"], owed["trusted"], owed["issues"]), (True, True, [101]))
        self.assertEqual((owed["pr_type"], owed["story"], owed["epic"], owed["delivery"]), ("standard", None, None, None))
        self.assertEqual(owed["slices"], [{"number": 201, "title": "One", "parent": 101}])
        self.assertEqual([(i["type"], i["line"]) for i in owed["to_file"]],
                         [("bug", "- To file: bug — the timer keeps running (`x.py`), see #9")])
        self.assertEqual([(g["group"], [e["id"] for e in g["entries"]]) for g in owed["polish_groups"]],
                         [("helpers", ["P1.1", "P1.2"]), ("other", ["P1.3"]), (None, ["P1.5"])])
        self.assertEqual((owed["branch"], owed["worktree"]), (pr.branch, str(self.worktree(pr))))
        self.assertEqual(Path(owed["body_path"]).read_text(encoding="utf-8"), self.BODY)

    def test_an_issue_elsewhere_is_never_read_as_the_one_with_its_number_here(self):
        other = self.open_pr(2)
        other.sub_issues = [{"number": 203, "title": "Unrelated", "state": "OPEN"}]
        there = [issue_node(number, "octo/other") for number in (other.issue, 204, 205)]
        pr = self.merged(closes_elsewhere=there[:1])
        pr.sub_issues += [dict(there[1], state="OPEN"), dict(there[2], state="CLOSED")]
        owed = self.route("post-merge", pr)
        self.assertEqual((owed["issues"], [s["number"] for s in owed["slices"]]), ([101], [201]))
        self.assertEqual([n.split()[1] for n in owed["notices"]], [there[0]["url"], there[1]["url"]])

    def test_an_epics_stories_are_never_closed_as_slices(self):
        for fields in ({"issue_labels": ["epic"]}, {"issue_title": "Epic: widgets"}):
            self.prs.clear()
            pr = self.merged(**fields)
            self.assertEqual(self.route("post-merge", pr)["slices"], [])
            self.route("release", None)
            git(["worktree", "remove", "--force", str(self.worktree(pr))], self.root)
            git(["branch", "-D", pr.branch], self.root)
            git(["push", "-q", "origin", "--delete", pr.branch], self.root)

    def test_another_authors_findings_need_a_trusted_author(self):
        pr = self.merged(author="someone")
        real = self._answers
        for association, trusted in (("MEMBER", True), ("CONTRIBUTOR", False)):
            self._answers = lambda: ((argv, association if ".author_association" in argv else answer)
                                     for argv, answer in real())
            owed = self.route("post-merge", pr)
            self.assertEqual(owed["trusted"], trusted)
            self.assertEqual(len(owed["slices"]), 1)  # still reported: the operator needs its number

    def test_a_failed_read_after_the_merge_still_answers(self):
        pr = self.merged()
        self.gh_fail = [["pr", "view"]]
        owed = self.route("post-merge", pr)
        self.assertEqual((owed["merged"], len(owed["notices"])), (None, 1))
        self.assertTrue(owed["notices"][0].startswith("POST_MERGE_UNREAD: #1: "))
        self.gh_fail = ()
        self.assertEqual(set(owed), set(self.route("post-merge", pr)))

    def test_a_repo_that_cannot_be_read_hides_no_merge(self):
        pr = self.merged()
        self.gh_fail = [["api", "repos/%s" % REPO]]
        owed = self.route("post-merge", pr)
        self.assertEqual((owed["merged"], owed["pr_type"], len(owed["slices"]), len(owed["to_file"])), (True, None, 1, 1))
        self.assertEqual(owed["notices"], [])
        pr.unlinked = True
        owed = self.route("post-merge", pr)
        self.assertEqual((owed["merged"], len(owed["to_file"])), (True, 1))
        self.assertTrue(owed["notices"][0].startswith("SLICES_UNREAD: the default branch"))

    def test_a_read_dropped_once_or_a_worktree_unread_costs_no_finding(self):
        pr = self.merged(author="someone")
        with self.in_process(), \
                mock.patch.object(merge_route.prep_evaluator, "_fetch_pr_author_association",
                                  side_effect=[None, "MEMBER"]), \
                mock.patch.object(workspace, "list_work_branches", side_effect=RuntimeError("git failed")):
            owed, notices = merge_route.build_post_merge(REPO, 1, "main", str(self.root), self.scratch / "pr-1")
        self.assertEqual((owed["merged"], owed["trusted"], owed["worktree"]), (True, True, None))
        self.assertEqual((len(owed["slices"]), len(owed["to_file"])), (1, 1))
        self.assertEqual([notice.split(":")[0] for notice in notices], ["WORKTREE_UNREAD"])

    def test_a_pr_not_merged_into_this_target_owes_nothing(self):
        pr = self.merged()
        for state, base in (("OPEN", "main"), ("CLOSED", "main"), ("MERGED", "release")):
            pr.state, pr.base = state, base
            owed = self.route("post-merge", pr)
            self.assertEqual((owed["merged"], owed["slices"], owed["to_file"], owed["polish_groups"]),
                             (False, [], [], []))


class StoryPostMergeTests(MergerSandbox):
    """What a merged story owes its epic (#290): story 101, merged by PR 1, with 102 still open."""

    SHAPE = "`Clock.now()` returns UTC."

    def setUp(self):
        super().setUp()
        self.open_epic()
        self.pr = self.open_story(1)
        self.pr.plan = "## Epic contract\n- Delivers: `clock`\n"
        self.pr.sub_issues = [{"number": 201, "title": "One", "state": "OPEN"}]
        self.epic.others = [102]

    def merged(self, how="squash"):
        self.merge(self.pr, how)
        self.prep("1")
        return self.route("post-merge", self.pr)

    def entry(self, shape=SHAPE):
        self.write(self.tmp, {"shape.txt": shape})
        return self.route("delivery-entry", self.pr, "--shape-file", self.tmp / "shape.txt")

    def line(self, pr=1, story=101, shape=SHAPE):
        return "- #%d — delivered: %s @ `%s` (PR #%d, merged 2026-12-21)" % (story, shape, self.pr.merge_commit, pr)

    def record(self, *args, **kwargs):
        story = kwargs.get("story", 101)
        return "<!-- epic-delivery-log:v2:story:%d -->\n%s" % (story, self.line(*args, **kwargs))

    def notices(self, answer):
        return [notice.split(":")[0] for notice in answer["notices"]]

    def test_what_a_merged_story_owes(self):
        owed = self.merged()
        self.assertEqual((owed["pr_type"], owed["issues"], owed["notices"]), ("story", [101], []))
        self.assertEqual(owed["slices"], [{"number": 201, "title": "One", "parent": 101}])
        self.assertEqual(owed["story"], {"number": 101, "recorded": False, "counted": False})
        self.assertEqual(owed["epic"], {"number": 9, "open_stories": 1, "total": 2, "tick_path": None})
        delivery = owed["delivery"]
        self.assertIsNone(delivery["previous_path"])
        self.assertIn("+change 1", Path(delivery["diff_path"]).read_text(encoding="utf-8"))
        self.assertIn("Delivers: `clock`", Path(delivery["plan_path"]).read_text(encoding="utf-8"))

    def test_the_diff_is_the_storys_own_whatever_the_merge_made(self):
        # The epic branch gains a commit, brought into the PR before the merge: it is no part of what the story delivered.
        other = self.open_story(2)
        self.merge(other)
        worktree = self.worktree(self.pr)
        git(["fetch", "-q", "origin"], worktree)
        git(["merge", "-q", "--no-edit", "origin/" + self.epic.branch], worktree)
        git(["push", "-q", "origin", self.pr.branch], worktree)
        before = self.remote(self.epic.branch)
        diffs = []
        for how in ("squash", "merge"):
            git(["update-ref", "refs/heads/" + self.epic.branch, before], self.origin.path)
            git(["fetch", "-q", "origin", "+%s:refs/remotes/origin/%s" % (self.epic.branch, self.epic.branch)], self.root)
            self.pr.state, self.pr.head = "OPEN", None
            diffs.append(Path(self.merged(how)["delivery"]["diff_path"]).read_text(encoding="utf-8"))
            self.route("release", None)
        self.assertEqual(diffs[0], diffs[1])
        self.assertIn("file1.txt", diffs[0])
        self.assertNotIn("file2.txt", diffs[0])

    def test_each_write_reaches_the_record_the_story_already_has(self):
        self.merged()
        entry = self.entry()
        self.assertEqual({key: entry[key] for key in ("write", "comment_id", "epic", "story")},
                         {"write": "comment", "comment_id": None, "epic": 9, "story": 101})
        self.assertEqual(Path(entry["path"]).read_text(encoding="utf-8"), self.record())

        earlier = self.earlier_pr()
        self.epic.comments = ["a note", self.record(pr=earlier, shape="old")]
        owed = self.route("post-merge", self.pr)
        self.assertEqual(owed["story"], {"number": 101, "recorded": False, "counted": True})  # another PR's
        self.assertEqual(Path(owed["delivery"]["previous_path"]).read_text(encoding="utf-8"), self.epic.comments[1])
        entry = self.entry()
        self.assertEqual((entry["write"], entry["comment_id"]), ("edit-comment", 901))
        self.assertEqual(Path(entry["path"]).read_text(encoding="utf-8"), self.record())

        legacy = "<!-- epic-delivery-log:v1 -->\n**Epic delivery log** — #9 Epic\n%s\n%s"
        self.epic.comments = [legacy % (self.line(story=102), self.line(pr=earlier, shape="old"))]
        owed = self.route("post-merge", self.pr)
        self.assertEqual(Path(owed["delivery"]["previous_path"]).read_text(encoding="utf-8"),
                         self.line(pr=earlier, shape="old"))
        entry = self.entry()
        self.assertEqual((entry["write"], entry["comment_id"]), ("replace-legacy", 900))
        self.assertEqual(Path(entry["path"]).read_text(encoding="utf-8"), legacy % (self.line(story=102), self.line()))

    def test_a_pr_merged_behind_its_epic_shows_only_its_own_work(self):
        self.merge(self.open_story(2))
        self.merge(self.pr, behind=True)
        self.prep("1")
        diff = Path(self.route("post-merge", self.pr)["delivery"]["diff_path"]).read_text(encoding="utf-8")
        self.assertIn("file1.txt", diff)
        self.assertNotIn("file2.txt", diff)

    def earlier_pr(self, at="2026-12-21T09:29:59Z"):
        """PR 5, which delivered the story too and merged ``at``."""
        other = self.open_pr(5, branch="101-change-v2", base=self.epic.branch)
        other.issue, other.state, other.head, other.merged_at = 105, "MERGED", self.remote(other.branch), at
        return other.number

    def test_a_record_naming_a_pr_that_merged_later_stands(self):
        self.epic.comments = [self.record(pr=self.earlier_pr("2026-12-21T09:30:01Z"))]
        owed = self.merged()
        self.assertEqual((owed["story"], owed["delivery"]), ({"number": 101, "recorded": False, "counted": True}, None))
        self.assertEqual((self.notices(owed), len(owed["slices"])), (["DELIVERY_NEWER"], 1))
        self.assertEqual(self.entry()["write"], "none")
        self.gh_fail = [["pr", "view", "5"]]
        owed = self.route("post-merge", self.pr)
        self.assertEqual((owed["story"], self.notices(owed)), (None, ["EPIC_UNREAD"]))
        self.assertIn("names #5, which could not be read", owed["notices"][0])

    def test_two_legacy_logs_are_said_and_a_story_in_either_gets_no_third_record(self):
        legacy = "<!-- epic-delivery-log:v1 -->\n%s"
        self.epic.comments = [legacy % self.line(), legacy % self.line(story=102)]
        owed = self.merged()
        self.assertEqual((owed["delivery"], self.notices(owed)), (None, ["DELIVERY_LOG_AMBIGUOUS"]))
        for comment in (900, 901):
            self.assertIn("issuecomment-%d" % comment, owed["notices"][0])
        self.assertIsNone(self.entry()["write"])
        self.epic.comments[0] = legacy % self.line(story=103)
        owed = self.route("post-merge", self.pr)
        self.assertIsNotNone(owed["delivery"])
        self.assertEqual(self.notices(owed), ["DELIVERY_LOG_AMBIGUOUS"])
        self.assertEqual(self.entry()["write"], "comment")

    def test_a_branch_pushed_onto_the_epics_is_read_whole(self):
        self.commit(self.worktree(self.pr), {"later.txt": "a second commit\n"})
        git(["push", "-q", "origin", self.pr.branch], self.worktree(self.pr))
        diff = Path(self.merged("push")["delivery"]["diff_path"]).read_text(encoding="utf-8")
        self.assertIn("file1.txt", diff)
        self.assertIn("later.txt", diff)
        self.pr.base_oid = self.pr.head
        self.assertEqual(self.notices(self.route("post-merge", self.pr)), ["DELIVERY_DIFF_UNREAD"])

    def test_a_pr_already_recorded_writes_nothing_and_still_owes_the_rest(self):
        for body in (self.record(), "<!-- epic-delivery-log:v1 -->\n%s" % self.line()):
            self.epic.comments = [body]
            owed = self.merged() if self.pr.state == "OPEN" else self.route("post-merge", self.pr)
            self.assertEqual((owed["story"], owed["delivery"]), ({"number": 101, "recorded": True, "counted": True}, None))
            self.assertEqual(len(owed["slices"]), 1)
            entry = self.entry()
            self.assertEqual((entry["write"], entry["path"]), ("none", None))

    def test_an_epic_that_cannot_be_read_leaves_the_story_alone(self):
        self.pr.body = "## Follow-ups\n- To file: bug — a finding\n"
        self.merged()
        self.gh_fail = [["issue", "view", "9"]]
        owed = self.route("post-merge", self.pr)
        self.assertEqual((owed["story"], owed["epic"], owed["delivery"], owed["slices"]), (None, None, None, []))
        self.assertEqual((self.notices(owed), len(owed["to_file"]), owed["issues"]), (["EPIC_UNREAD"], 1, [101]))
        entry = self.entry()
        self.assertEqual((entry["write"], entry["story"], self.notices(entry)), (None, None, ["EPIC_UNREAD"]))

    def test_a_diff_that_cannot_be_read_records_nothing(self):
        self.merge(self.pr)
        git(["update-ref", "-d", "refs/pull/1/head"], self.origin.path)
        self.prep("1")
        owed = self.route("post-merge", self.pr)
        self.assertEqual((owed["delivery"], self.notices(owed)), (None, ["DELIVERY_DIFF_UNREAD"]))
        self.assertEqual(owed["story"], {"number": 101, "recorded": False, "counted": False})

    def test_a_story_recorded_twice_names_both_comments_and_takes_no_third(self):
        self.epic.comments = [self.record(story=102), self.record(story=102), self.record(pr=5), self.record(pr=6)]
        owed = self.merged()
        self.assertEqual((owed["delivery"], self.notices(owed)), (None, ["DELIVERY_LOG_AMBIGUOUS"]))
        self.assertFalse(owed["story"]["counted"])
        for comment in (902, 903):
            self.assertIn("issuecomment-%d" % comment, owed["notices"][0])
        self.assertNotIn("issuecomment-900", owed["notices"][0])
        entry = self.entry()
        self.assertEqual((entry["write"], self.notices(entry)), (None, ["DELIVERY_LOG_AMBIGUOUS"]))
        # Another story's two records are no reason to leave this one out.
        self.epic.comments = self.epic.comments[:2]
        self.assertIsNotNone(self.route("post-merge", self.pr)["delivery"])
        self.assertEqual(self.entry()["write"], "comment")

    def test_a_record_an_untrusted_author_posted_is_no_record(self):
        self.epic.comments = [self.record()]
        thread = self.epic.thread
        self.epic.thread = lambda: [dict(comment, author_association="NONE") for comment in thread()]
        owed = self.merged()
        self.assertFalse(owed["story"]["recorded"])
        self.assertEqual(self.notices(owed), ["MARKER_UNTRUSTED"])
        self.assertEqual(self.entry()["write"], "comment")

    def test_an_untrusted_authors_story_is_named_and_gets_nothing_to_write(self):
        self.epic.native, self.epic.others = False, []
        self.epic.body = "## Stories\n- [ ] #101 — Clock\n"
        self.pr.author = "someone"
        real = self._answers
        self._answers = lambda: ((argv, "NONE" if ".author_association" in argv else answer) for argv, answer in real())
        owed = self.merged()
        self.assertEqual((owed["trusted"], owed["story"]), (False, {"number": 101, "recorded": False, "counted": False}))
        self.assertEqual((owed["delivery"], owed["epic"]["tick_path"]), (None, None))

    def test_a_legacy_epics_line_is_staged_ticked(self):
        self.epic.native, self.epic.others = False, []
        self.epic.body = "## Stories\n- [ ] #101 — Clock\n- [ ] #102 — Other\n- [x] #103 — Done\n"
        epic = self.merged()["epic"]
        self.assertEqual((epic["open_stories"], epic["total"]), (1, 3))
        self.assertEqual(Path(epic["tick_path"]).read_text(encoding="utf-8"),
                         self.epic.body.replace("- [ ] #101", "- [x] #101"))
        self.epic.body = Path(epic["tick_path"]).read_text(encoding="utf-8")
        self.assertIsNone(self.route("post-merge", self.pr)["epic"]["tick_path"])

    def test_the_last_story_leaves_none_open(self):
        self.epic.closed = {102}
        self.assertEqual(self.merged()["epic"], {"number": 9, "open_stories": 0, "total": 2, "tick_path": None})

    def test_a_pr_that_names_none_of_the_epics_stories_closes_nothing(self):
        self.epic.native = False
        owed = self.merged()
        self.assertEqual((owed["story"], owed["delivery"], owed["slices"], owed["issues"]), (None, None, [], [101]))
        self.assertEqual(owed["epic"]["number"], 9)
        self.epic.native = True  # linked, the same command finishes it
        self.assertEqual(self.route("post-merge", self.pr)["story"]["number"], 101)
        self.epic.native = False
        self.write(self.tmp, {"shape.txt": self.SHAPE})
        refused = self.route_result("delivery-entry", self.pr, "--shape-file", self.tmp / "shape.txt")
        self.assertEqual((refused.returncode, refused.stdout), (2, ""))
        self.assertIn("merged no story", refused.stderr)

    def test_a_pr_into_another_branch_owes_its_branch_issues_slices_and_no_record(self):
        git(["push", "-q", "origin", "HEAD:refs/heads/release"], self.root)
        self.target = "release"
        pr = self.open_pr(3, branch="103-change", base="release")
        pr.sub_issues = [{"number": 203, "title": "Three", "state": "OPEN"}]
        self.merge(pr)
        self.prep("3")
        owed = self.route("post-merge", pr)
        self.assertEqual((owed["pr_type"], owed["issues"], [s["number"] for s in owed["slices"]]),
                         ("standard", [103], [203]))
        self.assertEqual((owed["story"], owed["epic"], owed["delivery"]), (None, None, None))

    def test_a_shape_that_is_no_delivered_paragraph_is_a_usage_error(self):
        self.merged()
        for shape in ("", " \n", "## Delivered\n`Clock`", "code: AMBIGUOUS\nno diff"):
            self.write(self.tmp, {"shape.txt": shape})
            result = self.route_result("delivery-entry", self.pr, "--shape-file", self.tmp / "shape.txt")
            self.assertEqual((result.returncode, result.stdout), (2, ""), shape)
        result = self.route_result("delivery-entry", self.pr, "--shape-file", self.tmp / "absent.txt")
        self.assertEqual((result.returncode, result.stdout), (2, ""))

    def test_a_shape_may_speak_of_a_refusal(self):
        self.merged()
        entry = self.entry("The `scan` verdict is one line, or `code: AMBIGUOUS`; see #9.")
        self.assertEqual(entry["write"], "comment")

    def test_an_untrusted_plan_comment_is_no_plan_and_is_said(self):
        thread = self.pr.issue_thread
        self.pr.issue_thread = lambda: [dict(comment, author_association="NONE") for comment in thread()]
        owed = self.merged()
        self.assertIsNone(owed["delivery"]["plan_path"])
        self.assertIn("MARKER_UNTRUSTED", self.notices(owed))

    def test_a_plan_that_could_not_be_read_whole_is_said_and_no_plan_is_not(self):
        self.merged()
        real, calls = merge_route.read_issue, []

        def flaky(number, *args):
            calls.append(number)
            if number == 101 and calls.count(101) <= failures:
                raise merge_route._Unread("dropped")
            return real(number, *args)

        def owed():
            calls.clear()
            with self.in_process(), mock.patch.object(merge_route, "read_issue", flaky):
                payload, notices = merge_route.build_post_merge(REPO, 1, self.target, str(self.root),
                                                                self.scratch / "pr-1")
            return payload["delivery"]["plan_path"] is not None, [notice.split(":")[0] for notice in notices]

        failures = 1
        self.assertEqual(owed(), (True, []))
        failures = 2
        self.assertEqual(owed(), (False, ["SLICES_UNREAD", "DELIVERY_PLAN_UNREAD"]))
        failures = 0
        self.pr.issue_comments = [self.pr.plan_body]
        self.assertEqual(owed(), (False, ["DELIVERY_PLAN_UNREAD"]))
        said = self.route("post-merge", self.pr)["notices"][0]
        self.assertIn("carries 2 plan comments", said)
        self.assertIn("issuecomment-10101", said)
        self.pr.plan, self.pr.issue_comments = None, []
        self.assertEqual(owed(), (False, []))

    def test_two_records_beside_a_legacy_line_do_not_count(self):
        self.epic.comments = [self.record(pr=5), self.record(pr=6), "<!-- epic-delivery-log:v1 -->\n%s" % self.line(pr=4)]
        self.earlier_pr()
        self.prs[4] = self.prs[5]
        self.prs[4].number = 4
        self.assertFalse(self.merged()["story"]["counted"])

    def test_a_failed_read_writes_nothing(self):
        self.merged()
        self.gh_fail = [["pr", "view"]]
        entry = self.entry()
        self.assertEqual((entry["write"], self.notices(entry)), (None, ["POST_MERGE_UNREAD"]))


class UsageTests(MergerSandbox):
    def test_bad_arguments_exit_2_with_no_envelope(self):
        tail = ["--target", "main", "--token", "t", "--scratch-dir", self.scratch, "--lock-dir", self.locks]
        for args in ([], ["check", REPO] + tail, ["check", "widgets", "1"] + tail, ["check", REPO, "0"] + tail,
                     ["check", REPO, "1", "--after-push", "abc"] + tail,
                     ["check", REPO, "1", "--local-gate", "pass"] + tail, ["check", REPO, "1", "--target", "main"]):
            result = self.run_script("merge_route.py", args)
            self.assertEqual((result.returncode, result.stdout), (2, ""), msg=str(args))
        self.assertFalse(self.locks.exists())

    def test_an_untrusted_lock_or_scratch_path_is_a_hard_failure(self):
        pr = self.open_pr(1)
        self.approve(pr)
        self.prep()
        folder = self.scratch / "pr-1"
        folder.chmod(0o777)
        result = self.route_result("check", pr)
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn(str(folder), result.stderr)
        self.locks.chmod(0o777)
        result = self.route_result("check", pr)
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn(str(self.locks), result.stderr)


if __name__ == "__main__":
    unittest.main()
