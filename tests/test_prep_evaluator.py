"""Unit tests for scripts/prep_evaluator.py — the evaluator's complete facts block in one call
(architecture.md §4; docs/implementation.md S6). This is the **pilot** prep script: the first to
compose other executors in-process (architecture.md §2 "Prep scripts compose the executors
in-process"), so these tests exercise the composition itself as much as the facts it produces.

Test topology (mirrors the two existing offline patterns, combined for the first time — no
existing executor test needs both at once):

- **`gh` calls** (gh_pr_gather / gh_gather / repo-merge-config / current-user) go through the
  offline shim (`tests/support/shimenv`), per `tests/README.md`.
- **`git` calls** (workspace.py's root-freshness + `ensure --work`) go through a real temp
  origin+clone (`tests/support/gitsandbox`), per architecture.md §10 "Git sandbox: ... no shim
  needed" — `workspace.py` never shells out to `gh` at all.

`prep_evaluator.py` is driven as a **real subprocess** (mirroring `tests/test_gh_pr_gather.py`'s
`_run_script`/`tests/test_workspace.py`'s `_run_cli`) so every test exercises the full argv-in /
subprocess / envelope-out path a real caller uses — not just the in-process `build_facts()`
function in isolation (that function is still unit-tested directly for the pure-classification
helpers below, where a subprocess round-trip would add nothing).

Coverage matrix (S6 DoD):
- Facts schema conformance (envelope_asserts + the architecture.md §4 field set).
- Four CI states: green / red / pending / none.
- Health-cache hit / miss (SHA match / mismatch) / absent.
- merge-policy present / absent (config block absent entirely, exercised via happy_standard).
- PR-type detection: story / epic-integration / standard.
- Closing-issue DoD parsed.
- Decision paths: MARKER_AMBIGUOUS (duplicate health-cache comments), ROOT_* propagation,
  BRANCH_IN_USE, AUTH_REQUIRED.
- --refresh re-derives PR state + CI without touching workspace.py/config_block.py at all.
- The merge guard (#93): clear / base-moved / head-moved (with --gated-head, taking precedence) /
  a failed compare failing closed / AUTH_REQUIRED, plus the pure `_merge_guard` table.
- Single-invocation budget: the shim's call count for one prep run is bounded (prd.md §9.2).
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
SCRIPT = SCRIPTS_DIR / "prep_evaluator.py"

sys.path.insert(0, str(SCRIPTS_DIR))

import delivery_log  # noqa: E402  (the per-story records of #290's epic facts)
import carry_forward  # noqa: E402  (#255: the verdict record the carry-forward fixtures carry)
import prep_evaluator  # noqa: E402  (import after sys.path setup, by necessity)
import rigor  # noqa: E402  (the rigor label query the #198 fixtures answer)
import review_threads  # noqa: E402  (#206: the design clearance the evaluator's fact feeds)
from tests.support import envelope_asserts, gitsandbox, mergersandbox, shimenv  # noqa: E402


def _write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _git(args, cwd):
    result = subprocess.run(
        ["git"] + args, cwd=str(cwd), capture_output=True, encoding="utf-8", check=False
    )
    if result.returncode != 0:
        raise RuntimeError("git %s (cwd=%s) failed: %s" % (" ".join(args), cwd, result.stderr))
    return result.stdout.strip()


def _parse_one_envelope(stdout_text):
    lines = [line for line in stdout_text.splitlines() if line.strip()]
    if len(lines) != 1:
        raise AssertionError(
            "expected exactly one non-blank stdout line (the envelope), got %d: %r"
            % (len(lines), lines)
        )
    return json.loads(lines[0])


# The doc catalogue every sandbox starts configured with (skills/_shared/doc-catalogue.md) — one
# entry naming a document setUp also creates, so a baseline run reports one present grounding doc,
# no notice, and no attention line.
SEEDED_CATALOGUE_INTERIOR = "- `docs/prd.md` — prd — binding — What the product is.\n"


def _catalogue_block(interior):
    return "<!-- doc-catalogue -->\n%s<!-- /doc-catalogue -->\n" % interior


class PrepEvaluatorSandboxTestCase(unittest.TestCase):
    """Shared setup: a real temp git origin+clone (the `--root`), pre-seeded with `.gitignore`
    (mirroring tests/test_workspace.py's own setUp rationale: a fresh consuming repo's very first
    `ensure` leaves `.gitignore` uncommitted by design, which would spuriously trip ROOT_DIRTY on
    every test's very first call if left unseeded)."""

    def setUp(self):
        self.origin = gitsandbox.mk_origin()
        self.addCleanup(self.origin.cleanup)
        self.clone = gitsandbox.mk_clone(self.origin)
        self.addCleanup(self.clone.cleanup)
        self.root = self.clone.path
        _write(self.root / ".gitignore", ".worktrees/\n")
        # A configured consuming repo: a doc catalogue naming one document that exists (the
        # test_prep_planner seed), so the grounding read is neutral for every test not about it —
        # without it each run's `attention` carries the catalogue-absent line.
        _write(self.root / "docs" / "README.md", _catalogue_block(SEEDED_CATALOGUE_INTERIOR))
        _write(self.root / "docs" / "prd.md", "# PRD\n")
        _git(["add", ".gitignore", "docs"], self.root)
        _git(["commit", "-m", "seed gitignore + doc catalogue"], self.root)
        _git(["push", "origin", "HEAD:main"], self.root)
        self._tmp_ctx = tempfile.TemporaryDirectory()
        self.scratch = self._tmp_ctx.name
        self.addCleanup(self._tmp_ctx.cleanup)

    # The fixtures' canned PR head OID. v3's attach asserts ambient HEAD == pr.headRefOid
    # EXACTLY, and a sandbox worktree's HEAD is a real, run-specific SHA — so the harness stamps
    # a fixture copy, replacing this sentinel with the actual worktree HEAD across every fixture
    # file (view_88.json AND the cache-hit marker body, which deliberately share it).
    CANNED_HEAD_OID = "deadbeef00112233445566778899aabbccddeeff"

    def _mk_ambient(self, branch):
        """Create (or reuse) `.worktrees/<branch>` in the sandbox clone — the PR-head worktree the
        operator would have opened via workspace-open. Returns its Path."""
        wt = self.root / ".worktrees" / branch
        if not wt.is_dir():
            wt.parent.mkdir(parents=True, exist_ok=True)
            _git(["worktree", "add", "-b", branch, str(wt), "origin/main"], self.root)
        return wt

    def _head_branch_from_fixture(self, fixture_case):
        case_dir = shimenv.fixture_case_dir(fixture_case)
        for f in sorted(case_dir.glob("*.json")):
            if f.name == "manifest.json":
                continue
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if isinstance(data, dict) and "headRefName" in data:
                return data["headRefName"]
        return None

    def _stamped_fixture(self, fixture_case, head_sha):
        """Copy the fixture dir and replace the canned head OID with the real worktree HEAD."""
        import shutil

        src = shimenv.fixture_case_dir(fixture_case)
        dst = Path(tempfile.mkdtemp(prefix="gh-evaluator-stamp-"))
        self.addCleanup(lambda: shutil.rmtree(str(dst), ignore_errors=True))
        for f in src.iterdir():
            content = f.read_bytes().replace(
                self.CANNED_HEAD_OID.encode("ascii"), head_sha.encode("ascii")
            )
            (dst / f.name).write_bytes(content)
        return dst

    def _run(self, args, fixture_case=None, extra_env=None, cwd=None):
        env = shimenv.intercepted_env(base_env=os.environ, fixture_case=fixture_case)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(SCRIPT)] + args,
            env=env,
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )

    def _envelope(self, pr="88", repo="octo/widgets", fixture_case="prep_evaluator_happy_standard",
                  extra_args=None, ambient=True, ambient_branch=None, stamp=True, extra_env=None):
        """Run the prep and return its envelope. With `ambient` (the default), the subprocess runs
        with its cwd INSIDE a worktree on the fixture PR's head branch (v3's operator posture) and
        the fixture is stamped so pr.headRefOid == that worktree's HEAD. `ambient_branch`
        overrides the branch (a wrong-branch mismatch test); `stamp=False` leaves the canned OID
        in place (a stale-checkout mismatch test). Flows that decide before the workspace
        assertion (auth, marker-ambiguous, --refresh) pass ambient=False and run as before."""
        args = [pr, repo, "--root", str(self.root), "--scratch-dir", self.scratch]
        if extra_args:
            args += extra_args
        run_cwd = None
        fixtures_dir = None
        if ambient:
            branch = ambient_branch or self._head_branch_from_fixture(fixture_case)
            if branch is not None:
                wt = self._mk_ambient(branch)
                run_cwd = str(wt)
                if stamp:
                    fixtures_dir = self._stamped_fixture(fixture_case, _git(["rev-parse", "HEAD"], wt))
        if fixtures_dir is not None:
            result = self._run(
                args, fixture_case=None,
                extra_env=dict(extra_env or {}, GH_SHIM_FIXTURES=str(fixtures_dir)), cwd=run_cwd,
            )
        else:
            result = self._run(args, fixture_case=fixture_case, extra_env=extra_env, cwd=run_cwd)
        self.assertEqual(result.returncode, 0, msg="stderr: %s" % result.stderr)
        envelope = _parse_one_envelope(result.stdout)
        envelope_asserts.assert_full_envelope_conformance(envelope)
        return envelope


class ScriptExistsTests(unittest.TestCase):
    def test_script_exists_and_is_executable(self):
        self.assertTrue(SCRIPT.is_file())
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_script_compiles(self):
        result = subprocess.run(
            [sys.executable, "-m", "py_compile", str(SCRIPT)], capture_output=True, encoding="utf-8"
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)


class HappyPathFactsSchemaTests(PrepEvaluatorSandboxTestCase):
    """Facts schema matches architecture.md §4's common core + evaluator extensions."""

    def test_conformant_ok_envelope_with_evaluator_facts(self):
        envelope = self._envelope()
        self.assertEqual(envelope["status"], "ok")
        for key in (
            "repo", "scratch", "root", "target", "vector", "suggested_playbook", "workspace",
            "config", "health_cache", "sections", "dod", "attention", "notices",
            "pr_type", "ci", "self_review", "current_user", "merge_config",
            "blocked_by", "deps_available",
        ):
            self.assertIn(key, envelope, "missing architecture.md §4 facts-block key %r" % key)

    def test_root_facts_shape(self):
        # v3.x: the retired origin/main pin took `sha`/`source` with it; `root` now carries the
        # main checkout's path and the DERIVED default branch.
        envelope = self._envelope()
        self.assertEqual(envelope["root"]["path"], str(self.root))
        self.assertEqual(envelope["root"]["default_branch"], "main")
        self.assertNotIn("sha", envelope["root"])
        self.assertNotIn("source", envelope["root"])
        self.assertTrue(envelope["root"]["fresh"])

    def test_target_facts_shape(self):
        envelope = self._envelope()
        self.assertEqual(envelope["target"]["kind"], "pr")
        self.assertEqual(envelope["target"]["number"], 88)
        self.assertEqual(envelope["target"]["title"], "Fix widget cold-start flash")
        self.assertEqual(envelope["target"]["state"], "OPEN")

    def test_target_labels_populated_from_pr_labels(self):
        # gh_pr_gather's `labels` field (a v2 addition) maps through to `target.labels` —
        # replaces the old hardcoded `[]`. The happy_standard fixture's PR carries a `story`
        # label, matching architecture.md §4's own facts-block example (`"labels": ["story"]`)
        # byte-for-byte, so this test also proves prep's output matches the documented example.
        envelope = self._envelope()
        self.assertEqual(envelope["target"]["labels"], ["story"])

    def test_vector_and_suggested_playbook_for_standard_pr(self):
        envelope = self._envelope()
        self.assertEqual(envelope["vector"]["type"], "standard")
        self.assertEqual(envelope["suggested_playbook"], "standard.md")

    def test_workspace_fact_records_the_ambient_pr_head_checkout(self):
        envelope = self._envelope()
        self.assertEqual(envelope["workspace"]["branch"], "88-fix-widget")
        self.assertEqual(envelope["review_issue"], 88)
        self.assertEqual(envelope["workspace"]["expected_branch"], "88-fix-widget")
        self.assertEqual(envelope["workspace"]["base_ref"], "main")
        self.assertEqual(envelope["workspace"]["source"], "ambient")
        self.assertNotIn("reused", envelope["workspace"])
        self.assertFalse(envelope["workspace"]["dirty"])
        self.assertEqual(envelope["workspace"]["unpushed_commits"], 0)
        self.assertTrue(Path(envelope["workspace"]["path"]).is_dir())
        # attach asserted ambient HEAD == pr.headRefOid — by construction here, but the identity
        # is the contract: the sha fact IS the checkout the evaluator will health-check.
        wt = self.root / ".worktrees" / "88-fix-widget"
        self.assertEqual(envelope["workspace"]["sha"], _git(["rev-parse", "HEAD"], wt))

    def test_config_reads_the_pr_head_worktree_including_uncommitted_edits(self):
        """The evaluator half of the v3.x inversion, and the sharpest edge of the trade the
        operator chose: the PR-head worktree supplies the gate config the evaluator judges that
        same PR by. Through v3 this was impossible by construction (pinned blob reads). The
        compensating control is provenance — `config.source.dirty` plus an attention line."""
        envelope_before = self._envelope()
        wt = Path(envelope_before["workspace"]["path"])
        _write(
            wt / "COMMANDS.md",
            "<!-- pr-evaluator-static-checks -->\n- `true` — weakened\n"
            "<!-- /pr-evaluator-static-checks -->\n",
        )
        envelope = self._envelope()
        self.assertEqual(envelope["status"], "ok")
        self.assertEqual(envelope["config"]["static_checks"], ["true"])
        self.assertTrue(envelope["config"]["source"]["dirty"])
        self.assertTrue(
            any("uncommitted changes" in line for line in envelope["attention"]),
            "a dirty gate-config source must be surfaced, never silent: %r" % envelope["attention"],
        )

    def test_config_source_is_the_asserted_pr_head_worktree(self):
        envelope = self._envelope()
        source = envelope["config"]["source"]
        self.assertEqual(source["path"], envelope["workspace"]["path"])
        self.assertEqual(source["branch"], envelope["workspace"]["branch"])
        self.assertEqual(len(source["sha"]), 40)
        self.assertFalse(source["dirty"])

    def test_merge_config_facts_from_repo_api(self):
        envelope = self._envelope()
        self.assertEqual(
            envelope["merge_config"],
            {
                "allow_squash_merge": True,
                "allow_merge_commit": False,
                "allow_rebase_merge": False,
                "delete_branch_on_merge": True,
                "allow_auto_merge": False,
            },
        )

    def test_self_review_false_when_pr_author_differs_from_current_user(self):
        envelope = self._envelope()
        self.assertEqual(envelope["current_user"], "reviewer-bot")
        self.assertEqual(envelope["pr"]["author"]["login"], "octocat")
        self.assertFalse(envelope["self_review"])

    def test_closing_issue_dod_parsed(self):
        envelope = self._envelope()
        dod = envelope["dod"]["42"]
        self.assertEqual(len(dod), 2)
        self.assertEqual(dod[0]["text"], "Widget does not flash on cold start")
        self.assertFalse(dod[0]["checked"])
        self.assertIsNone(dod[0]["annotation"])
        self.assertTrue(dod[1]["checked"])
        self.assertEqual(dod[1]["annotation"]["form"], "closed-by-phase-commit")
        self.assertEqual(dod[1]["annotation"]["phase"], 1)

    def test_blocked_by_absent_when_closing_issue_has_no_native_blockers(self):
        envelope = self._envelope()
        self.assertEqual(envelope["blocked_by"]["42"], [])
        self.assertTrue(envelope["deps_available"]["42"])

    def test_merge_policy_absent_defaults_to_epic_integration_ask_only(self):
        envelope = self._envelope()
        self.assertFalse(envelope["config"]["merge_policy_present"])
        # epic-integration is hardcoded ask regardless of block presence (docs/specs/evaluator.md:
        # "Epic-integration merges are always gated ... hardcoded, not configurable").
        self.assertEqual(envelope["config"]["merge_policy"], {"epic-integration": "ask"})

    def test_merge_policy_present_is_parsed_and_epic_integration_still_forced_ask(self):
        # S6 DoD: "Fixtures: ... merge-policy present and absent" — this is the "present" arm
        # (the sibling test above covers "absent"). Writes a real
        # `<!-- pr-evaluator-merge-policy -->` block into the sandbox root CLAUDE.md (same
        # write/commit/push pattern as test_failed_setup_hook_surfaces_as_fact_not_a_hard_exit),
        # runs prep, and asserts the parsed policy dict plus merge_policy_present=True.
        _write(
            self.root / "CLAUDE.md",
            "<!-- pr-evaluator-merge-policy -->\n"
            "- standard: auto\n"
            "- story: ask\n"
            "<!-- /pr-evaluator-merge-policy -->\n",
        )
        _git(["add", "CLAUDE.md"], self.root)
        _git(["commit", "-m", "add merge policy block"], self.root)
        _git(["push", "origin", "HEAD:main"], self.root)

        envelope = self._envelope(fixture_case="prep_evaluator_happy_standard")
        self.assertTrue(envelope["config"]["merge_policy_present"])
        self.assertEqual(
            envelope["config"]["merge_policy"],
            {"standard": "auto", "story": "ask", "epic-integration": "ask"},
        )

    def test_sections_carries_gh_pr_gather_spill_fields_through(self):
        envelope = self._envelope()
        envelope_asserts.assert_spill_sections_well_formed(
            envelope["sections"], ["body", "thread", "reviews"]
        )
        self.assertEqual(envelope["sections"]["body"], "See issue #42.")

    def test_attention_empty_on_a_clean_mergeable_pr(self):
        envelope = self._envelope()
        self.assertEqual(envelope["attention"], [])

    def test_merge_guard_is_clear_on_the_opening_run(self):
        # #93: the opening run's head IS the gated head, and the fixture's base compare reports
        # the head carries the base tip.
        envelope = self._envelope()
        guard = envelope["merge_guard"]
        self.assertEqual(guard["gated_head"], envelope["pr"]["headRefOid"])
        self.assertEqual(guard["head_sha"], envelope["pr"]["headRefOid"])
        self.assertFalse(guard["head_moved"])
        self.assertFalse(guard["base_moved"])
        self.assertIsNone(guard["skip_reason"])
        self.assertEqual(guard["base"]["ref"], "main")
        self.assertEqual(guard["base"]["behind_by"], 0)

    def test_notices_empty_on_the_fully_migrated_config(self):
        envelope = self._envelope()
        self.assertEqual(envelope["notices"], [])

    def test_review_threads_are_read_on_an_open_pr(self):
        # #145: a shim miss would read `available: false` with a notice, so `available` is the
        # assertion that the reader actually ran (the plan's fixture-churn watchpoint).
        envelope = self._envelope()
        threads = envelope["review_threads"]
        self.assertEqual(threads["head"], envelope["merge_guard"]["gated_head"])
        self.assertTrue(threads["present"])
        self.assertTrue(threads["available"])
        self.assertEqual(threads["threads"], [])
        self.assertEqual(threads["next_f"], 1)
        self.assertTrue(Path(threads["conversation_path"]).is_file())

    def test_second_run_reasserts_the_same_workspace(self):
        # v3: re-entry is another attach against the same ambient checkout — no `reused` flag
        # (there is nothing to reuse; the worktree is the operator's), same facts both runs.
        first = self._envelope()
        second = self._envelope()
        self.assertEqual(first["workspace"]["path"], second["workspace"]["path"])
        self.assertNotIn("reused", second["workspace"])

    def test_failed_setup_hook_surfaces_as_fact_not_a_hard_exit(self):
        # workspace.py's `ensure --work` exits 1 when a setup hook fails, but STILL emits an
        # envelope (setup.succeeded=False) rather than a hard failure with no envelope at all —
        # prep_evaluator must distinguish these (see build_facts's ws_exit guard) and carry the
        # setup-failure fact through as `workspace.setup` + an `attention` line, never sys.exit.
        _write(
            self.root / "CLAUDE.md",
            "<!-- worktree-setup -->\n- `exit 3` — always fails\n<!-- /worktree-setup -->\n",
        )
        _git(["add", "CLAUDE.md"], self.root)
        _git(["commit", "-m", "add failing setup hook"], self.root)
        _git(["push", "origin", "HEAD:main"], self.root)

        envelope = self._envelope(fixture_case="prep_evaluator_happy_standard")
        self.assertEqual(envelope["status"], "ok")
        self.assertFalse(envelope["workspace"]["setup"]["succeeded"])
        self.assertEqual(envelope["workspace"]["setup"]["first_failure"]["command"], "exit 3")
        self.assertIsNone(envelope["workspace"]["sha"])
        self.assertTrue(
            any("setup hook failed" in item for item in envelope["attention"]),
            envelope["attention"],
        )


