"""Offline tests for the evaluator skill (docs/implementation.md S7).

Two offline surfaces the S7 DoD/Testing section names:

1. **Routing-table fixtures** (`vector` → `playbooks/<file>`). The router's visible routing table
   (`skills/evaluator/SKILL.md` §2) is the contract that maps a prep-derived `vector.type` to the
   one playbook a session reads. These tests PARSE that table out of the router markdown and assert
   the mapping is (a) exactly the three PR types the vector can take, (b) each pointing at a real
   `playbooks/<file>` that exists on disk, and (c) byte-consistent with what
   `prep_evaluator._suggested_playbook` proposes for the same PR type — since the router "confirms
   `suggested_playbook` against the table" (architecture.md §5), a divergence between the table and
   the script would silently break routing with no offline harness to catch it otherwise.

2. **`--dry-run` persist envelopes.** Every GitHub write the playbooks specify goes through
   `gh_persist.py` (SKILL.md §3). These tests run each such invocation with `--dry-run` against the
   offline shim and assert the envelope is conformant (status ok, `would_run` present, no live gh
   call) — proving the exact persist invocations the playbooks name are well-formed, without a live
   repo. The merge executor (`gh pr merge`) and the draft-flip (`gh pr ready --undo`) are NOT
   gh_persist ops (no persist subcommand covers them — see the module's raw-gh note below), so they
   are not dry-run-tested here; they are covered by the parity protocol's live scenarios.

Structural router assertions (line counts, no PR-type conditionals, grep gates) live alongside the
routing-table parse so a single `python3 tests/run.py` catches a router that drifts out of the S7
size/shape bar.

No network: gh_persist.py's `gh` calls resolve to the offline shim via tests/run.py's PATH wiring;
the dry-run path performs no gh call at all (asserted).
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
SKILL_DIR = REPO_ROOT / "skills" / "evaluator"
ROUTER = SKILL_DIR / "SKILL.md"
PLAYBOOKS_DIR = SKILL_DIR / "playbooks"
GH_PERSIST = SCRIPTS_DIR / "gh_persist.py"
SHARED_VERDICT_RECORD = REPO_ROOT / "skills" / "_shared" / "verdict-record.md"

sys.path.insert(0, str(SCRIPTS_DIR))

import prep_evaluator  # noqa: E402  (import after sys.path setup, by necessity)
import review_threads  # noqa: E402
from tests.support import envelope_asserts, shimenv  # noqa: E402
from tests.support.retired_tokens import (  # noqa: E402
    FORBIDDEN_CONTRACT_TOKENS,
    rename_namespace,
)


# ---------------------------------------------------------------------------
# Router routing-table parse
# ---------------------------------------------------------------------------

# The router's §2 table rows look like:  | `standard` | `playbooks/standard.md` | ... |
# First cell = a backticked vector.type; second cell = a backticked playbooks/<file>.
_ROUTE_ROW_RE = re.compile(
    r"^\|\s*`(?P<vector>[a-z-]+)`\s*\|\s*`(?P<playbook>playbooks/[a-z0-9-]+\.md)`\s*\|"
)


def _parse_router_routing_table(router_text):
    """Return an ordered dict {vector.type: playbooks/<file>} parsed from the router's routing
    table. Only rows whose first two cells are a backticked vector type and a backticked
    `playbooks/<file>` path count — the header row (`| `vector.type` | Playbook | … |`) and the
    separator row don't match, so the parse is robust to table position."""
    mapping = {}
    for line in router_text.splitlines():
        match = _ROUTE_ROW_RE.match(line)
        if match:
            mapping[match.group("vector")] = match.group("playbook")
    return mapping


class RouterRoutingTableTests(unittest.TestCase):
    def setUp(self):
        self.router_text = ROUTER.read_text(encoding="utf-8")
        self.table = _parse_router_routing_table(self.router_text)

    def test_router_exists_and_has_no_model_effort_pins(self):
        # Model/effort are not pinned — skills inherit the invoking session's model and effort.
        self.assertTrue(ROUTER.is_file(), "router SKILL.md must exist")
        head = "\n".join(self.router_text.splitlines()[:8])
        self.assertIn("name: evaluator", head)
        self.assertNotIn("model:", head)
        self.assertNotIn("effort:", head)

    def test_routing_table_covers_exactly_the_three_pr_types(self):
        # The vector.type set the evaluator can see is exactly {standard, story, epic-integration}
        # (prep_evaluator._detect_pr_type). The visible table must map each, and only these.
        self.assertEqual(
            set(self.table.keys()),
            {"standard", "story", "epic-integration"},
            "router routing table vectors must be exactly the three prep pr_types, got %r"
            % (sorted(self.table.keys()),),
        )

    def test_every_routed_playbook_file_exists(self):
        for vector, playbook in self.table.items():
            target = SKILL_DIR / playbook
            self.assertTrue(
                target.is_file(),
                "routing table maps %r -> %r but %s does not exist" % (vector, playbook, target),
            )

    def test_table_matches_prep_suggested_playbook_for_each_type(self):
        # architecture.md §5: prep proposes `suggested_playbook`; the router confirms it against the
        # table. A divergence would silently mis-route. Assert byte-consistency: for each PR type,
        # the table's target basename == prep's proposed basename.
        for pr_type, playbook in self.table.items():
            proposed = prep_evaluator._suggested_playbook(pr_type, "OPEN")
            self.assertEqual(
                Path(playbook).name,
                proposed,
                "router table maps %r -> %r but prep proposes %r"
                % (pr_type, Path(playbook).name, proposed),
            )

    def test_prep_suggested_playbook_only_targets_files_the_table_lists(self):
        # The reverse direction: every basename prep can propose is a file the table routes to (so
        # prep never suggests a playbook the router has no row for).
        table_basenames = {Path(p).name for p in self.table.values()}
        for pr_type in ("standard", "story", "epic-integration"):
            self.assertIn(prep_evaluator._suggested_playbook(pr_type, "OPEN"), table_basenames)

    def test_evaluate_spine_exists_and_is_referenced_by_every_routed_playbook(self):
        # architecture.md §5: a playbook may pull in its skill's single shared spine and nothing
        # else. Every routed playbook must reference evaluate-spine.md (they open by reading it).
        spine = PLAYBOOKS_DIR / "evaluate-spine.md"
        self.assertTrue(spine.is_file(), "the shared spine evaluate-spine.md must exist")
        for playbook in self.table.values():
            text = (SKILL_DIR / playbook).read_text(encoding="utf-8")
            self.assertIn(
                "evaluate-spine.md",
                text,
                "routed playbook %s must reference the shared spine evaluate-spine.md" % playbook,
            )


# ---------------------------------------------------------------------------
# Router structural bar (S7 DoD boxes 1 & 3)
# ---------------------------------------------------------------------------