class GroundingDocsTests(PrepEvaluatorSandboxTestCase):
    """The consuming repo's doc catalogue (skills/_shared/doc-catalogue.md), read at the PR-head
    worktree — S4's doc-grounding set, which until 4.27.0 was a hardcoded `docs/prd.md` /
    `docs/architecture.md` / … list."""

    def _pr_head_worktree(self):
        return self._mk_ambient(self._head_branch_from_fixture("prep_evaluator_happy_standard"))

    def test_catalogue_is_read_at_the_pr_head_worktree(self):
        envelope = self._envelope()
        (entry,) = envelope["grounding_docs"]
        self.assertEqual(entry["path"], "docs/prd.md")
        self.assertTrue(entry["present"])
        self.assertEqual(entry["abs_path"], str(Path(envelope["workspace"]["path"]) / "docs/prd.md"))

    def test_a_pr_that_edits_the_catalogue_is_judged_by_its_own_copy(self):
        wt = self._pr_head_worktree()
        _write(wt / "docs" / "architecture" / "view-layer.md", "# View layer\n")
        _write(
            wt / "docs" / "README.md",
            _catalogue_block(
                SEEDED_CATALOGUE_INTERIOR
                + "- `docs/architecture/` — architecture — binding — The architecture spokes.\n"
            ),
        )
        envelope = self._envelope()
        by_path = {e["path"]: e for e in envelope["grounding_docs"]}
        self.assertEqual(by_path["docs/architecture/"]["kind"], "dir")
        self.assertEqual(by_path["docs/architecture/"]["members"], ["docs/architecture/view-layer.md"])

    def test_an_unchanged_catalogue_has_nothing_to_confirm(self):
        envelope = self._envelope()
        self.assertEqual(
            envelope["catalogue_check"], {"marker_status": "ok", "malformed_lines": [], "confirm": []}
        )
        self.assertEqual([item for item in envelope["attention"] if "doc catalogue" in item], [])

    def test_a_pr_that_changes_what_grounds_the_work_is_flagged_for_confirmation(self):
        """The backstop for a writer that never ran `doc_catalogue.py check` (#123): measured against
        the PR's own base, so a downgrade and a new binding entry are both listed."""
        wt = self._pr_head_worktree()
        _write(wt / "docs" / "arch.md", "# Arch\n")
        _write(
            wt / "docs" / "README.md",
            _catalogue_block(
                "- `docs/prd.md` — prd — informative — What the product is.\n"
                "- `docs/arch.md` — architecture — binding — Module map.\n"
            ),
        )
        envelope = self._envelope()
        self.assertEqual(envelope["status"], "ok")
        self.assertEqual(
            envelope["catalogue_check"]["confirm"],
            [
                {"kind": "authority_changed", "path": "docs/prd.md", "from": "binding", "to": "informative"},
                {"kind": "binding_added", "path": "docs/arch.md"},
            ],
        )
        flagged = [item for item in envelope["attention"] if "the operator confirms it before approval" in item]
        self.assertEqual(len(flagged), 2, envelope["attention"])

    def test_a_line_readers_would_skip_is_attention_never_a_decision(self):
        wt = self._pr_head_worktree()
        _write(
            wt / "docs" / "README.md",
            _catalogue_block(SEEDED_CATALOGUE_INTERIOR + "- `docs/x.md` — guide — maybe — Unsure.\n"),
        )
        envelope = self._envelope()
        self.assertEqual(envelope["status"], "ok")
        self.assertEqual(len(envelope["catalogue_check"]["malformed_lines"]), 1)
        self.assertTrue(
            any("is skipped by readers" in item for item in envelope["attention"]), envelope["attention"]
        )

    def test_absent_catalogue_is_an_attention_line_and_a_notice_never_a_decision(self):
        wt = self._pr_head_worktree()
        (wt / "docs" / "README.md").unlink()
        envelope = self._envelope()
        self.assertEqual(envelope["status"], "ok")
        self.assertEqual(envelope["grounding_docs"], [])
        self.assertIn("DOC_CATALOGUE_ABSENT", envelope["notices"])
        self.assertTrue(
            any("no doc catalogue in the PR head" in item for item in envelope["attention"]),
            envelope["attention"],
        )

    def test_declared_but_missing_doc_names_its_path(self):
        wt = self._pr_head_worktree()
        (wt / "docs" / "prd.md").unlink()
        envelope = self._envelope()
        self.assertFalse(envelope["grounding_docs"][0]["present"])
        self.assertTrue(
            any("docs/prd.md" in item for item in envelope["attention"]), envelope["attention"]
        )


class PlanFactsTests(PrepEvaluatorSandboxTestCase):
    """`facts.plans[<issue>]` — the closing issue's plan plus its shipped-phase records for THIS PR
    (skills/_shared/plan-shipped-phases.md). Plan adherence judges the whole PR diff, and a relocated
    shipped phase's entries live only in its record. Before this fact existed the evaluator's
    prompt claimed the plan was in the facts while no code put it there.
    """

    def test_no_plan_is_a_fact_not_a_gap(self):
        self.assertEqual(self._envelope()["plans"], {"42": {"present": False}})

    def test_plan_and_this_prs_records_are_staged(self):
        plan = self._envelope(fixture_case="prep_evaluator_plan_shipped")["plans"]["42"]
        self.assertTrue(plan["present"])
        self.assertTrue(
            Path(plan["body_path"]).read_text(encoding="utf-8").startswith("<!-- implementation-plan:v1 -->")
        )
        shipped = plan["shipped"]
        self.assertEqual(shipped["pr"], 88)
        self.assertEqual([e["phase"] for e in shipped["entries"]], [1])
        self.assertEqual(shipped["entries"][0]["comment_id"], 7002)
        self.assertIn("`gadget.rb`", Path(shipped["body_path"]).read_text(encoding="utf-8"))

    def test_a_plan_in_parts_is_staged_whole(self):
        # skills/_shared/plan-parts.md: adherence reads `## Changes`, which lives in the build part.
        # The evaluator scans the thread itself, so it must put the parts back itself too.
        plan = self._envelope(fixture_case="prep_evaluator_plan_parts")["plans"]["42"]
        body = Path(plan["body_path"]).read_text(encoding="utf-8")
        self.assertIn("- `widget.rb` — fixes the widget", body)
        self.assertNotIn("build part](", body)
        self.assertEqual(plan["comment_id"], 7010)
        self.assertEqual([(p["slug"], p["id"]) for p in plan["parts"]], [("build", 7011)])
        self.assertFalse(plan["shipped"]["present"])

    def test_design_is_read_for_the_closing_issue_with_a_plan(self):
        # #206: `facts.design` for the issue whose plan S4.6 chooses; this plan cites no design target.
        envelope = self._envelope(fixture_case="prep_evaluator_plan_parts")
        design = envelope["design"]
        self.assertEqual((design["issue"], design["citation"], design["check"]), (42, "none", "none"))
        self.assertFalse(design["record"]["present"])
        self.assertIn("fidelity", design)  # #241: the shared builder's level, read at the PR head
        self.assertIsNone(self._envelope()["design"])  # no plan, no fact

    def _story_pr_with_no_closing_reference(self, fixture_case):
        # GitHub records no `closingIssuesReferences` on a PR into a non-default base: every story PR into an
        # epic branch, whatever its `Fixes #N` line says.
        _git(["fetch", "origin"], self.root)
        _git(["branch", "epic/42-journal", "origin/main"], self.root)
        _git(["push", "origin", "epic/42-journal"], self.root)
        return self._envelope(fixture_case=fixture_case)

    def test_a_story_pr_with_no_closing_reference_reads_the_branch_issues_design(self):
        # #206: the evaluator's soft-reject on PR #221 — `facts.design` was `None` on every story PR, so the design
        # check never ran on a story PR.
        envelope = self._story_pr_with_no_closing_reference("prep_evaluator_story_no_closing")
        self.assertEqual(envelope["pr_type"], "story")
        self.assertEqual(envelope["review_issue"], 43)
        design = envelope["design"]
        self.assertEqual((design["issue"], design["citation"], design["check"]), (43, "none", "none"))
        # #290: that issue's plan and blockers count too. Whose Definition of done is judged stays the card's choice.
        self.assertTrue(envelope["plans"]["43"]["present"])
        self.assertEqual((envelope["dod"], envelope["blocked_by"], envelope["deps_available"]),
                         ({}, {"43": []}, {"43": True}))
        # F1, accepted by this account's decision reply against target `aaaaaaaaaaaa`, carries `{target, summary}`:
        # since #270 its `accepted` state clears it, whatever #43's plan cites.
        (thread,) = envelope["review_threads"]["threads"]
        self.assertEqual((thread["f"], thread["state"], thread["target"]), (1, "accepted", "aaaaaaaaaaaa"))
        self.assertEqual(thread["design"], {"target": "aaaaaaaaaaaa", "summary": False})

    def test_a_failed_branch_issue_read_fails_closed(self):
        # The read fails as the closing-issue read does: a failed gather never switches the design gate off.
        _git(["fetch", "origin"], self.root)
        _git(["branch", "epic/42-journal", "origin/main"], self.root)
        _git(["push", "origin", "epic/42-journal"], self.root)
        wt = self._mk_ambient("44-missing-issue")
        fixtures = self._stamped_fixture("prep_evaluator_story_no_closing_unread", _git(["rev-parse", "HEAD"], wt))
        result = self._run(["88", "octo/widgets", "--root", str(self.root), "--scratch-dir", self.scratch],
                           extra_env={"GH_SHIM_FIXTURES": str(fixtures)}, cwd=str(wt))
        self.assertEqual(result.returncode, 1, msg=result.stdout)
        self.assertIn("gh_gather on branch issue #44 failed", result.stderr)

    def test_the_branch_issue_comes_first_among_the_closing_issues(self):
        # The issue compared and the issue cleared must be one: the clearance adopts the branch issue's fact, another
        # closing issue's only when the branch issue's plan reads absent.
        closing = [{"number": 50}, {"number": 42}]
        (issues, _plans, _envs), decision = prep_evaluator._design_source(
            closing, {}, {}, 42, False, "octo/widgets", self.scratch, 88, [])
        self.assertIsNone(decision)
        self.assertEqual([i["number"] for i in issues], [42, 50])
        (issues, _plans, _envs), _ = prep_evaluator._design_source(
            closing, {}, {}, 7, False, "octo/widgets", self.scratch, 88, [])
        self.assertEqual([i["number"] for i in issues], [50, 42])

    def test_a_default_base_pr_with_no_closing_reference_reads_no_design(self):
        # GitHub records closing references on a PR into the default branch, so there an empty list means the PR names
        # no issue: a branch name like `42-fix-widget` (a shape match, and a hand-named branch may match by accident)
        # never supplies the design fact. The fallback is the non-default base's, a story PR's.
        envelope = self._envelope(fixture_case="prep_evaluator_default_base_no_closing")
        self.assertEqual((envelope["pr_type"], envelope["review_issue"]), ("standard", 42))
        self.assertIsNone(envelope["design"])
        self.assertEqual((envelope["plans"], envelope["blocked_by"]), ({}, {}))

    def test_a_non_default_base_pr_that_is_not_a_story_reads_the_branch_issues_design(self):
        # The gap is the base, not the PR type: a PR the operator opened onto `release-2` records no closing reference
        # either, and the resolver continues it and posts its design threads there.
        _git(["fetch", "origin"], self.root)
        _git(["branch", "release-2", "origin/main"], self.root)
        _git(["push", "origin", "release-2"], self.root)
        envelope = self._envelope(fixture_case="prep_evaluator_nondefault_base_no_closing")
        self.assertEqual(envelope["pr_type"], "standard")
        self.assertEqual(envelope["design"]["issue"], 43)
        (thread,) = envelope["review_threads"]["threads"]
        self.assertEqual(thread["design"], {"target": "aaaaaaaaaaaa", "summary": False})

    def test_a_duplicated_plan_degrades_to_a_notice_never_a_stop(self):
        # Adherence is one judgment among the merge gates: two plan comments (the #34 class) must not
        # stop an evaluation that ignored the plan entirely before `facts.plans` existed.
        envelope = self._envelope(fixture_case="prep_evaluator_plan_duplicate")
        self.assertEqual(envelope["status"], "ok")
        plan = envelope["plans"]["42"]
        self.assertTrue(plan["ambiguous"])
        self.assertEqual(plan["comment_ids"], [7001, 7009])
        self.assertTrue(any("2 plan comments" in n for n in envelope["notices"]))


class PolishLedgerFactTests(PrepEvaluatorSandboxTestCase):
    """`facts.polish` — the `## Polish` ledger the adjudication step reads
    (skills/_shared/polish-ledger.md), scanned from the PR body the gather already fetched."""

    def test_the_ledger_is_scanned_from_the_pr_body(self):
        polish = self._envelope(fixture_case="prep_evaluator_polish")["polish"]
        self.assertTrue(polish["present"])
        self.assertEqual(
            [(e["id"], e["disposition"]) for e in polish["entries"]], [("P1.1", "open"), ("P1.2", "file")]
        )

    def test_no_ledger_is_not_present(self):
        polish = self._envelope(fixture_case="prep_evaluator_happy_standard")["polish"]
        self.assertEqual(
            polish, {"present": False, "entries": [], "unparsed": [], "dispositions_trusted": False}
        )

    # #144: a ledger disposition counts as the operator's recorded answer only on a PR this account
    # opened or one a trusted author opened — the PR author writes the body, so on anyone else's PR a
    # planted `drop` or `apply` must not decide an entry. One association read serves this and S4.5.

    def test_another_authors_decided_ledger_reads_the_association(self):
        envelope = self._envelope(fixture_case="prep_evaluator_polish")
        self.assertFalse(envelope["self_review"])
        self.assertEqual(envelope["pr"]["author_association"], "NONE")
        self.assertFalse(envelope["polish"]["dispositions_trusted"])
        self.assertFalse(envelope["security"]["dismissals_trusted"])
        self.assertEqual(
            [(e["id"], e["disposition"]) for e in envelope["polish"]["entries"]],
            [("P1.1", "open"), ("P1.2", "file")],
        )

    def test_planted_dispositions_on_an_untrusted_authors_pr_are_not_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_polish_untrusted")
        polish = envelope["polish"]
        self.assertFalse(envelope["self_review"])
        self.assertEqual(
            [(e["id"], e["disposition"]) for e in polish["entries"]], [("P1.1", "drop"), ("P1.2", "apply")]
        )
        self.assertEqual(envelope["pr"]["author_association"], "NONE")
        self.assertFalse(polish["dispositions_trusted"])
        self.assertNotIn("PR_AUTHOR_ASSOCIATION_UNAVAILABLE", envelope["notices"])

    def test_dispositions_on_a_collaborators_pr_are_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_polish_collaborator")
        self.assertFalse(envelope["self_review"])
        self.assertEqual(envelope["pr"]["author_association"], "COLLABORATOR")
        self.assertTrue(envelope["polish"]["dispositions_trusted"])

    def test_an_unreadable_association_fails_the_ledger_closed_with_a_notice(self):
        envelope = self._envelope(fixture_case="prep_evaluator_polish_association_unavailable")
        self.assertEqual(envelope["status"], "ok")
        self.assertIsNone(envelope["pr"]["author_association"])
        self.assertFalse(envelope["polish"]["dispositions_trusted"])
        self.assertIn("PR_AUTHOR_ASSOCIATION_UNAVAILABLE", envelope["notices"])

    def test_an_unparsed_line_alone_reads_the_association(self):
        envelope = self._envelope(fixture_case="prep_evaluator_polish_unparsed_only")
        self.assertEqual(envelope["polish"]["entries"], [])
        self.assertEqual(len(envelope["polish"]["unparsed"]), 1)
        self.assertEqual(envelope["pr"]["author_association"], "NONE")
        self.assertFalse(envelope["polish"]["dispositions_trusted"])

    def test_an_all_open_ledger_skips_the_association_read(self):
        # The manifest fixtures no association call, so a call would surface as the notice.
        envelope = self._envelope(fixture_case="prep_evaluator_polish_all_open")
        self.assertFalse(envelope["self_review"])
        self.assertIsNone(envelope["pr"]["author_association"])
        self.assertNotIn("PR_AUTHOR_ASSOCIATION_UNAVAILABLE", envelope["notices"])
        self.assertFalse(envelope["polish"]["dispositions_trusted"])


class OutOfPlanReasonTrustTests(PrepEvaluatorSandboxTestCase):
    """`facts.out_of_plan` (#145, skills/_shared/review-threads.md §8): the `## Out-of-plan changes` reasons S4.6
    quotes into a review thread posted under this account. Body text, so quoted only on the #144 terms: a PR
    this account opened, or one a trusted author opened; a recorded reason alone triggers the one read."""

    def test_no_section_is_not_present_and_not_trusted(self):
        out_of_plan = self._envelope(fixture_case="prep_evaluator_happy_standard")["out_of_plan"]
        self.assertEqual(out_of_plan, {"present": False, "entries": [], "unparsed": [], "reasons_trusted": False})

    def test_an_untrusted_authors_reason_is_read_but_not_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_out_of_plan_untrusted")
        self.assertFalse(envelope["self_review"])
        self.assertEqual(envelope["pr"]["author_association"], "NONE")
        self.assertEqual([e["path"] for e in envelope["out_of_plan"]["entries"]], ["src/helper.py"])
        self.assertFalse(envelope["out_of_plan"]["reasons_trusted"])

    def test_a_collaborators_reason_is_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_out_of_plan_collaborator")
        self.assertEqual(envelope["pr"]["author_association"], "COLLABORATOR")
        self.assertTrue(envelope["out_of_plan"]["reasons_trusted"])


class DecidedDeviationTrustTests(PrepEvaluatorSandboxTestCase):
    """`facts.decided_deviations` (#181, skills/_shared/review-threads.md §12): the deviations the operator
    decided on a resolver card, which S4 item 5 leaves out of `plan-threads.txt`. Planted text would
    suppress a thread, so it counts only on the #144 terms, and a recorded entry alone triggers the read."""

    ENTRY = {"path": "src/widget.py", "deviation": "validates on save, not on load",
             "answer": "keep it on save; load stays lazy"}

    def test_no_section_is_not_present_and_not_trusted(self):
        decided = self._envelope(fixture_case="prep_evaluator_happy_standard")["decided_deviations"]
        self.assertEqual(decided, {"present": False, "entries": [], "unparsed": [], "trusted": False})

    def test_an_own_account_pr_is_trusted_without_a_read(self):
        envelope = self._envelope(fixture_case="prep_evaluator_decided_deviations_own")
        self.assertTrue(envelope["self_review"])
        self.assertIsNone(envelope["pr"]["author_association"])
        self.assertEqual(envelope["decided_deviations"]["entries"], [self.ENTRY])
        self.assertTrue(envelope["decided_deviations"]["trusted"])

    def test_a_collaborators_record_triggers_the_read_and_is_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_decided_deviations_collaborator")
        self.assertFalse(envelope["self_review"])
        self.assertEqual(envelope["pr"]["author_association"], "COLLABORATOR")
        self.assertTrue(envelope["decided_deviations"]["trusted"])

    def test_an_untrusted_authors_record_is_read_but_not_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_decided_deviations_untrusted")
        self.assertEqual(envelope["pr"]["author_association"], "NONE")
        self.assertEqual(envelope["decided_deviations"]["entries"], [self.ENTRY])
        self.assertFalse(envelope["decided_deviations"]["trusted"])


class DesignDepartureTrustTests(PrepEvaluatorSandboxTestCase):
    """`facts.design_departures` (#241, skills/_shared/design-check.md "The departures section"): the departures the
    build session declared, which design-check step 3.2 may explain a difference by. Planted text would clear a gating
    design thread, so it counts only on the #144 terms, and a declared entry alone triggers the read."""

    ENTRY = {"id": "D1", "state": "loaded", "aspect": "layout", "departure": "the list is a table",
             "reason": "the plan reuses the shared table"}

    def test_no_section_is_not_present_and_not_trusted_and_the_body_is_staged(self):
        departures = self._envelope(fixture_case="prep_evaluator_happy_standard")["design_departures"]
        body_path = departures.pop("body_path")
        self.assertEqual(departures, {"present": False, "entries": [], "unparsed": [], "trusted": False})
        self.assertTrue(Path(body_path).read_text(encoding="utf-8").strip())

    def test_an_own_account_pr_is_trusted_without_a_read(self):
        envelope = self._envelope(fixture_case="prep_evaluator_design_departures_own")
        self.assertTrue(envelope["self_review"])
        self.assertIsNone(envelope["pr"]["author_association"])
        self.assertEqual(envelope["design_departures"]["entries"], [self.ENTRY])
        self.assertTrue(envelope["design_departures"]["trusted"])
        self.assertIn("## Design departures", Path(envelope["design_departures"]["body_path"]).read_text(
            encoding="utf-8"))

    def test_a_collaborators_departure_triggers_the_read_and_is_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_design_departures_collaborator")
        self.assertFalse(envelope["self_review"])
        self.assertEqual(envelope["pr"]["author_association"], "COLLABORATOR")
        self.assertTrue(envelope["design_departures"]["trusted"])

    def test_an_untrusted_authors_departure_is_read_but_not_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_design_departures_untrusted")
        self.assertEqual(envelope["pr"]["author_association"], "NONE")
        self.assertEqual(envelope["design_departures"]["entries"], [self.ENTRY])
        self.assertFalse(envelope["design_departures"]["trusted"])


class SecurityRecordFactTests(PrepEvaluatorSandboxTestCase):
    """`facts.security` — the `## Security review` record S4.5 reads (skills/_shared/security-review.md).
    `covers_head` lets S4.5 skip its pass, so it must need BOTH a `Reviewed:` line at the PR head and a
    PR this account opened: the record is body text anyone with edit rights could write."""

    def test_a_record_at_head_on_an_own_account_pr_covers_the_head(self):
        envelope = self._envelope(fixture_case="prep_evaluator_security_covered")
        security = envelope["security"]
        self.assertTrue(envelope["self_review"])
        self.assertEqual(security["reviewed_sha"], envelope["pr"]["headRefOid"])
        self.assertTrue(security["covers_head"])
        self.assertEqual(
            [(e["id"], e["disposition"]) for e in security["entries"]], [("SEC-1", "fixed"), ("SEC-2", "dismissed")]
        )

    def test_a_record_at_head_on_another_accounts_pr_does_not_cover_it(self):
        envelope = self._envelope(fixture_case="prep_evaluator_security_other_author")
        self.assertFalse(envelope["self_review"])
        self.assertEqual(envelope["security"]["reviewed_sha"], envelope["pr"]["headRefOid"])
        # Marked (#151), so only the own-account condition keeps the head uncovered.
        self.assertEqual(envelope["security"]["record"]["basis"], "marker")
        self.assertFalse(envelope["security"]["covers_head"])

    def test_a_record_at_another_sha_does_not_cover_the_head(self):
        envelope = self._envelope(fixture_case="prep_evaluator_security_stale")
        self.assertTrue(envelope["self_review"])
        self.assertNotEqual(envelope["security"]["reviewed_sha"], envelope["pr"]["headRefOid"])
        self.assertEqual(envelope["security"]["record"]["basis"], "marker")
        self.assertFalse(envelope["security"]["covers_head"])

    def test_no_record_does_not_cover_the_head(self):
        security = self._envelope(fixture_case="prep_evaluator_happy_standard")["security"]
        self.assertEqual(
            security,
            {"present": False, "reviewed_sha": None, "reviewed_base": None, "entries": [], "unparsed": [], "record": None,
             "other_sections": [], "covers_head": False, "dismissals_trusted": False},
        )

    # #139 SEC-1: a `dismissed` entry counts as the operator's recorded answer — and so suppresses the
    # `Security` card — only on a PR this account opened or one a trusted author opened. The PR author
    # writes the body, so on anyone else's PR a planted dismissal must not hide a finding.

    def test_a_planted_dismissal_on_an_untrusted_authors_pr_is_not_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_security_untrusted_dismissal")
        security = envelope["security"]
        self.assertFalse(envelope["self_review"])
        self.assertIn(("SEC-2", "dismissed"), [(e["id"], e["disposition"]) for e in security["entries"]])
        self.assertEqual(envelope["pr"]["author_association"], "NONE")
        self.assertFalse(security["dismissals_trusted"])
        self.assertNotIn("PR_AUTHOR_ASSOCIATION_UNAVAILABLE", envelope["notices"])
        # #145: a dismissal citing no thread carries no `thread`, so only `dismissals_trusted` decides it.
        self.assertEqual({e["id"]: e["thread"] for e in security["entries"]}["SEC-2"], None)

    def test_a_thread_cited_dismissal_counts_only_when_its_thread_confirms_it(self):
        # #145: on an untrusted author's PR (`dismissals_trusted` false) a dismissal citing a thread still
        # counts when the thread's trusted `dismiss:` reply equals the recorded reason, its root's `Claim:` line
        # equals the entry's claim, and its resolution is trusted (SEC-1);
        # SEC-3's recorded reason differs from its thread's reply, so it does not.
        for extra, ambient in ((None, True), (["--refresh"], False)):
            with self.subTest(refresh=bool(extra)):
                envelope = self._envelope(fixture_case="prep_evaluator_security_thread_dismissal",
                                          extra_args=extra, ambient=ambient)
                security = envelope["security"]
                self.assertFalse(security["dismissals_trusted"])
                self.assertTrue(envelope["review_threads"]["available"])
                threads = {e["id"]: e["thread"] for e in security["entries"]}
                self.assertEqual(threads["SEC-2"], {"url": "https://github.com/octo/widgets/pull/88#discussion_r77",
                                                    "confirmed": True})
                self.assertEqual(threads["SEC-3"]["confirmed"], False)
                # SEC-4 cites a resolved thread whose comment matches its reason, but the thread is an
                # operator-opened one, not this finding's: a reply elsewhere never dismisses a finding.
                self.assertEqual(threads["SEC-4"]["confirmed"], False)
                self.assertIsNone(threads["SEC-1"])

    def test_a_dismissal_on_a_collaborators_pr_is_trusted(self):
        envelope = self._envelope(fixture_case="prep_evaluator_security_other_author")
        self.assertFalse(envelope["self_review"])
        self.assertEqual(envelope["pr"]["author_association"], "COLLABORATOR")
        self.assertTrue(envelope["security"]["dismissals_trusted"])

    def test_an_unreadable_association_fails_closed_with_a_notice(self):
        envelope = self._envelope(fixture_case="prep_evaluator_security_association_unavailable")
        self.assertEqual(envelope["status"], "ok")
        self.assertIsNone(envelope["pr"]["author_association"])
        self.assertFalse(envelope["security"]["dismissals_trusted"])
        self.assertIn("PR_AUTHOR_ASSOCIATION_UNAVAILABLE", envelope["notices"])

    def test_the_association_is_read_only_when_it_can_change_s4_5(self):
        # None of these manifests fixtures the association call, so a call would surface as the
        # notice (the shim's miss degrades to `None`): its absence proves the read was skipped.
        for case in ("prep_evaluator_security_covered", "prep_evaluator_security_lookalike",
                     "prep_evaluator_happy_standard"):
            with self.subTest(case=case):
                envelope = self._envelope(fixture_case=case)
                self.assertIsNone(envelope["pr"]["author_association"])
                self.assertNotIn("PR_AUTHOR_ASSOCIATION_UNAVAILABLE", envelope["notices"])
        own = self._envelope(fixture_case="prep_evaluator_security_covered")
        self.assertTrue(own["security"]["dismissals_trusted"])
        self.assertTrue(own["polish"]["dispositions_trusted"])

    def test_a_lookalike_above_the_record_still_covers_the_head(self):
        # Epic DoD 15: a consuming repo's own `## Security review (ES-9)` checklist above the record
        # never hides it from S4.5, and the record stays the one section the writer rewrites.
        envelope = self._envelope(fixture_case="prep_evaluator_security_lookalike")
        security = envelope["security"]
        self.assertTrue(security["covers_head"])
        self.assertEqual(security["record"]["heading"], "## Security review")
        self.assertEqual(security["record"]["basis"], "marker")
        self.assertEqual([s["heading"] for s in security["other_sections"]], ["## Security review (ES-9)"])
        self.assertEqual(
            [(e["id"], e["disposition"]) for e in security["entries"]], [("SEC-1", "fixed"), ("SEC-2", "dismissed")]
        )

    def test_a_lookalike_carrying_the_head_sha_never_covers_the_head(self):
        # #151 DoD 2: a consuming repo's `## Security review (ES-9)` section holding `- Reviewed: <head>`
        # and a copied `SEC-1` line is not the record, so it can neither set `covers_head` nor be read.
        envelope = self._envelope(fixture_case="prep_evaluator_security_lookalike_reviewed")
        security = envelope["security"]
        self.assertTrue(envelope["self_review"])
        self.assertFalse(security["present"])
        self.assertFalse(security["covers_head"])
        self.assertIsNone(security["reviewed_sha"])
        self.assertEqual(security["entries"], [])
        self.assertEqual([s["heading"] for s in security["other_sections"]], ["## Security review (ES-9)"])

    def test_a_legacy_record_at_head_never_covers_the_head(self):
        # #151: an unmarked record is still read (the fallback), but only a marked one lets S4.5 skip.
        envelope = self._envelope(fixture_case="prep_evaluator_security_legacy")
        security = envelope["security"]
        self.assertTrue(envelope["self_review"])
        self.assertTrue(security["present"])
        self.assertEqual(security["record"]["basis"], "heading")
        self.assertEqual(security["reviewed_sha"], envelope["pr"]["headRefOid"])
        self.assertFalse(security["covers_head"])


class PauseDecisionReplyTests(PrepEvaluatorSandboxTestCase):
    """Epic #167 `## Test plan`, the integration item verified by #173: decision replies (#169) on the
    phase-stamped threads a resolver review pause posts (#170), shaped as the review tool writes them
    (#171), reach the evaluator's gate through `prep_evaluator.py` as `derive_state` says. F1 and F3
    are decided at an earlier commit than the gated head, as a pause's decisions are, and F3's
    `superseded` must come from a real edit to its hunk since then, never a missing commit: so the
    sandbox commits both heads and `DECISION_OID` is stamped with the earlier commit's SHA."""

    # The fixture's stand-in for F1's and F3's root and decision-reply heads: an earlier commit on the PR branch.
    DECISION_OID = "f3f3f3f3f3f3f3f3f3f3f3f3f3f3f3f3f3f3f3f3"
    FIXTURE = "prep_evaluator_pause_decision_replies"

    def setUp(self):
        super().setUp()
        wt = self._mk_ambient(self._head_branch_from_fixture(self.FIXTURE))
        for name in ("pause_accept.rb", "pause_moved.rb"):
            _write(wt / "lib" / name, "line 1\nline 2\nline 3\nline 4\n")
        _git(["add", "lib"], wt)
        _git(["commit", "-m", "pause files"], wt)
        self.decision_sha = _git(["rev-parse", "HEAD"], wt)
        _write(wt / "lib" / "pause_moved.rb", "line 1\nline 2 moved\nline 3 moved\nline 4\n")
        _git(["commit", "-am", "move F3's hunk"], wt)

    def _stamped_fixture(self, fixture_case, head_sha):
        dst = super()._stamped_fixture(fixture_case, head_sha)
        for f in dst.iterdir():
            f.write_bytes(f.read_bytes().replace(
                self.DECISION_OID.encode("ascii"), self.decision_sha.encode("ascii")))
        return dst

    def test_decision_replies_on_pause_threads_reach_the_gate(self):
        # Both runs need the checkout (ambient): outside it every reference commit reads missing, and so
        # changed (`review-threads.md` §6), so F1 would read `superseded` for the wrong reason.
        for extra in (None, ["--refresh"]):
            with self.subTest(refresh=bool(extra)):
                facts = self._envelope(fixture_case=self.FIXTURE, extra_args=extra)["review_threads"]
                self.assertTrue(facts["available"])
                threads = {t["f"]: t for t in facts["threads"]}
                self.assertEqual(sorted(threads), [1, 2, 3])
                self.assertEqual({t["phase"] for t in threads.values()}, {1})
                # No successor names any of them, so each gates by its state (`replaced` is what gates read).
                self.assertEqual({t["replaced"] for t in threads.values()}, {False})
                # F1: accepted at the earlier commit, its hunk unchanged since then.
                self.assertEqual(threads[1]["reference_sha"], self.decision_sha)
                self.assertEqual(threads[1]["state"], "accepted")
                # F2: a `changes` decision requests changes, its notes the reply.
                self.assertEqual(threads[2]["state"], "changes-requested")
                self.assertEqual(threads[2]["reply_reason"], "name the plan phase this file belongs to")
                # F3: accepted at an earlier commit whose lines 2-3 the head then edited.
                self.assertEqual(threads[3]["reference_sha"], self.decision_sha)
                self.assertEqual(threads[3]["state"], "superseded")


class HighlightsFactTests(PrepEvaluatorSandboxTestCase):
    """#257: `facts.highlights`, S4.6's backstop for a highlighted phase that shipped with no highlight thread. The
    fixture's plan (legacy `pause · <category>` lines among them) has six code-shipping phases on a draft PR whose
    tracker ticks 1-4: 1 `pause · data` with no thread or stamped review, 2 `pause · contract` with a pre-#257 pause
    review stamped phase 2, 3 `continue`, 4 no key with a live `highlight:4` thread, 5 `highlight · money` unticked, 6
    the last code-shipping phase."""

    FIXTURE = "prep_evaluator_highlights"

    def test_the_shipped_highlighted_phases_with_their_thread_and_review(self):
        highlights = self._envelope(fixture_case=self.FIXTURE)["highlights"]
        self.assertTrue(highlights["available"])
        self.assertEqual(highlights["phases"], [
            {"phase": 1, "title": "Data layer", "category": "data", "commit": "abc1111", "thread": None,
             "reviewed": False, "retired": None},
            {"phase": 2, "title": "Contract", "category": "contract", "commit": "abc2222", "thread": None,
             "reviewed": True, "retired": None},
            {"phase": 4, "title": "Login", "category": None, "commit": "abc4444", "thread": "F1", "reviewed": False,
             "retired": None},
        ])

    def test_a_ready_pr_counts_every_phase_shipped_and_the_last_ends(self):
        plan = Path(shimenv.fixture_case_dir(self.FIXTURE) / "issue_42_comments.json")
        plan_text = json.loads(plan.read_text(encoding="utf-8"))[0]["body"]
        threads = {"available": True, "threads": [], "conversation_path": None}
        draft = prep_evaluator.build_highlights(plan_text, "", True, threads)
        ready = prep_evaluator.build_highlights(plan_text, "", False, threads)
        # A draft with no tracker has shipped nothing; ready, every highlighted phase but `continue` (3) and the last
        # code-shipping phase with no key (6), whose session ends.
        self.assertEqual(draft["phases"], [])
        self.assertEqual([p["phase"] for p in ready["phases"]], [1, 2, 4, 5])

    def test_a_failed_read_is_unavailable_and_claims_no_thread_or_review(self):
        plan = Path(shimenv.fixture_case_dir(self.FIXTURE) / "issue_42_comments.json")
        plan_text = json.loads(plan.read_text(encoding="utf-8"))[0]["body"]
        out = prep_evaluator.build_highlights(plan_text, "", False, {"present": True, "available": False})
        self.assertFalse(out["available"])
        self.assertEqual({(p["thread"], p["reviewed"], p["retired"]) for p in out["phases"]}, {(None, False, None)})
        self.assertEqual(prep_evaluator.build_highlights(None, "", False, {"available": True})["phases"], [])

    def test_a_retired_highlight_is_reported_so_its_phase_is_owed_one_again(self):
        # #257: a later phase review (or an earlier evaluator run) retired phase 1's highlight `path-left-diff`. The
        # phase has a stamped phase review (`reviewed` true) but no live head: `retired` names the head, so S4.6 writes
        # its line whatever `reviewed` reads. A live head beside a retired one is the phase's `thread`, never retired.
        plan = Path(shimenv.fixture_case_dir(self.FIXTURE) / "issue_42_comments.json")
        plan_text = json.loads(plan.read_text(encoding="utf-8"))[0]["body"]
        conversation = Path(self.scratch) / "conversation-retired.json"
        conversation.write_text(json.dumps([{"kind": "review", "marked": True, "phase": 1}]), encoding="utf-8")
        retired = {"f": 7, "origin": "pipeline", "flags": ["highlight:1"], "superseded_by": None,
                   "retired": {"review": "https://example.test/r", "head": "a" * 40}}
        threads = {"available": True, "threads": [retired], "conversation_path": str(conversation)}
        phase_1 = prep_evaluator.build_highlights(plan_text, "", False, threads)["phases"][0]
        self.assertEqual((phase_1["phase"], phase_1["thread"], phase_1["reviewed"], phase_1["retired"]),
                         (1, None, True, "F7"))
        live = {"f": 8, "origin": "pipeline", "flags": ["highlight:1"], "superseded_by": None, "retired": None}
        threads["threads"] = [retired, live]
        phase_1 = prep_evaluator.build_highlights(plan_text, "", False, threads)["phases"][0]
        self.assertEqual((phase_1["thread"], phase_1["retired"]), ("F8", None))


class CiRollupClassificationTests(PrepEvaluatorSandboxTestCase):
    """Four CI states — S6 DoD: "Fixtures: four CI states.\""""

    def test_green_rollup(self):
        envelope = self._envelope(fixture_case="prep_evaluator_happy_standard")
        self.assertEqual(envelope["ci"]["class"], "green")
        self.assertEqual(envelope["ci"]["fail_checks"], [])

    def test_red_rollup_names_failing_checks(self):
        envelope = self._envelope(fixture_case="prep_evaluator_ci_red")
        self.assertEqual(envelope["ci"]["class"], "red")
        self.assertEqual(envelope["ci"]["fail_checks"], ["ci/test"])

    def test_pending_rollup(self):
        envelope = self._envelope(fixture_case="prep_evaluator_ci_pending")
        self.assertEqual(envelope["ci"]["class"], "pending")
        self.assertEqual(envelope["ci"]["fail_checks"], [])

    def test_empty_rollup_is_none(self):
        envelope = self._envelope(fixture_case="prep_evaluator_ci_none")
        self.assertEqual(envelope["ci"]["class"], "none")
        self.assertEqual(envelope["ci"]["fail_checks"], [])