class RouterStructuralBarTests(unittest.TestCase):
    def test_router_at_most_150_lines(self):
        n = len(ROUTER.read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(n, 150, "router SKILL.md is %d lines (bar: <= 150)" % n)

    def test_router_plus_largest_playbook_at_most_485(self):
        # S7 DoD box 7 / prd.md §10: router + largest playbook <= half of v1's 971 = 485.
        router_lines = len(ROUTER.read_text(encoding="utf-8").splitlines())
        playbook_lines = {
            p.name: len(p.read_text(encoding="utf-8").splitlines())
            for p in PLAYBOOKS_DIR.glob("*.md")
        }
        largest = max(playbook_lines.values())
        self.assertLessEqual(
            router_lines + largest,
            485,
            "router (%d) + largest playbook (%d) = %d exceeds 485 (half of v1's 971): %r"
            % (router_lines, largest, router_lines + largest, playbook_lines),
        )

    def test_playbook_bodies_have_no_pr_type_conditionals(self):
        # S7 DoD box 1: playbook bodies contain no PR-type conditionals (no `if story … else …`).
        # The route IS the branch; a playbook is a linear narrative. Flag any `if <pr-type> …`
        # branching construct in a body.
        banned = re.compile(
            r"\bif\b[^.\n]{0,40}\b(story|standard|epic-integration|epic integration)\b"
            r"[^.\n]{0,40}\belse\b",
            re.IGNORECASE,
        )
        for playbook in PLAYBOOKS_DIR.glob("*.md"):
            for i, line in enumerate(playbook.read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(
                    banned.search(line),
                    "playbook %s:%d looks like a PR-type conditional: %r"
                    % (playbook.name, i, line),
                )

    def test_no_forbidden_tokens_under_skill_dir(self):
        # S7 DoD box 3: zero retired-executor tokens, zero old skill-invocation namespace strings, zero v1
        # GATHER_/PERSIST_ op names anywhere under skills/evaluator/.
        forbidden = FORBIDDEN_CONTRACT_TOKENS
        for path in SKILL_DIR.rglob("*.md"):
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                hit = forbidden.search(line)
                self.assertIsNone(
                    hit,
                    "forbidden contract token under skills/evaluator/ at %s:%d — %r"
                    % (path.relative_to(REPO_ROOT), i, hit.group(0) if hit else None),
                )

    def test_no_raw_gh_persist_or_gather_writes(self):
        # S7 DoD box 3: no raw `gh` writes that BYPASS gh_persist.py / gh_gather.py. The persist/
        # gather ops are gh issue|pr create/edit/comment/review/close/reopen and gh api ... DELETE.
        # The only raw `gh` commands allowed are the merge executor (`gh pr merge` — no persist op
        # exists for it) and the PR-state toggles (`gh pr ready --undo`, the read `gh pr view` /
        # `gh pr checks --watch`). Assert no persist-op-bypassing raw write appears.
        raw_write = re.compile(
            r"\bgh\s+(issue|pr)\s+(create|edit|comment|review|close|reopen)\b"
            r"|\bgh\s+api\b[^\n]*\bDELETE\b"
        )
        for path in SKILL_DIR.rglob("*.md"):
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                # Allow the frozen `gh pr view … --json mergeStateStatus` read that appears in a
                # handoff Why example (a read, not a write) — it doesn't match raw_write anyway.
                hit = raw_write.search(line)
                self.assertIsNone(
                    hit,
                    "raw gh persist/gather WRITE bypassing a script at %s:%d — %r"
                    % (path.relative_to(REPO_ROOT), i, hit.group(0) if hit else None),
                )


# ---------------------------------------------------------------------------
# --dry-run persist envelopes for the writes the playbooks specify
# ---------------------------------------------------------------------------


def _run_persist(args, body_text=None):
    """Run gh_persist.py <args> as a real subprocess under the offline shim. When body_text is
    given, write it to a temp file and substitute the placeholder token @BODY@ in args with the
    path (so callers name the body inline). Returns (completed_process, parsed_envelope_or_None)."""
    env = shimenv.intercepted_env(base_env=os.environ, fixture_case=None)
    ctx = None
    if body_text is not None:
        ctx = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
        ctx.write(body_text)
        ctx.close()
        args = [a.replace("@BODY@", ctx.name) for a in args]
    try:
        proc = subprocess.run(
            [sys.executable, str(GH_PERSIST)] + args,
            env=env,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
    finally:
        if ctx is not None:
            os.unlink(ctx.name)
    envelope = None
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    if len(lines) == 1:
        envelope = json.loads(lines[0])
    return proc, envelope


class PlaybookPersistDryRunTests(unittest.TestCase):
    """Each GitHub write the evaluator playbooks specify, run with --dry-run: a conformant envelope,
    status ok, `would_run` present, exit 0, no live gh call. These are the exact gh_persist
    invocation SHAPES the playbooks name (SKILL.md §3 / spine S3.5, S4-untick, S7-post; story route
    Actions 1-3; residual follow-up comment)."""

    def _assert_dry_run_ok(self, proc, envelope, expected_op):
        self.assertEqual(proc.returncode, 0, msg="stderr: %s" % proc.stderr)
        self.assertIsNotNone(envelope, "expected exactly one envelope on stdout")
        envelope_asserts.assert_full_envelope_conformance(envelope)
        self.assertEqual(envelope.get("status"), "ok")
        self.assertEqual(envelope.get("op"), expected_op)
        self.assertTrue(envelope.get("dry_run"))
        self.assertIn("would_run", envelope)

    def test_health_cache_comment_dry_run(self):
        # spine S3.5: gh_persist.py comment <repo> pr <PR> <health-cache.md> [--delete-marker-id …]
        proc, env = _run_persist(
            ["comment", "octo/widgets", "pr", "287", "@BODY@", "--delete-marker-id", "9911", "--dry-run"],
            body_text="<!-- pr-evaluator-health-cache:v1 -->\nbody\n",
        )
        self._assert_dry_run_ok(proc, env, "comment")

    def test_review_comment_dry_run_approve(self):
        # spine S7-post: gh_persist.py comment <repo> pr-review <PR> <review.md> --review-action approve
        proc, env = _run_persist(
            ["comment", "octo/widgets", "pr-review", "287", "@BODY@", "--review-action", "approve", "--dry-run"],
            body_text="APPROVE review body\n",
        )
        self._assert_dry_run_ok(proc, env, "comment")

    def test_review_comment_dry_run_soft_reject(self):
        # spine S7-post soft-reject: --review-action comment
        proc, env = _run_persist(
            ["comment", "octo/widgets", "pr-review", "287", "@BODY@", "--review-action", "comment", "--dry-run"],
            body_text="COMMENT soft-reject body\n",
        )
        self._assert_dry_run_ok(proc, env, "comment")

    def test_dod_untick_edit_body_dry_run(self):
        # spine S4-untick: gh_persist.py edit-body <repo> <issue> <issue-body-corrected.md>
        proc, env = _run_persist(
            ["edit-body", "octo/widgets", "101", "@BODY@", "--dry-run"],
            body_text="## Definition of done\n- [ ] X (resolver claimed phase 2, commit abc1234; evaluator rejected: mismatch)\n",
        )
        self._assert_dry_run_ok(proc, env, "edit-body")

    def test_story_close_dry_run(self):
        # story route Action 1: gh_persist.py close <repo> <story> --reason completed
        proc, env = _run_persist(
            ["close", "octo/widgets", "151", "--reason", "completed", "--dry-run"]
        )
        self._assert_dry_run_ok(proc, env, "close")

    def test_epic_checkbox_edit_body_dry_run(self):
        # story route Action 2: gh_persist.py edit-body <repo> <epic> <epic-body-updated.md>
        proc, env = _run_persist(
            ["edit-body", "octo/widgets", "150", "@BODY@", "--dry-run"],
            body_text="## Stories\n- [x] #151\n",
        )
        self._assert_dry_run_ok(proc, env, "edit-body")

    def test_delivery_log_comment_dry_run(self):
        # story route Action 3: gh_persist.py comment <repo> issue <epic> <delivery-log.md> [--delete-marker-id …]
        proc, env = _run_persist(
            ["comment", "octo/widgets", "issue", "150", "@BODY@", "--delete-marker-id", "7722", "--dry-run"],
            body_text="<!-- epic-delivery-log:v1 -->\n**Epic delivery log** — #150 Title\n- #151 — delivered: X @ `abc1234` (PR #287, merged 2026-07-04)\n",
        )
        self._assert_dry_run_ok(proc, env, "comment")

    def test_followups_body_weave_dry_run(self):
        # standard/story/epic-integration residual filing: the URLs land in the PR body's
        # `## Follow-ups` (gh_persist.py edit-pr-body), where the epic residue reads them.
        proc, env = _run_persist(
            ["edit-pr-body", "octo/widgets", "287", "@BODY@", "--dry-run"],
            body_text="Fixes #142\n\n## Follow-ups\n- #310 — filed after merge\n",
        )
        self._assert_dry_run_ok(proc, env, "edit-pr-body")

    def test_dry_run_makes_no_live_gh_call(self):
        # Belt-and-braces: the dry-run path must not touch gh at all. If it did, the offline shim
        # (with no fixture case set) would fail loudly on an unexpected argv, so a clean exit 0 with
        # a would_run envelope IS the proof no gh call fired — assert both here explicitly.
        proc, env = _run_persist(
            ["close", "octo/widgets", "151", "--reason", "completed", "--dry-run"]
        )
        self.assertEqual(proc.returncode, 0, msg="stderr: %s" % proc.stderr)
        self.assertTrue(env.get("dry_run"))
        self.assertNotIn("url", env, "a dry-run must not carry a live-write url")


class SliceBackstopTests(unittest.TestCase):
    """The merge-time slice-closing backstop (#17). The resolver owns closing a slice as its last
    serving phase ships; the evaluator only catches slices an interrupted run left open, because a
    slice still open behind a merged parent leaves the rollup permanently short."""

    def setUp(self):
        self.story = re.sub(
            r"\s+", " ", (PLAYBOOKS_DIR / "story.md").read_text(encoding="utf-8").replace("**", "")
        )
        self.standard = re.sub(
            r"\s+", " ", (PLAYBOOKS_DIR / "standard.md").read_text(encoding="utf-8").replace("**", "")
        )
        self.epic = (PLAYBOOKS_DIR / "epic-integration.md").read_text(encoding="utf-8")

    def test_story_route_closes_the_stories_own_slices(self):
        self.assertRegex(self.story, r"close any of the story's own open sub-issues")
        self.assertIn("epic-story-hierarchy.md", self.story)

    def test_standard_route_closes_the_issues_slices_since_auto_close_does_not(self):
        """The parent auto-closes on merge into `main`; its sub-issues never do."""
        self.assertRegex(self.standard, r"its sub-issues do not")
        self.assertRegex(self.standard, r"close any remaining deliverable slices")

    def test_both_routes_frame_it_as_a_backstop_not_the_owner(self):
        for text, name in ((self.story, "story.md"), (self.standard, "standard.md")):
            self.assertRegex(text, r"backstop only", name)
            self.assertRegex(text, r"resolver normally closes each as its last serving phase ships", name)

    def test_neither_route_ticks_acceptance_criteria(self):
        """Two writers for one projection is the defect this avoids."""
        for text, name in ((self.story, "story.md"), (self.standard, "standard.md")):
            self.assertRegex(text, r"Don't tick the slices' `## Acceptance criteria` here", name)

    def test_epic_integration_is_untouched(self):
        """An epic's sub-issues are STORIES, not slices, and this route explicitly files no story
        bookkeeping — adding a slice sweep here would contradict that sentence."""
        self.assertIn("files no story bookkeeping", self.epic)
        self.assertNotIn("deliverable slice", self.epic)

    def test_slice_close_dry_run(self):
        proc, envelope = _run_persist(
            ["close", "octo/widgets", "104", "--reason", "completed", "--dry-run"]
        )
        self.assertEqual(proc.returncode, 0, msg="stderr: %s" % proc.stderr)
        envelope_asserts.assert_full_envelope_conformance(envelope)
        self.assertEqual(envelope.get("op"), "close")
        self.assertTrue(envelope.get("dry_run"))


class PolishAdjudicationTests(unittest.TestCase):
    """S5.5: the evaluator proposes and the operator decides the resolver's `## Polish` ledger
    (skills/_shared/polish-ledger.md) — apply / re-plan / file / drop — before S7's post timing,
    because `auto` merges on the APPROVE post."""

    def setUp(self):
        self.spine = re.sub(r"\s+", " ", (PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8"))
        self.reference = re.sub(
            r"\s+", " ", (SKILL_DIR / "references" / "polish-adjudication.md").read_text(encoding="utf-8")
        )
        # The steps the evaluator shares with the resolver's finalisation (4.30.0) live in one file.
        self.triage = re.sub(
            r"\s+", " ", (REPO_ROOT / "skills" / "_shared" / "polish-triage.md").read_text(encoding="utf-8")
        )

    def test_the_step_sits_before_the_post_timing(self):
        self.assertIn("## S5.5 — Polish ledger", self.spine)
        self.assertLess(self.spine.index("## S5.5 — Polish ledger"), self.spine.index("**Post timing.**"))
        self.assertIn("an operator-confirmed polish `apply` (S5.5)", self.spine)

    def test_the_operator_decides_every_entry_on_its_own_card(self):
        # The #959 run (PR #1000): only `apply` got a card, and under `ask` it folded into the Approve
        # card — 17 file/drop entries reached the operator as one line, with no way to re-plan one.
        self.assertIn('`header: "Polish"`', self.triage)
        self.assertIn("the operator decides **every** entry §1 proposed a disposition for", self.reference)
        self.assertIn("`file` and `drop` included, on any verdict and under either merge policy", self.reference)
        for option in ("**File as follow-up**", "**Apply in this PR**", "**Re-plan**", "**Drop**"):
            self.assertIn(option, self.triage)
            # The shared triage owns the labels; the spine and CLAUDE.md point at the card, never restate it.
            self.assertNotIn(option, self.spine)
        # The reference runs the shared card rather than restating its option list.
        self.assertIn("../../_shared/polish-triage.md", self.reference)
        self.assertNotIn("- **File as follow-up**", self.reference)
        claude_md = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertNotIn("File / Apply in this PR / Re-plan / Drop", claude_md)
        self.assertIn("the proposal first and marked recommended", self.triage)
        self.assertIn("a second `Polish` card with one question per group — at most 4; re-plan groups past "
                      "the cap (§3) follow on further cards", self.triage)
        self.assertNotIn("more groups ask a second card after the first is answered", self.triage)
        self.assertNotIn("ride along", self.reference)
        self.assertNotIn("ride along", self.triage)
        self.assertNotIn("ride along", self.spine)
        # The operator's card is the only bound on polish round-trips — never a counter.
        self.assertIn("deliberately an operator decision, not a counter", self.reference)

    def test_groups_are_themes_with_one_proposal_each(self):
        # Operator feedback (4.34.0): seam-and-type groups read as random, and a group mixing proposals
        # forced a split answer by id. Card groups are themes; filing groups are computed apart.
        self.assertIn("## 3. Group by theme", self.triage)
        self.assertIn("**Every entry in a group shares one proposal**", self.triage)
        self.assertIn("a theme whose entries were proposed differently splits by proposal", self.triage)
        self.assertIn("Keep it to **at most 4 groups**", self.triage)
        self.assertIn("merge the smallest groups that share a proposal into one labelled `Minor — <proposal>`",
                      self.triage)
        self.assertIn("give every entry proposed `file` its **filing group**", self.triage)
        self.assertIn("the card's groups never decide the filing", self.triage)
        self.assertNotIn("one group for all the `drop` proposals", self.triage)

    def test_a_digest_shows_the_code_before_any_card(self):
        # Operator feedback (4.34.0): with no code shown, the operator applied entries out of caution.
        self.assertIn("## 4. Show the digest", self.triage)
        # #231: the digest is the card's supporting block, printed in the card's message; #245: after its brief.
        self.assertIn("Before any card, print the digest in the same message as the card, after the card's brief — it "
                      "is the card's supporting block", self.triage)
        summary = " ".join((REPO_ROOT / "skills" / "evaluator" / "references" / "pr-summary.md").read_text(encoding="utf-8").split())
        self.assertIn("Whenever the `Threads` card renders, in every run, both blocks print in the same message as the "
                      "card, after its brief and before the card, as its supporting blocks, and the card's question "
                      "names them", summary)
        # A follow-on group card reprints the digest it names; the first card's message may be out of view.
        self.assertIn("reprints each asked group's digest block (the first card's message may be out of view)",
                      self.triage)
        # The cards render the contract's brief rather than restating a narrower subset of it.
        self.assertIn('The message prints the card\'s brief ([`asking-the-user.md`](asking-the-user.md) "The brief") '
                      'before the digest; the question carries its compact core', self.triage)
        self.assertIn("The message prints one brief per question, each opening with its group's theme in bold",
                      self.triage)
        self.assertIn("Each question carries its compact core, names the group's theme and ids", self.triage)
        self.assertIn("It is not a fixed per-card default: Take all is the sum of the entries' proposals", self.triage)
        # #245: the code at an anchor is a gist and a script-built link; the code prints on `kind: code` and "more".
        self.assertIn("**the code at the anchor** — a one-line gist of what the code there does, or a before → after "
                      "sketch of the change the entry asks for, and the entry's link", self.triage)
        self.assertIn("one `review_threads.py code-links` call over every entry's anchor", self.triage)
        self.assertIn("prints only where the entry's `kind` is `code`, and on \"more\" for any entry", self.triage)
        adjudication = " ".join((REPO_ROOT / "skills" / "evaluator" / "references" / "polish-adjudication.md")
                                .read_text(encoding="utf-8").split())
        self.assertIn("`--root \"<facts.workspace.path>\" --pr-url <facts.pr.url> --base-ref <facts.pr.baseRefName> "
                      "--pr-head <merge_guard.gated_head> --anchors-file \"<facts.scratch>/code-links-anchors.txt\"` (the "
                      "anchors written there, never on the command line)", adjudication)
        security = " ".join((REPO_ROOT / "skills" / "_shared" / "security-review.md").read_text(encoding="utf-8").split())
        self.assertIn("a link to the code at the anchor, as its supporting block. The links come from one "
                      "`review_threads.py code-links` call over every finding's anchor", security)
        self.assertIn("`--root \"<facts.workspace.path>\" --pr-url <facts.pr.url> --base-ref <facts.pr.baseRefName> "
                      "--pr-head <merge_guard.gated_head>`, the anchors in `--anchors-file`, never on the command line",
                      security)
        self.assertIn("(`<path>:<start>-<end>`, written to its anchors file, never on the command line)", self.triage)
        self.assertIn("**what applying it costs**", self.triage)
        self.assertIn("A group proposed `file` ends with the follow-up issues it would file as", self.triage)
        self.assertIn("The digest is not a gate", self.triage)

    def test_the_approve_card_puts_its_default_first(self):
        # #231: a recommendation goes first, marked; the S7-gate's default is one, so it leads the card.
        spine = " ".join((PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8").split())
        self.assertIn("A default step 1 set, else the run's verdict, is the card's recommendation: that option goes "
                      "first, marked per", spine)
        self.assertLess(self.triage.index("## 4. Show the digest"), self.triage.index("## 5. Take or ask"))

    def test_the_first_question_takes_all_recommendations(self):
        self.assertIn("**Take all recommendations** — first, marked recommended", self.triage)
        self.assertIn("**Review by group** — a second card asks group by group", self.triage)
        self.assertIn("With only one group, skip this question", self.triage)
        self.assertIn("including reviving a no-shown-cost drop", self.triage)
        self.assertIn("**Take all recommendations** → each entry's proposal, recorded as if answered entry by "
                      "entry", self.triage)
        self.assertNotIn("**Take all recommendations**", self.spine)
        self.assertNotIn("**Take all recommendations**", self.reference)

    def test_re_plan_is_offered_only_on_in_scope_groups(self):
        self.assertIn("Offered only on a group proposed `apply` or re-plan", self.triage)
        self.assertIn("says what the choice does **for this group**", self.triage)

    def test_take_all_never_hides_a_re_plan(self):
        # PR #76 review: take-all records a re-plan proposal as Re-plan, which re-routes the session.
        self.assertIn("**A re-plan proposal is always named with its route**", self.triage)
        self.assertIn("the take-all answer must not hide it", self.triage)
        # Each re-plan names a different plan decision, so the Minor merge never folds two together.
        self.assertIn("**Never merge re-plan groups**", self.triage)

    def test_the_dropped_list_shows_without_a_card_and_revives_with_one_group(self):
        self.assertIn("**When the triage has no entry to propose**, print the dropped list alone whenever it has entries",
                      self.triage)
        # #275: a caller that took every proposal still prints the whole digest, then its announcement.
        self.assertIn("**When every proposal is taken** (§5), the digest prints in full, followed by the caller's "
                      "announcement, and no card follows", self.triage)
        self.assertIn("in the ledger or held for this pass's S5.2 write", self.triage)
        self.assertIn("that question's \"Other\" then takes the revivals too", self.triage)
        self.assertIn("recorded `drop` the same way, without asking", self.triage)
        # The evaluator still writes the ledger when §1 left nothing to ask.
        self.assertIn("or, when §1 left nothing to ask, after §1", self.reference)

    def test_drop_groups_get_no_code_excerpt(self):
        self.assertIn("A group proposed `drop` gets the other lines only", self.triage)

    def test_the_take_all_question_is_not_restated_outside_the_triage(self):
        # CLAUDE.md: "Never restate the card's options outside it."
        for path in (PLAYBOOKS_DIR / "evaluate-spine.md", SKILL_DIR / "references" / "polish-adjudication.md",
                     REPO_ROOT / "CLAUDE.md", REPO_ROOT / "docs" / "architecture.md"):
            text = path.read_text(encoding="utf-8").lower()
            self.assertNotIn("take-all", text, path.name)
            self.assertNotIn("take all recommendations", text, path.name)

    def test_the_polish_card_precedes_the_approve_card_which_never_carries_the_ledger(self):
        self.assertIn("Ask **before** the S7-gate `Approve PR` card and before any S7-post", self.reference)
        self.assertIn("asked before the S7-gate card, which never carries the ledger", self.spine)
        self.assertIn("The polish ledger is already decided (S5.5); the card does not re-ask it.", self.spine)
        for retired in ("fold it into the S7-gate", "**Needs Revision** applies them", "**File instead**",
                        "**Merge anyway**"):
            self.assertNotIn(retired, self.reference)
            self.assertNotIn(retired, self.spine)

    def test_an_unfixed_apply_is_rechecked_not_skipped(self):
        # A revision run can leave a confirmed `apply` unfixed (Accept current / abort); skipping it
        # on the next run would merge past the operator's decision.
        self.assertIn("an `open` (or, where a card asks, `unasked`), unfixed `apply`, `file`, or `premise false` `drop` entry",
                      self.spine)
        # PR #62 review: forcing it with no card left no way to release it — it is re-proposed.
        self.assertIn("marked `confirmed on a prior run, left unfixed`", self.reference)
        self.assertNotIn("no new card", self.reference)
        self.assertIn("the operator may re-apply, file it instead, or drop it", self.reference)
        self.assertIn("`resolved otherwise at <short-sha>`", self.reference)

    def test_the_recheck_verifies_the_claim_not_only_the_anchor(self):
        # PR #1000's P1.1 described what the code already did; the filed follow-up carried it.
        self.assertIn("check the entry's **claim**, not only that the anchor still exists", self.triage)
        self.assertIn("`premise false at head — <why>`", self.triage)
        self.assertIn("`narrowed: <what holds>`", self.triage)
        self.assertIn("Re-check each entry's claim at head", self.spine)

    def test_a_file_entry_is_rechecked_after_a_revision(self):
        # A `file` answered on a verdict that sent the PR back is still unfiled; the revision may fix it.
        self.assertIn("Next, every `file` entry — decided on an earlier run whose verdict sent the PR back, "
                      "or at the resolver's finalisation", self.reference)
        self.assertIn("still true at head → keep it, not asked again; gone → `drop` with "
                      "`resolved otherwise at <short-sha>`", self.reference)
        self.assertIn("carries no `open`, unfixed `apply`, `file`, or `premise false` `drop` entry", self.reference)

    def test_file_entries_carry_their_group_and_narrowed_claim_to_filing(self):
        # PR #65 review: the card's groups and a `narrowed:` claim must survive to the residual filing.
        self.assertIn("the note carrying `group: <its filing group from the digest>`", self.triage)
        self.assertNotIn("`group: <the question's group label>`", self.triage)
        ledger = re.sub(r"\s+", " ", (REPO_ROOT / "skills" / "_shared" / "polish-ledger.md").read_text(encoding="utf-8"))
        self.assertIn("a `narrowed:` note supersedes the item's claim", ledger)
        self.assertIn("one issue per recorded `group:`", ledger)
        self.assertIn("never regrouped at filing", ledger)
        for name in ("standard.md", "story.md"):
            text = re.sub(r"\s+", " ", (PLAYBOOKS_DIR / name).read_text(encoding="utf-8"))
            self.assertIn("one issue per recorded `group:`, each briefed from its item and note", text, name)
        # The integration PR's are the merger's to file (#287).
        post_merge = " ".join((REPO_ROOT / "skills" / "merger" / "references" / "post-merge.md")
                              .read_text(encoding="utf-8").split())
        self.assertIn("`polish_groups` — one issue per group", post_merge)

    def test_apply_on_a_two_intent_entry_records_the_chosen_intent(self):
        self.assertIn("record the answer as `intent: <chosen>` in the note", self.triage)
        ledger = re.sub(r"\s+", " ", (REPO_ROOT / "skills" / "_shared" / "polish-ledger.md").read_text(encoding="utf-8"))
        self.assertIn("**An `apply` note's `intent:` is the operator's decision.**", ledger)
        fix_round = re.sub(
            r"\s+", " ",
            (REPO_ROOT / "skills" / "resolver" / "references" / "review-fix-round.md").read_text(encoding="utf-8"),
        )
        # An `apply` may be recorded at the resolver's finalisation too, so the fix round names no recorder.
        self.assertIn("each `apply` item — built to its note's `intent:` when it carries one", fix_round)

    def test_an_already_comment_verdict_keeps_its_own_marker_and_route(self):
        # The rewrite had dropped this: the evaluator's own soft-reject is not the operator's decision.
        self.assertIn("On a verdict that is **already** COMMENT", self.reference)
        self.assertIn("the review keeps the evaluator's header and the `COMMENT (soft-reject)` marker", self.reference)
        self.assertIn("except that a **Re-plan** answer routes to `planner revise` as an S4-untick does", self.reference)
        self.assertIn("When the polish answer is what turned an APPROVE into COMMENT", self.reference)
        rubric = re.sub(
            r"\s+", " ", (SKILL_DIR / "references" / "handoff-renderings.md").read_text(encoding="utf-8")
        )
        self.assertIn("`COMMENT (soft-reject)` when the evaluator's own verdict was already COMMENT", rubric)
        self.assertIn("on a Re-plan answer about an intent the plan leaves open, the two intents the note names", rubric)

    def test_an_in_scope_entry_needing_a_decision_is_proposed_as_re_plan(self):
        self.assertIn("- **re-plan** — the entry sits inside this PR's scope", self.triage)
        # The DoD is `facts.dod`; `facts.plans` carries only plan comments.
        self.assertIn("or the issue's Definition of done in `facts.dod`", self.triage)
        self.assertIn("plus `facts.plans` and `facts.dod`", self.reference)
        self.assertIn("a list of required behaviour is a minimum, a definition is not", self.triage)
        self.assertIn("two fixes fit, each serving a different intent", self.triage)
        # Out of scope files instead, carrying the open question to the follow-up's planner.
        self.assertIn("An entry **outside** this PR's scope that also needs an intent decided files too",
                      self.triage)
        # A Re-plan answer is recorded as `apply` (the closed disposition set is unchanged) and forces
        # the planner route.
        self.assertIn("**Re-plan** → `apply`, the note prefixed `operator: re-plan —`", self.triage)
        self.assertIn("the operator answered **Re-plan** on any entry", self.reference)
        ledger = re.sub(r"\s+", " ", (REPO_ROOT / "skills" / "_shared" / "polish-ledger.md").read_text(encoding="utf-8"))
        # #275: finalisation takes its own proposals; the ledger says who decides what, not "the operator, always".
        self.assertNotIn("The operator decides every disposition", ledger)
        self.assertIn("**Who decides each disposition.**", ledger)
        planner = re.sub(
            r"\s+", " ",
            (REPO_ROOT / "skills" / "planner" / "references" / "revise-reconciliation.md").read_text(encoding="utf-8"),
        )
        self.assertIn("for an entry whose note leads `operator: re-plan`, settle the decision the note names", planner)

    def test_an_untick_soft_reject_routes_straight_to_the_planner(self):
        rubric = re.sub(
            r"\s+", " ", (SKILL_DIR / "references" / "handoff-renderings.md").read_text(encoding="utf-8")
        )
        self.assertIn("**When the verdict included an S4-untick**, re-route to **`/ctrl-freaq:planner revise #<issue>`**", rubric)
        for name in ("standard.md", "story.md", "epic-integration.md"):
            text = re.sub(r"\s+", " ", (PLAYBOOKS_DIR / name).read_text(encoding="utf-8"))
            self.assertIn("S4-untick, a plan-changing polish `apply`, or a thread reply", text, name)

    def test_the_apply_criteria_have_one_owner(self):
        # CLAUDE.md "render, don't restate": the list lives in the shared ledger contract only.
        ledger = (REPO_ROOT / "skills" / "_shared" / "polish-ledger.md").read_text(encoding="utf-8")
        self.assertIn("## Apply criteria", ledger)
        self.assertIn('"Apply criteria"', self.reference)
        for copy in ("wrong user-visible copy", "a misleading name on a public"):
            self.assertNotIn(copy, self.reference)
            self.assertNotIn(copy, self.triage)
            fix_round = (REPO_ROOT / "skills" / "resolver" / "references" / "review-fix-round.md").read_text(encoding="utf-8")
            self.assertNotIn(copy, fix_round)

    def test_an_apply_criteria_ledger_entry_is_a_resolver_miss(self):
        self.assertIn("an `apply`-criteria entry here is a **resolver miss**", self.reference)

    def test_the_evaluator_is_the_backstop_after_finalisation(self):
        # 4.30.0: the resolver's finalisation asks first; the evaluator never re-asks a decided entry,
        # except an `apply` left unfixed (which it re-proposes so the operator can release it).
        self.assertIn("This step is the **backstop**", self.reference)
        # #275: finalisation's own proposals are decided too (`auto:`), and the evaluator re-asks one more kind.
        self.assertIn("is not asked about again here, except §1's unfixed `apply`, a `premise false` drop whose claim "
                      "holds at head (`premise disputed`), and, at `resolver+backstop`, an `auto:` drop whose reason is "
                      "wrong at head or which meets the \"Apply criteria\" (`drop disputed`)", self.reference)
        self.assertIn("confirmed on an earlier run or at the resolver's finalisation", self.reference)
        self.assertIn("This is the backstop: the resolver's finalisation already decided every entry its final pass "
                      "left — taking its own proposals unasked (`auto:`), asking only about a re-plan", self.spine)
        # PR #71 review: "never re-asked" contradicted the unfixed-`apply` re-proposal one sentence later.
        self.assertIn("a decided entry is not re-asked unless it is an unfixed `apply`, a `premise false` drop whose "
                      "claim holds at head, or, at `resolver+backstop`, an `auto:` drop the re-check disputes "
                      "(`drop disputed`)", self.spine)
        self.assertNotIn("a decided entry is never re-asked", self.spine)
        # The one proposal rule that differs: the evaluator keeps the Apply criteria; finalisation's bar
        # is lower, because applying there costs a fix round, not a revision session.
        self.assertIn("### The apply bar", self.triage)
        self.assertIn("- **Resolver finalisation** — the entry is in this PR's scope", self.triage)
        self.assertIn("- **Evaluator** — the entry meets", self.triage)
        # PR #71 review: the evaluator's bar lives once, in the shared file; the reference points at it and
        # keeps only what is the evaluator's own — the resolver-miss naming and the tiering diagnostic.
        self.assertIn("the evaluator's rule in that file's \"The apply bar\"", self.reference)
        self.assertNotIn("Applying here costs a whole resolver session", self.reference)
        self.assertIn("When most `open` entries reaching this step meet the criteria, the resolver's in-loop "
                      "defect/polish line is misplaced", self.reference)
        # `file` still files after the merge, whoever recorded it.
        self.assertIn("Filed **after the merge**", self.triage)

    def test_a_premise_false_drop_is_rechecked_at_head(self):
        # PR #71 review: the docs said the evaluator re-checks every decided entry, but a `drop` the code's
        # author proposed at finalisation (`premise false at head`) was never looked at again.
        self.assertIn("Next, every `drop` whose note leads `premise false at head`", self.reference)
        self.assertIn("re-propose the entry at §2, marked `premise disputed: <what holds>`", self.reference)
        self.assertIn("a re-proposed drop says `premise disputed: <what holds>`", self.reference)
        self.assertIn("a `premise false` drop whose claim it finds holds at head (`premise disputed`)", self.triage)
        for path in (REPO_ROOT / "skills" / "_shared" / "polish-ledger.md", REPO_ROOT / "CLAUDE.md",
                     REPO_ROOT / "docs" / "architecture.md"):
            text = " ".join(path.read_text(encoding="utf-8").split())
            self.assertNotIn("re-checks every decided entry", text, path.name)
            self.assertIn("`premise false` `drop`", text, path.name)

    def test_no_positional_cross_references(self):
        # CLAUDE.md "Stable §-anchors over positional cross-references".
        for text in (self.reference, self.triage):
            self.assertNotRegex(text, r"\((?:above|below)\)|`[^`]+` (?:above|below)\b")

    def test_dispositions_are_written_once_after_the_answer(self):
        self.assertIn("gh_persist.py edit-pr-body", self.reference)
        self.assertIn("the ledger never records a decision the operator overrode", self.reference)

    def test_the_route_depends_on_whether_the_plan_changes(self):
        self.assertIn("**`/ctrl-freaq:planner revise #<issue>`**", self.reference)
        self.assertIn("**`/ctrl-freaq:resolver #<issue>`**", self.reference)
        rubric = re.sub(
            r"\s+", " ", (SKILL_DIR / "references" / "handoff-renderings.md").read_text(encoding="utf-8")
        )
        self.assertIn("Operator-confirmed polish `apply` (S5.5)", rubric)
        self.assertIn("/ctrl-freaq:planner revise #142", rubric)

    def test_the_disposition_write_dry_runs_through_edit_pr_body(self):
        proc, env = _run_persist(
            ["edit-pr-body", "octo/widgets", "287", "@BODY@", "--dry-run"],
            body_text="Fixes #142\n\n## Polish\n- P1.1 · file — x — a.py / f — later\n",
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertEqual(env.get("op"), "edit-pr-body")
        self.assertIn("pr edit", env["would_run"])

    def test_residual_filing_folds_in_ledger_file_entries(self):
        for name in ("standard.md", "story.md", "epic-integration.md"):
            text = re.sub(r"\s+", " ", (PLAYBOOKS_DIR / name).read_text(encoding="utf-8"))
            self.assertIn("`file`", text, "%s must file the ledger's `file` entries" % name)


class EpicResidueTests(unittest.TestCase):
    """4.37.0: the epic-integration verdict reads what the epic's merged story PRs deferred from
    `facts.epic.residue` (prep reads the story PR bodies), and a deferral that maps to the epic's DoD
    re-routes to the slicer — the only way work reaches the epic branch, and the only edge writer."""

    def setUp(self):
        self.epic = re.sub(
            r"\s+", " ", (PLAYBOOKS_DIR / "epic-integration.md").read_text(encoding="utf-8")
        )

    def test_the_route_reads_the_residue_fact_never_the_story_prs(self):
        self.assertIn("`facts.epic.residue`", self.epic)
        self.assertIn("never fetch a story PR to find them", self.epic)
        for key in ("open_follow_ups", "file_polish", "undecided_polish", "story_prs_path"):
            self.assertIn("`%s`" % key, self.epic, key)
        self.assertIn("`EPIC_RESIDUE_UNAVAILABLE`", self.epic)

    def test_unlinked_entries_are_re_checked_at_head_so_a_shipped_fix_never_re_blocks(self):
        # Review of #79: a `file` entry adopted as a story and shipped kept mapping to the DoD and
        # soft-rejected every integration run. Linked entries resolve through their issue; unlinked
        # ones are re-checked at head.
        self.assertIn("one whose claim no longer holds at head is resolved", self.epic)
        self.assertIn("A ledger entry the issue `covers` is judged through it, once", self.epic)
        self.assertIn("follow-ups-section.md", self.epic)
        self.assertNotIn("handoff below", self.epic)

    def test_the_writers_render_the_shared_follow_ups_contract(self):
        shared = REPO_ROOT / "skills" / "_shared" / "follow-ups-section.md"
        self.assertTrue(shared.is_file())
        for path in (
            PLAYBOOKS_DIR / "standard.md",
            REPO_ROOT / "skills" / "resolver" / "references" / "follow-up-tracking.md",
        ):
            self.assertIn("follow-ups-section.md", path.read_text(encoding="utf-8"), path.name)
        for name in ("standard.md", "story.md", "epic-integration.md"):
            text = (PLAYBOOKS_DIR / name).read_text(encoding="utf-8")
            self.assertIn("`Filed:`", text, name)
            self.assertNotIn("*Filed* entries", text, name)

    def test_story_ledgers_are_judged_not_re_asked(self):
        self.assertIn("S5.5 adjudicates this PR's own ledger only", self.epic)
        self.assertIn("and `drop` entries were decided at their story's merge: context, never a block", self.epic)

    def test_a_mapped_deferral_re_routes_to_the_slicer(self):
        self.assertIn("`/ctrl-freaq:slicer #<epic>`", self.epic)
        rubric = (SKILL_DIR / "references" / "handoff-renderings.md").read_text(encoding="utf-8")
        self.assertIn("**Re-route → `/ctrl-freaq:slicer #<epic> adopt #<issue>`**", rubric)
        shared = (REPO_ROOT / "skills" / "_shared" / "handoff-format.md").read_text(encoding="utf-8")
        self.assertIn("- evaluator → slicer (an epic-integration soft-reject on a story's deferral", shared)

    def test_residual_filing_weaves_into_the_body_on_every_route(self):
        # A comment is invisible to the residue scan, which reads PR bodies only.
        for name in ("standard.md", "story.md", "epic-integration.md"):
            text = re.sub(r"\s+", " ", (PLAYBOOKS_DIR / name).read_text(encoding="utf-8"))
            self.assertIn("`## Follow-ups`", text, name)
            self.assertNotIn("post the URLs as a brief PR comment", text, name)


class FollowUpBatchTests(unittest.TestCase):
    """The residual-filing step spawns its sub-agents concurrently — the items are independent, and
    serial spawning costs the drafter's full round-trip each in series."""

    def test_standard_route_spawns_the_follow_up_batch_in_one_message(self):
        standard = re.sub(
            r"\s+", " ", (PLAYBOOKS_DIR / "standard.md").read_text(encoding="utf-8").replace("**", "")
        )
        self.assertIn("spawned together in one message", standard)


class ArtifactRenderingByteCompatTests(unittest.TestCase):
    """The artifact renderings this skill writes must diff clean against the S1-captured v1 examples
    (S7 DoD box 2). Parses the fenced template block out of each reference and the matching example
    and asserts byte-equality of the template body."""

    EXAMPLES_DIR = REPO_ROOT / "docs" / "specs" / "examples"
    REFERENCES_DIR = SKILL_DIR / "references"

    @staticmethod
    def _fenced_blocks(path, fence):
        text = path.read_text(encoding="utf-8")
        blocks, cur, inb = [], [], False
        for line in text.splitlines():
            if line.strip() == fence:
                if inb:
                    blocks.append("\n".join(cur))
                    cur = []
                    inb = False
                else:
                    inb = True
                continue
            if inb:
                cur.append(line)
        return blocks

    def test_health_cache_template_byte_compatible(self):
        mine = self._fenced_blocks(self.REFERENCES_DIR / "health-cache-comment.md", "````")[0]
        example = self._fenced_blocks(self.EXAMPLES_DIR / "pr-evaluator-health-cache.md", "````")[0]
        self.assertEqual(mine, example, "health-cache rendering diverges from the S1 example")

    def test_delivery_log_template_byte_compatible(self):
        """#41: the log is now a SET of per-story comments plus a legacy tier, so this reference
        carries TWO fences. Both are pinned, and both are selected by PREDICATE rather than by index
        — an index-based pin silently starts comparing the wrong fence the moment the document is
        reordered, and the tempting "fix" is then to reorder the document back. Same technique as
        `test_handoff_standard_terminal_byte_compatible` below.
        """
        mine = self._fenced_blocks(self.REFERENCES_DIR / "epic-delivery-log.md", "```")

        per_story = next((b for b in mine if ":v2:story:" in b), None)
        self.assertIsNotNone(per_story, "the per-story entry template must be present")
        example = self._fenced_blocks(
            self.EXAMPLES_DIR / "epic-delivery-log-per-story.md", "```"
        )[0]
        self.assertEqual(
            per_story, example, "per-story delivery-log rendering diverges from its example"
        )

        # The legacy tier is read forever with no backfill, so its rendering stays pinned to the
        # S1 example that defined it — that file is the historical record and is never edited.
        legacy = next((b for b in mine if b.startswith("<!-- epic-delivery-log:v1 -->")), None)
        self.assertIsNotNone(legacy, "the legacy tier's template must remain documented")
        legacy_example = self._fenced_blocks(self.EXAMPLES_DIR / "epic-delivery-log.md", "```")[0]
        self.assertEqual(
            legacy, legacy_example, "legacy delivery-log rendering diverges from the S1 example"
        )

    def test_handoff_standard_terminal_byte_compatible(self):
        # v3: pinned against handoff-evaluator-v3.md (the operator-owned-workspace rendering,
        # which supersedes the S1 capture; that file stays unedited as the v2 historical record).
        example = self._fenced_blocks(self.EXAMPLES_DIR / "handoff-evaluator-v3.md", "```")[0]
        mine_blocks = self._fenced_blocks(self.REFERENCES_DIR / "handoff-renderings.md", "```")
        match = next(
            (b for b in mine_blocks if b.startswith("## Handoff") and "Add CSV export (#142) · merged" in b),
            None,
        )
        self.assertIsNotNone(match, "the standard-terminal handoff shape must be present")
        self.assertEqual(
            match, rename_namespace(example), "standard-terminal handoff diverges from the S1 example"
        )


class WorkspaceModelV3Tests(unittest.TestCase):
    """v3 workspace-model pins: no cleanup fence removes the worktree (the evaluator runs inside
    it), and the terminal/cleanup language hands the operator workspace-close."""

    def test_no_remove_work_invocation_anywhere(self):
        skill_dir = REPO_ROOT / "skills" / "evaluator"
        for path in sorted(skill_dir.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(
                "remove --work", text,
                "%s still invokes worktree removal — that is workspace-close's, exclusively"
                % path.name,
            )

    def test_terminal_and_cleanup_language_hand_off_workspace_close(self):
        renderings = (REPO_ROOT / "skills" / "evaluator" / "references" / "handoff-renderings.md").read_text(encoding="utf-8")
        self.assertIn("worktree retained — release with workspace-close", renderings)
        self.assertIn("/ctrl-freaq:workspace-close", renderings)

    def test_router_names_workspace_mismatch(self):
        router = (REPO_ROOT / "skills" / "evaluator" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("WORKSPACE_MISMATCH", router)


def _fenced_lines(text):
    """Every line inside a ``` fence (a handoff's indented next-action block sits inside one)."""
    lines, inside = [], False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            inside = not inside
            continue
        if inside:
            lines.append(line)
    return lines


def _between(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i + len(start))]


class MergeGuardTests(unittest.TestCase):
    """#93: the merge lands only the commit it gated, against the base it lands on. The offline
    suite runs no `gh pr merge`, so the prompt half is pinned here and the fact half in
    tests/test_prep_evaluator.py."""

    SPINE = PLAYBOOKS_DIR / "evaluate-spine.md"
    RENDERINGS = SKILL_DIR / "references" / "handoff-renderings.md"
    HANDOFF_FORMAT = REPO_ROOT / "skills" / "_shared" / "handoff-format.md"

    def test_every_fenced_gh_pr_merge_is_pinned_to_the_gated_head(self):
        # A scan, so a third merge form added later cannot miss the pin.
        found = 0
        merger = REPO_ROOT / "skills" / "merger"
        for path in [*SKILL_DIR.rglob("*.md"), *merger.rglob("*.md")]:
            for line in _fenced_lines(path.read_text(encoding="utf-8")):
                if re.search(r"\bgh\s+pr\s+merge\b", line):
                    found += 1
                    self.assertIn(
                        "--match-head-commit", line,
                        "unpinned gh pr merge in %s: %r" % (path.relative_to(REPO_ROOT), line),
                    )
        self.assertGreaterEqual(found, 6)  # the spine's two forms, the BLOCKED rendering and the merger's three

    def test_s7_merge_refreshes_with_the_gated_head_and_reads_the_guard(self):
        merge = _between(self.SPINE.read_text(encoding="utf-8"), "**S7-merge**", "**S7-skip**")
        self.assertIn("--gated-head", merge)
        self.assertIn("merge_guard.skip_reason", merge)
        self.assertIn("on the `ask` path too", merge)
        self.assertIn("or the operator deferred the merge", " ".join(merge.split()))
        # The non-zero-exit recovery reads the fact, never gh's stderr.
        self.assertIn("merge_guard.head_moved", merge)
        # A thread dismissal recorded this run is checked by script before the merge (#145 cold read).
        self.assertIn("`dismissed` entry's `thread.confirmed` is not `true`", " ".join(merge.split()))

    def test_a_guard_reason_outranks_blocked_and_a_deferred_merge(self):
        # The audit override on #93: a BLOCKED or deferred merge must not reach the print-a-merge
        # shape while the guard holds, or a head missing the base tip gets a merge command.
        spine = self.SPINE.read_text(encoding="utf-8")
        gate = _between(spine, "**S7-gate**", "**S7-merge**")
        self.assertIn("--refresh --gated-head", gate)
        self.assertIn("`merge_guard.skip_reason` outranks `deferred`", gate)
        # The deferred path reads a fresh guard at S7-merge's refresh, not step 1's stale one.
        self.assertIn('Approve, or the "Other" deferred-merge → S7-merge', gate)
        self.assertIn("named, never `deferred`", gate)
        # A guard skip found before the post posts no review — no card, no APPROVE on a head
        # nobody gated (the plan's "A guard skip found before S7-post posts no review").
        self.assertIn("`merge_guard.skip_reason` set → S7-skip now, with no card and no review post", gate)
        skip = _between(spine, "**S7-skip**", "## Return to the routed playbook")
        order = [skip.index(token) for token in (
            "merge_guard.skip_reason", "`head-moved`", "`base-moved`", "`DIRTY`", "`BLOCKED`",
            "`deferred`",
        )]
        self.assertEqual(order, sorted(order), "S7-skip must rank the guard ahead of the rest")
        self.assertIn("print **no** `gh pr merge`", skip)
        # The route is the routed playbook's (epic-integration splits it), never the spine's.
        self.assertNotIn("re-gate route", skip)

    def test_a_head_moved_during_the_ci_wait_is_skipped_not_re_gated(self):
        # #258: the CI wait overlaps the evaluation, so the head check moved with it, to the CI join.
        ci = _between(self.SPINE.read_text(encoding="utf-8"), "**S3.2 CI class.**", "**S3.3")
        self.assertNotIn("re-enter S3.1", ci)
        for token in ("--gated-head", "head-moved", "ci-overlap.md"):
            self.assertIn(token, ci)
        ref = (SKILL_DIR / "references" / "ci-overlap.md").read_text(encoding="utf-8")
        join = " ".join(_between(ref, "## §4 The CI join", "## §5 Which writes wait").split())
        self.assertNotIn("re-enter S3.1", join)
        self.assertIn("`prep_evaluator.py --refresh --gated-head <gated head>`", join)
        # head-moved is checked before base-moved, as S7-skip ranks them, and gives no verdict.
        self.assertLess(join.index("**`head-moved`**"), join.index("**`base-moved`**"))
        self.assertIn("Stop at S7-skip as `head-moved`, with no verdict, and discard the evaluation", join)

    def test_the_closed_set_grows_by_the_two_guard_reasons(self):
        text = self.HANDOFF_FORMAT.read_text(encoding="utf-8")
        merge_row = next(line for line in text.splitlines() if line.startswith("| PR `merge` |"))
        for reason in ("head-moved", "base-moved", "DIRTY", "BLOCKED", "deferred", "verdict"):
            self.assertIn("`skipped (%s)`" % reason, merge_row)
        re_routes = text[text.index("## Re-routes"):]
        self.assertIn("- evaluator → evaluator (a re-gate", re_routes)

    def test_the_rubric_re_gate_row_names_every_reason_and_a_workspace(self):
        text = self.RENDERINGS.read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if "**Re-gate → `/ctrl-freaq:evaluator" in line)
        for token in ("`DIRTY`", "`head-moved`", "`base-moved`", "`Workspace:`"):
            self.assertIn(token, row)
        self.assertIn("never a `gh pr merge`", row)

    def test_the_head_moved_fence_moves_the_branch_instead_of_fast_forwarding(self):
        # P1.1: a head moved by a force push (a rebase, or the epic drift rectification's) is no
        # fast-forward of the worktree's branch, so `merge --ff-only` failed with no next step.
        row = next(line for line in self.RENDERINGS.read_text(encoding="utf-8").splitlines()
                   if "**Re-gate → `/ctrl-freaq:evaluator" in line)
        self.assertIn("git -C <workspace-path> reset --keep origin/<branch>", row)
        self.assertNotIn("--ff-only", row)
        text = self.HANDOFF_FORMAT.read_text(encoding="utf-8")
        entry = next(line for line in text[text.index("## Re-routes"):].splitlines()
                     if line.startswith("- evaluator → evaluator (a re-gate"))
        self.assertIn("reset --keep", entry)
        self.assertNotIn("fast-forwarded", entry)

    def test_the_worked_re_gate_fence_re_runs_the_evaluator_and_prints_no_merge(self):
        text = self.RENDERINGS.read_text(encoding="utf-8")
        fences = text.split("```")[1::2]  # the odd segments are the fence interiors
        block = next(b for b in fences if "## Handoff" in b and "skipped (base-moved)" in b)
        self.assertIn("/ctrl-freaq:evaluator #", block)
        self.assertNotIn("gh pr merge", block)
        self.assertIn("**Workspace:**", block)

    def test_s7_skip_reaches_base_moved_on_a_standard_or_story_pr_only_in_the_four_cases(self):
        # #255: the evaluator brings a moved base in itself, so `base-moved` ends a standard or story
        # PR's session only where base-update.md §2 says.
        skip = " ".join(_between(self.SPINE.read_text(encoding="utf-8"), "**S7-skip**",
                                 "## Return to the routed playbook").split())
        self.assertIn("on a standard or story PR `base-moved` reaches here only in", skip)
        self.assertIn("§2's four cases", skip)
        row = next(line for line in self.RENDERINGS.read_text(encoding="utf-8").splitlines()
                   if "**Re-gate → `/ctrl-freaq:evaluator" in line and "`head-moved`" in line)
        self.assertIn("only in that file's §2 four cases", row)
        self.assertIn("a base update that conflicts ends on `DIRTY`", row)


class DefaultBranchSplitTests(unittest.TestCase):
    """#287: the evaluator merges no PR into the default branch. `facts.merged_by` says who does; for `merger` the
    session ends at the posted verdict with the merger's command, and the story route keeps its merge."""

    SPINE = PLAYBOOKS_DIR / "evaluate-spine.md"
    REFS = SKILL_DIR / "references"
    SHARED = REPO_ROOT / "skills" / "_shared"

    @staticmethod
    def _flat(path):
        return " ".join(path.read_text(encoding="utf-8").split())

    def setUp(self):
        self.spine = self._flat(self.SPINE)

    def test_s7_ends_at_the_posted_verdict_for_a_merger_pr(self):
        policy = self.spine[self.spine.index("## S7 — Merge-approval gate"):self.spine.index("**S7-gate**")]
        self.assertIn("**Who merges** is `facts.merged_by`", policy)
        self.assertIn("this session merges nothing and ends at the posted verdict, **S7-queued**; S7-merge does not run",
                      policy)
        queued = _between(self.spine, "**S7-queued** (APPROVE", "**S7-merge** (APPROVE")
        self.assertIn("no merge, no post-merge action, no cleanup", queued)
        self.assertIn("`/ctrl-freaq:merger #<PR>` with `merge: queued`", queued)
        self.assertIn("`merge: skipped (no-record)`, back to the evaluator", queued)
        self.assertNotIn("gh pr merge", queued)
        self.assertIn("**S7-merge** (APPROVE, `facts.merged_by` `evaluator`)", self.spine)
        gate = _between(self.spine, "4. **Route:**", "**S7-queued**")
        self.assertLess(gate.index("`facts.merged_by` `merger` and an Approve → S7-queued"), gate.index("→ S7-merge"))

    def test_an_approval_is_written_only_over_a_fresh_read_under_either_policy(self):
        # Review of phase 4: with S7-merge gone, nothing re-read the head after the opening under `auto`, or after
        # the card under `ask`, before the record queued the PR.
        queued = _between(self.spine, "**S7-queued** (APPROVE", "**S7-merge** (APPROVE")
        self.assertIn("under either policy", queued)
        order = [queued.index(token) for token in (
            "`--refresh --gated-head <gated head>`", "1. **Unread:** a refresh that failed", "2. **Not open:**",
            "3. **Draft:** `facts.pr.isDraft`", "4. **What the merger could only send back**", "5. **Unsettled evidence:**",
            "`thread.confirmed` is not `true`", "a `/code-review` run that found issues",
            "6. **A request for changes nobody was asked about:**", "7. **None of these:**", "Then write the verdict record", "then S7-post")]
        self.assertEqual(order, sorted(order))
        self.assertIn("a refresh that failed is a stop, never an approval", queued)
        # Every stop posts no review, whatever the operator answered, and each has its row.
        self.assertIn("the handoff carries `review: not run` and names an **Approve** it did not act on", queued)
        rows = (self.REFS / "handoff-renderings.md").read_text(encoding="utf-8").splitlines()
        for opening in ("| Would approve, and the merger merges it, but the last check",
                        "| The merger merges it, but the PR was merged or closed"):
            row = next(line for line in rows if line.startswith(opening))
            self.assertIn("`review: not run`, `merge: not run`", row)
        self.assertTrue(any("`DIRTY` at S7-gate step 1 or S7-queued |" in line for line in rows))
        timing = _between(self.spine, "**Post timing.**", "**S7-post**")
        self.assertIn("on a PR the merger merges, S7-queued, which posts it", timing)
        self.assertIn("S7-skip only for a stop found before the approval is written", self.spine)

    def test_a_pr_the_merger_could_only_send_back_is_never_approved(self):
        gate = _between(self.spine, "**S7-gate**", "2. **Ask**")
        self.assertIn("S7-queued's stops 1–5 apply here first, in that order and by the same routes", gate)
        queued = _between(self.spine, "**S7-queued** (APPROVE", "**S7-merge** (APPROVE")
        self.assertIn("on a standard PR `DIRTY`, or a `base-moved` when its record would hold `Inputs: none`", queued)
        # A conflict means the base moved too: the skip names the conflict, not the base the merger would bring in.
        self.assertIn("passed over on a standard PR the merger merges unless its record would hold `Inputs: none`",
                      self.spine)
        # A standing request for changes is asked about under either policy, never queued in silence.
        self.assertIn("so does a `facts.pr.reviewDecision` of `CHANGES_REQUESTED`, which the merger never merges over",
                      self.spine)
        self.assertIn("If that void fails too, the older APPROVE still counts", self._flat(self.REFS / "base-update.md"))
        when = _between(self._flat(self.REFS / "base-update.md"), "## §1 When", "## §2 The update")
        self.assertIn("stops at S7 as `base-moved`, before its approval", when)
        entry = next(line for line in (self.SHARED / "handoff-format.md").read_text(encoding="utf-8").splitlines()
                     if line.startswith("- evaluator → evaluator (a re-gate"))
        self.assertIn("when its verdict record would hold `Inputs: none`", entry)
        self.assertIn("post no fallback: it would hold `Inputs: none`", self._flat(self.REFS / "base-update.md"))
        # Red CI the operator overrides is approvable, but the merger refuses it: the card and the handoff say so.
        discrepancy = _between(self.spine, "**Trust local gate**", "**Treat as red**")
        self.assertIn("the merger merges only on green CI", discrepancy)
        row = next(line for line in (self.REFS / "handoff-renderings.md").read_text(encoding="utf-8").splitlines()
                   if line.startswith("| Approved, and the merger merges it"))
        self.assertIn("CI still red under a trusted local gate", row)

    def test_the_default_branch_routes_hold_no_merge_or_post_merge_action(self):
        epic_raw = (PLAYBOOKS_DIR / "epic-integration.md").read_text(encoding="utf-8")
        self.assertNotIn("```", epic_raw)
        self.assertNotIn("## After the merge", epic_raw)
        self.assertNotIn("rm -rf", epic_raw)
        self.assertIn("This route has no post-merge action.", self._flat(PLAYBOOKS_DIR / "epic-integration.md"))
        standard = self._flat(PLAYBOOKS_DIR / "standard.md")
        head = standard[:standard.index("## After the merge")]
        self.assertIn("run **only after S7-merge actually merged**, which only a `facts.merged_by` `evaluator` PR reaches",
                      head)
        self.assertIn("S7-queued included, skip to the handoff", head)
        # Both name the reference that runs them now.
        for name in ("standard.md", "epic-integration.md"):
            self.assertIn("../../merger/references/post-merge.md", self._flat(PLAYBOOKS_DIR / name), name)

    def test_the_story_route_keeps_its_merge_and_post_merge_actions(self):
        story = self._flat(PLAYBOOKS_DIR / "story.md")
        for token in ("**only after S7-merge actually merged**", "## Action 1", "## Action 2", "## Action 3",
                      "## Residual follow-ups + cleanup"):
            self.assertIn(token, story)
        self.assertNotIn("merger", story)

    def test_one_plain_approve_and_the_epic_stops_before_the_card(self):
        for path in SKILL_DIR.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("Approve (merge commit", text, path.name)
            self.assertNotIn("Approve (squash)", text, path.name)
        gate = _between(self.spine, "**S7-gate**", "2. **Ask**")
        self.assertIn("on the epic-integration PR `base-moved` or `mergeStateStatus` `DIRTY`",
                      _between(self.spine, "**S7-queued** (APPROVE", "**S7-merge** (APPROVE"))
        self.assertIn("one the merger merges goes on to the card, since the merger brings the base in", gate)
        row = next(line for line in (self.REFS / "handoff-renderings.md").read_text(encoding="utf-8").splitlines()
                   if line.startswith("| Epic-integration PR, would approve"))
        self.assertIn("`review: not run`", row)

    def test_the_base_update_check_points_follow_merged_by(self):
        ref = self._flat(self.REFS / "base-update.md")
        when = _between(ref, "## §1 When", "## §2 The update")
        self.assertIn("all four when `facts.merged_by` is `evaluator`, only the first when it is `merger`", when)
        self.assertIn("a `base-moved` read at the second or third point changes nothing", when)
        self.assertIn("except on a PR the merger merges, which goes on at the head it has", when)
        join = _between(self._flat(self.REFS / "ci-overlap.md"), "3. **`base-moved`**", "4. **Still `pending`**")
        self.assertIn("on a standard PR the merger merges, go on to step 4", join)
        self.assertIn("a standard or story PR this session merges (`facts.merged_by` `evaluator`) takes "
                      "`ci-overlap.md` §4 step 3 (any other PR goes on to its step 4)", self.spine)

    def test_the_merger_carries_a_verdict_with_no_fresh_security_pass(self):
        ref = self._flat(self.REFS / "base-update.md")
        carry = _between(ref, "**The merger carries a verdict too**", "A carried verdict is the record's APPROVE")
        self.assertIn("It runs no security pass, whatever `facts.carry_forward.security_skip` says", carry)

    def test_residual_findings_go_over_as_to_file_lines(self):
        polish = _between(self.spine, "## S5.5 — Polish ledger", "## S6 — Merge strategy")
        self.assertIn("**`To file:` lines** (`facts.merged_by` `merger`, on a verdict still APPROVE", polish)
        self.assertIn("a `## Polish` `file` entry gets none, since the merger reads the ledger", polish)
        self.assertIn("removed when it no longer holds at head", polish)
        self.assertIn("and per `Note:` line that warrants an issue, that nothing filed and no `To file:` line already "
                      "records", polish)
        contract = self._flat(self.SHARED / "follow-ups-section.md")
        self.assertIn("An evaluation that approves again re-checks the `To file:` lines an earlier approval left",
                      contract)
        # An epic branch's story route reads none, and the contract says so rather than promising a filer.
        self.assertIn("Retargeted onto an epic branch it is a story PR, whose route reads no `To file:` line: nothing files "
                      "them", contract)

    def test_an_evaluators_own_merge_is_never_into_the_default_branch(self):
        text = self._flat(self.SHARED / "handoff-format.md")
        ending = _between(text, "## Terminal endings", "Terminal endings exist on:")
        self.assertNotIn("merged into main", ending)
        self.assertNotIn("auto-close", ending)
        self.assertIn("The issue stays open until `<base>` reaches the default branch", ending)
        self.assertIn("After `squash →` / `merge →` it is never the default branch", text)

    def test_the_closed_set_and_the_routes_name_the_merger(self):
        text = (self.SHARED / "handoff-format.md").read_text(encoding="utf-8")
        merge_row = next(line for line in text.splitlines() if line.startswith("| PR `merge` |"))
        self.assertIn("`queued`", merge_row)
        self.assertIn("`skipped (no-record)`", merge_row)
        flat = " ".join(text.split())
        self.assertIn("is **not** terminal at the evaluator: it goes forward to the `merger`", flat)
        self.assertIn("evaluator → merger (the project root, where the merger runs)", flat)
        renderings = (self.REFS / "handoff-renderings.md").read_text(encoding="utf-8")
        block = next(b for b in renderings.split("```")[1::2] if "merge: queued" in b)
        self.assertIn("    /ctrl-freaq:merger #287", block)
        self.assertNotIn("**Cleanup:**", block)
        self.assertNotIn("gh pr merge", block)
        # No worked shape prints a merge command, or a base-moved skip past the opening, for a default-branch PR.
        for shape in renderings.split("```")[1::2]:
            if "gh pr merge" in shape or "skipped (base-moved)" in shape:
                self.assertNotIn("base main", shape)

    def test_a_refresh_never_answers_for_what_only_a_full_prep_reads(self):
        # Review of phase 4: the record and the void now follow a `--refresh`, which reports `carry_forward` and `rigor`
        # null. Read as answers, they write an uncarriable approval, or leave an older approval standing.
        router = self._flat(ROUTER)
        rule = _between(router, "**A refresh reads GitHub, never the checkout.**", "Every other fact is the newest")
        for fact in ("rigor", "carry_forward", "config", "workspace", "grounding_docs", "catalogue_check", "design.block",
                     "design.fidelity", "epic", "root.path"):
            self.assertIn("`%s`" % fact, rule)
        record = _between(self._flat(self.REFS / "base-update.md"), "## §5 The verdict record", "## §6 What the summary")
        self.assertIn("value in this section and §6 is the latest full prep's**", record)
        self.assertIn('never "no counted record"', record)
        # A record this session posted replaced the one the full prep reported, so the receipt's id comes first.
        self.assertIn("is the post receipt's `comment_id` when this session posted a record since its latest full prep, "
                      "else `facts.carry_forward.record.comment_id`", record)
        self.assertIn("both the latest full prep's (SKILL.md §1)", self._flat(self.REFS / "handoff-renderings.md"))

    def test_the_router_names_the_fact_and_the_merger(self):
        router = self._flat(ROUTER)
        self.assertIn("`merged_by` (#287: which skill merges this PR", router)
        self.assertIn("`merger`, `workspace-close`", router)


class BaseUpdateTests(unittest.TestCase):
    """#255 phase 3: the evaluator brings a moved base into a standard or story PR itself
    (`workspace.py sync-base`), re-gates the new head with a full prep, and carries its verdict forward
    when `facts.carry_forward.holds`. The procedure lives in references/base-update.md; the spine and the
    router only point at it."""

    REF = SKILL_DIR / "references" / "base-update.md"
    SPINE = PLAYBOOKS_DIR / "evaluate-spine.md"
    RENDERINGS = SKILL_DIR / "references" / "handoff-renderings.md"

    def setUp(self):
        self.raw = self.REF.read_text(encoding="utf-8")
        self.ref = " ".join(self.raw.split())
        self.spine = " ".join(self.SPINE.read_text(encoding="utf-8").split())

    def _section(self, start, end):
        return " ".join(_between(self.raw, start, end).split())

    def test_the_four_check_points_and_only_standard_or_story_prs(self):
        when = self._section("## §1 When", "## §2 The update")
        for point in ("**The opening prep**", "before S3.1, so a health-cache hit never skips the check",
                      "**The S3.2 refresh**", "**The S7-gate step 1 refresh.**", "**The S7-merge pre-merge refresh.**"):
            self.assertIn(point, when)
        self.assertIn("**standard or story PR**", when)
        self.assertIn("The **epic-integration PR never runs `sync-base`**", when)
        # The spine points at it from every check point.
        s3 = self.spine[self.spine.index("## S3 — Health gate"):self.spine.index("**S3.1 Cache hit.**")]
        self.assertIn("base-update.md", s3)
        for start, end in (("**S3.2 CI class.**", "**S3.3"), ("**S7-gate**", "**S7-merge**"),
                           ("**S7-merge**", "**S7-skip**")):
            self.assertIn("base-update.md", self.spine[self.spine.index(start):self.spine.index(end)], start)
        # An update at S7-merge never merges the new, ungated head in the same pass (#255 R3.2).
        merge = self.spine[self.spine.index("**S7-merge**"):self.spine.index("**S7-skip**")]
        self.assertIn("updates the base and goes on from S3 at the new head, never merging in this pass", merge)
        # A skip at the opening point posted no review and ran no health gate (#255 R3.3).
        row = next(line for line in self.RENDERINGS.read_text(encoding="utf-8").splitlines()
                   if "**Re-gate → `/ctrl-freaq:evaluator" in line and "`head-moved`" in line)
        self.assertIn("(the opening prep's base update, S3.2's CI join, S7-gate step 1 or S7-queued) carries `review: not run`",
                      row)
        self.assertIn("one found at the opening prep or S3.2 also `health: not run`", row)
        # #258: the S3.2 check point is the CI join's refresh.
        self.assertIn("**The S3.2 refresh** at the CI join after the watch returns", when)

    def test_the_bound_is_three_and_every_run_counts(self):
        when = self._section("## §1 When", "## §2 The update")
        self.assertIn("`BASE_UPDATE_BOUND` = 3 `sync-base` runs per session", when)
        self.assertIn("Every run counts, whatever its outcome", when)
        self.assertIn("after the third run takes today's S7-skip `base-moved` and the re-gate handoff", when)

    def test_the_update_call_merges_the_prs_own_base(self):
        fences = [b for b in self.raw.split("```")[1::2] if "sync-base" in b]
        self.assertEqual(len(fences), 1)
        call = " ".join(fences[0].split())
        self.assertIn('--work "<facts.pr.headRefName>" --base "<facts.pr.baseRefName>"', call)

    def test_each_outcome_routes_by_kind(self):
        update = self._section("## §2 The update", "## §3 The full prep")
        self.assertIn("| `merged` and `pushed` | §3", update)
        # A no-op update re-reads the guard rather than falling into a `base-moved` skip (#255 R3.6).
        self.assertIn("still `base-moved` → run the update again, each run counting toward the bound", update)
        # A `behind` refusal means the PR head moved: the head-moved route, never a re-run (#255 R3.11).
        self.assertIn("A `relation` of `behind` means the PR head moved remotely: today's `head-moved` route", update)
        # The rejected-push row keys on the field only that outcome sets (#255 R3.12).
        self.assertIn("| `push_error` set (the push was rejected;", update)
        self.assertIn("Today's `DIRTY` route", update)
        # #258: at the S3.2 join the evaluation already overlapped the CI wait and may have written.
        self.assertIn("At the opening point this ends the session before any evaluation runs; at the S3.2 join, "
                      "after the evaluation that overlapped the CI wait, whose writes `Why:` names", update)
        # The AMBIGUOUS-card exit.
        self.assertIn("`AMBIGUOUS`", update)
        self.assertIn("**leave the base as it is**", update)
        self.assertIn("ends the session on the re-gate handoff, `merge: skipped (base-moved)`", update)
        # A rejected push is routed by whether the refresh reads head-moved.
        self.assertIn("`merge_guard.head_moved` → today's `head-moved` route", update)
        self.assertIn("The head did not move", update)
        self.assertIn("`push_error` quoted in `Why:`", update)
        # Every hard exit: no retry, the re-gate handoff.
        self.assertIn("A **hard exit**", update)
        self.assertIn("stop without retrying, and end on the re-gate handoff, `merge: skipped (base-moved)`", update)
        self.assertIn("exactly **four cases**", update)

    def test_the_re_prep_is_a_full_run_at_the_new_head(self):
        re_prep = self._section("## §3 The full prep", "## §4 Carry-forward")
        fence = next(b for b in self.raw.split("```")[1::2] if "prep_evaluator.py" in b)
        self.assertNotIn("--refresh", fence)
        self.assertNotIn("--gated-head", fence)
        self.assertIn("--after-push <sync_base.after>", fence)
        self.assertIn("[--expect-ci]", fence)
        self.assertIn("never `--refresh`", re_prep)
        self.assertIn("only when the head before the update had CI — the pre-update `facts.ci.class` was not `none`",
                      re_prep)
        self.assertIn("A repo with no CI passes it never, and still reaches the local gate", re_prep)
        self.assertIn("Its `pr.headRefOid` is the **gated head**", re_prep)
        self.assertIn("re-run the same full prep once", re_prep)
        # The spine's S3.2 pointer keeps the condition (#255 R3.4).
        ci = self.spine[self.spine.index("**S3.2 CI class.**"):self.spine.index("**S3.3")]
        self.assertIn("carries `--expect-ci` when the pre-update `facts.ci.class` was not `none`", ci)

    def test_three_ci_not_registered_reads_end_on_a_merge_not_run_re_gate(self):
        re_prep = self._section("## §3 The full prep", "## §4 Carry-forward")
        self.assertIn("After **three consecutive** `CI_NOT_REGISTERED` reads", re_prep)
        self.assertIn("the full prep's own `--expect-ci` read counting as the first", re_prep)
        self.assertIn("`merge: not run`", re_prep)
        row = next(line for line in self.RENDERINGS.read_text(encoding="utf-8").splitlines()
                   if "three consecutive `CI_NOT_REGISTERED` reads" in line)
        self.assertIn("**Re-gate → `/ctrl-freaq:evaluator #<PR>`**", row)
        self.assertIn("`health: not run`, `merge: not run`", row)

    def test_the_carried_and_still_run_lists(self):
        carry = self._section("## §4 Carry-forward", "## §5 The verdict record")
        carried = carry[carry.index("**Carried from the recorded head**"):carry.index("**Still run at the new head:**")]
        for item in ("the S2 `Issue link` answer", "S4 — all five dimensions, S4-untick and the catalogue confirm",
                     "the blast-radius judgment, the out-of-plan triage and the S4 item 5 plan-threads list",
                     "the S5.5 polish decisions", "**only** when `facts.carry_forward.security_skip`"):
            self.assertIn(item, carried)
        still = carry[carry.index("**Still run at the new head:**"):]
        for item in ("S3 — the health cache, the CI wait, or the local gate",
                     "the live review-thread read and its gate — a failed or partial read still blocks APPROVE",
                     "the confirmation of every thread-cited security dismissal",
                     "the design check with its `flags` pass, when `facts.design.check` is `run`",
                     "the rigor read", "the sensitive-path forced ask", "native `blocked by`",
                     "the merge policy and the merge guard"):
            self.assertIn(item, still)
        self.assertIn("`holds: false` for any reason means the full evaluation, never a partial carry", self.ref)
        # The carried skip writes Reviewed: at the new gated head.
        self.assertIn("with `Reviewed:` set to the new gated head", carried)

    def test_the_record_is_written_on_every_approve_before_s7_post_timing(self):
        # #286: the command lines and their flag sources stay in §5; the rules live in the shared contract.
        record = self._section("## §5 The verdict record", "## §6 What the summary")
        shared = " ".join(SHARED_VERDICT_RECORD.read_text(encoding="utf-8").split())
        self.assertIn("[`../../_shared/verdict-record.md`](../../_shared/verdict-record.md)", record)
        self.assertIn("**Every APPROVE writes it**", record)
        self.assertIn("**Every APPROVE writes one**", shared)
        for text in (record, shared):
            self.assertIn("**before S7's post timing**", text)
        self.assertIn("carry_forward.py render --head <gated head> --verdict APPROVE", record)
        self.assertIn("**`--inputs none`** when the issues the verdict was judged against are not exactly "
                      "`facts.carry_forward.inputs_issues`", record)
        # #286: the render line records S6's merge and carries the counted approval time.
        self.assertIn("[--approved-at <facts.carry_forward.approved_at>] --merge <S6's strategy>", record)
        self.assertIn('[--squash-subject-file "<facts.scratch>/squash-subject.txt" '
                      '--squash-body-file "<facts.scratch>/squash-body.md"]', record)
        # Validator 4's shape: every GitHub write goes through gh_persist.py.
        self.assertIn('gh_persist.py comment <owner/repo> pr <PR> "<facts.scratch>/verdict-record.md"', record)
        s5 = self.spine[self.spine.index("## S5 — Verdict"):self.spine.index("## S5.5 — Polish ledger")]
        s6 = self.spine[self.spine.index("## S6 — Merge strategy"):self.spine.index("## S7 — Merge-approval gate")]
        # The S5.5 answers can still turn the verdict, so the record waits for them (#255 R3.5), and since #286
        # it records S6's merge, so it waits for S6 too: S5 points at S6, whose last step writes it.
        self.assertIn("The verdict record waits for S5.5 and S6: S6's last step writes or voids it", s5)
        self.assertIn("Once S5.5's answers have settled the verdict and S6 has decided the merge (after any "
                      "confirmation S6 asked), and before S7's post timing", s6)
        # #287: the record is what queues a PR for the merger, so it waits for S7's answer and last refresh.
        self.assertIn("or, on a PR the merger merges, at S7-queued, since a record is what queues the PR — an APPROVE "
                      "writes", s6)
        self.assertLess(s6.index("**Merge-readiness flags**"), s6.index("**The verdict record.**"))
        gate = self.spine[self.spine.index("**S7-gate**"):self.spine.index("**S7-merge**")]
        self.assertIn("on an **Approve** of a PR the merger merges, S7-queued makes it", gate)
        self.assertIn("or, on a PR the merger merges, at S7-queued: after its refresh and any **Approve** the operator "
                      "had to give, and just before the review posts", record)
        self.assertIn("**On a PR the merger merges, the record is written last** (#287)", shared)
        self.assertIn("write the composed subject, one line, to `<facts.scratch>/squash-subject.txt` with the "
                      "file-write tool, never on a shell line", s6)
        # The merge reads the subject from that file, so the PR title never reaches a shell line.
        merge = self.spine[self.spine.index("**S7-merge**"):self.spine.index("**S7-skip**")]
        self.assertIn('--subject "$(cat "<facts.scratch>/squash-subject.txt")"', merge)
        self.assertNotIn('--subject "<composed subject>"', merge)
        rendering = " ".join(self.RENDERINGS.read_text(encoding="utf-8").split())
        self.assertIn('--subject "$(cat /tmp/gh-evaluator-287/squash-subject.txt)"', rendering)
        # A record too long for one comment is never carried: a carried S4 could not rebuild its plan-threads
        # list (#255 R3.1). The fallback keeps the approval time and the merge (#286).
        self.assertIn("re-renders with `--inputs none` and without the three block files", shared)
        self.assertIn("it can never be carried, so the next base update evaluates in full", shared)
        self.assertIn("**The fallback keeps the approval time and the recorded merge**", shared)
        self.assertIn("keeping `--approved-at`, `--merge` and the squash files", record)

    def test_the_carried_line_follows_the_fact_not_the_session(self):
        # A carry can hold on an opening prep with no update this session (#255 R3.10).
        carry = self._section("## §4 Carry-forward", "## §5 The verdict record")
        self.assertIn("on an opening prep whose head an earlier update already made", carry)
        self.assertIn("since the fact reads the chain from the record, not the session", carry)
        summary = self._section("## §6 What the summary", "The handoff's")
        self.assertIn("When `facts.carry_forward.holds`, or a base update ran this session", summary)
        refs = SKILL_DIR / "references"
        comment = " ".join((refs / "review-comment.md").read_text(encoding="utf-8").split())
        self.assertIn("Included **only** when `facts.carry_forward.holds`, or a base update ran this session", comment)
        pr_summary = " ".join((refs / "pr-summary.md").read_text(encoding="utf-8").split())
        self.assertIn("when `facts.carry_forward.holds` or a base update ran this session", pr_summary)

    def test_every_comment_with_a_counted_record_rewrites_it_in_place(self):
        record = self._section("## §5 The verdict record", "## §6 What the summary")
        self.assertIn("**A COMMENT voids the record** whenever one is counted", record)
        self.assertIn("**Needs Revision** / **Reject** at S7-gate", record)
        self.assertIn("gh_persist.py edit-comment <owner/repo> <comment_id>", record)
        self.assertIn("With no counted record a COMMENT writes nothing", record)
        # A record with no REST id is superseded by a newer COMMENT record, never left standing (#255 R4.4): the
        # rule lives in the shared contract (#286), the command in §5.
        shared = " ".join(SHARED_VERDICT_RECORD.read_text(encoding="utf-8").split())
        self.assertIn("**posts the COMMENT record as a new comment** with no `--delete-marker-id`", shared)
        self.assertIn("**A COMMENT voids the record** whenever one is counted", shared)
        self.assertIn("With no counted record, a COMMENT writes nothing", shared)
        self.assertIn("When that id is `null`, post the COMMENT record with `gh_persist.py comment <owner/repo> pr "
                      "<PR> \"<facts.scratch>/verdict-record.md\"` and no `--delete-marker-id` instead", record)
        gate = self.spine[self.spine.index("**S7-gate**"):self.spine.index("**S7-merge**")]
        self.assertIn("Needs Revision / Reject → void the verdict record", gate)

    def test_the_epic_integration_playbook_runs_no_sync_base(self):
        epic = " ".join((PLAYBOOKS_DIR / "epic-integration.md").read_text(encoding="utf-8").split())
        self.assertIn("this route runs no `sync-base` base update", epic)
        for line in _fenced_lines((PLAYBOOKS_DIR / "epic-integration.md").read_text(encoding="utf-8")):
            self.assertNotIn("sync-base", line)

    def test_no_raw_gh_write_in_the_new_reference(self):
        for line in _fenced_lines(self.raw):
            self.assertIsNone(re.search(r"gh +(issue|pr) +(create|edit|comment|review|close|reopen)", line), line)

    def test_the_spine_and_router_point_at_it_inside_existing_lines(self):
        router = " ".join(ROUTER.read_text(encoding="utf-8").split())
        self.assertIn("or, after a base update, of the full run at the new head", router)
        self.assertIn("`carry_forward` (#255", router)
        self.assertIn("its one commit is the base merge `workspace.py sync-base` makes", router)

    def test_every_statement_of_the_skip_names_the_carried_skip(self):
        # The binding PRD sentence and the shared contract must not drift apart.
        prd = " ".join((REPO_ROOT / "docs" / "prd.md").read_text(encoding="utf-8").split())
        self.assertIn("reruns the security pass unless the PR body records one at the gated head, or at an earlier "
                      "head whose own changes a base-only update carried unchanged to the gated head, on a PR the "
                      "evaluator's own account opened", prd)
        shared = " ".join((REPO_ROOT / "skills" / "_shared" / "security-review.md").read_text(encoding="utf-8").split())
        skip = shared[shared.index("- **The skip:**"):shared.index("- **Fix:**", shared.index("- **The skip:**"))]
        self.assertIn("**The carried skip** (#255)", skip)
        self.assertIn("`facts.carry_forward.security_skip`", skip)
        write = shared[shared.index("- **Write:** whenever S4.5"):]
        self.assertIn("or skipped on `facts.carry_forward.security_skip`", write)
        self.assertIn("or when the carried skip ran", write)
        arch = " ".join((REPO_ROOT / "docs" / "architecture.md").read_text(encoding="utf-8").split())
        self.assertIn("After a base update the pass is also skipped on `facts.carry_forward.security_skip`", arch)



class CiOverlapTests(unittest.TestCase):
    """#258: when CI is still pending at the opening prep, the evaluator runs S4, S4.5 and S4.6 §1–§4 while a
    main-loop background watch waits, then a named CI join takes CI's result before S4.6's gate and S5. The
    procedure lives in references/ci-overlap.md; the spine, router and standard playbook state the order and
    point at it."""

    REF = SKILL_DIR / "references" / "ci-overlap.md"
    SPINE = PLAYBOOKS_DIR / "evaluate-spine.md"
    RENDERINGS = SKILL_DIR / "references" / "handoff-renderings.md"
    THREADS = SKILL_DIR / "references" / "review-threads.md"

    def setUp(self):
        self.raw = self.REF.read_text(encoding="utf-8")
        self.ref = " ".join(self.raw.split())
        self.spine_raw = self.SPINE.read_text(encoding="utf-8")
        self.spine = " ".join(self.spine_raw.split())

    def _section(self, start, end):
        return " ".join(_between(self.raw, start, end).split())

    def _s32(self):
        return self.spine[self.spine.index("**S3.2 CI class.**"):self.spine.index("**S3.3")]

    def test_the_watch_is_a_main_loop_background_command_never_polled(self):
        fences = self.raw.split("```")[1::2]
        self.assertEqual(len(fences), 1, "the reference carries exactly one fence: the watch")
        watch = " ".join(fences[0].split())
        self.assertIn("gh pr checks <PR>", watch)
        self.assertIn("--watch", watch)
        self.assertIn('> "<facts.scratch>/ci-watch.log" 2>&1', watch)
        section = self._section("## §2 The watch", "## §3 What runs while CI runs")
        self.assertIn("**harness-tracked background command** (`run_in_background: true`)", section)
        self.assertIn("evaluator's **main loop** owns — not a sub-agent", section)
        self.assertIn("The session never polls the watch", section)
        self.assertIn("the harness notifies the session when the command exits", section)
        # The fence left the spine with the procedure.
        self.assertNotIn("ci-watch.log", self.spine)

    def test_the_overlap_runs_s4_s4_5_and_s4_6_1_to_4_and_stages_the_untick(self):
        runs = self._section("## §3 What runs while CI runs", "**Failures and cards during the overlap.**")
        order = [runs.index(token) for token in ("1. **S4**", "2. **S4.5**", "3. **S4.6 §1–§4**")]
        self.assertEqual(order, sorted(order))
        self.assertIn("stage the S4-untick's corrected body to `<facts.scratch>/issue-body-corrected.md` but do "
                      "**not** apply it", runs)
        self.assertIn("The overlap ends there, before S4.6 §5", runs)
        self.assertIn("`base-update.md` §4's still-run list", runs)
        when = self._section("## §1 When", "## §2 The watch")
        self.assertIn("**opening prep** reads `facts.ci.class` `pending` and S3.1 missed", when)
        self.assertIn("a health-cache hit (S3.1) skips to S4 and never reaches the overlap", when)
        self.assertIn("the full prep at the new head (`base-update.md` §3)", when)

    def test_the_join_runs_its_steps_in_order(self):
        join = self._section("## §4 The CI join", "## §5 Which writes wait")
        steps = ("1. **Refresh**", "2. **`head-moved`**", "3. **`base-moved`**", "4. **Still `pending`**",
                 "5. **Re-classify**", "6. **The held S4-untick**", "7. **S4.6 from §2**", "8. **S5**")
        order = [join.index(step) for step in steps]
        self.assertEqual(order, sorted(order), "the CI join's steps are out of order")
        self.assertIn("whichever is later: the overlap has finished S4.6 §4", join)
        self.assertIn("and the watch has exited. Never earlier, even when the watch exits first", join)
        self.assertIn("then S3.3–S3.5: the `Health check` card, the local gate, the `CI vs local` card", join)
        self.assertIn("exactly as **Re-check** does (`review-threads.md` §5)", join)
        self.assertIn("reusing `assess.json`, the triage and the design files", join)
        # A --refresh carries no step values, block or fidelity: the join reuses the opening run's.
        self.assertIn("stay the opening run's, since a `--refresh` carries none", join)

    def test_whether_the_watch_returned_is_the_refreshed_ci_class(self):
        join = self._section("## §4 The CI join", "## §5 Which writes wait")
        self.assertIn("whether the watch returned is this refresh's `facts.ci.class`, never the watch's exit code "
                      "or log", join)
        self.assertIn("`pending` with no `CI_NOT_REGISTERED` notice", join)
        self.assertIn("Start the watch again (§2), wait for it to exit, and start the join again at step 1", join)
        self.assertIn("`pending` with `CI_NOT_REGISTERED`", join)
        self.assertIn("`base-update.md` §3's `--expect-ci` re-read and its bound of three consecutive reads", join)
        # A re-read is a join read: it re-enters at step 1, so registered-but-running checks go back to the watch
        # and nothing reaches the re-classification with `pending`.
        self.assertIn("That re-read is this step 1 run again", join)
        self.assertIn("a read that finds checks registered ends that run of reads", join)
        self.assertIn("Step 5 is never reached with `pending`", join)
        self.assertIn("the join re-reads by starting again at its step 1",
                      " ".join((SKILL_DIR / "references" / "base-update.md").read_text(encoding="utf-8").split()))

    def test_the_writes_statement_names_all_five_and_keeps_the_order(self):
        writes = self._section("## §5 Which writes wait", "## §6 Leaving before the verdict")
        early = writes[writes.index("**Early, during the overlap"):writes.index("**Held until the join:**")]
        order = [early.index(token) for token in (
            "S4.5 `## Security review` record", "design-captures comment", "S4.6 `review-post`")]
        self.assertEqual(order, sorted(order))
        self.assertIn("so the operator can answer the threads while CI runs", early)
        held = writes[writes.index("**Held until the join:**"):writes.index("**After the gate, as today:**")]
        self.assertIn("the S4-untick `edit-body`", held)
        self.assertIn("before the verdict review posts", held)
        self.assertIn("the resolver reads as a sticky veto, so it is only ever written against a head the run goes "
                      "on to gate", held)
        after = writes[writes.index("**After the gate, as today:**"):]
        self.assertIn("thread-dismissal record", after)
        self.assertIn("S5.5's dispositions", after)
        self.assertIn("every later PR-body write restaged from the body last written", after)
        # The spine's S3.2 bullet states the same split, its why included.
        s32 = self._s32()
        for token in ("the S4.5 record", "the design-captures comment", "S4.6's `review-post`", "the S4-untick",
                      "the thread-dismissal record", "so the operator can answer the threads while CI runs",
                      "a sticky veto written only against a head the run goes on to gate"):
            self.assertIn(token, s32)
        # The plan's attribution never ships in skill prose.
        self.assertNotIn("[user decision", self.raw)
        self.assertNotIn("[user decision", self.spine)

    def test_cards_are_serial_and_no_local_gate_runs_during_the_overlap(self):
        cards = self._section("**Failures and cards during the overlap.**", "## §4 The CI join")
        self.assertIn("Cards are asked one at a time", cards)
        self.assertIn("No local gate runs during the overlap: S3.4 runs only at the join", cards)
        self.assertIn("raises no `Threads` card yet", cards)
        self.assertIn("A `needs_decision` envelope is carded at once", cards)
        self.assertIn("The `Threads` card, the `Security` card's first case and every S4.6 §5 gate wait for the join",
                      cards)
        join = self._section("## §4 The CI join", "## §5 Which writes wait")
        self.assertIn("with every card it raised answered", join)
        self.assertIn("The local gate's commands complete before step 6", join)

    def test_only_an_opening_pending_changes(self):
        s31 = self.spine[self.spine.index("**S3.1 Cache hit.**"):self.spine.index("**S3.2 CI class.**")]
        self.assertIn("Skip to S4.", s31)
        s32 = self._s32()
        for bullet in (
            "- `green` → CI verified the branch at this SHA. `HEALTH_OK=true`; skip to S3.5 (write cache).",
            "- `none` → no CI registered; the local gate decides. Continue to S3.3.",
            "- `red` → record `fail_checks`; the local gate still runs and S3.5's discrepancy gate reconciles.",
        ):
            self.assertIn(bullet, s32)
        when = self._section("## §1 When", "## §2 The watch")
        self.assertIn("an opening `green`, `red` or `none` runs S3.2–S3.5 first, then S4–S4.6, exactly as before",
                      when)

    def test_the_health_rule_before_the_verdict(self):
        leave = self._section("## §6 Leaving before the verdict", "`review:` stays")
        self.assertIn("`not run` for every exit before the join's step 5", leave)
        for case in ("a `head-moved` the join found", "one of `base-update.md` §2's four cases",
                     "ends on `DIRTY`", "the three-consecutive-`CI_NOT_REGISTERED` exit"):
            self.assertIn(case, leave)
        self.assertIn("From step 5 on", leave)
        self.assertIn("per the re-classified result and any local gate that ran", leave)
        # Only handoff-format.md's closed set: a bare check mark is no `health:` value.
        self.assertIn("`✅ at <short-sha>` or `❌ at <short-sha>`", leave)
        text = self.RENDERINGS.read_text(encoding="utf-8")
        flat = " ".join(text.split())
        self.assertIn("`health: not run` until the CI join re-classifies CI", flat)
        self.assertIn("then `✅ at <short-sha>` / `❌ at <short-sha>` per that result", flat)
        row = next(line for line in text.splitlines()
                   if "**Re-gate → `/ctrl-freaq:evaluator" in line and "`head-moved`" in line)
        self.assertIn("a join skip comes after the overlap's early writes, which its `Why:` names", row)
        ci_row = next(line for line in text.splitlines() if "three consecutive `CI_NOT_REGISTERED` reads" in line)
        self.assertIn("names the overlap's early writes", ci_row)

    def test_a_moved_head_discards_the_evaluation_and_names_the_early_writes(self):
        leave = self._section("## §6 Leaving before the verdict", "**The `health:` marker**")
        self.assertIn("no verdict, no S4-untick, no dismissal record, no S5.5 write", leave)
        for token in ("`Reviewed:` short SHA", "the captures comment's URL", "the `F<n>` ids `review-post` posted",
                      "the S4-untick was held and not written"):
            self.assertIn(token, leave)
        # The other join exits that the renderings and base-update.md point here for name the writes too.
        others = self._section("**Every other exit at the join before S5**", "**The `health:` marker**")
        self.assertIn("names the same early writes in its `Why:`, and says the held S4-untick was dropped", others)
        for case in ("one of `base-update.md` §2's four cases", "ends on `DIRTY`",
                     "the three-consecutive-`CI_NOT_REGISTERED` exit"):
            self.assertIn(case, others)

    def test_every_statement_of_the_order_names_the_overlap(self):
        header = self.spine[:self.spine.index("All facts named below")]
        self.assertIn("overlapping the evaluation up to the threads' post", header)
        s3 = self.spine[self.spine.index("## S3 — Health gate"):self.spine.index("**S3.1 Cache hit.**")]
        self.assertIn("ci-overlap.md", s3)
        router = " ".join(ROUTER.read_text(encoding="utf-8").split())
        route = router[router.index("## 2. Route"):router.index("## 3. Invariants")]
        self.assertIn("a CI run pending at the opening overlaps the evaluation up to the threads' post", route)
        self.assertIn("at the CI join after a CI wait", router)
        standard = " ".join((PLAYBOOKS_DIR / "standard.md").read_text(encoding="utf-8").split())
        self.assertIn("a CI run pending at the opening overlaps the evaluation up to the threads' post", standard)
        untick = self.spine[self.spine.index("**S4-untick.**"):self.spine.index("## S4.5")]
        self.assertIn("at the CI join", untick)
        self.assertIn("ci-overlap.md", untick)
        skip = self.spine[self.spine.index("**S7-skip**"):self.spine.index("## Return to the routed playbook")]
        self.assertIn("a skip from S3.2's CI join, S7-gate step 1 or S7-queued comes before any verdict review, so it carries "
                      "`review: not run`", skip)
        prd = " ".join((REPO_ROOT / "docs" / "prd.md").read_text(encoding="utf-8").split())
        self.assertIn("When CI is still running at the opening, the evaluation, security review and review threads "
                      "run alongside it", prd)

    def test_the_no_refresh_window_names_the_join(self):
        s46 = self.spine[self.spine.index("## S4.6 — Review threads"):self.spine.index("## S5 — Verdict")]
        self.assertIn("No prep refresh between `review-post` and the gate except **Re-check** and the CI join", s46)
        threads = " ".join(self.THREADS.read_text(encoding="utf-8").split())
        self.assertIn("**No prep refresh between `review-post` and the gate** except the card's **Re-check**", threads)
        self.assertIn("and the CI join's refresh", threads)
        intro = threads[:threads.index("## 1. The signals at the gated head")]
        self.assertIn("§1–§4 run while CI runs and §5 waits for the CI join", intro)
        join = self._section("## §4 The CI join", "## §5 Which writes wait")
        self.assertIn("The join's refresh is the one stated exception to S4.6's rule", join)
        self.assertIn("Between the join's own `review-post` and the gate there is still no refresh but **Re-check**",
                      join)

    def test_a_base_moved_join_deletes_the_stale_inputs_before_sync_base(self):
        join = self._section("## §4 The CI join", "## §5 Which writes wait")
        step = join[join.index("3. **`base-moved`**"):join.index("4. **Still `pending`**")]
        for name in ("out-of-plan-triage.md", "design-comparison.md", "design-explanations.json",
                     "design-classification.md", "design-sites.txt", "highlight-sites.txt",
                     "issue-body-corrected.md"):
            self.assertIn(name, step)
        self.assertLess(step.index("first delete"), step.index("update the base per `base-update.md` §1–§3"))
        self.assertIn("drops the held S4-untick with the old head", step)
        self.assertIn("a `pending` there overlaps again", step)
        # A base already in the head leaves the run at the same head with its inputs gone: it re-runs the overlap.
        self.assertIn("When the update finds the base already in the head (`sync_base.already_current`)", step)
        self.assertIn("go back to §3 and run the overlap again at that head", step)
        # Only what step 3 deleted is remade: nothing re-judged, no card re-asked, and `flags` over the newest read.
        for token in ("only as far as it remakes what this step deleted", "no dimension is judged again",
                      "S4.5 does not run again", "re-runs only a step that wrote a deleted file",
                      "over the re-read's thread read and `facts.highlights`, never the opening prep's",
                      "the carried triage copied in place again, never dispatched"):
            self.assertIn(token, step)
        self.assertNotIn("S4's un-tick staging and S4.6 §1–§4", step)
        update = " ".join(_between((SKILL_DIR / "references" / "base-update.md").read_text(encoding="utf-8"),
                                   "## §2 The update", "## §3 The full prep").split())
        row = update[update.index("| `sync_base.already_current`"):update.index("| `merged` and `pushed`")]
        self.assertIn("[`ci-overlap.md`](ci-overlap.md) §4 step 3", row)
        # The spine's pointer goes through step 3, never straight to the base update.
        s32 = self._s32()
        self.assertIn("takes `ci-overlap.md` §4 step 3", s32)
        self.assertLess(s32.index("§4 step 3"), s32.index("base-update.md"))
        self.assertNotIn("a standard or story PR updates the base per", s32)


    def test_writes_after_the_join_start_from_what_github_holds_now(self):
        # Cold read on #258: the held un-tick and the PR-body chain must not revert an edit made while CI ran.
        join = self._section("## §4 The CI join", "## §5 Which writes wait")
        step6 = join[join.index("6. **The held S4-untick**"):join.index("7. **S4.6 from §2**")]
        self.assertIn("never §3's copy, which would revert any edit made to the issue while CI ran", step6)
        self.assertIn("gh_gather.py <issue> <owner/repo>", step6)
        self.assertIn("gets no un-tick: the verdict review names it, and S4 is not judged again", step6)
        writes = self._section("## §5 Which writes wait", "## §6 Leaving before the verdict")
        self.assertIn("After the join, the body last written is read from the newest refresh", writes)
        self.assertIn("so an edit made to the PR body while CI ran, which the gate has read, stands", writes)
        router = " ".join(ROUTER.read_text(encoding="utf-8").split())
        self.assertIn("and the CI join's issue read before its held S4-untick", router)
        threads = " ".join(self.THREADS.read_text(encoding="utf-8").split())
        self.assertIn("after a **Re-check** or the CI join's refresh, that refresh's facts stand in", threads)

    def test_health_is_not_run_until_a_result_exists(self):
        leave = self._section("## §6 Leaving before the verdict", "`review:` stays")
        self.assertIn("once `HEALTH_OK` is `true` or `false`", leave)
        self.assertIn("`not run` while it is unset or `null`", leave)
        self.assertIn("S3.3's **Skip for now** (`HEALTH_OK=null`)", leave)
        flat = " ".join(self.RENDERINGS.read_text(encoding="utf-8").split())
        self.assertIn("while it is unset or `null` (S3.3's **Skip for now**), still `not run`", flat)

    def test_every_landed_base_update_clears_the_old_heads_inputs(self):
        prep = " ".join(_between((SKILL_DIR / "references" / "base-update.md").read_text(encoding="utf-8"),
                                 "## §3 The full prep", "## §4 Carry-forward").split())
        self.assertIn("Before it, delete the conditional S4.6 inputs this session may have written at the old head", prep)
        self.assertIn("at the S7-gate step 1 and S7-merge points S4.6 has already run", prep)
        self.assertIn("the S4-untick's `issue-body-corrected.md` included", prep)
        self.assertNotIn("bar `issue-body-corrected.md`", prep)
        self.assertLess(prep.index("Before it, delete"), prep.index("After a merged and pushed update"))

    def test_no_raw_gh_write_in_the_new_reference(self):
        for line in _fenced_lines(self.raw):
            self.assertIsNone(re.search(r"gh +(issue|pr) +(create|edit|comment|review|close|reopen)", line), line)

    def test_the_spine_and_router_keep_their_line_counts(self):
        # Router + spine sat exactly at the 485 cap before #258; the procedure went into the reference.
        self.assertLessEqual(len(self.spine_raw.splitlines()), 364)
        self.assertLessEqual(len(ROUTER.read_text(encoding="utf-8").splitlines()), 121)


class SensitivePathsGateTests(unittest.TestCase):
    """#96: a PR that touches a declared sensitive path — or changes the declaration — merges only
    through the operator gate. The fact half (`config.sensitive_paths`) is pinned in
    tests/test_prep_evaluator.py; this pins that S7 reads it."""

    SPINE = PLAYBOOKS_DIR / "evaluate-spine.md"

    def test_s7_forces_ask_on_the_fact_whatever_the_type_policy(self):
        spine = self.SPINE.read_text(encoding="utf-8")
        policy = " ".join(_between(spine, "**Resolve the policy.**", "**Post timing.**").split())
        self.assertIn("`facts.config.sensitive_paths.forced_ask`", policy)
        self.assertIn("makes it `ask` whatever the type's entry says", policy)

    def test_the_gate_card_names_what_forced_it(self):
        gate = " ".join(_between(self.SPINE.read_text(encoding="utf-8"), "**S7-gate**", "**S7-merge**").split())
        self.assertIn(
            "when the opening prep's `forced_ask` (a refresh carries no `config`) — each of its `matches` "
            "pairs (or its `error`)", gate,
        )

    def test_the_forced_ask_never_jumps_ahead_of_the_merge_guard(self):
        # It defers the approval to S7-gate like any `ask`; step 1's guard skip still comes first.
        gate = _between(self.SPINE.read_text(encoding="utf-8"), "**S7-gate**", "**S7-merge**")
        self.assertLess(gate.index("merge_guard.skip_reason"), gate.index("forced_ask"))


class ReviewerSignalTests(unittest.TestCase):
    """#94: S2 reads a `/code-review` run's signal, in both shapes it can post.

    The negatives pin backticked literals because `/review.md` and `review-comment.md` paths legitimately
    contain the substring `/review`.
    """

    def test_s2_names_code_review_and_both_shapes(self):
        flat = " ".join((PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8").split())
        self.assertIn("**Prior `/code-review` signal.**", flat)
        self.assertIn('"Found N issues:"', flat)
        self.assertIn("the bundled skill's inline PR comments (only with `--comment`)", flat)
        self.assertIn("its ultra review's single findings comment (only with `--post`)", flat)
        self.assertIn("The resolver's review loop passes none — its record is the loop comment", flat)

    def test_no_evaluator_file_names_the_retired_command(self):
        for path in sorted(SKILL_DIR.rglob("*.md")):
            text = " ".join(path.read_text(encoding="utf-8").split())
            self.assertNotIn("`/review`", text, path.name)
            self.assertNotIn("/review` command", text, path.name)


class SecurityReviewStepTests(unittest.TestCase):
    """#95: S4.5 runs the security pass before the verdict, and an open entry blocks APPROVE."""

    def test_the_step_sits_between_s4_and_the_verdict(self):
        spine = (PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8")
        self.assertLess(spine.index("## S4 — "), spine.index("## S4.5 — Security review"))
        self.assertLess(spine.index("## S4.5 — Security review"), spine.index("## S5 — Verdict"))
        self.assertIn("../../_shared/security-review.md", spine)

    def test_both_verdict_conditions_name_the_open_entry(self):
        flat = " ".join((PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8").split())
        approve = flat[flat.index("**APPROVE** when"):flat.index("**COMMENT (soft-reject)** when")]
        comment = flat[flat.index("**COMMENT (soft-reject)** when"):flat.index("Compose the review body")]
        self.assertIn("no `## Security review` entry is `open`", approve)
        # Audit F1/F4 + review round 1: an unparsed line or an incomplete pass blocks too.
        self.assertIn("(an unparsed line or a pass that did not complete counts as one;", approve)
        self.assertIn("an open security finding (S4.5), as APPROVE counts it", comment)
        # #145: an entry whose dismiss proposal waits on its thread holds at the Threads card instead.
        self.assertIn("an entry whose dismiss proposal waits on its thread blocks through that thread, never a "
                      "soft-reject", approve)
        self.assertIn("unless its dismiss proposal waits on its thread", comment)



class ReviewThreadsGateTests(unittest.TestCase):
    """#145 phase 3: S4.6 derives, posts and gates on review threads; the `## PR summary` / `## Review
    items` blocks render before the gate; the `Security` card keeps its two fallback cases."""

    REFS = SKILL_DIR / "references"

    def setUp(self):
        self.spine_raw = (PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8")
        self.spine = " ".join(self.spine_raw.split())
        self.ref_path = self.REFS / "review-threads.md"
        self.ref = " ".join(self.ref_path.read_text(encoding="utf-8").split())
        self.summary = " ".join((self.REFS / "pr-summary.md").read_text(encoding="utf-8").split())
        self.router = " ".join(ROUTER.read_text(encoding="utf-8").split())

    def _fenced(self, path):
        lines, inside = [], False
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("```"):
                inside = not inside
                continue
            if inside:
                lines.append(line)
        return "\n".join(lines)

    def test_s4_6_sits_between_s4_5_and_s5_and_points_at_its_reference(self):
        self.assertLess(self.spine.index("## S4.5 — Security review"), self.spine.index("## S4.6 — Review threads"))
        self.assertLess(self.spine.index("## S4.6 — Review threads"), self.spine.index("## S5 — Verdict"))
        s46 = self.spine.split("## S4.6 — Review threads", 1)[1].split("## S5 — Verdict", 1)[0]
        for token in ("../references/review-threads.md", "../references/pr-summary.md", "`Threads` card",
                      "No prep refresh between `review-post` and the gate except **Re-check**"):
            self.assertIn(token, s46)

    def test_a_review_post_that_did_not_land_holds_approve(self):
        # Cold read, #145 phase 4: a failed post (or a needs_decision envelope) leaves the flagged code with
        # no visible thread, and a stranded pending review is invisible to the reader, so it must hold APPROVE.
        self.assertIn("`needs_decision` envelope (`BODY_TOO_LONG`, `EMPTY_BODY_FILE`, `AUTH_REQUIRED`) is SKILL.md's \"Decision card rule\"", self.ref)
        self.assertIn("Any other non-zero exit, or a decision left unanswered, means the threads did not land", self.ref)
        self.assertIn("`review-post` did not return an `ok` envelope (§4)", self.ref)
        self.assertIn("every `new` thread's `review-post` returned `ok`", self.spine)

    def test_a_body_sourced_security_reason_is_quoted_only_on_trusted_terms(self):
        self.assertIn("is the pipeline's proposal only when `facts.security.dismissals_trusted`", self.ref)

    def test_an_out_of_plan_reason_is_quoted_only_when_trusted(self):
        self.assertIn("when `facts.out_of_plan.reasons_trusted`", self.ref)
        self.assertIn("quoted only when `facts.out_of_plan.reasons_trusted`", self.summary)

    def test_a_decided_deviation_gets_no_plan_thread_only_when_trusted(self):
        # #181: S4 item 5 leaves a card-decided deviation out of plan-threads.txt, on the #144 trust terms.
        self.assertIn("only when `facts.decided_deviations.trusted` holds", self.spine)
        self.assertIn("Leave out a deviation you match to a `facts.decided_deviations` entry when "
                      "`facts.decided_deviations.trusted` holds", self.ref)
        self.assertIn("Untrusted, it keeps its line.", self.ref)
        self.assertIn("one line per decided deviation §2 left out of `plan-threads.txt`", self.ref)
        self.assertIn("each deviation S4 item 5 passed as decided on a resolver card (`facts.decided_deviations`, "
                      "only when `trusted`)", self.summary)
        router = " ".join((REPO_ROOT / "skills" / "evaluator" / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("`decided_deviations` (the `## Decided deviations` record;", router)

    def test_the_reference_runs_the_scripts_in_fences(self):
        fenced = self._fenced(self.ref_path)
        self.assertIn("scripts/review_threads.py flags", fenced)
        self.assertIn("scripts/gh_persist.py review-post", fenced)
        self.assertIn("scripts/blast_radius.py assess", fenced)
        self.assertIn("--head \"<merge_guard.gated_head>\"", fenced)

    def test_s4_6_runs_narrow_then_the_triage_before_flags(self):
        # #163: narrow stages the out-of-plan files the triage reads, and flags reads the triage's verdict.
        fenced = self._fenced(self.ref_path)
        self.assertIn("scripts/review_threads.py narrow", fenced)
        self.assertLess(fenced.index("scripts/review_threads.py narrow"), fenced.index("scripts/review_threads.py flags"))
        self.assertIn('--triage "<facts.scratch>/out-of-plan-triage.md"', fenced)
        self.assertIn('--splits "<facts.scratch>/splits.txt"', fenced)
        self.assertIn("--reasons-trusted <facts.out_of_plan.reasons_trusted>", fenced)
        self.assertIn("[`out-of-plan-triage-prompt.md`](out-of-plan-triage-prompt.md)", self.ref)
        self.assertIn("../references/out-of-plan-triage-prompt.md", self.spine)

    def test_the_triage_prompt_is_isolated_and_writes_nothing(self):
        prompt_path = REPO_ROOT / "skills" / "evaluator" / "references" / "out-of-plan-triage-prompt.md"
        prompt = prompt_path.read_text(encoding="utf-8")
        fenced = self._fenced(prompt_path)
        self.assertNotRegex(fenced, r"gh +(issue|pr) +(create|edit|comment|review|close|reopen)")
        self.assertIn("## Triage", prompt)
        self.assertIn("code: AMBIGUOUS", prompt)
        self.assertIn("- routine · <path> — <test|fixture|fallout>: <evidence>", prompt)
        self.assertIn("cannot call `AskUserQuestion`, and never writes to GitHub", prompt)
        self.assertIn("Do not include the blast-radius judgment's", prompt)

    def test_no_raw_graphql_in_any_skill_fence(self):
        for path in sorted((REPO_ROOT / "skills").rglob("*.md")):
            self.assertNotIn("gh api graphql", self._fenced(path), path)

    def test_the_plan_choice_and_the_no_plan_form(self):
        self.assertIn("`present` and not `ambiguous`", self.ref)
        self.assertIn("An `ambiguous` plan has no `body_path` and is never passed", self.ref)
        self.assertIn("every **epic-integration PR**: no judgment dispatch", self.ref)
        self.assertIn("with no `--plan` and no `--judgment`", self.ref)
        self.assertIn("never from `facts.config.sensitive_paths`, which is full-run only", self.ref)

    def test_the_gate_and_its_card(self):
        for token in (
            "**No APPROVE** while `facts.review_threads.available` is false",
            "a thread is not gating when it is `replaced` (a trusted successor replaced it), when it is `retired` (a "
            "trusted review stamp retired it and no",
            "when this run's posted `new[].supersedes` names it, or when `flags` listed it in `retired`",
            "nor is an `advisory` batch — the read's field, or a `new` entry's posted this run — while "
            "`unreviewed` or `superseded` (#181; a `changes-requested` advisory batch gates)",
            "**Soft-reject** when any gating thread, by the gating rule above, is `changes-requested`",
            "or to the planner when a reply would reverse a `## Architecture decisions` entry",
            "render the `Threads` judgment card",
            "**Re-check** re-runs prep with `--refresh --gated-head <gated head>`",
            "reusing `assess.json`",
            "**No prep refresh between `review-post` and the gate**",
        ):
            self.assertIn(token, self.ref)
        self.assertIn("the `Threads` card (S4.6: **Review with Claude** when a thread waits on a person / **Re-check** / "
                      "**End session**)", self.router)
        self.assertIn("S4.6's **Re-check** among them", self.router)
        self.assertIn("**Never resolve or unresolve a review thread**", self.router)

    def test_review_with_claude_is_offered_only_for_threads_the_review_tool_selects(self):
        ref = " ".join(self.ref.split())
        for token in (
            "offered only when a gating thread waits on a person — `unreviewed`, or an `operator-thread` with "
            "`pending_reply`, the threads the review tool selects — and `facts.review_issue` is set",
            "never on a read that did not complete or a `REVIEW_PENDING_CONFLICT` draft",
            "`review requested: /ctrl-freaq:review #<issue> in <facts.workspace.path>`",
            "since a stage never starts a session itself, and never run the skill in this session",
            "`<issue>` is `facts.review_issue`, the issue the PR's branch names",
            "Then re-raise the card with **Re-check** and **End session**",
            "stays off every re-raise until a **Re-check** posts new threads",
        ):
            self.assertIn(token, ref)

    def test_the_summary_renders_before_the_card_and_after_re_check(self):
        five = self.ref.split("## 5. Summary, then the gate", 1)[1]
        self.assertLess(five.index("[`pr-summary.md`](pr-summary.md)"), five.index("`Threads` judgment card"))
        self.assertIn("re-renders the summary, and gates again", five)
        self.assertIn("after posting and before the `Threads` card or the soft-reject, and again after every **Re-check**",
                      self.summary)

    def test_the_summary_contract_names_its_sections_and_item_grammar(self):
        order = [self.summary.index(x) for x in ("**What changed:**", "**By phase:**",
                                                  "**Decisions & deviations:**", "**Risk:**")]
        self.assertEqual(order, sorted(order))
        self.assertIn("- <ID> · <kind> · <state> — <one line> — <anchor> · <link>", self.summary)
        for family in ("`F<n>`", "`O<n>`", "`SEC-<n>`", "`P<phase>.<seq>`"):
            self.assertIn(family, self.summary)

    def test_thread_dismissals_and_the_security_cards_two_cases(self):
        self.assertIn("operator: <reason> · thread: <root comment url>", self.ref)
        # SEC-1/4/5: only a resolution-grade `dismiss:` reply on a thread whose `Claim:` line and path match the
        # entry is recorded.
        ref = " ".join(self.ref.split())
        self.assertIn("whose `dismiss_reason` is set — a `dismiss:` reply by the viewer or a resolution-grade author", ref)
        self.assertIn("whose `claim` equals the entry's claim and whose `path` is the entry's anchor path", ref)
        self.assertIn("`Claim: <claim>`, copied verbatim from the thread's `claims`", self.ref)
        # #181: the script writes how to answer (the template's closing line), so the instruction matches how the
        # answer is read; the rendering writes none of its own.
        closing = review_threads.CLOSINGS["security"]
        self.assertIn("reply `dismiss: <reason>`, then resolve the thread", closing)
        self.assertIn("leave it unresolved", closing)
        self.assertIn("Write no diff link and no closing instruction of your own (a successor's link to its "
                      "predecessor is yours, below).", ref)
        self.assertIn("link the predecessor (`predecessor.url`)", ref)
        self.assertNotIn("then resolve, to dismiss", self.ref)
        shared = " ".join((REPO_ROOT / "skills" / "_shared" / "security-review.md").read_text(encoding="utf-8").split())
        self.assertIn("The `Security` card renders for **exactly two cases**", shared)

    def test_the_verdict_counts_threads(self):
        s5 = self.spine.split("## S5 — Verdict", 1)[1].split("## S5.5", 1)[0]
        self.assertIn("no review thread gates (S4.6", s5)
        # #163 (R2.14, R2.16): APPROVE and COMMENT both apply §5's gating rule, which reads `replaced`.
        self.assertIn("`superseded` that gates by `references/review-threads.md` §5's gating rule — not `replaced`", s5)
        self.assertIn("a `changes-requested` thread or an `operator-thread` without `pending_reply` that gates by that "
                      "same §5 gating rule (S4.6", s5)

    def test_every_gate_reads_replaced_never_a_bare_successor_name(self):
        # #163 (R2.14): a named thread a person commented on after its successor still gates.
        evaluator = REPO_ROOT / "skills" / "evaluator"
        texts = {
            "spine": self.spine,
            "review-threads": self.ref,
            "review-comment": (evaluator / "references" / "review-comment.md").read_text(encoding="utf-8"),
            "pr-summary": self.summary,
            "review-fix-round": (REPO_ROOT / "skills" / "resolver" / "references" / "review-fix-round.md")
            .read_text(encoding="utf-8"),
            "contract": (REPO_ROOT / "skills" / "_shared" / "review-threads.md").read_text(encoding="utf-8"),
        }
        for name, text in texts.items():
            flat = " ".join(text.split())
            self.assertIn("replaced", flat, name)
            self.assertNotIn("gates nothing, whatever its state", flat, name)
            self.assertNotIn("successor names gates nothing", flat, name)

    def test_split_requests_come_from_the_whole_comment_history(self):
        # #163 (R2.15): `reply_reason` resets once the resolver replies; a mixed reply defers the split.
        ref = " ".join(self.ref.split())
        self.assertIn("read from **every** such comment in that thread's `comments`", ref)
        self.assertIn("never from `reply_reason` alone, which resets once the resolver replies", ref)
        self.assertIn("while the head is `changes-requested` and its latest trusted human comment asks for more than "
                      "a split, write no line for it this run", ref)


class HighlightBackstopTests(unittest.TestCase):
    """#257 phase 4: S4.6 posts a `highlight` thread for each highlighted phase that shipped with none, from
    `facts.highlights`, never for one a pre-#257 pause review covered, and again for one whose file left the diff."""

    def setUp(self):
        self.ref = " ".join((SKILL_DIR / "references" / "review-threads.md").read_text(encoding="utf-8").split())
        self.spine = " ".join((PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8").split())
        self.router = " ".join(ROUTER.read_text(encoding="utf-8").split())

    def test_the_sites_file_comes_from_the_fact(self):
        self.assertIn("`highlight-sites.txt` (#257)", self.ref)
        self.assertIn("for each `phases[]` entry whose `thread` is `null` and either `reviewed` is false or `retired` is "
                      "set", self.ref)
        self.assertIn("one line `<phase> <path>:<line>[-<line>] — <what to look at>`", self.ref)
        # A highlight an earlier review retired (its file left the diff) is owed again whatever `reviewed` reads.
        self.assertIn("an earlier run — a later phase review, or an earlier evaluation — retired its highlight", self.ref)
        self.assertIn("`retired`, a highlight head an earlier review retired when its file left the diff", self.router)
        self.assertIn("Only on an `available` `facts.highlights`", self.ref)
        self.assertIn("`## Changes (file-level)` entries name", self.ref)
        self.assertIn('[--highlights "<facts.scratch>/highlight-sites.txt"]', self.ref)
        self.assertIn("`flags` has no fallback site: a line it `rejected` is fixed and the call re-run, never dropped",
                      self.ref)

    def test_a_highlight_whose_file_left_the_diff_posts_again(self):
        # The phase 2 deferral (R2.3): `flags` retires such a head `path-left-diff`, leaving the phase with none.
        self.assertIn("when `flags` `retired` a head `path-left-diff` whose ref is a `facts.highlights` entry's `thread`, "
                      "that phase is left with no highlight; add its line now, whatever its `reviewed` reads", self.ref)
        self.assertIn("run `flags` again — the second run's payload is the one §3 and §4 use", self.ref)

    def test_the_resolvers_highlights_match_and_the_body_is_written(self):
        self.assertIn("its highlight threads (`highlight:<N>`, #257), which `flags` matches like its own", self.ref)
        self.assertIn("a highlight matches on its key alone, wherever it is anchored", self.ref)
        self.assertIn("**A highlight** (a `highlight:<N>` key, #257)", self.ref)
        self.assertIn("`highlights` (#257: each highlighted plan phase that shipped", self.router)
        self.assertIn("the highlight backstop's sites", self.spine)


class RigorStepValueTests(unittest.TestCase):
    """#198 phase 3: the evaluator's threads, polish backstop and merge gate read step values, never a level name; the
    level reaches a script only as `--rigor`; a step the build skipped is never a gap."""

    def setUp(self):
        from tests.support import rigor_prose
        self.rigor_prose = rigor_prose
        self.paths = list(rigor_prose.markdown_files(SKILL_DIR))
        self.spine = " ".join((PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8").split())
        self.threads_path = SKILL_DIR / "references" / "review-threads.md"
        self.threads = " ".join(self.threads_path.read_text(encoding="utf-8").split())
        self.polish = " ".join((SKILL_DIR / "references" / "polish-adjudication.md").read_text(encoding="utf-8").split())

    def test_every_named_step_key_exists_and_no_rule_conditions_on_a_level(self):
        self.assertEqual(self.rigor_prose.unknown_step_keys(self.paths), [])
        self.assertEqual(self.rigor_prose.level_conditions(self.paths), [])

    def test_every_fenced_assess_and_flags_call_passes_the_level(self):
        calls = 0
        for fence in re.findall(r"```bash\n(.*?)```", self.threads_path.read_text(encoding="utf-8"), re.S):
            if "blast_radius.py assess" in fence or "review_threads.py flags" in fence:
                calls += 1
                # SEC-4 on PR #199: the untrusted-author case sets `full_rules` alone, so the switch to `full` sits in
                # the template itself, not only in the prose beside it.
                self.assertIn("--rigor <facts.rigor.level, or full on facts.rigor.full_rules>", fence)
        self.assertEqual(calls, 2)
        self.assertIn("--base-ref <base> --rigor <facts.rigor.level, or full on facts.rigor.full_rules>` with no `--plan`",
                      self.threads)
        self.assertIn("On `facts.rigor.full_rules` the call passes `--rigor full`, not `--rigor <facts.rigor.level>`",
                      self.threads)

    def test_the_judgment_triage_and_plan_threads_follow_the_steps(self):
        self.assertIn("**The judgment** — per `facts.rigor.steps.judgment`", self.threads)
        self.assertIn("Steps 5 and 6 run per `facts.rigor.steps.out_of_plan_triage`", self.threads)
        # One filter for plan threads, the script's: the file is written at every level, and a line `--rigor` drops
        # is named in S4 item 5's assessment (#198 cold read).
        self.assertIn("Write it at every level, as the resolver's phase review does: `flags --rigor` is the one filter",
                      self.threads)
        self.assertNotIn("Write the file only when", self.threads)
        self.assertIn("else named in this dimension's assessment", self.spine)
        self.assertIn("the opening prep's (#198; a `--refresh` carries none", self.threads)
        self.assertIn("the judgment per `facts.rigor.steps.judgment`, the triage per "
                      "`facts.rigor.steps.out_of_plan_triage`", self.spine)

    def test_a_skipped_step_is_no_gap(self):
        self.assertIn("**A step the build skipped is no gap** (#198)", self.spine)
        self.assertIn("A `budget` exit is history and reopens nothing", self.spine)

    def test_the_polish_backstop_follows_polish_card(self):
        self.assertIn("follow `facts.rigor.steps.polish_card`", self.spine)
        self.assertIn("**Which entries, by `polish_card`** (#198)", self.polish)
        self.assertIn("an `unasked` entry counts as `open`", self.polish)
        self.assertIn("An unfixed `apply` is the exception", self.polish)
        self.assertIn("It re-checks no `file` entry, no `premise false` drop and no `auto:` drop", self.polish)
        self.assertIn("entries outside `facts.rigor_record.listed_entries`", self.polish)
        self.assertIn("that `apply` round takes one light re-review, not counted toward the limit", self.polish)
        # `none` asks no card: neither the `file` nor the `premise false` re-check runs, and the spine's "every
        # entry" is the entries this step takes.
        none = self.polish.split("- `none` —", 1)[1].split("At every value", 1)[0]
        self.assertIn("§1 re-checks no `file` entry, no `premise false` drop and no `auto:` drop", none)
        self.assertIn("The operator decides **every** entry this step takes under `facts.rigor.steps.polish_card`",
                      self.spine)

    def test_the_backstop_re_checks_auto_drops(self):
        # #275: finalisation's own drops are re-checked at `resolver+backstop` only, since no operator saw them.
        self.assertIn("Next, at `resolver+backstop` only, every other `drop` whose note leads `auto:`", self.polish)
        self.assertIn("re-propose it at §2, marked `drop disputed: <what holds>`", self.polish)
        self.assertIn("`premise false at head` (read past a leading `auto: `", self.polish)
        self.assertIn("the `auto:` drop re-check included", self.polish)
        medium = self.polish.split("- `resolver+open-or-unfixed-apply` —", 1)[1].split("- `none` —", 1)[0]
        self.assertIn("no `auto:` drop", medium)
        none = self.polish.split("- `none` —", 1)[1].split("At every value", 1)[0]
        self.assertIn("no `auto:` drop", none)
        self.assertIn("`taken unasked at finalisation, left unfixed` when its note leads `auto:`", self.polish)
        self.assertIn("or, at `resolver+backstop`, an `auto:` `drop`", self.spine)

    def test_a_rigor_block_change_forces_ask(self):
        self.assertIn("the declaration itself, the `<!-- ctrl-freaq-rigor -->` block or the `<!-- ui-prototype -->` "
                      "block (#241) changed, or that read failed", self.spine)


class DesignCheckTests(unittest.TestCase):
    """#206: the evaluator's comparison at the gated head, its `flags` inputs and its gate."""

    def setUp(self):
        refs = SKILL_DIR / "references"
        self.threads_raw = (refs / "review-threads.md").read_text(encoding="utf-8")
        self.threads = " ".join(self.threads_raw.split())
        self.renderings = " ".join((refs / "handoff-renderings.md").read_text(encoding="utf-8").split())

    def test_the_flags_fence_passes_all_four_design_inputs(self):
        fences = [b for i, b in enumerate(self.threads_raw.split("```")) if i % 2 == 1]
        flags = [b for b in fences if "review_threads.py flags" in b]
        self.assertEqual(len(flags), 1)
        for flag in ('--design-verdict "<facts.scratch>/design-comparison.md"',
                     '--design-sites "<facts.scratch>/design-sites.txt"',
                     "--design-target <facts.design.record.fingerprint>",
                     '--design-states "<facts.scratch>/design-states.json"',
                     '--design-build "<facts.scratch>/design-build"'):
            self.assertIn(flag, flags[0], flag)

    def test_the_captures_upload_runs_before_review_post_and_the_body_names_no_capture(self):
        # #237: design-check step 6 before `review-post`; the Design bullet no longer gives the build's capture as a
        # local path that is not uploaded — the script shows both captures.
        self.assertIn("run design-check step 6 first", self.threads)
        self.assertLess(self.threads.index("run design-check step 6 first"),
                        self.threads.index("gh_persist.py review-post <owner/repo> <PR>"))
        design = self.threads[self.threads.index("- **Design** (a `design:"):]
        design = design[:design.index("- **A successor**")]
        self.assertNotIn("not uploaded", design)
        self.assertIn("Write no capture reference or path", design)
        self.assertIn("`apply-captures`' `not_uploaded`", self.threads)
        self.assertIn("before §3's review body, which names its `not_uploaded`, is written", self.threads)

    def test_the_check_runs_the_shared_procedure_on_run_only(self):
        self.assertIn("**The design check** (#206) — when `facts.design.check` is `run`", self.threads)
        self.assertIn("../../_shared/design-check.md", self.threads)
        self.assertIn("design-comparison-prompt.md", self.threads)
        self.assertIn("`facts.design` is `null` on an epic-integration PR", self.threads)

    def test_the_design_gate_lets_an_accepted_design_thread_clear(self):
        # #270: an `accepted` design thread or group gates nothing, like any other thread.
        self.assertNotIn("`threads[].design.adopted`", self.threads)
        for phrase in ("**The design gate** (#206) — **no APPROVE** while `facts.design.check` is `hold`",
                       "so an `accepted` one — resolved in GitHub, or by the operator's `accept` decision reply — gates "
                       "nothing (#270)",
                       "`DESIGN_VERDICT_UNREAD` or `DESIGN_TARGET_MISMATCH`",
                       "`uncovered_design` or `unanchored_design`",
                       "The decision-reply set is unchanged"):
            self.assertIn(phrase, self.threads, phrase)

    def test_the_hold_routes(self):
        row = self.renderings[self.renderings.index("| Design check holds"):]
        row = row[:row.index("| Operator-confirmed polish")]
        self.assertIn("**`/ctrl-freaq:planner #<issue>`** when `facts.design.citation` is `revised`", row)
        self.assertIn("**`/ctrl-freaq:designer #<issue>`** when it is `unapproved` or `missing`", row)
        self.assertIn("**`/ctrl-freaq:setup`** for no block", row)
        # #241: a block with no readable fidelity level holds and routes to setup too; no default level.
        self.assertIn("**`/ctrl-freaq:setup`** for no block or no fidelity level", row)
        self.assertIn("ctrl-freaq assumes no default level", row)
        self.assertIn("the block declares no readable fidelity level (`facts.design.fidelity.level` null", self.threads)
        self.assertIn("`<!-- ui-prototype -->` block, or a block with no readable fidelity level (#241), while a target is cited",
                      self.threads)
        self.assertIn("re-run `/ctrl-freaq:setup` to record the `**Fidelity:**` line", self.threads)
        self.assertIn("a soft-reject (spine S5's COMMENT", row)
        self.assertIn("`state: draft`, `review: COMMENT (soft-reject)`", row)

    def test_the_spine_gates_on_the_design_gate(self):
        # #206, round 1: APPROVE is decided in the spine, so the design gate must be named there.
        spine = " ".join((PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8").split())
        s5 = spine[spine.index("## S5 — Verdict"):]
        approve = s5[:s5.index("**COMMENT (soft-reject)**")]
        self.assertIn("the design gate holds nothing", approve)
        self.assertIn("an `accepted` design thread or design group gates nothing, #270", approve)
        self.assertNotIn("adopted", approve)
        comment = s5[s5.index("**COMMENT (soft-reject)**"):s5.index("Compose the review body")]
        self.assertIn("a design-check hold", comment)
        # #241: the no-fidelity-level hold is named in both, not left to review-threads.md alone.
        self.assertIn("no missing `<!-- ui-prototype -->` block or fidelity level while a target is cited", approve)
        self.assertIn("or a block with no readable fidelity level (#241), while the plan cites a target", comment)
        s7 = spine[spine.index("## S7 — Merge-approval gate and merge"):]
        self.assertIn("the `<!-- ui-prototype -->` block (#241) changed, or that read failed", s7)

    def test_the_verdict_review_names_a_design_hold(self):
        comment = " ".join((SKILL_DIR / "references" / "review-comment.md").read_text(encoding="utf-8").split())
        self.assertIn("## `## Design check` section", comment)
        self.assertIn("- Design check held —", comment)
        self.assertIn("- Design check did not complete —", comment)

    def test_the_procedure_starts_each_run_from_fresh_inputs(self):
        # #206, round 3: a re-compare must never read an earlier run's build capture or sites file.
        shared = " ".join((SKILL_DIR.parent / "_shared" / "design-check.md").read_text(encoding="utf-8").split())
        self.assertIn("Empty `<facts.scratch>/design-build/` first", shared)
        self.assertIn("Write `<facts.scratch>/design-sites.txt` afresh on every run — empty when no state differs",
                      shared)

    def test_cold_read_routes(self):
        # #206, cold read: an unanchored difference soft-rejects to the resolver; a hold the plan's phases cannot place
        # routes to the planner; a failed capture is the tooling, never a state the build does not reach.
        self.assertIn("**So does** a non-empty `unanchored_design` (#206)", self.threads)
        self.assertIn("a build-check phase the plan cannot place (`citation: current`, `check_phase: null`)", self.threads)
        self.assertIn("`check: none` runs no comparison and adds no hold of its own", self.threads)
        self.assertNotIn("could not be captured in at all", self.threads)
        self.assertIn("or `current` with `facts.design.check_phase` `null`", self.renderings)
        spine = " ".join((PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8").split())
        self.assertIn("a non-empty `unanchored_design` (S4.6, #206; each state named, routed to the resolver)", spine)
        self.assertIn("whenever `flags` wrote a spec (`spec_path`", spine)
        shared = " ".join((SKILL_DIR.parent / "_shared" / "design-check.md").read_text(encoding="utf-8").split())
        self.assertIn("**The capture fails** (the tooling)", shared)
        self.assertIn("**The build does not reach a state** (the product)", shared)
        contract = " ".join((SKILL_DIR.parent / "_shared" / "review-threads.md").read_text(encoding="utf-8").split())
        self.assertIn("Its `full` value holds all eight kinds", contract)
        # #270: an `accepted` design thread clears like any other; record adoption decides no gate.
        self.assertIn("decides no gate any more", contract)

    def test_a_recheck_reruns_a_failed_comparison(self):
        self.assertIn("first re-runs §1 step 7, since the operator may have fixed what failed: from the refreshed prep's "
                      "`facts.design`", self.threads)
        self.assertIn("with the opening run's block (a refreshed prep reads none)", self.threads)

    def test_the_summary_never_lists_an_accepted_design_thread_as_gating(self):
        # #270: an `accepted` design thread clears, so the order line names none as gating.
        summary = " ".join((SKILL_DIR / "references" / "pr-summary.md").read_text(encoding="utf-8").split())
        self.assertNotIn("an `accepted` design thread that still gates", summary)
        self.assertNotIn("adopted", summary)


class DesignDepartureTests(unittest.TestCase):
    """#241: explained differences post on one summary the operator approves once; an `accepted` summary clears, at
    every place the evaluator decides or reports the gate."""

    def setUp(self):
        refs = SKILL_DIR / "references"
        self.threads_raw = (refs / "review-threads.md").read_text(encoding="utf-8")
        self.threads = " ".join(self.threads_raw.split())

    def test_step_seven_classifies_after_comparing(self):
        step7 = self.threads[self.threads.index("7. **The design check** (#206)"):self.threads.index("## 2. Which code")]
        self.assertIn("then run design-check steps 3.1 and 3.2 (#241)", step7)
        self.assertIn('`--pr-body "<facts.design_departures.body_path>"`', step7)
        self.assertIn("`--trusted <facts.design_departures.trusted>`", step7)
        self.assertIn("design-departure-prompt.md", step7)
        self.assertLess(step7.index("design-comparison-prompt.md"), step7.index("design-departure-prompt.md"))

    def test_the_flags_fence_passes_the_classification_pair(self):
        fences = [b for i, b in enumerate(self.threads_raw.split("```")) if i % 2 == 1]
        flags = [b for b in fences if "review_threads.py flags" in b]
        self.assertEqual(len(flags), 1)
        self.assertIn('[--design-explanations "<facts.scratch>/design-explanations.json" \\\n'
                      '    --design-classification "<facts.scratch>/design-classification.md"]', flags[0])
        self.assertIn("the two classification inputs together, whenever this run's `design-classification.md` exists (written by "
                      "`explain` or by design-check step 3.2)",
                      self.threads)

    def test_the_gate_lets_an_accepted_summary_clear(self):
        gate = self.threads[self.threads.index("- **The design gate** (#206)"):self.threads.index("- **Soft-reject**")]
        self.assertIn("**A design summary** (`threads[].design.summary` true, #241) keeps its rule: an `accepted` "
                      "summary gates nothing", gate)
        self.assertIn("and a design group (`group: design`, #241) the same for all its states at once", gate)
        self.assertNotIn("adopted", gate)

    def test_the_spine_approve_condition_exempts_an_accepted_summary(self):
        spine = " ".join((PLAYBOOKS_DIR / "evaluate-spine.md").read_text(encoding="utf-8").split())
        s5 = spine[spine.index("## S5 — Verdict"):]
        approve = s5[:s5.index("**COMMENT (soft-reject)**")]
        self.assertIn("an `accepted` design summary (`threads[].design.summary` true, #241) keeps its rule and clears "
                      "too", approve)
        self.assertIn("`facts.design_departures`", spine)

    def test_the_pr_summary_never_lists_an_accepted_summary_as_gating(self):
        summary = " ".join((SKILL_DIR / "references" / "pr-summary.md").read_text(encoding="utf-8").split())
        order = summary[summary.index("**Order:**"):summary.index("Other `accepted` and `fixed` items")]
        # #270: no `accepted` design thread, group or summary is listed as gating.
        self.assertNotIn("`accepted` design", order)
        self.assertNotIn("adopted", order)

    def test_the_summary_body_carries_its_explanations(self):
        self.assertIn("- **A design summary** (`summary` set, #241): one line per explanation in `design.explanations`",
                      self.threads)
        self.assertIn("the review walk shows this text, not an excerpt", self.threads)

    def test_a_recheck_reclassifies_from_the_refreshed_departures(self):
        self.assertIn("it re-runs design-check steps 3.1 and 3.2 over the opening run's `design-comparison.md`, from "
                      "the refreshed prep's `facts.design_departures` (#241)", self.threads)

    def test_the_router_names_the_fact(self):
        router = ROUTER.read_text(encoding="utf-8")
        self.assertIn("`design_departures` (#241: the `## Design departures` record", router)


if __name__ == "__main__":
    unittest.main()