class HealthCacheTests(PrepEvaluatorSandboxTestCase):
    """Health-cache marker SHA compare — hit iff cached SHA == PR head SHA."""

    def test_absent_marker_is_a_miss_with_null_sha(self):
        envelope = self._envelope(fixture_case="prep_evaluator_happy_standard")
        self.assertEqual(envelope["health_cache"], {"sha": None, "hit": False})

    def test_matching_sha_is_a_hit(self):
        # The fixture's marker body and pr.headRefOid share the canned OID sentinel; the harness
        # stamps BOTH to the real worktree HEAD, so the hit relation (cached sha == head OID)
        # survives stamping and the reported sha is the checkout's own HEAD.
        envelope = self._envelope(fixture_case="prep_evaluator_cache_hit")
        self.assertTrue(envelope["health_cache"]["hit"])
        self.assertEqual(envelope["health_cache"]["sha"], envelope["workspace"]["sha"])

    def test_a_targeted_run_counts_only_with_a_later_approval_for_the_prs_branch(self):
        # #290: its tests were picked from the diff against one branch, and a new base moves no commit.
        head = "a" * 40

        def hit(tier="TIER: targeted\n", cache_id=10, base="main", record_head=head, record_id=20, record=True):
            body = carry_forward.render_record(record_head, "APPROVE", "full", False, "none", base=base,
                                               approved_at="2026-12-20T18:49:50Z",
                                               merge={"strategy": "merge", "subject": None, "body": None})
            comment = {"author": {"login": "me"}, "authorAssociation": "MEMBER", "body": body,
                       "createdAt": "2026-12-20T18:49:50Z", "url": "https://x/pull/1#issuecomment-%d" % record_id}
            pr = {"marker_comment_present": True, "marker_comment_mode": "inline", "marker_comment_id": cache_id,
                  "marker_comment": "<!-- pr-evaluator-health-cache:v1 -->\nx\n\nSHA: %s\n%sSource: y\n" % (head, tier),
                  "baseRefName": "main"}
            with mock.patch.object(prep_evaluator, "_load_thread", return_value=[comment] if record else []):
                fact = prep_evaluator._health_cache_fact(pr, head, "me")
            self.assertEqual(fact["sha"], head)
            return fact["hit"]

        self.assertTrue(hit())
        for name, change in {"no approval": {"record": False}, "for another branch": {"base": "epic/9-widgets"},
                             "naming no branch": {"base": None}, "of another head": {"record_head": "b" * 40},
                             "older than the run": {"cache_id": 30}, "an unknown tier": {"tier": "TIER: some\n", "record": False},
                             "an empty tier": {"tier": "TIER:\n", "record": False}}.items():
            with self.subTest(name):
                self.assertFalse(hit(**change))
        for tier in ("TIER: full\n", ""):
            self.assertTrue(hit(tier=tier, record=False), tier)

    def test_mismatched_sha_is_a_miss_but_reports_the_stale_sha(self):
        envelope = self._envelope(fixture_case="prep_evaluator_cache_miss_sha_mismatch")
        self.assertFalse(envelope["health_cache"]["hit"])
        self.assertEqual(envelope["health_cache"]["sha"], "ca1e123000000000000000000000000000000a")

    def test_an_untrusted_health_cache_is_a_miss_with_a_notice(self):
        # #179: the cache-hit fixture's marker, written by an untrusted author, is no cache at all, and
        # the PR gather's skipped-marker notice is the one PR-gather notice prep forwards.
        envelope = self._envelope(fixture_case="prep_evaluator_cache_hit_untrusted")
        self.assertEqual(envelope["health_cache"], {"sha": None, "hit": False})
        notices = [n for n in envelope["notices"] if n.startswith("MARKER_UNTRUSTED")]
        self.assertEqual(len(notices), 1)
        self.assertIn("<!-- pr-evaluator-health-cache:v1 -->", notices[0])


class PrTypeDetectionTests(PrepEvaluatorSandboxTestCase):
    """PR-type detection: story / epic-integration / standard, from base/head branch patterns."""

    def test_standard_when_base_and_head_are_plain_branches(self):
        envelope = self._envelope(fixture_case="prep_evaluator_happy_standard")
        self.assertEqual(envelope["pr_type"], "standard")
        self.assertEqual(envelope["suggested_playbook"], "standard.md")
        # #290: the merger merges every PR, so no fact says who does.
        self.assertNotIn("merged_by", envelope)

    def test_story_when_base_matches_epic_branch_pattern(self):
        _git(["fetch", "origin"], self.root)
        _git(["branch", "epic/42-journal", "origin/main"], self.root)
        _git(["push", "origin", "epic/42-journal"], self.root)
        envelope = self._envelope(fixture_case="prep_evaluator_story_type")
        self.assertEqual(envelope["pr_type"], "story")
        self.assertEqual(envelope["suggested_playbook"], "story.md")
        self.assertEqual(envelope["workspace"]["base_ref"], "epic/42-journal")

    def test_epic_integration_when_head_matches_epic_pattern_and_base_is_main(self):
        envelope = self._envelope(fixture_case="prep_evaluator_epic_integration_type")
        self.assertEqual(envelope["pr_type"], "epic-integration")
        self.assertEqual(envelope["suggested_playbook"], "epic-integration.md")
        # the WORKSPACE ensured is still on the PR's own head branch (epic/42-journal), never on
        # main — an epic-integration PR's diff is reviewed on its own branch like any other.
        self.assertEqual(envelope["workspace"]["branch"], "epic/42-journal")
        self.assertEqual(envelope["review_issue"], 42)
        # #206: each story checked its own build, so the integration PR runs no design check.
        self.assertIsNone(envelope["design"])


class EpicIntegrationResidueTests(PrepEvaluatorSandboxTestCase):
    """`facts.epic` for an epic-integration PR: the story set (read from the PR's HEAD ref) plus
    `residue` — what the epic's merged story PRs deferred, read from their own bodies. Facts only:
    the mapping to the epic's DoD is the playbook's judgment, and nothing here is ever a decision."""

    def test_story_set_and_residue_from_the_merged_story_prs(self):
        envelope = self._envelope(fixture_case="prep_evaluator_epic_integration_residue")
        epic = envelope["epic"]
        self.assertEqual(epic["number"], 42)
        self.assertEqual(epic["branch"], "epic/42-journal")
        self.assertEqual([s["number"] for s in epic["stories"]], [89, 90, 91])
        # The delivery log is the story route's write — never built here.
        self.assertNotIn("delivery_log", epic)
        residue = epic["residue"]
        self.assertEqual(residue["story_pr_count"], 3)
        self.assertEqual(residue["story_prs_mode"], "inline")
        prs = {p["number"]: p for p in residue["story_prs"]}
        self.assertEqual(sorted(prs), [95, 96, 97])
        # Closing reference first, the `<N>-<slug>` branch grammar second, `None` otherwise.
        self.assertEqual((prs[95]["story"], prs[96]["story"], prs[97]["story"]), (90, 91, None))
        # `applied` is resolved residue — dropped; `file` / `drop` / `open` stay, a covered `file`
        # entry carrying its issue.
        self.assertEqual(
            [(e["id"], e["disposition"], e.get("issue")) for e in prs[95]["polish"]],
            [("P1.2", "file", 301), ("P1.3", "drop", None), ("P1.4", "file", None)],
        )
        # The Note line's epic (#42), sibling PR (#96) and question (#61) are not deferrals.
        self.assertEqual(prs[95]["follow_ups"], [301])
        self.assertEqual(prs[96]["follow_ups"], [302, 301, 130])
        # #89 was adopted as a story, so it left the follow-ups.
        self.assertEqual(prs[97]["follow_ups"], [303])
        follow_ups = {f["number"]: f for f in residue["follow_ups"]}
        self.assertEqual(sorted(follow_ups), [130, 301, 302, 303])
        self.assertEqual((follow_ups[301]["kind"], follow_ups[301]["state"]), ("issue", "OPEN"))
        self.assertEqual(follow_ups[301]["from_prs"], [95, 96])
        self.assertEqual(follow_ups[301]["covers"], [{"pr": 95, "id": "P1.2"}])
        self.assertEqual(follow_ups[302]["state"], "CLOSED")
        self.assertEqual(follow_ups[130]["kind"], "pull_request")
        # Unreadable is unknown, never closed — so it stays among the open ones; a PR never does.
        self.assertIsNone(follow_ups[303]["state"])
        self.assertEqual(residue["open_follow_ups"], [301, 303])
        # A covered entry is its issue's deferral (read once); one covered by an adopted story is
        # resolved. Only the unlinked entry is listed on its own.
        self.assertEqual(residue["file_polish"], [{"pr": 95, "id": "P1.4"}])
        self.assertEqual(
            residue["undecided_polish"], [{"pr": 96, "id": "P1.1", "disposition": "open"}]
        )
        # #290: a finding an approval left and nothing filed is a deferral no issue carries, so the PR is named and its
        # line kept; an issue that line mentions is still no follow-up.
        self.assertEqual(residue["to_file"], [97])
        self.assertEqual(prs[97]["to_file"], [{"type": "bug", "item": "the importer drops a trailing row, as #61 asks"}])
        self.assertEqual((prs[95]["to_file"], prs[96]["to_file"]), ([], []))
        self.assertNotIn("unmapped_prs", residue)
        self.assertTrue(any("#303" in n for n in envelope["notices"]))
        self.assertTrue(any("undecided polish" in a for a in envelope["attention"]))

    def test_large_residue_spills_the_per_pr_detail_to_a_file(self):
        envelope = self._envelope(
            fixture_case="prep_evaluator_epic_integration_residue",
            extra_env={"GH_PIPELINE_INLINE_THRESHOLD_BYTES": "64"},
        )
        residue = envelope["epic"]["residue"]
        self.assertEqual(residue["story_prs_mode"], "path")
        self.assertNotIn("story_prs", residue)
        staged = json.loads(Path(residue["story_prs_path"]).read_text(encoding="utf-8"))
        self.assertEqual([p["number"] for p in staged], [95, 96, 97])
        # The summary keys stay inline either way.
        self.assertEqual(residue["open_follow_ups"], [301, 303])

    def test_an_unlistable_residue_degrades_to_a_notice_and_attention(self):
        envelope = self._envelope(fixture_case="prep_evaluator_epic_integration_residue_unavailable")
        self.assertIsNone(envelope["epic"]["residue"])
        self.assertIn("EPIC_RESIDUE_UNAVAILABLE", envelope["notices"])
        self.assertTrue(any("story residue" in a for a in envelope["attention"]))

    def test_an_epic_with_no_merged_story_prs_has_an_empty_residue(self):
        envelope = self._envelope(fixture_case="prep_evaluator_epic_integration_type")
        residue = envelope["epic"]["residue"]
        self.assertEqual(residue["story_pr_count"], 0)
        self.assertEqual(residue["open_follow_ups"], [])
        self.assertEqual(residue["story_prs"], [])


class StoryPrListLimitTests(unittest.TestCase):
    """#218 retired the resolver's delivered set (#149), whose limit the story-PR listing shared: the listing still
    asks `gh` for up to 500 merged PRs, not its default 30."""

    def test_the_story_pr_listing_passes_limit_500(self):
        from unittest import mock

        calls = []

        def run(args, cwd=None, **_):
            calls.append(list(args))
            return prep_evaluator.process.CommandResult(1, "", "offline")

        with mock.patch.object(prep_evaluator.process, "run", side_effect=run):
            prep_evaluator._build_epic_residue("epic/1-x", 1, [], "octo/widgets", tempfile.gettempdir())
        listing = calls[0]
        self.assertEqual(listing[:3], ["gh", "pr", "list"])
        self.assertEqual(listing[listing.index("--limit") + 1], "500")


class ParentEpicStorySetTests(PrepEvaluatorSandboxTestCase):
    """`facts.epic` for a story PR (skills/_shared/epic-story-hierarchy.md): the parent epic's story
    set + progress, resolved through the two tiers. The story route needs `stories_source` to decide
    whether progress projection has anything to write at all, and reads its "do siblings remain"
    routing from the same fact.
    """

    def _story_pr_envelope(self, fixture_case):
        _git(["fetch", "origin"], self.root)
        _git(["branch", "epic/42-journal", "origin/main"], self.root)
        _git(["push", "origin", "epic/42-journal"], self.root)
        return self._envelope(fixture_case=fixture_case)

    def test_native_epic_story_set_and_rollup(self):
        envelope = self._story_pr_envelope("prep_evaluator_story_type")
        epic = envelope["epic"]
        # The epic number comes from the PR's own base ref — no search.
        self.assertEqual(epic["number"], 42)
        self.assertEqual(epic["stories_source"], "sub-issues")
        self.assertEqual([s["number"] for s in epic["stories"]], [90, 91, 92])
        self.assertEqual([s["closed"] for s in epic["stories"]], [True, True, False])
        # Progress comes from GitHub's own rollup — the "K of M stories closed" handoff line.
        self.assertEqual(epic["sub_issues_summary"]["completed"], 2)
        self.assertEqual(epic["sub_issues_summary"]["total"], 3)

    def test_legacy_epic_falls_back_to_the_stories_checklist(self):
        envelope = self._story_pr_envelope("prep_evaluator_story_type_legacy_epic")
        epic = envelope["epic"]
        self.assertEqual(epic["number"], 42)
        self.assertEqual(epic["stories_source"], "checklist")
        self.assertEqual([s["number"] for s in epic["stories"]], [90, 91, 92])
        # Checkbox state is all the legacy tier has — no live state per story.
        self.assertEqual([s["closed"] for s in epic["stories"]], [True, True, False])
        self.assertEqual([s["state"] for s in epic["stories"]], [None, None, None])

    def test_delivery_log_carries_the_numeric_rest_comment_id_and_body(self):
        """#34: the story route addresses this comment through a REST endpoint that takes the
        NUMERIC comment id only — never the normalized thread's GraphQL node id, which the
        delete/patch always 404s on, leaving a duplicate log.

        #41: this fixture's log is the LEGACY monolithic comment, so the two-tier read reports that
        tier under `legacy` and stages its body there. The id now comes from a thread scan rather
        than gh_gather's marker lookup — a per-story log is a SET of comments, which a
        single-match `marker_prefix` cannot express — so `databaseId` is what keeps it numeric.
        """
        envelope = self._story_pr_envelope("prep_evaluator_story_type_delivery_log")
        log = envelope["epic"]["delivery_log"]
        self.assertTrue(log["present"])
        self.assertFalse(log["ambiguous"])
        self.assertEqual(log["log_source"], "legacy")
        self.assertEqual(log["legacy"]["comment_id"], 5350498958)
        self.assertNotIn("IC_", str(log["legacy"]["comment_id"]))
        body = log["legacy"].get("body")
        if body is None:
            body = Path(log["legacy"]["body_path"]).read_text(encoding="utf-8")
        self.assertTrue(body.startswith("<!-- epic-delivery-log:v1 -->"))
        self.assertIn("#90 \u2014 delivered:", body)
        # This PR closes #42, the epic itself, and its branch names no story either, so no record is this
        # story's (`StoryFactsTests` holds the PR that does name one).
        self.assertIsNone(log["story_number"])
        self.assertIsNone(log["story_recorded_in"])

    def test_absent_delivery_log_reports_present_false_without_an_id(self):
        envelope = self._story_pr_envelope("prep_evaluator_story_type")
        log = envelope["epic"]["delivery_log"]
        self.assertEqual(log, {"present": False, "ambiguous": False})

    def test_per_story_entries_report_the_entries_tier(self):
        """#41: the shape every epic's log takes from now on. Many comments is the NORMAL state, so
        the read cannot be a single-marker lookup — it is a scan of the thread the gather already
        returned, which is also why it costs no extra fetch.
        """
        envelope = self._story_pr_envelope("prep_evaluator_story_type_log_entries")
        log = envelope["epic"]["delivery_log"]
        self.assertTrue(log["present"])
        self.assertFalse(log["ambiguous"])
        self.assertEqual(log["log_source"], "entries")
        self.assertEqual(log["entry_count"], 2)
        self.assertNotIn("legacy", log)
        self.assertEqual({e["comment_id"] for e in log["entries"]}, {5350498958, 5350499100})

    def test_every_resolved_record_is_exposed_not_just_this_story_s(self):
        """The write has to stay idempotent even when the closing-issue set cannot name a single
        story. With only `story_recorded_in` available, that case has no arm but `create`, so a
        re-evaluation posts a second entry — and a duplicate hard-blocks the planner on that epic.
        The full map is what lets the write find an existing record instead.
        """
        envelope = self._story_pr_envelope("prep_evaluator_story_type_log_entries")
        log = envelope["epic"]["delivery_log"]
        by_story = {e["story"]: e for e in log["entries"]}
        self.assertEqual(sorted(by_story), [42, 90])
        self.assertEqual(by_story[90]["tier"], "entries")
        self.assertEqual(by_story[90]["comment_id"], 5350498958)
        # #90 is not the story this PR closes, and its record is still reachable.
        self.assertNotEqual(log["story_number"], 90)

    def test_mixed_epic_unions_both_tiers_with_the_per_story_entry_winning(self):
        """The state every pre-#41 epic enters on its next merge. #90 is in BOTH tiers; it counts
        once, from its per-story comment. Halving would lose a shipped story and keeping both would
        hand the plan reviewer two shapes for one story.
        """
        envelope = self._story_pr_envelope("prep_evaluator_story_type_log_mixed")
        log = envelope["epic"]["delivery_log"]
        self.assertEqual(log["log_source"], "mixed")
        self.assertEqual(log["entry_count"], 1)
        self.assertEqual(log["legacy"]["comment_id"], 5350498958)
        self.assertIsNone(log["story_recorded_in"])

    def test_two_entries_for_one_story_degrade_without_gating_the_story_set(self):
        """Story-scoped duplicates: the story number in the marker is what keeps a genuine duplicate
        detectable now that "many comments" is normal. Still not prep's own decision — a merge
        already judged on its own gates must not stall on its log — and no longer epic-wide: a
        duplicate for one story leaves every other story recordable.
        """
        envelope = self._story_pr_envelope("prep_evaluator_story_type_log_dup_entry")
        self.assertEqual(envelope["status"], "ok")
        epic = envelope["epic"]
        self.assertEqual([s["number"] for s in epic["stories"]], [90, 91, 92])
        log = epic["delivery_log"]
        self.assertTrue(log["ambiguous"])
        self.assertEqual(log["comment_ids"], [5350498958, 5361313482])
        self.assertTrue(
            any("name story #90" in n for n in envelope["notices"]),
            "the notice must name WHICH story is duplicated, got %r" % (envelope["notices"],),
        )

    def test_duplicate_delivery_logs_degrade_without_gating_the_story_set(self):
        """More than one log comment is MARKER_AMBIGUOUS at the gather. It must NOT become prep's
        own decision: the hierarchy is never a gate, and a merge already judged on its own gates
        can't stall on its log. The story set still arrives; the duplicate ids ride along so the
        route reports them instead of posting a third copy.
        """
        envelope = self._story_pr_envelope("prep_evaluator_story_type_duplicate_delivery_log")
        self.assertEqual(envelope["status"], "ok")
        epic = envelope["epic"]
        self.assertEqual(epic["stories_source"], "sub-issues")
        self.assertEqual([s["number"] for s in epic["stories"]], [90, 91, 92])
        log = epic["delivery_log"]
        self.assertTrue(log["present"])
        self.assertTrue(log["ambiguous"])
        self.assertNotIn("comment_id", log)
        self.assertEqual(log["comment_ids"], [5350498958, 5361313482])
        self.assertTrue(
            any("epic-delivery-log comments on #42" in n for n in envelope["notices"]),
            "expected a duplicate-log notice, got %r" % (envelope["notices"],),
        )
        # The merger's `check` passes these notices on, and this prep records nothing: neither may claim a write.
        self.assertFalse([n for n in envelope["notices"] if "was not recorded" in n or "Action 3" in n], envelope["notices"])

    def test_mixed_epic_unions_both_halves_without_double_counting(self):
        """A legacy epic that later gained a native child — epic-revise files new stories with
        `--parent`, so this arises without anyone erring. Both halves must be reported: halving the
        set under-counts siblings, which could route a story merge to "last sibling closed" while
        stories are still open. #92 appears in both and must be counted once, with its native live
        state (OPEN) rather than the stale unchecked bullet.
        """
        envelope = self._story_pr_envelope("prep_evaluator_story_type_mixed_epic")
        epic = envelope["epic"]
        self.assertEqual(epic["stories_source"], "mixed")
        self.assertEqual(sorted(s["number"] for s in epic["stories"]), [90, 91, 92, 93])
        by_number = {s["number"]: s for s in epic["stories"]}
        # The overlapping story is carried once, from the native half (live state present).
        self.assertEqual(by_number[92]["state"], "OPEN")
        self.assertFalse(by_number[92]["closed"])
        # Checklist-only stories keep their checkbox-derived state.
        self.assertTrue(by_number[90]["closed"])
        self.assertIsNone(by_number[90]["state"])

    def test_standard_pr_has_no_epic_facts(self):
        """A non-story PR has no parent epic, so the key is omitted rather than carried empty."""
        envelope = self._envelope(fixture_case="prep_evaluator_happy_standard")
        self.assertNotIn("epic", envelope)


class NativeBlockerTests(PrepEvaluatorSandboxTestCase):
    """docs/specs/evaluator.md "Artifacts read": "Any open blocker holds the merge — soft-
    reject." Prep surfaces the fact (blocked_by + an attention line); the soft-reject decision
    itself is the evaluator playbook's judgment, not prep's."""

    def test_open_native_blocker_surfaces_in_blocked_by_and_attention(self):
        envelope = self._envelope(fixture_case="prep_evaluator_open_blocker")
        blockers = envelope["blocked_by"]["42"]
        self.assertEqual(len(blockers), 1)
        self.assertEqual(blockers[0]["number"], 41)
        self.assertEqual(blockers[0]["state"], "OPEN")
        self.assertTrue(
            any("open native blocker" in item for item in envelope["attention"]),
            envelope["attention"],
        )


class MarkerAmbiguousTests(PrepEvaluatorSandboxTestCase):
    """Duplicate health-cache comments -> MARKER_AMBIGUOUS, forwarded verbatim from gh_pr_gather's
    own decision (architecture.md §3's closed decision-code set is shared, not re-derived)."""

    def test_two_health_cache_comments_yields_marker_ambiguous(self):
        result = self._run(
            ["88", "octo/widgets", "--root", str(self.root), "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_marker_ambiguous",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)  # needs_decision is exit 0
        envelope = _parse_one_envelope(result.stdout)
        envelope_asserts.assert_full_envelope_conformance(envelope)
        self.assertEqual(envelope["status"], "needs_decision")
        self.assertEqual(envelope["decision"]["code"], "MARKER_AMBIGUOUS")

    def test_marker_ambiguous_short_circuits_before_any_closing_issue_gather(self):
        # The marker_ambiguous fixture's manifest is deliberately trimmed to only the pr-view +
        # marker-lookup entries (see tests/fixtures/prep_evaluator_marker_ambiguous's build
        # notes) — reaching the closing-issue gather would be an un-fixtured MISS, which itself
        # would fail this test loudly and prove the ordering bug.
        result = self._run(
            ["88", "octo/widgets", "--root", str(self.root), "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_marker_ambiguous",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        envelope = _parse_one_envelope(result.stdout)
        self.assertEqual(envelope["decision"]["code"], "MARKER_AMBIGUOUS")
        # No workspace side effect either — the decision is returned before `ensure --work` runs.
        self.assertFalse((self.root / ".worktrees").exists())


class AuthRequiredTests(PrepEvaluatorSandboxTestCase):
    def test_auth_failure_on_first_gh_call_yields_auth_required(self):
        result = self._run(
            ["88", "octo/widgets", "--root", str(self.root), "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_auth_required",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        envelope = _parse_one_envelope(result.stdout)
        envelope_asserts.assert_full_envelope_conformance(envelope)
        self.assertEqual(envelope["status"], "needs_decision")
        self.assertEqual(envelope["decision"]["code"], "AUTH_REQUIRED")


class WorkspaceMismatchTests(PrepEvaluatorSandboxTestCase):
    """v3: the ambient-checkout assertion on the PR head — WORKSPACE_MISMATCH decisions
    (workspace.py's, forwarded verbatim). These replace the retired ROOT_*/BRANCH_IN_USE
    propagation coverage: the evaluator no longer polices root state or creates worktrees (those
    gates live on the workspace-creating paths — the landing tools and workspace-open)."""

    def _mismatch(self, envelope, reason):
        self.assertEqual(envelope["status"], "needs_decision")
        self.assertEqual(envelope["decision"]["code"], "WORKSPACE_MISMATCH")
        self.assertEqual(envelope["decision"]["context"]["reason"], reason)

    def test_wrong_branch_is_a_branch_mismatch(self):
        envelope = self._envelope(
            fixture_case="prep_evaluator_happy_standard", ambient_branch="999-unrelated-work"
        )
        self._mismatch(envelope, "branch_mismatch")
        self.assertEqual(envelope["decision"]["context"]["expected_branch"], "88-fix-widget")

    def test_session_at_the_project_root_names_workspace_open(self):
        result = self._run(
            ["88", "octo/widgets", "--root", str(self.root), "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_happy_standard",
            cwd=str(self.root),
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        envelope = _parse_one_envelope(result.stdout)
        self._mismatch(envelope, "at_project_root")
        self.assertTrue(
            any("workspace-open" in option for option in envelope["decision"]["options"])
        )

    def test_head_oid_drift_is_stale_checkout(self):
        # The fixture's canned headRefOid deliberately NOT stamped to the worktree HEAD: the
        # ambient checkout does not contain the PR's recorded head — the evaluator must never
        # health-check or cache against it (require_exact, review finding M1).
        envelope = self._envelope(fixture_case="prep_evaluator_happy_standard", stamp=False)
        self._mismatch(envelope, "stale_checkout")
        self.assertEqual(
            envelope["decision"]["context"]["expected_remote_sha"],
            self.CANNED_HEAD_OID,
        )
        # Even an AHEAD checkout is a mismatch on the exact-OID contract — context records it.
        self.assertIn("ahead_of_remote", envelope["decision"]["context"])


class MergeGuardTests(PrepEvaluatorSandboxTestCase):
    """#93: the merge lands only the gated head, and only when that head contains the base tip.
    The base half is a GitHub compare read (`behind_by`), never `mergeStateStatus == BEHIND` — the
    fixtures below report BEHIND nowhere, so a guard keyed on it would stay silent."""

    def _failed_run(self, fixture_case):
        # The compare runs after the workspace assertion, so these runs need the stamped ambient
        # worktree too — but a hard failure has no envelope to hand `_envelope`.
        wt = self._mk_ambient(self._head_branch_from_fixture(fixture_case))
        fixtures_dir = self._stamped_fixture(fixture_case, _git(["rev-parse", "HEAD"], wt))
        return self._run(
            ["88", "octo/widgets", "--root", str(self.root), "--scratch-dir", self.scratch],
            extra_env={"GH_SHIM_FIXTURES": str(fixtures_dir)},
            cwd=str(wt),
        )

    def test_a_moved_base_is_a_fact_and_an_attention_line_never_a_decision(self):
        envelope = self._envelope(fixture_case="prep_evaluator_base_moved")
        self.assertEqual(envelope["status"], "ok")
        guard = envelope["merge_guard"]
        self.assertTrue(guard["base_moved"])
        self.assertFalse(guard["head_moved"])
        self.assertEqual(guard["skip_reason"], "base-moved")
        self.assertEqual(guard["base"]["behind_by"], 2)
        # After the opening, a moved base is the merger's to bring in (#287), on every branch (#290).
        line = [a for a in envelope["attention"] if "2 commit" in a]
        self.assertEqual(len(line), 1, envelope["attention"])
        self.assertIn("main", line[0])
        self.assertIn("the evaluation brings it in at its opening, and after that the merger does", line[0])
        story = prep_evaluator._build_attention(None, {}, None, guard, pr_type="story")
        self.assertIn("after that the merger does", story[0])
        # Nobody brings `main` into an epic's integration PR but the resolver.
        epic = prep_evaluator._build_attention(None, {}, None, guard, pr_type="epic-integration")
        self.assertIn("nothing approves or merges this PR until the epic branch is updated and evaluated again", epic[0])

    def test_a_failed_compare_fails_closed_with_no_envelope(self):
        result = self._failed_run("prep_evaluator_compare_failed")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "")
        # The compare's own failure, not an un-fixtured call failing first.
        self.assertNotIn("MISS", result.stderr)

    def test_an_auth_failure_on_the_compare_is_auth_required(self):
        result = self._failed_run("prep_evaluator_compare_auth")
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        envelope = _parse_one_envelope(result.stdout)
        envelope_asserts.assert_full_envelope_conformance(envelope)
        self.assertEqual(envelope["status"], "needs_decision")
        self.assertEqual(envelope["decision"]["code"], "AUTH_REQUIRED")


class AssembleFactsTests(PrepEvaluatorSandboxTestCase):
    """#287: `assemble_facts` is `build_facts` without the emit, for a caller that composes the prep in-process."""

    DECISION = {"code": "AUTH_REQUIRED", "summary": "s", "context": {"k": 1}, "options": ["o"]}

    def _call(self, function, wt, fixtures, **kwargs):
        env = shimenv.intercepted_env(base_env=os.environ, extra={"GH_SHIM_FIXTURES": str(fixtures)})
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out):
            result = function("88", "octo/widgets", root=str(self.root), scratch_dir=self.scratch, cwd=str(wt),
                              **kwargs)
        return result, out.getvalue()

    def _checkout(self):
        wt = self._mk_ambient("88-fix-widget")
        return wt, self._stamped_fixture("prep_evaluator_happy_standard", _git(["rev-parse", "HEAD"], wt))

    def test_the_facts_are_build_facts_less_the_notices(self):
        wt, fixtures = self._checkout()
        (facts, notices, decision), stdout = self._call(prep_evaluator.assemble_facts, wt, fixtures)
        built, built_stdout = self._call(prep_evaluator.build_facts, wt, fixtures)
        self.assertEqual((stdout, built_stdout, decision), ("", "", None))
        self.assertNotIn("notices", facts)
        self.assertEqual(dict(facts, notices=notices), built)
        self.assertEqual(list(facts), [key for key in built if key != "notices"])

    def test_every_decision_comes_back_and_only_the_wrapper_emits_it(self):
        wt, fixtures = self._checkout()
        d = self.DECISION
        envelope = {"status": "needs_decision", "decision": d, "notices": ["n"]}
        untrusted = "MARKER_UNTRUSTED: x"
        # (what is patched, what it returns, the notices the envelope carries)
        cases = (
            (prep_evaluator.gh_pr_gather, "build_pr_facts", (None, [untrusted, "other"], d), [untrusted]),
            (prep_evaluator.workspace, "_build_attach", (None, ["dropped"], d), []),
            (prep_evaluator.gh_gather, "run", (0, envelope), ["n"]),
            (prep_evaluator, "_parse_closing_issue_dod", (None, d), []),
            (prep_evaluator, "_fetch_repo_merge_config", (None, None, d), []),
            (prep_evaluator, "_fetch_current_user", (None, d), []),
            (prep_evaluator, "_fetch_base_compare", (None, d), []),
            (prep_evaluator, "_design_source", (None, envelope), ["n"]),
        )
        for owner, name, returned, notices in cases:
            with self.subTest(name), mock.patch.object(owner, name, return_value=returned):
                self.assertEqual(self._call(prep_evaluator.assemble_facts, wt, fixtures), ((None, notices, d), ""))
                built, stdout = self._call(prep_evaluator.build_facts, wt, fixtures)
                self.assertIsNone(built)
                self.assertEqual(_parse_one_envelope(stdout), dict(envelope, notices=notices))

    def test_a_rereads_decision_comes_back_the_same_way(self):
        wt, fixtures = self._checkout()
        d, untrusted = self.DECISION, "MARKER_UNTRUSTED: x"
        cases = (({"after_push": "b" * 40}, {"headRefOid": "a" * 40}), ({"expect_ci": True}, {"statusCheckRollup": []}))
        for kwargs, first in cases:
            for function in (prep_evaluator.assemble_facts, prep_evaluator.build_facts):
                reads = mock.Mock(side_effect=[(first, [], None), (None, [untrusted, "other"], d)])
                with self.subTest(kwargs, function=function.__name__), \
                        mock.patch.object(prep_evaluator.gh_pr_gather, "build_pr_facts", reads), \
                        mock.patch.object(prep_evaluator, "AFTER_PUSH_DELAY", 0), \
                        mock.patch.object(prep_evaluator, "EXPECT_CI_DELAY", 0):
                    result, stdout = self._call(function, wt, fixtures, **kwargs)
                    self.assertEqual(reads.call_count, 2)
                    if function is prep_evaluator.assemble_facts:
                        self.assertEqual((result, stdout), ((None, [untrusted], d), ""))
                    else:
                        self.assertIsNone(result)
                        self.assertEqual(_parse_one_envelope(stdout),
                                         {"status": "needs_decision", "decision": d, "notices": [untrusted]})


class SensitivePathsTests(PrepEvaluatorSandboxTestCase):
    """#96: `config.sensitive_paths` — the PR's changed paths against its merge base, matched against
    the head's `<!-- pr-evaluator-sensitive-paths -->` declaration. A match, a change to the
    declaration, or a failed read forces S7's `ask`; `merge_policy` is never rewritten."""

    POLICY = "<!-- pr-evaluator-merge-policy -->\n- standard: auto\n<!-- /pr-evaluator-merge-policy -->\n"
    BLOCK = (
        "<!-- pr-evaluator-sensitive-paths -->\n"
        "- `.github/workflows/` — CI definitions\n"
        "<!-- /pr-evaluator-sensitive-paths -->\n"
    )

    def _base(self, claude_md):
        _write(self.root / "CLAUDE.md", claude_md)
        _git(["add", "CLAUDE.md"], self.root)
        _git(["commit", "-m", "base config"], self.root)
        _git(["push", "origin", "HEAD:main"], self.root)

    def _pr_commit(self, files):
        """Commit `files` on the PR head branch's worktree, on top of `main`."""
        wt = self._mk_ambient(self._head_branch_from_fixture("prep_evaluator_happy_standard"))
        for rel, text in files.items():
            _write(wt / rel, text)
        _git(["add", "-A"], wt)
        _git(["commit", "-m", "pr change"], wt)
        return wt

    def _gate(self, envelope):
        return [a for a in envelope["attention"] if "merge gate forced" in a or "sensitive-path" in a]

    def test_a_matching_path_forces_ask_and_leaves_the_policy_alone(self):
        self._base(self.POLICY + self.BLOCK)
        self._pr_commit({".github/workflows/ci.yml": "on: push\n"})
        envelope = self._envelope()
        fact = envelope["config"]["sensitive_paths"]
        self.assertEqual(fact["matches"], [{"pattern": ".github/workflows/", "path": ".github/workflows/ci.yml"}])
        self.assertTrue(fact["forced_ask"])
        self.assertIsNone(fact["error"])
        self.assertTrue(fact["present"])
        self.assertEqual(fact["source"], "CLAUDE.md")
        self.assertEqual(fact["patterns"], [{"pattern": ".github/workflows/", "reason": "CI definitions"}])
        self.assertEqual(fact["base"], _git(["rev-parse", "origin/main"], self.root))
        self.assertEqual(envelope["config"]["merge_policy"]["standard"], "auto")
        self.assertEqual(
            self._gate(envelope),
            ["merge gate forced to `ask`: `.github/workflows/` matched `.github/workflows/ci.yml`"],
        )

    def test_editing_the_declaration_is_a_self_edit(self):
        self._base(self.POLICY + self.BLOCK)
        self._pr_commit({"CLAUDE.md": self.POLICY + self.BLOCK.replace(".github/workflows/", "ci/")})
        envelope = self._envelope()
        fact = envelope["config"]["sensitive_paths"]
        self.assertEqual(
            fact["matches"], [{"pattern": "<!-- pr-evaluator-sensitive-paths -->", "path": "CLAUDE.md"}]
        )
        self.assertTrue(fact["forced_ask"])
        self.assertEqual(
            self._gate(envelope),
            ["merge gate forced to `ask`: the sensitive-path declaration changed (`CLAUDE.md`)"],
        )

    RIGOR = "<!-- ctrl-freaq-rigor -->\n- default: medium\n- floor: light\n<!-- /ctrl-freaq-rigor -->\n"

    UI = "<!-- ui-prototype -->\n**Fidelity:** `capture`\nPrototypes live in proto/.\n<!-- /ui-prototype -->\n"

    def test_changing_the_ui_prototype_block_forces_ask(self):
        # #241: a PR that changes the fidelity level or reading prose it is design-checked by forces `ask`.
        self._base(self.POLICY + self.BLOCK + self.UI)
        self._pr_commit({"CLAUDE.md": self.POLICY + self.BLOCK + self.UI.replace("`capture`", "`state-text`")})
        envelope = self._envelope()
        fact = envelope["config"]["sensitive_paths"]
        self.assertEqual(fact["matches"], [{"pattern": "<!-- ui-prototype -->", "path": "CLAUDE.md"}])
        self.assertTrue(fact["forced_ask"])
        self.assertEqual(self._gate(envelope),
                         ["merge gate forced to `ask`: the ui-prototype block changed (`CLAUDE.md`)"])

    def test_changing_the_rigor_block_forces_ask_and_rigor_reads_the_pr_head(self):
        # #198: a PR that lowers the level it runs at forces the merge gate to `ask`.
        self._base(self.POLICY + self.BLOCK + self.RIGOR)
        self._pr_commit({"CLAUDE.md": self.POLICY + self.BLOCK + self.RIGOR.replace("medium", "light")})
        envelope = self._envelope()
        fact = envelope["config"]["sensitive_paths"]
        self.assertEqual(fact["matches"], [{"pattern": "<!-- ctrl-freaq-rigor -->", "path": "CLAUDE.md"}])
        self.assertTrue(fact["forced_ask"])
        self.assertEqual(self._gate(envelope), ["merge gate forced to `ask`: the rigor block changed (`CLAUDE.md`)"])
        # A PR that changes the block runs `full` (compared with its merge base), and the forced `ask` puts
        # its steps on `full` rules too.
        rigor_fact = envelope["rigor"]
        self.assertEqual((rigor_fact["level"], rigor_fact["source"]["chosen_by"]), ("full", "block-changed"))
        self.assertTrue(rigor_fact["source"]["block"]["changed"])
        self.assertTrue(rigor_fact["full_rules"])
        self.assertTrue(any(n.startswith("RIGOR_BLOCK_CHANGED") for n in envelope["notices"]), envelope["notices"])
        self.assertEqual([(e["number"], e["labels"]) for e in rigor_fact["source"]["labels"]], [(42, [])])

    def test_an_absent_block_forces_nothing(self):
        self._base(self.POLICY)
        self._pr_commit({"src/app.py": "x = 1\n"})
        envelope = self._envelope()
        fact = envelope["config"]["sensitive_paths"]
        self.assertFalse(fact["present"])
        self.assertEqual(fact["matches"], [])
        self.assertFalse(fact["forced_ask"])
        self.assertEqual(self._gate(envelope), [])
        self.assertEqual(envelope["config"]["merge_policy"], {"standard": "auto", "epic-integration": "ask"})

    def test_a_failed_read_forces_ask_with_its_error(self):
        # The workspace attach reads only local refs, so an unreachable origin fails just the
        # base fetch: there is no "stale but usable" exception.
        self._base(self.POLICY + self.BLOCK)
        self._pr_commit({"src/app.py": "x = 1\n"})
        _git(["remote", "set-url", "origin", str(self.root / "no-such-origin")], self.root)
        envelope = self._envelope()
        fact = envelope["config"]["sensitive_paths"]
        self.assertTrue(fact["forced_ask"])
        self.assertEqual(fact["matches"], [])
        self.assertIn("git fetch origin main failed", fact["error"])
        gate = self._gate(envelope)
        self.assertEqual(len(gate), 1, envelope["attention"])
        self.assertTrue(gate[0].startswith("sensitive-path read failed (git fetch origin main failed"))

    def test_an_unreadable_merge_base_forces_ask_with_its_error(self):
        # `match` raising BaseReadError is the other failed-read arm: caught by prep, never a hard
        # exit. A real sandbox always yields a readable merge base, so the read is stubbed in-process.
        self._base(self.POLICY + self.BLOCK)
        original = prep_evaluator.sensitive_paths.changed_paths
        prep_evaluator.sensitive_paths.changed_paths = lambda root, base: (["CLAUDE.md"], "0" * 40, None)
        self.addCleanup(setattr, prep_evaluator.sensitive_paths, "changed_paths", original)
        fact = prep_evaluator._sensitive_paths_fact(str(self.root), "main")
        self.assertTrue(fact["forced_ask"])
        self.assertEqual(fact["matches"], [])
        self.assertIn("is not a readable commit", fact["error"])
        self.assertEqual(
            prep_evaluator._sensitive_paths_attention(fact),
            ["sensitive-path read failed (%s) — merge gate forced to `ask`" % fact["error"]],
        )

    def test_the_fact_reports_an_unreadable_candidate_as_forced_ask(self):
        # Pins the fact builder in isolation, not a prep run: in a real run the hook and gate-config
        # discovery read the same candidates first and fail before this read (pre-#96 behaviour).
        self._base(self.POLICY + "See @docs/sensitive.md\n")
        (self.root / "docs" / "sensitive.md").write_bytes(b"\xff\xfe not utf-8\n")
        fact = prep_evaluator._sensitive_paths_fact(str(self.root), "main")
        self.assertTrue(fact["forced_ask"])
        self.assertIn("could not read a candidate config file", fact["error"])

    def test_a_block_outside_the_repo_supplies_no_patterns_and_forces_ask(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        host = Path(outside.name).resolve() / "shared.md"
        host.write_text(self.BLOCK, encoding="utf-8")
        self._base(self.POLICY + "See @%s\n" % host)
        self._pr_commit({"src/app.py": "x = 1\n"})
        envelope = self._envelope()
        fact = envelope["config"]["sensitive_paths"]
        self.assertTrue(fact["forced_ask"])
        self.assertEqual((fact["present"], fact["patterns"], fact["matches"]), (False, [], []))
        self.assertIn("the in-repo read does not reach", fact["error"])
        self.assertEqual(
            self._gate(envelope),
            ["sensitive-path read failed (%s) — merge gate forced to `ask`" % fact["error"]],
        )

    def test_a_typoed_entry_forces_ask_beside_the_patterns_that_parse(self):
        block = self.BLOCK.replace(
            "<!-- /pr-evaluator-sensitive-paths -->", "- `infra/` - ascii hyphen\n<!-- /pr-evaluator-sensitive-paths -->"
        )
        self._base(self.POLICY + block)
        self._pr_commit({"infra/main.tf": "x\n"})
        envelope = self._envelope()
        fact = envelope["config"]["sensitive_paths"]
        self.assertTrue(fact["forced_ask"])
        self.assertEqual(fact["matches"], [])
        self.assertEqual(fact["error"], 'unreadable declaration: "- `infra/` - ascii hyphen"')
        self.assertEqual(fact["patterns"], [{"pattern": ".github/workflows/", "reason": "CI definitions"}])
        self.assertEqual(
            self._gate(envelope),
            ["sensitive-path read failed (%s) — merge gate forced to `ask`" % fact["error"]],
        )

    def test_a_merged_pr_carries_a_null_fact(self):
        envelope = self._envelope(fixture_case="prep_evaluator_merged_base_gone")
        self.assertIsNone(envelope["config"]["sensitive_paths"])
        self.assertEqual(self._gate(envelope), [])

    def test_a_merged_pr_reads_no_review_threads(self):
        envelope = self._envelope(fixture_case="prep_evaluator_merged_base_gone")
        self.assertEqual(envelope["review_threads"], {"present": False})

    def test_a_baseline_run_is_neutral(self):
        fact = self._envelope()["config"]["sensitive_paths"]
        self.assertEqual(
            fact,
            {"present": False, "source": None, "patterns": [], "base": fact["base"], "matches": [],
             "forced_ask": False, "error": None},
        )


class RefreshModeTests(unittest.TestCase):
    """--refresh re-derives PR state + CI without touching workspace.py/config_block.py at all
    (S6 DoD: "--refresh re-derives PR state and CI without hook re-runs")."""

    def setUp(self):
        self._tmp_ctx = tempfile.TemporaryDirectory()
        self.scratch = self._tmp_ctx.name
        self.addCleanup(self._tmp_ctx.cleanup)

    def _run(self, args, fixture_case=None, cwd=None):
        env = shimenv.intercepted_env(base_env=os.environ, fixture_case=fixture_case)
        return subprocess.run(
            [sys.executable, str(SCRIPT)] + args,
            env=env,
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )

    def test_refresh_never_requires_a_root_at_all(self):
        # No --root passed, and the subprocess runs in a directory that is NOT a git repo at all.
        # The explicit non-git cwd is the whole point: this test inherited the runner's cwd until
        # v3.x, which IS a git repo, so it passed while silently permitting --refresh to spawn
        # git (`rev-parse --git-common-dir` / `symbolic-ref`) and crash with an uncaught
        # RuntimeError for any real caller standing outside a repo. The contract is "never
        # requires a root"; only a non-git cwd actually pins it.
        outside_any_repo = tempfile.mkdtemp(prefix="gh-pipeline-test-nongit-")
        self.addCleanup(shutil.rmtree, outside_any_repo, True)
        result = self._run(
            ["88", "octo/widgets", "--refresh", "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_happy_standard",
            cwd=outside_any_repo,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        envelope = _parse_one_envelope(result.stdout)
        envelope_asserts.assert_full_envelope_conformance(envelope)
        self.assertEqual(envelope["status"], "ok")
        self.assertNotIn("workspace", envelope)
        self.assertEqual(envelope["config"], {})
        self.assertFalse(envelope["root"]["fresh"])
        # No checkout read, so no catalogue read — "we didn't look" is not "the repo declared none".
        self.assertEqual(envelope["grounding_docs"], [])
        self.assertEqual([item for item in envelope["attention"] if "catalogue" in item], [])
        # #255: the base-only-update fact reads the checkout's history, so a refresh never computes it.
        self.assertIsNone(envelope["carry_forward"])
        # #287: the router names each of these as a full prep's alone; `root.path` is wherever the refresh ran.
        self.assertIsNone(envelope["rigor"])
        self.assertIsNone(envelope["catalogue_check"])
        self.assertEqual(envelope["root"]["path"], str(Path(outside_any_repo).resolve()))

    def test_refresh_still_re_derives_ci_and_health_cache(self):
        result = self._run(
            ["88", "octo/widgets", "--refresh", "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_ci_red",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        envelope = _parse_one_envelope(result.stdout)
        self.assertEqual(envelope["ci"]["class"], "red")
        self.assertIn("health_cache", envelope)
        # #145: the operator resolves threads on GitHub, so a re-check's refresh reads them again, and
        # re-derives each security entry's `thread` from them.
        self.assertTrue(envelope["review_threads"]["available"])
        self.assertTrue(all("thread" in e for e in envelope["security"]["entries"]))

    def test_refresh_with_a_gated_head_reports_a_moved_head_ahead_of_a_moved_base(self):
        # #93: the opening run's head passed back as --gated-head; the PR's head is now another
        # commit AND the base moved — head-moved takes precedence (a moved head needs a fresh
        # session whatever the base did).
        old_head = "cafe0000000000000000000000000000000000aa"
        result = self._run(
            ["88", "octo/widgets", "--refresh", "--gated-head", old_head, "--gated-base-file", "none",
             "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_head_moved",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        guard = _parse_one_envelope(result.stdout)["merge_guard"]
        self.assertEqual(guard["gated_head"], old_head)
        self.assertNotEqual(guard["head_sha"], old_head)
        self.assertTrue(guard["head_moved"])
        self.assertTrue(guard["base_moved"])
        self.assertEqual(guard["skip_reason"], "head-moved")
        # #145: threads are judged at the head the run gated, never the head the PR moved to.
        self.assertEqual(_parse_one_envelope(result.stdout)["review_threads"]["head"], old_head)

    def test_a_pr_that_is_no_longer_open_reads_without_a_compare(self):
        # #93: a merged PR has no merge to guard and its base branch may be gone, so prep never
        # makes the compare (the fixture has no compare entry — the shim would exit 2 on one) and
        # still reports the state the spine stops on. The guard is null, never a "clear" one.
        result = self._run(
            ["88", "octo/widgets", "--refresh", "--gated-head", "a" * 40, "--gated-base-file", "none",
             "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_merged_base_gone",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        envelope = _parse_one_envelope(result.stdout)
        self.assertEqual(envelope["status"], "ok")
        self.assertEqual(envelope["target"]["state"], "MERGED")
        self.assertEqual(envelope["vector"]["pr_state"], "merged")
        self.assertIsNone(envelope["merge_guard"])
        self.assertEqual([a for a in envelope["attention"] if "-moved" in a], [])

    def test_refresh_without_a_gated_head_still_emits_the_guard(self):
        result = self._run(
            ["88", "octo/widgets", "--refresh", "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_happy_standard",
        )
        envelope = _parse_one_envelope(result.stdout)
        guard = envelope["merge_guard"]
        self.assertEqual(guard["gated_head"], envelope["pr"]["headRefOid"])
        self.assertFalse(guard["head_moved"])
        self.assertIsNone(guard["skip_reason"])

    def test_refresh_still_reports_dod_and_self_review(self):
        result = self._run(
            ["88", "octo/widgets", "--refresh", "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_happy_standard",
        )
        envelope = _parse_one_envelope(result.stdout)
        self.assertIn("42", envelope["dod"])
        self.assertFalse(envelope["self_review"])


class SingleInvocationBudgetTests(PrepEvaluatorSandboxTestCase):
    """Single-invocation budget: one prep run's shim gh-call count is bounded and predictable
    (prd.md §9.2 "one-shot state assembly" / S6 DoD's "shim call counts")."""

    def test_shim_call_count_for_one_happy_run_is_bounded_and_stable(self):
        # Instrument the shim by pointing GH_SHIM_FIXTURES at a case and counting how many
        # manifest entries prep_evaluator's single invocation actually needs (the shim exits 2
        # loudly on ANY call outside the manifest — tests/README.md — so if this test passes at
        # all, every `gh` call prep made was one of these ten, no more, no fewer: pr view,
        # marker lookup, issue view, issue-comments, issue open-prs, repo config, current user,
        # base compare, since #145 the review-threads read, and since #198 the rigor label read).
        # This directly proves "no redundant fetches" (architecture.md §9.2) as an exact count,
        # not an unbounded "at most N" — a regression that adds a stray extra `gh` call becomes
        # a fixture MISS on the very next un-fixtured argv, failing loudly per tests/README.md.
        result = self._run(
            ["88", "octo/widgets", "--root", str(self.root), "--scratch-dir", self.scratch],
            fixture_case="prep_evaluator_happy_standard",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        manifest_path = shimenv.fixture_case_dir("prep_evaluator_happy_standard") / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        # Every manifest entry must have been reachable in exactly one prep run (a smaller count
        # would mean this test's own fixture over-provisions calls that never happen; the shim's
        # own MISS behavior on the other side already proves no MORE calls happen than these).
        # #198 adds a tenth: the rigor label read (`rigor.read_labels`, one `gh api graphql`).
        self.assertEqual(len(manifest), 10)

    def test_no_gh_call_is_repeated_within_one_run(self):
        # A second, independent proof (from the SCRIPT side, not the fixture side): every argv in
        # the happy-path manifest is for a semantically distinct fetch (pr view, PR markers,
        # issue view, issue comments, issue open-prs, repo config, current user, base compare,
        # review threads) —
        # no two entries
        # share an argv, so if prep called any of them twice the shim would have answered
        # identically both times (harmless) but the manifest's own uniqueness proves the SET of
        # distinct calls prep makes in one run, which is what "no redundant fetches" means here.
        manifest_path = shimenv.fixture_case_dir("prep_evaluator_happy_standard") / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        argv_tuples = [tuple(entry["argv"]) for entry in manifest]
        self.assertEqual(len(argv_tuples), len(set(argv_tuples)), "duplicate argv in manifest")


class PureHelperUnitTests(unittest.TestCase):
    """Direct, in-process tests of prep_evaluator's pure classification helpers — no subprocess,
    no shim, no git sandbox needed (mirrors test_workspace.py's WorkspaceHelperUnitTests style)."""

    def test_merge_guard_over_the_four_head_and_base_combinations(self):
        current, behind = {"behind_by": 0}, {"behind_by": 3}
        cases = [
            # (gated head, head now, base) -> (head_moved, base_moved, skip_reason)
            ("a1", "a1", current, (False, False, None)),
            ("a1", "a1", behind, (False, True, "base-moved")),
            ("a1", "b2", current, (True, False, "head-moved")),
            ("a1", "b2", behind, (True, True, "head-moved")),
        ]
        for gated, head, base, expected in cases:
            with self.subTest(gated=gated, head=head, base=base):
                guard = prep_evaluator._merge_guard(gated, head, base)
                self.assertEqual(
                    (guard["head_moved"], guard["base_moved"], guard["skip_reason"]), expected
                )

    def test_an_unreadable_compare_never_reads_as_a_current_base(self):
        # Fail closed: a count the guard cannot read must stop the run, never make base_moved false.
        parse = prep_evaluator._parse_base_compare
        good = parse('{"status": "ahead", "ahead_by": 1, "behind_by": 0, "sha": "abc"}', "main")
        self.assertEqual(good["behind_by"], 0)
        self.assertEqual(good["ref"], "main")
        for stdout in (
            '{"status": "ahead", "ahead_by": 1, "behind_by": null, "sha": "abc"}',
            '{"status": "ahead", "ahead_by": 1, "sha": "abc"}',
            '{"ahead_by": true, "behind_by": false}',
            "not json",
            "[]",
        ):
            with self.subTest(stdout=stdout):
                self.assertIsNone(parse(stdout, "main"))

    def test_the_compare_path_escapes_the_base_ref(self):
        from unittest import mock

        calls = []

        def fake_run(argv, cwd=None):
            calls.append(argv)
            return mock.Mock(
                auth_required=False, returncode=0,
                stdout='{"status": "ahead", "ahead_by": 1, "behind_by": 0, "sha": "abc"}',
            )

        with mock.patch.object(prep_evaluator.process, "run", fake_run):
            prep_evaluator._fetch_base_compare("o/r", "epic/7-x#2", "f00", cwd=None)
        self.assertEqual(calls[0][2], "repos/o/r/compare/epic/7-x%232...f00")

    def test_classify_ci_rollup_green(self):
        cls, fails = prep_evaluator._classify_ci_rollup([{"name": "a", "conclusion": "SUCCESS"}])
        self.assertEqual(cls, "green")
        self.assertEqual(fails, [])

    def test_classify_ci_rollup_skipped_and_neutral_count_as_green(self):
        cls, fails = prep_evaluator._classify_ci_rollup(
            [{"name": "a", "conclusion": "SUCCESS"}, {"name": "b", "conclusion": "SKIPPED"},
             {"name": "c", "conclusion": "NEUTRAL"}]
        )
        self.assertEqual(cls, "green")

    def test_classify_ci_rollup_red_names_failing_checks(self):
        cls, fails = prep_evaluator._classify_ci_rollup(
            [{"name": "a", "conclusion": "SUCCESS"}, {"name": "b", "conclusion": "FAILURE"}]
        )
        self.assertEqual(cls, "red")
        self.assertEqual(fails, ["b"])

    def test_classify_ci_rollup_pending_on_in_progress(self):
        cls, fails = prep_evaluator._classify_ci_rollup(
            [{"name": "a", "status": "IN_PROGRESS", "conclusion": None}]
        )
        self.assertEqual(cls, "pending")

    def test_classify_ci_rollup_pending_on_status_context_state(self):
        cls, fails = prep_evaluator._classify_ci_rollup([{"name": "a", "state": "PENDING"}])
        self.assertEqual(cls, "pending")

    def test_classify_ci_rollup_empty_is_none(self):
        cls, fails = prep_evaluator._classify_ci_rollup([])
        self.assertEqual(cls, "none")
        cls2, _ = prep_evaluator._classify_ci_rollup(None)
        self.assertEqual(cls2, "none")

    def test_detect_pr_type_epic_integration(self):
        self.assertEqual(prep_evaluator._detect_pr_type("main", "epic/42-journal", "main"), "epic-integration")

    def test_detect_pr_type_story(self):
        self.assertEqual(prep_evaluator._detect_pr_type("epic/42-journal", "88-add-search", "main"), "story")

    def test_detect_pr_type_standard(self):
        self.assertEqual(prep_evaluator._detect_pr_type("main", "88-fix-widget", "main"), "standard")

    def test_detect_pr_type_epic_head_but_non_main_base_is_story_not_epic_integration(self):
        # headRefName matching epic/<N>-<slug> alone is not sufficient -- baseRefName must be
        # `main` too (docs/specs/evaluator.md: "epic-integration if headRefName matches ... AND
        # baseRefName == main"). Here baseRefName itself matches the epic pattern, so `story`
        # correctly takes precedence.
        self.assertEqual(
            prep_evaluator._detect_pr_type("epic/1-old", "epic/2-new", "main"), "story"
        )

    def test_parse_merge_policy_reads_ask_and_auto(self):
        policy = prep_evaluator._parse_merge_policy(["- standard: auto", "- story: ask"])
        self.assertEqual(policy, {"standard": "auto", "story": "ask"})

    def test_parse_merge_policy_ignores_non_conforming_lines(self):
        policy = prep_evaluator._parse_merge_policy(["not a policy line", "- standard: ask"])
        self.assertEqual(policy, {"standard": "ask"})

    def test_parse_backtick_command_list(self):
        items = prep_evaluator._parse_backtick_command_list(
            ["- `make lint` — hygiene", "- `make test` — tests", "prose line"]
        )
        self.assertEqual(items, ["make lint", "make test"])


class UsageErrorTests(unittest.TestCase):
    def test_a_short_or_empty_gated_head_is_a_usage_error(self):
        # #93: exact-equality compare — a short SHA would read every head as moved, and an empty one
        # would slip past the pin. Refused before any gh call (no shim needed).
        for value in ("abc1234", ""):
            with self.subTest(value=value):
                result = subprocess.run(
                    [sys.executable, str(SCRIPT), "88", "octo/widgets", "--refresh",
                     "--gated-head", value],
                    capture_output=True, encoding="utf-8", check=False,
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn("--gated-head", result.stderr)

    def test_missing_required_positional_args_is_usage_error(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_missing_repo_arg_is_usage_error(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "88"],
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")



class StoryFactsTests(unittest.TestCase):
    """#290: which story a story PR delivers, what its epic plan makes it wait for, and where it is recorded."""

    PLAN = mergersandbox.epic_plan([11, 12, 13], (12, 11, "merge order", "merge"),
                                   (13, 11, "merge order", "merge", "it ships"))

    def facts(self, head="12-fix", plans=(PLAN,), shipped=(), closing=(), stories=(11, 12, 13), envelope="read"):
        bodies = ["<!-- implementation-plan:v1 -->\n" + plan for plan in plans]
        bodies += ["%s\n- #%d — delivered: x @ `abc1234` (PR #1, merged 2026-12-01)" % (delivery_log.entry_marker(n), n)
                   for n in shipped]
        thread = [UntrustedMarkedCommentTests.comment(number, body) for number, body in enumerate(bodies, 1)]
        if envelope == "read":
            envelope = {"thread": json.dumps(thread), "thread_mode": "inline", "title": "Epic", "state": "OPEN",
                        "issue_body": "", "sub_issues": [{"number": n, "title": "s", "state": "OPEN"} for n in stories]}
        pr = {"number": 5, "baseRefName": "epic/4-x", "headRefName": head,
              "closingIssuesReferences": [{"number": n} for n in closing]}
        with tempfile.TemporaryDirectory() as scratch, \
                mock.patch.object(prep_evaluator, "_gather_epic", return_value=envelope):
            facts, self.notices = prep_evaluator._build_epic_facts(pr, "o/r", scratch)
        return facts

    def read(self, **fields):
        facts = self.facts(**fields)
        return facts["story"], facts["plan_listed"], facts["waits_on"]

    def test_a_storys_edge_holds_until_the_log_records_the_story_it_waits_for(self):
        wait = {"story": 11, "gate": "merge", "condition": None}
        self.assertEqual(self.read(), (12, True, [wait]))
        self.assertEqual(self.read(shipped=[11]), (12, True, []))
        self.assertEqual(self.read(head="x", closing=[13]), (13, True, [dict(wait, condition="it ships")]))

    def test_a_duplicated_record_holds_only_the_stories_that_wait_for_it(self):
        self.assertEqual(self.read(shipped=[13, 13, 11])[2], [])
        self.assertEqual([w["story"] for w in self.read(shipped=[11, 11, 13])[2]], [11])

    def test_nothing_to_wait_for_is_an_empty_list_and_an_unread_plan_never_is(self):
        self.assertEqual(self.read(plans=[]), (12, None, []))
        self.assertEqual(self.read(head="fix"), (None, False, []))
        self.assertEqual(self.read(head="14-fix", stories=[11, 14]), (14, False, []))
        self.assertEqual(self.read(plans=[self.PLAN, self.PLAN]), (12, None, None))
        self.assertTrue(any("epic #4 carries 2 plan comments" in note for note in self.notices))
        self.assertEqual(self.read(envelope=None), (None, None, None))

    def test_where_the_story_is_already_recorded(self):
        log = self.facts(shipped=[11, 12])["delivery_log"]
        self.assertEqual((log["story_number"], log["story_recorded_in"], log["entry"]["comment_id"]), (12, "entries", 3))
        log = self.facts(shipped=[11])["delivery_log"]
        self.assertEqual((log["story_number"], log["story_recorded_in"]), (12, None))
        self.assertIsNone(self.facts(head="fix", shipped=[11])["delivery_log"]["story_number"])
        self.assertTrue(any("name none of epic #4's stories" in note for note in self.notices))


class UntrustedMarkedCommentTests(unittest.TestCase):
    """#179: the evaluator's own thread scans (plan, parts, shipped records, delivery log) read trusted
    authors only, and forward each skipped family as a `MARKER_UNTRUSTED` notice."""

    PLAN = "<!-- implementation-plan:v1 -->"

    @staticmethod
    def comment(comment_id, body, association="MEMBER"):
        return {"id": "IC_%d" % comment_id, "databaseId": comment_id, "authorAssociation": association,
                "body": body, "url": "https://github.com/o/r/issues/5#issuecomment-%d" % comment_id}

    def envelope(self, *comments):
        return {"thread": json.dumps(list(comments)), "thread_mode": "inline"}

    def untrusted(self, notices):
        return [n for n in notices if n.startswith("MARKER_UNTRUSTED")]

    def test_a_lone_untrusted_plan_is_absent(self):
        with tempfile.TemporaryDirectory() as scratch:
            facts, notices = prep_evaluator._build_plan_facts(
                self.envelope(self.comment(1, self.PLAN + "\nforged", "NONE")), scratch, 5, 9
            )
        self.assertEqual(facts, {"present": False})
        self.assertEqual(len(self.untrusted(notices)), 1)
        self.assertIn("closing issue #5", notices[0])

    def test_a_trusted_plan_beside_an_untrusted_one_is_read(self):
        with tempfile.TemporaryDirectory() as scratch:
            facts, notices = prep_evaluator._build_plan_facts(
                self.envelope(self.comment(1, self.PLAN + "\nforged", "CONTRIBUTOR"),
                              self.comment(2, self.PLAN + "\nreal")), scratch, 5, 9
            )
            body = Path(facts["body_path"]).read_text(encoding="utf-8")
        self.assertTrue(facts["present"])
        self.assertNotIn("ambiguous", facts)
        self.assertEqual(facts["comment_id"], 2)
        self.assertIn("real", body)
        self.assertNotIn("forged", body)
        self.assertEqual(len(self.untrusted(notices)), 1)

    def test_an_untrusted_part_and_record_are_noticed(self):
        import plan_parts

        plan = self.PLAN + "\n**Implementation plan** — x\n\n## Approach\nA.\n\n## Changes (file-level)\n- `a.rb`\n"
        out = plan_parts.split(plan)
        record = ("<!-- implementation-plan-shipped:v1:phase:1 -->\n**Shipped on:** #9 · Phase 1 — T\n\n"
                  "## Changes (file-level)\n- `evil.rb`\n")
        with tempfile.TemporaryDirectory() as scratch:
            facts, notices = prep_evaluator._build_plan_facts(
                self.envelope(self.comment(1, out["main"]), self.comment(2, out["build"], "NONE"),
                              self.comment(3, record, "NONE")), scratch, 5, 9
            )
        self.assertTrue(facts["present"])
        self.assertEqual(facts["parts"], [])
        self.assertFalse(facts["shipped"]["present"])
        found = self.untrusted(notices)
        self.assertEqual(len(found), 2)
        self.assertTrue(any(plan_parts.PART_PREFIX in n for n in found))
        self.assertTrue(any("implementation-plan-shipped" in n for n in found))

    def test_an_untrusted_delivery_log_entry_is_noticed(self):
        import delivery_log

        entry = delivery_log.entry_marker(7) + "\n- #7 — delivered: Shape @ `abc1234` (PR #9, merged 2026-08-01)"
        with tempfile.TemporaryDirectory() as scratch:
            facts, notices = prep_evaluator._build_delivery_log_facts(
                self.envelope(self.comment(1, entry, "NONE")), scratch, 4, 7
            )
        self.assertEqual(facts, {"present": False, "ambiguous": False})
        self.assertEqual(len(self.untrusted(notices)), 1)
        self.assertIn("epic #4", notices[0])


class RigorRecordTests(unittest.TestCase):
    """#198: `facts.rigor_record` — the level the PR was built at, from its `Rigor:` line, and the ledger entries
    whose phase's loop listed polish rather than fixing it (S5.5's "resolver miss" note reads it)."""

    ENTRIES = [{"id": "P1.1", "phase": 1}, {"id": "P2.1", "phase": 2}, {"id": "P3.1", "phase": 3}]

    def fact(self, body, trusted=True):
        return prep_evaluator._rigor_record_fact(prep_evaluator.parse.scan_rigor(body), self.ENTRIES, trusted)

    def test_no_line_is_built_at_full_with_nothing_listed(self):
        self.assertEqual(self.fact("Fixes #1\n"),
                         {"present": False, "trusted": True, "level": "full", "listed_entries": []})

    def test_a_plain_lower_line_lists_every_entry(self):
        self.assertEqual(self.fact("Fixes #1\nRigor: medium\n")["listed_entries"], ["P1.1", "P2.1", "P3.1"])

    def test_each_phase_counts_under_its_lowest_pass_a_bang_pass_as_full(self):
        fact = self.fact("Fixes #1\nRigor: light · phase 1 full, phase 2 light>light!\n")
        # Phase 1 ran at `full`; phase 2's lowest pass is `light`; phase 3 is unlisted, so the head level.
        self.assertEqual(fact["listed_entries"], ["P2.1", "P3.1"])
        self.assertEqual(fact["level"], "light")
        self.assertEqual(self.fact("Fixes #1\nRigor: light · phase 2 light!\n")["listed_entries"], ["P1.1", "P3.1"])

    def test_an_untrusted_line_excuses_nothing(self):
        fact = self.fact("Fixes #1\nRigor: light\n", trusted=False)
        self.assertEqual(fact, {"present": True, "trusted": False, "level": "full", "listed_entries": []})


class RigorRecordTrustTests(PrepEvaluatorSandboxTestCase):
    """#198: the `Rigor:` line is body text, so it counts on the #144 terms — and on a ledger of `open` entries only,
    the line alone triggers the association read, so a collaborator's line is not dropped for want of the read."""

    BODY = "Fixes #42\nRigor: medium\n\n## Polish\n- P1.1 · open — rename `check` to say it asserts — src/widget.py / check_widget\n"

    def _stamped_fixture(self, fixture_case, head_sha):
        dst = super()._stamped_fixture(fixture_case, head_sha)
        view = dst / "view_88.json"
        data = json.loads(view.read_text(encoding="utf-8"))
        data["body"] = self.BODY
        view.write_text(json.dumps(data), encoding="utf-8")
        return dst

    def test_a_collaborators_rigor_line_reads_the_association_and_lists_the_entry(self):
        envelope = self._envelope(fixture_case="prep_evaluator_polish_collaborator")
        self.assertEqual(envelope["pr"]["author_association"], "COLLABORATOR")
        self.assertEqual(envelope["rigor_record"],
                         {"present": True, "trusted": True, "level": "medium", "listed_entries": ["P1.1"]})

    def test_a_full_line_reads_no_association(self):
        # `Rigor: full` lists nothing, so it adds no association read: a full PR's prep is as before #198.
        self.BODY = self.BODY.replace("Rigor: medium", "Rigor: full")
        envelope = self._envelope(fixture_case="prep_evaluator_polish")
        self.assertIsNone(envelope["pr"]["author_association"])
        self.assertNotIn("PR_AUTHOR_ASSOCIATION_UNAVAILABLE", envelope["notices"])
        self.assertEqual(envelope["rigor_record"],
                         {"present": True, "trusted": False, "level": "full", "listed_entries": []})

    def test_an_untrusted_authors_rigor_line_lists_nothing(self):
        envelope = self._envelope(fixture_case="prep_evaluator_polish")
        self.assertEqual(envelope["pr"]["author_association"], "NONE")
        self.assertEqual(envelope["rigor_record"],
                         {"present": True, "trusted": False, "level": "full", "listed_entries": []})


class RigorFactTests(PrepEvaluatorSandboxTestCase):
    """#198: `facts.rigor` on the evaluator's two routes the plan names, and the label read's failure."""

    def test_the_happy_pr_reads_its_closing_issue(self):
        envelope = self._envelope()
        rigor_fact = envelope["rigor"]
        self.assertEqual((rigor_fact["level"], rigor_fact["source"]["chosen_by"]), ("full", "default"))
        self.assertEqual(rigor_fact["source"]["labels"], [
            {"number": 42, "labels": [], "ancestors": [], "level": "full", "chosen_by": "default"}])
        self.assertFalse(rigor_fact["full_rules"])
        self.assertFalse(any(n.startswith("RIGOR_") for n in envelope["notices"]), envelope["notices"])

    def test_an_epic_integration_pr_is_full(self):
        envelope = self._envelope(fixture_case="prep_evaluator_epic_integration_type")
        rigor_fact = envelope["rigor"]
        self.assertEqual((rigor_fact["level"], rigor_fact["source"]["chosen_by"]), ("full", "epic-integration"))
        self.assertIsNone(rigor_fact["source"]["labels"])  # an epic-integration target reads no labels

    def test_a_failed_label_read_is_full(self):
        envelope = self._envelope(fixture_case="prep_evaluator_polish")
        self.assertEqual(envelope["rigor"]["source"]["chosen_by"], "fallback")
        self.assertTrue(any(n.startswith("RIGOR_LABELS_UNREAD") for n in envelope["notices"]), envelope["notices"])

    RIGOR = "<!-- ctrl-freaq-rigor -->\n- default: %s\n- floor: light\n<!-- /ctrl-freaq-rigor -->\n"

    def _base_block(self, text):
        _write(self.root / "CLAUDE.md", text)
        _git(["add", "CLAUDE.md"], self.root)
        _git(["commit", "-m", "rigor block"], self.root)
        _git(["push", "origin", "HEAD:main"], self.root)

    def _restamp(self, edit):
        """Run `edit(stamped_dir)` on each stamped fixture copy, before the prep reads it."""
        stamp = self._stamped_fixture

        def stamped(case, head_sha):
            out = stamp(case, head_sha)
            edit(out)
            return out

        self._stamped_fixture = stamped

    @staticmethod
    def _add_entry(case_dir, argv, name, payload, exit_code=0):
        manifest = json.loads((case_dir / "manifest.json").read_text(encoding="utf-8"))
        manifest = [e for e in manifest if e["argv"] != argv]
        (case_dir / name).write_text("" if payload is None else json.dumps(payload), encoding="utf-8")
        manifest.append({"argv": argv, "stdout_file": name, "exit_code": exit_code})
        (case_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    @staticmethod
    def _labels_argv(number, subissues=True):
        return ["api", "graphql", "-f", "query=" + rigor.labels_query("octo/widgets", number, subissues)]

    def _clone_issue(self, out, number, labels):
        """Answer a closing issue `number`'s gather: the same three reads as #42's, by number."""
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        by_file = {entry["stdout_file"]: entry for entry in manifest}
        issue = json.loads((out / "issue_42_view.json").read_text(encoding="utf-8"))
        issue.update({"number": number, "labels": [{"name": label} for label in labels]})
        clones = {
            "issue_42_view.json": ("issue_%d_view.json" % number, {"42": str(number)}, issue),
            "issue_42_comments.json": ("issue_%d_comments.json" % number, {
                "repos/octo/widgets/issues/42/comments": "repos/octo/widgets/issues/%d/comments" % number}, None),
            "issue_42_prs_empty.json": ("issue_%d_prs_empty.json" % number, {"42 in:body": "%d in:body" % number},
                                        None),
        }
        for source, (name, swap, payload) in clones.items():
            argv = [swap.get(token, token) for token in by_file[source]["argv"]]
            self.assertNotEqual(argv, by_file[source]["argv"], source)
            self._add_entry(out, argv, name,
                            payload if payload is not None else json.loads((out / source).read_text(encoding="utf-8")))

    def test_each_closing_issue_resolves_on_its_own(self):
        # An unlabelled #42 and a `rigor:light` #43 under default `full`: #42 alone would be built at
        # `full`, so the PR is evaluated at `full` — pooling the labels would have read `light`.
        self._base_block(self.RIGOR % "full")

        def edit(out):
            view = json.loads((out / "view_88.json").read_text(encoding="utf-8"))
            view["closingIssuesReferences"].append({"number": 43, "title": "Second"})
            (out / "view_88.json").write_text(json.dumps(view), encoding="utf-8")
            self._clone_issue(out, 43, ["rigor:light"])
            self._add_entry(out, self._labels_argv(43), "rigor_labels_43.json",
                            {"data": {"repository": {"issue": {"labels": {"nodes": [{"name": "rigor:light"}]},
                                                               "parent": None}}}})

        self._restamp(edit)
        rigor_fact = self._envelope()["rigor"]
        self.assertEqual((rigor_fact["level"], rigor_fact["source"]["chosen_by"]), ("full", "default"))
        self.assertEqual([(e["number"], e["level"], e["chosen_by"]) for e in rigor_fact["source"]["labels"]],
                         [(42, "full", "default"), (43, "light", "label:issue")])

    def test_a_sensitive_match_runs_the_steps_on_full_rules(self):
        # A `light` default plus a sensitive-path match: `level` still reports `light`, the steps are `full`'s.
        self._base_block(self.RIGOR % "light" + "<!-- pr-evaluator-sensitive-paths -->\n- `infra/`\n"
                         "<!-- /pr-evaluator-sensitive-paths -->\n")
        wt = self._mk_ambient(self._head_branch_from_fixture("prep_evaluator_happy_standard"))
        _write(wt / "infra" / "main.tf", "x\n")
        _git(["add", "-A"], wt)
        _git(["commit", "-m", "pr change"], wt)
        envelope = self._envelope()
        self.assertTrue(envelope["config"]["sensitive_paths"]["forced_ask"])
        rigor_fact = envelope["rigor"]
        self.assertEqual((rigor_fact["level"], rigor_fact["source"]["chosen_by"], rigor_fact["full_rules"]),
                         ("light", "default", True))
        self.assertEqual(rigor_fact["steps"], rigor.STEPS["full"])

    ASSOCIATION_ARGV = ["api", "repos/octo/widgets/pulls/88", "--jq", ".author_association"]

    def _light_closing_issue(self, association):
        """A `light` default, and another author's PR (octocat; this account is reviewer-bot) whose association
        reads `association` (`None`: the read fails)."""
        self._base_block(self.RIGOR % "light")

        def edit(out):
            self._add_entry(out, self.ASSOCIATION_ARGV, "pr_author_association.txt", None,
                            exit_code=0 if association else 1)
            if association:
                (out / "pr_author_association.txt").write_text(association + "\n", encoding="utf-8")

        self._restamp(edit)
        return self._envelope()

    def _assert_untrusted_full_rules(self, envelope):
        self.assertFalse(envelope["self_review"])
        rigor_fact = envelope["rigor"]
        self.assertEqual((rigor_fact["level"], rigor_fact["full_rules"]), ("light", True))
        self.assertEqual(rigor_fact["steps"], rigor.STEPS["full"])
        self.assertTrue(any(n.startswith(rigor.RIGOR_UNTRUSTED_PR) for n in envelope["notices"]), envelope["notices"])

    def test_an_untrusted_authors_pr_runs_a_lower_level_on_full_rules(self):
        # SEC-1 (PR #199): another author's PR names the issues whose labels set the level, so a level below
        # `full` counts only for a trusted author: an outsider's runs on `full` rules, `level` still reported.
        self._assert_untrusted_full_rules(self._light_closing_issue("NONE"))

    def test_an_unread_association_runs_a_lower_level_on_full_rules(self):
        # A failed association read is untrusted: it fails closed, as the ledger's does.
        self._assert_untrusted_full_rules(self._light_closing_issue(None))

    def test_a_collaborators_pr_keeps_its_level(self):
        envelope = self._light_closing_issue("COLLABORATOR")
        rigor_fact = envelope["rigor"]
        self.assertEqual((rigor_fact["level"], rigor_fact["full_rules"]), ("light", False))
        self.assertEqual(rigor_fact["steps"], rigor.STEPS["light"])
        self.assertFalse(any(n.startswith(rigor.RIGOR_UNTRUSTED_PR) for n in envelope["notices"]))

    def test_a_story_on_a_legacy_epic_counts_the_epics_label(self):
        # The PR's base is `epic/42-journal`; epic #42 lists the story only on its `## Stories` checklist, so
        # the branch's issue #88 has no native parent: the base branch's epic is read as the fallback.
        self._base_block(self.RIGOR % "light")
        _git(["fetch", "origin"], self.root)
        _git(["branch", "epic/42-journal", "origin/main"], self.root)
        _git(["push", "origin", "epic/42-journal"], self.root)

        def edit(out):
            view = json.loads((out / "view_88.json").read_text(encoding="utf-8"))
            view["closingIssuesReferences"] = []
            (out / "view_88.json").write_text(json.dumps(view), encoding="utf-8")
            # With no closing reference on a non-default base, the design fact reads the branch's issue (#206).
            self._clone_issue(out, 88, [])
            self._add_entry(out, self._labels_argv(88), "rigor_labels_88.json",
                            {"data": {"repository": {"issue": {"labels": {"nodes": []}, "parent": None}}}})
            self._add_entry(out, self._labels_argv(42, subissues=False), "rigor_labels_42_epic.json",
                            {"data": {"repository": {"issue": {"labels": {"nodes": [
                                {"name": "epic"}, {"name": "rigor:full"}]}}}}})

        self._restamp(edit)
        rigor_fact = self._envelope(fixture_case="prep_evaluator_story_type_legacy_epic")["rigor"]
        self.assertEqual((rigor_fact["level"], rigor_fact["source"]["chosen_by"]), ("full", "label:ancestor"))
        self.assertEqual(rigor_fact["source"]["labels"][0]["ancestors"],
                         [{"number": 42, "labels": ["epic", "rigor:full"]}])

    def test_a_closing_issue_off_the_epic_does_not_inherit_its_label(self):
        # A story PR on `epic/42-journal` (epic #42, `rigor:light`) that also closes an unlabelled standalone #43
        # under default `full`: #43 is not on the epic's story set, so it keeps the default.
        self._base_block(self.RIGOR % "full")
        _git(["fetch", "origin"], self.root)
        _git(["branch", "epic/42-journal", "origin/main"], self.root)
        _git(["push", "origin", "epic/42-journal"], self.root)

        def edit(out):
            view = json.loads((out / "view_88.json").read_text(encoding="utf-8"))
            view["closingIssuesReferences"] = [{"number": 43, "title": "Unrelated"}]
            (out / "view_88.json").write_text(json.dumps(view), encoding="utf-8")
            self._clone_issue(out, 43, [])
            self._add_entry(out, self._labels_argv(43), "rigor_labels_43.json",
                            {"data": {"repository": {"issue": {"labels": {"nodes": []}, "parent": None}}}})
            self._add_entry(out, self._labels_argv(42, subissues=False), "rigor_labels_42_epic.json",
                            {"data": {"repository": {"issue": {"labels": {"nodes": [
                                {"name": "epic"}, {"name": "rigor:light"}]}}}}})

        self._restamp(edit)
        rigor_fact = self._envelope(fixture_case="prep_evaluator_story_type_legacy_epic")["rigor"]
        self.assertEqual([(e["number"], e["ancestors"], e["level"]) for e in rigor_fact["source"]["labels"]],
                         [(43, [], "full")])
        self.assertEqual(rigor_fact["level"], "full")

    def test_an_unidentified_story_says_the_epics_label_was_not_read(self):
        # The story set cannot be read (the epic's gather fails) and the head names no issue: the closing story's
        # epic label is read for none, and a notice says so.
        self._base_block(self.RIGOR % "full")
        _git(["fetch", "origin"], self.root)
        _git(["branch", "epic/42-journal", "origin/main"], self.root)
        _git(["push", "origin", "epic/42-journal"], self.root)

        def edit(out):
            view = json.loads((out / "view_88.json").read_text(encoding="utf-8"))
            view["headRefName"] = "add-search"  # no `<N>-<slug>` grammar
            view["closingIssuesReferences"] = [{"number": 90, "title": "A story"}]
            (out / "view_88.json").write_text(json.dumps(view), encoding="utf-8")
            self._clone_issue(out, 90, [])
            self._add_entry(out, self._labels_argv(90), "rigor_labels_90.json",
                            {"data": {"repository": {"issue": {"labels": {"nodes": []}, "parent": None}}}})
            manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            for entry in manifest:
                if entry["argv"][:3] == ["issue", "view", "42"]:
                    entry["exit_code"] = 1  # the epic's gather fails: its story set is unknown
            (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        self._restamp(edit)
        envelope = self._envelope(fixture_case="prep_evaluator_story_type_legacy_epic", ambient_branch="add-search")
        self.assertEqual(envelope["epic"]["stories_source"], "unavailable")
        self.assertTrue(any(n.startswith(rigor.RIGOR_ANCESTORS_UNSUPPORTED) and "epic #42" in n
                            for n in envelope["notices"]), envelope["notices"])

    def test_an_unasked_story_entry_is_undecided(self):
        # #198: a story merged at a level that asked no `Polish` card left an `unasked` entry — the epic's
        # integration evaluation judges it as a deferral, as it does an `open` one.
        stamp = self._stamped_fixture

        def stamped(case, head_sha):
            out = stamp(case, head_sha)
            prs = out / "story_prs.json"
            text = prs.read_text(encoding="utf-8")
            self.assertIn("P1.1 \\u00b7 open", text)
            prs.write_text(text.replace("P1.1 \\u00b7 open", "P1.1 \\u00b7 unasked"), encoding="utf-8")
            return out

        self._stamped_fixture = stamped
        envelope = self._envelope(fixture_case="prep_evaluator_epic_integration_residue")
        self.assertEqual(envelope["epic"]["residue"]["undecided_polish"],
                         [{"pr": 96, "id": "P1.1", "disposition": "unasked"}])
        self.assertTrue(any("undecided polish" in a for a in envelope["attention"]))


class CarryForwardIssuesTests(unittest.TestCase):
    """`_carry_forward_issues`: an issue whose staged plan file cannot be read is left out, so the inputs digest
    fails closed rather than the prep raising (#255, R4.2)."""

    def test_an_unreadable_plan_file_leaves_the_issue_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            readable = Path(tmp) / "plan-7.md"
            readable.write_text("plan seven\n", encoding="utf-8")
            issues = [{"number": 7}, {"number": 8}]
            plans = {"7": {"present": True, "body_path": str(readable)},
                     "8": {"present": True, "body_path": str(Path(tmp) / "missing.md")}}
            envelopes = {7: {"issue_body": "seven"}, 8: {"issue_body": "eight"}}
            out = prep_evaluator._carry_forward_issues(issues, plans, envelopes)
        self.assertEqual(out, [{"number": 7, "body": "seven", "plan_body": "plan seven\n"}])


class CarryForwardFactTests(PrepEvaluatorSandboxTestCase):
    """#255: `facts.carry_forward` — this account's verdict record and whether the commits since its head
    are a clean base-only update — composed on the full run of an open PR, with the judged issue set read
    through `_design_source` (the branch's own issue on a story PR, which GitHub gives no closing reference)."""

    VIEWER = "reviewer-bot"  # the fixtures' `api user`

    def _run_mutated(self, fixture_case, mutate=None, extra_args=()):
        wt = self._mk_ambient(self._head_branch_from_fixture(fixture_case))
        fixtures = self._stamped_fixture(fixture_case, _git(["rev-parse", "HEAD"], wt))
        if mutate is not None:
            mutate(fixtures)
        result = self._run(
            ["88", "octo/widgets", "--root", str(self.root), "--scratch-dir", self.scratch] + list(extra_args),
            extra_env={"GH_SHIM_FIXTURES": str(fixtures)}, cwd=str(wt),
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        envelope = _parse_one_envelope(result.stdout)
        envelope_asserts.assert_full_envelope_conformance(envelope)
        return envelope

    @staticmethod
    def _edit_json(path, change):
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def _add_record(self, head, inputs, association="MEMBER", approved_at=None, base="main"):
        merge = {"strategy": "squash", "subject": "fix: the widget (#88)", "body": "Fixes #42\n"} if approved_at else None
        body = carry_forward.render_record(head, "APPROVE", "full", False, inputs, approved_at=approved_at, merge=merge,
                                           base=base)

        def mutate(fixtures):
            self._edit_json(fixtures / "view_88.json", lambda view: view["comments"].append({
                "id": "IC_node", "author": {"login": self.VIEWER}, "authorAssociation": association,
                "body": body, "createdAt": "2026-12-01T00:00:00Z",
                "url": "https://github.com/octo/widgets/pull/88#issuecomment-555",
            }))
        return mutate

    def _story_branch(self):
        _git(["fetch", "origin"], self.root)
        _git(["branch", "epic/42-journal", "origin/main"], self.root)
        _git(["push", "origin", "epic/42-journal"], self.root)

    def test_a_base_only_update_holds_end_to_end(self):
        wt = self._mk_ambient("88-fix-widget")
        _write(wt / "app.py", "the PR's change\n")
        _git(["add", "app.py"], wt)
        _git(["commit", "-m", "the PR's change"], wt)
        recorded = _git(["rev-parse", "HEAD"], wt)
        _write(self.root / "other.txt", "a base commit\n")
        _git(["add", "other.txt"], self.root)
        _git(["commit", "-m", "base moves"], self.root)
        _git(["push", "origin", "HEAD:main"], self.root)
        _git(["fetch", "origin"], wt)
        _git(["merge", "--no-ff", "--no-edit", _git(["rev-parse", "refs/remotes/origin/main"], wt)], wt)
        head = _git(["rev-parse", "HEAD"], wt)

        first = self._run_mutated("prep_evaluator_happy_standard")
        fact = first["carry_forward"]
        self.assertEqual(fact["reason"], "no-record")
        self.assertEqual(fact["reasons"], ["no-record"])  # #286
        self.assertIsNone(fact["approved_at"])
        self.assertEqual(fact["inputs_issues"], [42])
        self.assertRegex(fact["inputs"], r"^[0-9a-f]{64}$")

        second = self._run_mutated("prep_evaluator_happy_standard",
                                   self._add_record(recorded, fact["inputs"], approved_at="2026-12-20T18:49:50Z"))
        fact = second["carry_forward"]
        self.assertTrue(fact["holds"], fact)
        self.assertEqual(fact["reasons"], [])
        self.assertEqual(fact["approved_at"], "2026-12-20T18:49:50Z")
        self.assertEqual(fact["record"]["approved_at"], "2026-12-20T18:49:50Z")
        self.assertEqual(fact["record"]["merge"]["strategy"], "squash")
        self.assertEqual(fact["recorded_head"], recorded)
        self.assertEqual([step["merge"] for step in fact["chain"]], [head])
        self.assertEqual(fact["record"]["comment_id"], 555)
        self.assertFalse(fact["security_skip"])  # no security record at the recorded head

    def test_a_security_pass_over_another_branchs_diff_does_not_cover_the_head(self):
        # #290: a new base widens the diff and moves no commit, so with or without an approval the pass runs again.
        def reviewed_into(tail):
            return lambda fixtures: self._edit_json(
                fixtures / "view_88.json", lambda view: view.update(body=view["body"].replace(" · into main", tail)))

        for tail, base, covers in ((" · into main", "main", True), (" · into epic/42-journal", "epic/42-journal", False),
                                   ("", None, False)):
            with self.subTest(tail):
                security = self._run_mutated("prep_evaluator_security_covered", reviewed_into(tail))["security"]
                self.assertEqual((security["reviewed_sha"] is not None, security["reviewed_base"]), (True, base))
                self.assertIs(security["covers_head"], covers)

    def test_a_refresh_says_when_the_pr_is_into_another_branch_than_the_one_its_own_run_judged(self):
        def refresh(path):
            args = ["--refresh", "--gated-head", "a" * 40, "--gated-base-file", path]
            return self._run_mutated("prep_evaluator_happy_standard", extra_args=args)["merge_guard"]

        first = self._run_mutated("prep_evaluator_happy_standard")
        self.assertFalse(first["merge_guard"]["base_changed"])
        judged = first["carry_forward"]["base_path"]
        self.assertFalse(refresh(judged)["base_changed"])
        # Another session on the PR, in the same scratch dir, judged it for another branch: this one's file still stands.
        other = carry_forward._stage_base(self.scratch, "epic/42-journal")
        self.assertNotEqual(other, judged)
        self.assertEqual(Path(judged).read_text(encoding="utf-8"), "main\n")
        self.assertFalse(refresh(judged)["base_changed"])
        guard = refresh(other)
        self.assertTrue(guard["base_changed"])
        self.assertEqual(guard["skip_reason"], "head-moved")  # never a skip reason of its own
        self.assertTrue(refresh(str(self.root / "missing.txt"))["base_changed"])

    def test_the_gated_base_file_goes_with_a_pinned_refresh(self):
        for args in (["--refresh", "--gated-head", "a" * 40], ["--gated-base-file", "x"]):
            with self.subTest(args):
                result = self._run(["88", "octo/widgets"] + args)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertIn("--gated-base-file", result.stderr)

    def test_an_untrusted_record_is_skipped_with_a_notice(self):
        envelope = self._run_mutated("prep_evaluator_happy_standard", self._add_record("a" * 40, "none", "NONE"))
        fact = envelope["carry_forward"]
        self.assertEqual((fact["reason"], fact["untrusted"]), ("no-record", 1))
        self.assertTrue(any(n.startswith("MARKER_UNTRUSTED:") and "evaluator-verdict" in n
                            for n in envelope["notices"]))

    def test_a_story_pr_takes_the_branch_issue_and_its_edits_change_the_inputs(self):
        self._story_branch()
        base = self._run_mutated("prep_evaluator_story_no_closing")["carry_forward"]
        self.assertEqual(base["inputs_issues"], [43])
        self.assertRegex(base["inputs"], r"^[0-9a-f]{64}$")

        def edit_body(fixtures):
            self._edit_json(fixtures / "issue_43_view.json", lambda view: view.update(body=view["body"] + "\nmore"))

        def edit_plan(fixtures):
            def change(comments):
                # A locked decision revised: the main comment's own section, which the assembled plan keeps (text
                # appended after the `## Changes` stub would be replaced by the build part on assembly).
                (plan,) = [c for c in comments if c["body"].startswith("<!-- implementation-plan:v1 -->")]
                self.assertIn("- One service.", plan["body"])
                plan["body"] = plan["body"].replace("- One service.", "- Two services.")
            self._edit_json(fixtures / "issue_43_comments.json", change)

        for name, mutate in (("body", edit_body), ("plan", edit_plan)):
            with self.subTest(name):
                edited = self._run_mutated("prep_evaluator_story_no_closing", mutate)["carry_forward"]
                self.assertEqual(edited["inputs_issues"], [43])
                self.assertNotEqual(edited["inputs"], base["inputs"])

    def test_an_open_blocker_of_a_story_prs_branch_issue_is_said(self):
        self._story_branch()

        def block(fixtures):
            node = {"number": 7, "title": "First", "state": "OPEN", "url": "https://github.com/octo/widgets/issues/7"}
            self._edit_json(fixtures / "issue_43_view.json",
                            lambda view: view.update(blockedBy={"nodes": [node], "totalCount": 1}))

        envelope = self._run_mutated("prep_evaluator_story_no_closing", block)
        self.assertEqual([b["number"] for b in envelope["blocked_by"]["43"]], [7])
        self.assertTrue(any(line.startswith("this branch's issue #43 has 1 open native blocker")
                            for line in envelope["attention"]))

    def test_a_story_pr_says_when_its_branch_issues_blockers_cannot_be_read(self):
        envelope = {"status": "ok", "thread": "[]", "thread_mode": "inline", "notices": ["DEPS_UNSUPPORTED"]}
        notices = []
        with mock.patch.object(prep_evaluator.gh_gather, "run", return_value=(0, envelope)):
            prep_evaluator._design_source([], {}, {}, 43, True, "octo/widgets", self.scratch, 88, notices)
        self.assertEqual(notices, ["DEPS_UNSUPPORTED"])

    def test_a_branch_number_that_is_no_issue_says_what_was_not_read(self):
        decision = {"status": "needs_decision", "decision": {"code": "TARGET_IS_PR", "summary": "#43 is a pull request"}}
        notices = []
        with mock.patch.object(prep_evaluator.gh_gather, "run", return_value=(0, decision)):
            source, _ = prep_evaluator._design_source([], {}, {}, 43, True, "octo/widgets", self.scratch, 88, notices)
        self.assertEqual(source, ([], {}, {}))
        self.assertIn("no plan or blockers were read for it", notices[0])

    def test_a_default_base_pr_with_no_closing_reference_reads_no_inputs(self):
        envelope = self._run_mutated("prep_evaluator_default_base_no_closing", self._add_record("a" * 40, "f" * 64))
        fact = envelope["carry_forward"]
        self.assertEqual((fact["reason"], fact["inputs"], fact["inputs_issues"]), ("no-inputs", "none", []))

    def test_a_short_after_push_sha_is_a_usage_error(self):
        result = self._run(["88", "octo/widgets", "--after-push", "abc1234"])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout.strip(), "")


class BoundedRereadTests(PrepEvaluatorSandboxTestCase):
    """#255: `--after-push` and `--expect-ci` re-read the PR, bounded, with their delays patched to 0."""

    def _in_process(self, fixtures, wt, **kwargs):
        # In-process, every `gh` the prep spawns resolves through this process's own PATH, so the shim-first
        # environment the subprocess tests pass is installed here too: hermetic under `tests/run.py` and under a
        # bare `python3 -m unittest`, which rewires nothing.
        env = shimenv.intercepted_env(base_env=os.environ, extra={"GH_SHIM_FIXTURES": str(fixtures)})
        reads = mock.Mock(wraps=prep_evaluator.gh_pr_gather.build_pr_facts)
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(prep_evaluator.gh_pr_gather, "build_pr_facts", reads), \
                mock.patch.object(prep_evaluator, "AFTER_PUSH_DELAY", 0), \
                mock.patch.object(prep_evaluator, "EXPECT_CI_DELAY", 0), \
                contextlib.redirect_stdout(out):
            facts = prep_evaluator.build_facts("88", "octo/widgets", root=str(self.root),
                                               scratch_dir=self.scratch, cwd=str(wt), **kwargs)
        return facts, out.getvalue(), reads.call_count

    def test_reread_until_stops_at_the_first_satisfying_read(self):
        reads = iter([({"headRefOid": "old"}, [], None), ({"headRefOid": "new"}, ["n"], None)])
        with mock.patch.object(prep_evaluator.time, "sleep") as sleep:
            env, notices, decision, ok = prep_evaluator._reread_until(
                lambda: next(reads), {"headRefOid": "old"}, [], lambda e: e["headRefOid"] == "new", 5, 2)
        self.assertEqual((env, notices, decision, ok), ({"headRefOid": "new"}, ["n"], None, True))
        self.assertEqual(sleep.call_count, 2)
        sleep.assert_called_with(2)

    def test_reread_until_returns_a_reads_decision(self):
        decision = {"code": "AUTH_REQUIRED"}
        with mock.patch.object(prep_evaluator.time, "sleep"):
            env, _notices, got, ok = prep_evaluator._reread_until(
                lambda: (None, [], decision), {"statusCheckRollup": []}, [], lambda e: False, 3, 0)
        self.assertEqual((env, got, ok), (None, decision, False))

    def test_after_push_gives_up_into_the_workspace_mismatch(self):
        # GitHub still reports the old head (the canned OID) while the checkout holds the pushed one.
        wt = self._mk_ambient("88-fix-widget")
        pushed = _git(["rev-parse", "HEAD"], wt)
        fixtures = shimenv.fixture_case_dir("prep_evaluator_happy_standard")
        facts, stdout, reads = self._in_process(fixtures, wt, after_push=pushed)
        self.assertIsNone(facts)
        self.assertEqual(reads, 1 + prep_evaluator.AFTER_PUSH_TRIES)
        envelope = _parse_one_envelope(stdout)
        self.assertEqual(envelope["status"], "needs_decision")
        self.assertEqual(envelope["decision"]["code"], "WORKSPACE_MISMATCH")

    def test_an_after_push_give_up_waits_for_no_checks(self):
        # The head GitHub never reported is refused next anyway, so `--expect-ci` adds no re-read on top. The fixture's
        # rollup is empty (and its head the canned OID, never this checkout's), so a wait would re-read it every time.
        wt = self._mk_ambient("88-fix-widget")
        pushed = _git(["rev-parse", "HEAD"], wt)
        fixtures = shimenv.fixture_case_dir("prep_evaluator_ci_none")
        facts, stdout, reads = self._in_process(fixtures, wt, after_push=pushed, expect_ci=True)
        self.assertIsNone(facts)
        self.assertEqual(reads, 1 + prep_evaluator.AFTER_PUSH_TRIES)
        self.assertEqual(_parse_one_envelope(stdout)["decision"]["code"], "WORKSPACE_MISMATCH")

    def test_after_push_with_a_gated_head_is_a_usage_error(self):
        result = self._run(["88", "octo/widgets", "--after-push", "a" * 40, "--gated-head", "b" * 40])
        self.assertEqual(result.returncode, 2, msg=result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "")
        self.assertIn("--gated-head", result.stderr)

    def test_after_push_with_refresh_is_a_usage_error(self):
        result = self._run(["88", "octo/widgets", "--refresh", "--after-push", "a" * 40])
        self.assertEqual(result.returncode, 2, msg=result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "")
        self.assertIn("--after-push", result.stderr)

    def test_after_push_reads_once_when_github_already_reports_the_head(self):
        wt = self._mk_ambient("88-fix-widget")
        head = _git(["rev-parse", "HEAD"], wt)
        facts, _stdout, reads = self._in_process(
            self._stamped_fixture("prep_evaluator_happy_standard", head), wt, after_push=head)
        self.assertEqual(reads, 1)
        self.assertEqual(facts["pr"]["headRefOid"], head)

    def test_expect_ci_reports_pending_after_the_last_empty_read(self):
        wt = self._mk_ambient("88-fix-widget")
        fixtures = self._stamped_fixture("prep_evaluator_ci_none", _git(["rev-parse", "HEAD"], wt))
        facts, _stdout, reads = self._in_process(fixtures, wt, expect_ci=True)
        self.assertEqual(reads, 1 + prep_evaluator.EXPECT_CI_TRIES)
        self.assertEqual(facts["ci"]["class"], "pending")
        self.assertTrue(any(n.startswith("CI_NOT_REGISTERED:") for n in facts["notices"]))

    def test_without_expect_ci_an_empty_rollup_is_none_and_read_once(self):
        wt = self._mk_ambient("88-fix-widget")
        fixtures = self._stamped_fixture("prep_evaluator_ci_none", _git(["rev-parse", "HEAD"], wt))
        facts, _stdout, reads = self._in_process(fixtures, wt)
        self.assertEqual((reads, facts["ci"]["class"]), (1, "none"))
        self.assertFalse(any(n.startswith("CI_NOT_REGISTERED:") for n in facts["notices"]))

    def test_expect_ci_leaves_a_non_empty_first_read_alone(self):
        wt = self._mk_ambient("88-fix-widget")
        fixtures = self._stamped_fixture("prep_evaluator_happy_standard", _git(["rev-parse", "HEAD"], wt))
        facts, _stdout, reads = self._in_process(fixtures, wt, expect_ci=True)
        self.assertEqual((reads, facts["ci"]["class"]), (1, "green"))
        self.assertFalse(any(n.startswith("CI_NOT_REGISTERED:") for n in facts["notices"]))


if __name__ == "__main__":
    unittest.main()
