#!/usr/bin/env python3
"""prep_evaluator.py — the evaluator's complete facts block in one call (architecture.md §4;
docs/implementation.md S6). This is the **first prep script** — it pioneers the "compose the
executors in-process, one facts block" pattern S8 locks for every later prep script.

From-scratch v2 script (architecture.md §2/§9.2, docs/specs/evaluator.md): assembles the
evaluator's entire starting state — PR facts, the closing issue's DoD, gate config and the doc
catalogue read at the PR-head worktree, the CI rollup class, the health-cache hit/miss, PR-type detection, repo merge
config, and the self-review fact — as ONE JSON envelope on stdout, so the evaluator session's
state assembly is one Python process, never a subprocess chain and never more than one
model-mediated round-trip (prd.md §9.2).

Composition (architecture.md §2 "compose the executors in-process"; architecture.md §1 "the only
external processes any script may spawn are git/gh")::

    gh_pr_gather.build_pr_facts(...)      -- PR facts + thread + the health-cache marker comment
    gh_gather.run(..., stream=)           -- the closing issue's body + thread (per issue)
    workspace._build_attach(...)          -- assert the AMBIENT checkout IS the PR-head worktree
                                             (v3: the operator opened it via workspace-open and
                                             started this session inside it; ambient HEAD must
                                             equal pr.headRefOid — never health-check or cache
                                             against code the checkout doesn't contain)
    parse.parse_dod_bullets(...)          -- the closing issue's ## Definition of done, parsed
    config_block.read_block_anywhere
                                          -- the four gate-config blocks, read from the asserted
                                             PR-head worktree's WORKING TREE (the origin/main pin
                                             that once kept a PR from weakening its own gates is
                                             retired — architecture.md §6 rule 1)
    doc_catalogue.read_catalogue          -- the consuming repo's `<!-- doc-catalogue -->`
                                             grounding docs, read at the same PR-head worktree:
                                             a PR that legitimately edits a doc (or its catalogue
                                             entry) is judged against its own post-edit copy, and
                                             — the same knowing trade as gate config — a PR could
                                             also downgrade an entry's `binding` authority,
                                             which is why the next row exists
    doc_catalogue.build_check             -- the write-side catalogue check, re-run at the PR head
                                             against its merge-base with
                                             `origin/<baseRefName>` (#123): lines readers
                                             would skip, and every change that stops or starts a
                                             document grounding the work (`catalogue_check`), as
                                             attention the spine turns into a finding and a card
    _fetch_base_compare(...)              -- one `gh api .../compare/<base>...<head>` read: does
                                             the head contain the base tip? With `--gated-head`
                                             it becomes the `merge_guard` fact (#93) — the merge
                                             lands only the gated head, and only on a base
                                             current at the last refresh
    sensitive_paths.assess (changed_paths / read_declaration / match)
                                          -- the `<!-- pr-evaluator-sensitive-paths -->` read
                                             (#96), on the full run with an open PR, at the
                                             gated head: the PR's changed paths against its merge
                                             base, matched against the head's declaration (a
                                             change to the declaration itself always matches).
                                             `config.sensitive_paths.forced_ask` makes S7 `ask`
                                             whatever the type's policy; a failure of this
                                             read (git, the merge base, a non-UTF-8 base blob,
                                             or any `unparsed` line: a typoed entry, a block
                                             outside the repo) forces `ask` too, never a hard
                                             exit or a decision code
    carry_forward.build_carry_forward     -- `facts.carry_forward` (#255), on the full run with an
                                             open PR: this account's `<!-- evaluator-verdict:v1 -->`
                                             record from the PR thread already read, and whether
                                             every commit since its head is a clean base-only
                                             merge (git in the asserted worktree, no fetch) with
                                             the judged issues, plans and rigor unchanged — a
                                             script fact, since the evaluator made that merge

Every executor exposes a **pure, non-emitting core** — ``build_*(...) -> (payload, notices,
decision|None)`` — as of the S8 pattern lock (docs/specs/baseline.md §5): ``gh_pr_gather``,
``workspace`` (per subcommand), and ``config_block`` were retrofitted alongside the already-pure
``parse.py`` / ``gh_gather.run(stream=)`` references. This prep composes those cores **directly**
and acts on each core's returned ``decision`` channel (:func:`_forward_decision`),
emitting exactly one envelope of its own. The S6 pilot's ``contextlib.redirect_stdout`` capture
bridge — needed only because those executors used to emit-and-exit with no returnable core — is
**retired**: no prep captures another script's stdout, and no later prep may reintroduce it (§5
retro's rule for S9+).

Usage::

    prep_evaluator.py <pr-number> <owner/repo> [--root PATH] [--scratch-dir DIR] [--refresh]
                      [--gated-head <40-char SHA> --gated-base-file <path>] [--after-push <40-char SHA>] [--expect-ci]

``--root`` defaults to ``.`` and is normalized to the MAIN checkout via
``workspace._resolve_main_root`` — under v3 the session (and therefore the ambient cwd) sits
INSIDE the PR-head worktree. ``--scratch-dir`` defaults to ``/tmp/gh-evaluator-<pr-number>``
(CLAUDE.md's ``/tmp/gh-<skill>-<N>/`` convention) when omitted. ``--refresh`` re-derives the
volatile facts (PR state, CI rollup class, health-cache hit/miss, ``merge_guard``, the PR's
``review_threads``) without
re-asserting the workspace, re-running the setup hooks, or re-reading the gate config —
architecture.md §4: "prep supports --refresh and is re-run at the points where currency matters."
``--gated-head`` is the opening run's ``pr.headRefOid``, passed back on every later refresh so
``merge_guard.head_moved`` says whether the head changed since it was gated; absent, the gated
head is this run's own head (never pass a refresh's head — that would disable the pin).
``--gated-base-file`` (#290) goes with it: the same full run's ``carry_forward.base_path``, which holds the branch it judged
the PR for, so ``merge_guard.base_changed`` says whether the PR is still into it.
``--after-push`` (#255) is the head a base update just pushed: the PR is re-read, a bounded
``AFTER_PUSH_TRIES`` times ``AFTER_PUSH_DELAY`` seconds apart, until GitHub reports it as
``headRefOid`` (GitHub can lag a push); on give-up the run goes on with what it read, and the
workspace assertion's ``WORKSPACE_MISMATCH`` says so. ``--expect-ci`` (#255, full run or
``--refresh``) is passed on a head just pushed whose checks may not have registered yet: while the
rollup is empty the PR is re-read, ``EXPECT_CI_TRIES`` times ``EXPECT_CI_DELAY`` seconds apart, and
an empty rollup after the last read is ``ci.class: pending`` with the ``CI_NOT_REGISTERED`` notice,
never ``none``. These are the only timed waits in a prep, and both are bounded.

Exit codes (architecture.md §3): 0 with the facts-block envelope present (``status`` is ``"ok"``
or ``"needs_decision"``); 2 on a usage error (no envelope). Any other non-zero is an unclassified
hard `gh`/`git` failure surfaced by a composed executor — stderr carries the faithful error.
"""

import argparse
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import branching  # noqa: E402  (the `<N>-<slug>` branch grammar — a story PR's story)
import carry_forward  # noqa: E402  (the verdict record and the base-only-update fact, #255)
import ci_rollup  # noqa: E402  (the shared CI check-rollup classifier, #283)
import concurrency  # noqa: E402  (what an epic plan makes a story wait for, #290)
import config_block  # noqa: E402  (import after sys.path setup, by necessity; in-process composition)
import design_record  # noqa: E402  (the design record, the plan's citation and the build check, #206)
import doc_catalogue  # noqa: E402  (the consuming repo's declared grounding docs)
import gh_gather  # noqa: E402
import gh_pr_gather  # noqa: E402
import parse  # noqa: E402
import plan_parts  # noqa: E402  (the plan's part comments — skills/_shared/plan-parts.md)
import plan_shipped  # noqa: E402  (the shipped-phase records a relocated plan's detail lives in)
import review_threads  # noqa: E402  (the PR review threads S4.6 gates approval on, #145)
import rigor  # noqa: E402  (the rigor level, #198)
import sensitive_paths  # noqa: E402  (the sensitive-path declaration and its one matcher, #96)
import story_set  # noqa: E402  (the epic story set's two-tier read)
import workspace  # noqa: E402
from pipelib import process, trust  # noqa: E402
from pipelib.decisions import AMBIGUOUS, DOC_CATALOGUE_ABSENT, needs_decision  # noqa: E402
from pipelib.envelope import EXIT_OK, EXIT_USAGE_ERROR, emit_needs_decision, emit_ok  # noqa: E402
from pipelib.spill import read_section, resolve_threshold, spill_bytes  # noqa: E402
from pipelib.thread import load_thread  # noqa: E402

import delivery_log  # noqa: E402  (in-process composition, not a subprocess chain)

# Health-cache marker comment prefix (docs/specs/evaluator.md "Artifacts written") — self-read by
# gh_pr_gather's marker-comment lookup so the health check needs no second fetch.
HEALTH_CACHE_MARKER = "<!-- pr-evaluator-health-cache:v1 -->"

# The closing issue's plan (skills/planner/references/plan-schema.md), for the S3 "Plan adherence"
# judgment. Located by a thread scan like its shipped-phase records, never a `marker_prefix` gather:
# a duplicate must degrade to a notice here, not stop the merge (see `_build_plan_facts`).
PLAN_MARKER = "<!-- implementation-plan:v1 -->"

# The epic delivery log (skills/_shared/epic-delivery-log.md) — the merger is its SOLE writer.
# The markers, tier resolution and `log_source` classification live in `delivery_log.py`, shared
# with prep_planner so the writer's view and the reader's cannot drift (#41). The ids this prep
# hands the story route are REST NUMERIC ids, never the normalized thread's GraphQL node id, which
# every REST comment endpoint 404s on (#34: the playbook used to fetch the comment itself, landed
# in node-id space, so the delete silently failed and the log accumulated duplicates).

# The four gate-config marker names (docs/specs/evaluator.md), read at the root `main` SHA
# (architecture.md §6/§12: "gate config is pinned to trust ... never from a PR head").
_STATIC_CHECKS_MARKER = "pr-evaluator-static-checks"
_TEST_TARGET_MARKER = "pr-evaluator-test-target"
_ESCALATION_LABELS_MARKER = "pr-evaluator-escalation-labels"
_MERGE_POLICY_MARKER = "pr-evaluator-merge-policy"
# Legacy single-block backward-compat marker (docs/specs/evaluator.md "Known bugs/gaps",
# docs/specs/evaluator.md "Legacy config: health checks") — read alongside static-checks/test-target
# so prep surfaces both arms and lets
# the evaluator playbook (not this script) decide which to honor.
_LEGACY_HEALTH_CHECKS_MARKER = "pr-evaluator-health-checks"

# Candidate config files, in priority order — same discovery list workspace.py's
# `_candidate_hook_files` already uses for the worktree-setup/teardown blocks (COMMANDS.md,
# CLAUDE.md, then one level of `@`-include from either) — the docs/specs/evaluator.md config
# blocks are discovered identically ("Scan COMMANDS.md and CLAUDE.md ... and any file either
# @-includes"). `config_block.read_block_anywhere` (S12 promotion) defaults to this exact tuple, so
# this module no longer needs its own copy of the discovery loop — see the "Gate-config discovery"
# section below.

# CI rollup classification terminal-state vocabulary (docs/specs/evaluator.md §5.3) — moved to the shared
# `ci_rollup` module (#283) with the classifier, and bound here under their existing names.
_CI_RUNNING_CHECK_STATUSES = ci_rollup._CI_RUNNING_CHECK_STATUSES
_CI_RUNNING_CONTEXT_STATE = ci_rollup._CI_RUNNING_CONTEXT_STATE
_CI_SUCCESS_EQUIVALENT = ci_rollup._CI_SUCCESS_EQUIVALENT
_CI_FAILURE_EQUIVALENT = ci_rollup._CI_FAILURE_EQUIVALENT

# PR-type detection patterns (docs/specs/evaluator.md "PR-type classification"):
# `epic-integration` if headRefName matches `epic/<N>-<slug>` AND baseRefName == main; `story` if
# baseRefName matches `epic/<N>-<slug>`; `standard` otherwise (v1 names this bucket `regular`; the
# v2 architecture.md §4 vocabulary and this step's brief both name it `standard`).
_EPIC_BRANCH_RE = re.compile(r"^epic/\d+-.+$")

# Same pattern with the epic number captured — a story PR names its epic in its own base ref, so the
# epic is derivable without a search.
_EPIC_BRANCH_NUMBER_RE = re.compile(r"^epic/(\d+)-.+$")

# The bounded re-reads after a base update pushed a new head (#255). Module constants so the suite can
# patch them; the delays are seconds before each re-read. `--after-push`: GitHub can lag a push, and a
# stale `headRefOid` would make the workspace assertion refuse the checkout. `--expect-ci`: checks on a
# just-pushed head may not have registered, and an empty rollup would read `none` and send the session
# to the local gate. Five tries two seconds apart cover the push lag; ten fifteen seconds apart (about
# 150 s) cover a slow CI provider's registration — the `--expect-ci` pair is the shared `ci_rollup` one
# (#283), bound here so this module's call sites and the suite's patches read this module's names.
AFTER_PUSH_TRIES = 5
AFTER_PUSH_DELAY = 2
EXPECT_CI_TRIES = ci_rollup.EXPECT_CI_TRIES
EXPECT_CI_DELAY = ci_rollup.EXPECT_CI_DELAY

# The notice an `--expect-ci` run carries when no check registered on the head after its last read: the
# rollup reads `pending`, not `none`, and the evaluator's base-update procedure decides what follows.
CI_NOT_REGISTERED = ci_rollup.CI_NOT_REGISTERED



# ---------------------------------------------------------------------------
# In-process composition (architecture.md §2 "compose the executors in-process"; §1: only git/gh
# may be spawned as external processes — a `python3 <executor>.py` subprocess would be an unlisted
# third spawned binary). As of the S8 pattern lock (docs/specs/baseline.md §5) every executor
# exposes a pure, non-emitting `build_*(...) -> (payload, notices, decision|None)` core, so this
# prep calls those cores DIRECTLY and forwards a returned decision to its own single envelope —
# the S6 `redirect_stdout`/`io.StringIO` capture bridge is retired.
# ---------------------------------------------------------------------------


class _DiscardStream:
    """A minimal write-sink for ``gh_gather.run(stream=...)`` — the one remaining executor prep
    composes that emits-through-a-``stream=`` (its accepted-reference shape, S8 retro §5) while
    ALSO returning ``(exit, envelope)``. prep consumes only the returned envelope, so the emit is
    routed here and discarded rather than captured into a buffer — no ``io.StringIO``, no
    ``redirect_stdout``. Implements just the ``write``/``flush`` surface
    :func:`pipelib.envelope.emit` touches on a stream without a ``.buffer`` attribute."""

    def write(self, _data):
        return None

    def flush(self):
        return None


def _forward_decision(decision, notices=None):
    """Emit a composed core's returned ``decision`` (a ``pipelib.decisions`` code dict) AS-IS on
    prep's own stdout — this is prep's one and only envelope for the run — and return ``True`` when
    a decision was present, else ``False`` so the caller continues assembling facts.

    This is how ``MARKER_AMBIGUOUS`` (gh_pr_gather / gh_gather), ``AUTH_REQUIRED`` (any gh call),
    ``WORKSPACE_MISMATCH``/``BRANCH_IN_USE`` (workspace.py), and
    ``DOD_MALFORMED`` (parse.py, raised in-process — see :func:`_parse_closing_issue_dod`)
    propagate through prep untouched, per architecture.md §3's closed decision-code set: a composed
    core's decision IS prep's decision, verbatim, never re-derived or reworded.
    """
    if decision is not None:
        emit_needs_decision(decision, notices=notices)
        return True
    return False


# ---------------------------------------------------------------------------
# Gate-config discovery at the root `main` SHA (architecture.md §6/§12 "gate config is pinned to
# trust"). `--root` IS already the root main checkout (architecture.md §6: "project root ...
# always clean main"); prep reads these blocks directly from the root working tree rather than
# from any PR-head copy, and records the root SHA the read was pinned at.
#
# The multi-file candidate-discovery loop itself (COMMANDS.md, CLAUDE.md, one-level `@`-include,
# first well-formed block wins) is `config_block.read_block_anywhere` (S12 promotion) — this module
# used to carry its own copy (byte-identical to prep_resolver.py's), duplicated a third time by
# prep_planner.py; both preps now compose the shared, tested helper directly (architecture.md §2's
# in-process composition) instead.
# ---------------------------------------------------------------------------

_COMMAND_LIST_ITEM_RE = re.compile(r"^\s*-\s*`([^`]*)`")
_MERGE_POLICY_LINE_RE = re.compile(r"^\s*-\s*([A-Za-z][A-Za-z0-9_-]*)\s*:\s*(ask|auto)\s*$")


def _parse_backtick_command_list(interior_lines):
    """One backtick-quoted command per Markdown list item — the shared shape
    ``pr-evaluator-static-checks``, ``pr-evaluator-escalation-labels``, and the legacy
    ``pr-evaluator-health-checks`` block all use (docs/specs/evaluator.md "Legacy config: health
    checks"), the
    exact same per-line grammar ``workspace.py``'s ``_parse_command_list`` already applies to
    worktree-hook blocks — restated locally so this module has no cross-module dependency on a
    workspace.py private helper for an unrelated block family."""
    items = []
    for line in interior_lines:
        match = _COMMAND_LIST_ITEM_RE.match(line)
        if match:
            items.append(match.group(1))
    return items


def _parse_merge_policy(interior_lines):
    """``- <pr-type>: ask|auto`` per line (docs/specs/evaluator.md "Config: merge policy"). Returns a
    dict keyed by PR type. Unparseable lines (blank, prose) are skipped, not fatal — the merge
    policy block has no closed decision-code the way ``dod``/``phases`` do (architecture.md §3
    names no MERGE_POLICY_MALFORMED code), so a stray non-conforming line is simply not a policy
    entry, matching v1's own tolerant Markdown-list reading rather than a strict grammar.
    """
    policy = {}
    for line in interior_lines:
        match = _MERGE_POLICY_LINE_RE.match(line)
        if match:
            policy[match.group(1)] = match.group(2)
    return policy


def _read_gate_config(gate_root):
    """Read all four gate-config blocks (plus the legacy single-block fallback) once, from
    ``gate_root``'s working tree — the asserted PR-head worktree, uncommitted edits included. Until
    v3.x these were ``origin/main`` blob reads at a pin, so a PR could not set the gates that judge
    it; the operator's checkout is now the trusted source by decision, and ``config.source``
    reports which checkout/branch/SHA answered. Returns the ``config`` facts-block sub-object
    (without ``source``, added by the caller) plus a ``notices`` list for
    graceful-degradation cases the evaluator playbook should know about (e.g. "legacy block
    only") — mirroring architecture.md §3's ``notices: []`` channel for non-blocking
    degradations. Never itself asks the operator anything (gates-only-for-decisions,
    architecture.md §9); an absent test-target or static-checks block is a fact for the
    evaluator playbook to gate on, not a prep-time decision.
    """
    notices = []

    static_present, static_lines, static_source = config_block.read_block_anywhere(gate_root, _STATIC_CHECKS_MARKER)
    test_target_present, test_target_lines, test_target_source = config_block.read_block_anywhere(gate_root, _TEST_TARGET_MARKER)
    escalation_present, escalation_lines, _escalation_source = config_block.read_block_anywhere(gate_root, _ESCALATION_LABELS_MARKER)
    merge_policy_present, merge_policy_lines, _merge_policy_source = config_block.read_block_anywhere(gate_root, _MERGE_POLICY_MARKER)
    legacy_present, legacy_lines, legacy_source = config_block.read_block_anywhere(gate_root, _LEGACY_HEALTH_CHECKS_MARKER)

    if not static_present and legacy_present:
        # Backward-compat: treat the legacy flat list as the static-checks list and note the
        # degradation (docs/specs/evaluator.md "Known bugs/gaps": "legacy single-block path
        # always runs the full command list") — the evaluator playbook, not prep, decides whether
        # to skip test-selection on this arm; prep only surfaces the fact + notice.
        notices.append("LEGACY_HEALTH_CHECKS_BLOCK")

    static_checks = _parse_backtick_command_list(static_lines) if static_present else (
        _parse_backtick_command_list(legacy_lines) if legacy_present else []
    )
    escalation_labels = _parse_backtick_command_list(escalation_lines) if escalation_present else []
    merge_policy = _parse_merge_policy(merge_policy_lines) if merge_policy_present else {}
    # epic-integration is never configurable — always "ask" regardless of block content
    # (docs/specs/evaluator.md: "Epic-integration merges are always gated ... hardcoded, not
    # configurable"). Set unconditionally, after parsing, so a stray `epic-integration:` line in
    # the block can never override it.
    merge_policy["epic-integration"] = "ask"

    config = {
        "static_checks": static_checks,
        "static_checks_present": static_present,
        "test_target_present": test_target_present,
        "test_target_raw": "\n".join(test_target_lines) if test_target_present else None,
        "test_target_source": test_target_source,
        "escalation_labels": escalation_labels,
        "merge_policy": merge_policy,
        "merge_policy_present": merge_policy_present,
        "legacy_health_checks_present": legacy_present,
        "legacy_health_checks_source": legacy_source,
    }
    return config, notices


# ---------------------------------------------------------------------------
# CI rollup classification (docs/specs/evaluator.md §5.3) — green / red / pending / none.
# ---------------------------------------------------------------------------


# The classifier itself is the shared `ci_rollup.classify` (#283), bound under its existing name so every
# call site and test here reads it unchanged.
_classify_ci_rollup = ci_rollup.classify


# ---------------------------------------------------------------------------
# PR-type detection (docs/specs/evaluator.md "PR-type classification").
# ---------------------------------------------------------------------------


def _detect_pr_type(base_ref_name, head_ref_name, root_branch):
    if _EPIC_BRANCH_RE.match(head_ref_name or "") and base_ref_name == root_branch:
        return "epic-integration"
    if _EPIC_BRANCH_RE.match(base_ref_name or ""):
        return "story"
    return "standard"


# ---------------------------------------------------------------------------
# Parent-epic story set for a story PR (skills/_shared/epic-story-hierarchy.md).
# ---------------------------------------------------------------------------


# The thread read-back lives in `pipelib.thread` (three preps scan threads; one home).
_load_thread = load_thread


def _build_plan_facts(issue_envelope, scratch_dir, issue_number, pr_number):
    """``facts.plans[<issue>]`` — the closing issue's whole plan (the main comment with its part
    comments put back, skills/_shared/plan-parts.md) plus any legacy shipped-phase records
    (skills/_shared/plan-shipped-phases.md). Plan adherence (evaluate-spine.md S3 step 5) judges the
    whole PR diff, and a plan revised before 4.35.0 may still hold a shipped phase's `## Changes` /
    `## Data model / schema impact` / `## Test plan` entries in its record — so the evaluator needs
    both, as paths, always.

    Both are located by scanning the thread the gather already returned — never a ``marker_prefix``
    gather, whose second match is a hard ``MARKER_AMBIGUOUS``. Adherence is one judgment among the
    merge gates, so a duplicated plan or record DEGRADES to a notice rather than stopping the run —
    the delivery log's posture in this same prep, for the same reason.

    Records are read for the PR the plan's pointer bullets name (normally this PR; after a
    Start-fresh the closed PR's records are still the only copy of their entries).

    Returns ``(facts, notices)``.
    """
    thread = _load_thread(issue_envelope)
    # Only a trusted author's plan counts (pipelib.trust, #179): partitioned before the duplicate
    # check, so a stranger's marked comment can neither be the plan nor make it ambiguous.
    plans, untrusted_plans = trust.partition_trusted(
        [c for c in thread if (c.get("body") or "").startswith(PLAN_MARKER)]
    )
    untrusted_notices = []
    note = trust.untrusted_notice(untrusted_plans, PLAN_MARKER, "closing issue #%s" % issue_number)
    if note:
        untrusted_notices.append(note)
    if len(plans) != 1:
        # With no single main comment no part is assembled, but the reader still ignored the
        # untrusted ones: count them whatever the main comment's state, as gh_gather does.
        _, _, untrusted_parts = plan_parts.find_parts(thread)
        note = trust.untrusted_notice(
            untrusted_parts, plan_parts.PART_PREFIX, "closing issue #%s" % issue_number
        )
        if note:
            untrusted_notices.append(note)
    if not plans:
        return {"present": False}, untrusted_notices
    if len(plans) > 1:
        return {
            "present": True,
            "ambiguous": True,
            "comment_ids": [plan_shipped.comment_rest_id(c) for c in plans],
            "comment_urls": [c.get("url") for c in plans],
        }, untrusted_notices + [
            "closing issue #%s carries %d plan comments — plan adherence cannot pick one; judge "
            "without it and say so in the review" % (issue_number, len(plans))
        ]
    notices = list(untrusted_notices)
    # The whole plan: the main comment with its part comments put back (skills/_shared/plan-parts.md).
    # A duplicated part degrades to a notice, as a duplicated plan does — adherence is one judgment
    # among the merge gates, never a stop.
    plan_body, parts, part_notes, part_decision, untrusted_parts = plan_parts.assemble_from_thread(
        plans[0].get("body") or "", thread
    )
    note = trust.untrusted_notice(
        untrusted_parts, plan_parts.PART_PREFIX, "closing issue #%s" % issue_number
    )
    if note:
        notices.append(note)
    notices += ["closing issue #%s: %s" % (issue_number, note) for note in part_notes]
    if part_decision is not None:
        notices.append(
            "closing issue #%s: %s — plan adherence reads the plan without that part; judge the "
            "sections it carries without the plan and say so" % (issue_number, part_decision["summary"])
        )
    records, notes, decision = plan_shipped.read_pointed(thread, plan_body, pr_number)
    note = trust.untrusted_notice(
        records["untrusted"], plan_shipped.MARKER_PREFIX, "closing issue #%s" % issue_number
    )
    if note:
        notices.append(note)
    notices += ["closing issue #%s: %s" % (issue_number, note) for note in notes]
    if decision is not None:
        notices.append(
            "%s — plan adherence cannot read phase(s) %s from a record; judge them against the "
            "plan comment alone and say so (skills/_shared/plan-shipped-phases.md)"
            % (decision["summary"], ", ".join(str(p) for p in records["duplicated_phases"]))
        )
    shipped = plan_shipped.staged_fact(records, scratch_dir, "issue-%s-plan-shipped.md" % issue_number)
    return {
        "present": True,
        "comment_id": plan_shipped.comment_rest_id(plans[0]),
        "comment_url": plans[0].get("url"),
        "body_path": spill_bytes(
            plan_body.encode("utf-8"),
            "body",
            scratch_dir,
            force_path=True,
            filename="issue-%s-marker.md" % issue_number,
        )["body_path"],
        "parts": parts,
        "shipped": shipped,
    }, notices


def _build_design_facts(issues, plans_by_issue, issue_envelopes, scratch_dir, block_root, notices):
    """``facts.design`` (#206, skills/_shared/design-check.md) for the first issue in ``issues`` — ``_design_source``'s
    order: the branch's own issue first among the closing issues, or it alone on a non-default base with none — with a
    present, unambiguous plan. Its record is read from the thread the
    gather already fetched (`design_record.read_and_stage`, staged for the capture staging), the
    `<!-- ui-prototype -->` block at ``block_root`` (the asserted PR-head worktree; ``None`` on --refresh), and the
    whole plan's citation, through the one builder the planner, resolver and review preps share. ``issue`` names the
    issue it was read for. ``None`` with no such issue. Two trusted records DEGRADE to a notice and read as no record,
    so the check holds (`citation: missing`) — this prep's posture for a duplicated plan, never a stop."""
    for issue in issues:
        number = issue.get("number")
        plan = plans_by_issue.get(str(number)) or {}
        if number is None or not plan.get("present") or plan.get("ambiguous") or not plan.get("body_path"):
            continue
        thread = _load_thread(issue_envelopes[number])
        record, decision = design_record.read_and_stage(thread, scratch_dir, number, notices)
        if decision is not None:
            notices.append("issue #%s: %s — the design check reads no record and holds"
                           % (number, decision["summary"]))
            record, _notes, _decision = design_record.read_record([], number)
            record = dict(record, body_path=None)
        plan_body = Path(plan["body_path"]).read_text(encoding="utf-8")
        block = design_record.read_block(block_root) if block_root else None
        return dict(design_record.design_fact(record, block, plan_body), issue=number)
    return None


def _design_source(closing_issues, plans_by_issue, issue_envelopes, branch_issue, fallback, repo, scratch_dir,
                   pr_number, notices):
    """``((issues, plans_by_issue, issue_envelopes), decision)`` — what ``_build_design_facts`` reads (#206), whose first
    planned issue supplies ``facts.design``. A PR's design threads are its branch issue's (the resolver compared it), so
    the evaluator compares that issue's record too: the branch's issue comes first among the closing issues. When its
    plan reads absent, the fact falls through to the next planned closing issue, on the reading that no resolver pass
    compared the unplanned branch issue. With none and ``fallback`` (the
    caller's: the PR's base is not the default branch, where GitHub records no ``closingIssuesReferences`` — every
    story PR into an epic branch), the branch's issue is read here; into the default branch an empty list is the
    PR's own, and a branch name (a shape match) must not supply one. The caller also
    lists that issue's plan and blockers in ``facts.plans`` / ``facts.blocked_by`` (#290); ``facts.dod`` stays
    closing-issue-only. The read fails closed, as the closing-issue read does: an
    ``AUTH_REQUIRED`` is the returned ``decision`` for the caller to forward, a hard gather failure exits 1 (a transient
    one must never switch the design gate off), and only a decision that the number names no issue (``TARGET_IS_PR``)
    is a notice and an empty source."""
    if closing_issues:
        if branch_issue is not None:
            closing_issues = sorted(closing_issues, key=lambda issue: issue.get("number") != branch_issue)
        return (closing_issues, plans_by_issue, issue_envelopes), None
    if branch_issue is None or not fallback:
        return (closing_issues, plans_by_issue, issue_envelopes), None
    issue_exit, envelope = gh_gather.run(str(branch_issue), repo, scratch_dir=scratch_dir, stream=_DiscardStream())
    if envelope is not None and envelope.get("status") == "needs_decision":
        decision = envelope.get("decision") or {}
        if decision.get("code") == "AUTH_REQUIRED":
            return None, envelope
        notices.append("branch issue #%s: %s — the branch names no issue, so this PR has no design fact, and no plan or blockers were "
                       "read for it"
                       % (branch_issue, decision.get("summary") or decision.get("code")))
        return ([], {}, {}), None
    if issue_exit != 0 or envelope is None:
        sys.stderr.write("prep_evaluator: gh_gather on branch issue #%s failed (exit %d)\n" % (branch_issue, issue_exit))
        sys.exit(1)
    plan_facts, plan_notices = _build_plan_facts(envelope, scratch_dir, branch_issue, pr_number)
    # All of them, as for a closing issue: `facts.blocked_by` is read from this gather, so a host that serves no
    # dependencies has to be said (`DEPS_UNSUPPORTED`).
    notices.extend(envelope.get("notices") or [])
    notices.extend(plan_notices)
    return ([{"number": branch_issue}], {str(branch_issue): plan_facts}, {branch_issue: envelope}), None


def _build_delivery_log_facts(envelope, scratch_dir, epic_number, story_number):
    """``facts.epic.delivery_log`` — the log resolved across both tiers, plus THIS story's record.
    ``story_number`` is the story the PR delivers (``branching.story_for_pr``), or ``None``.

    Returns ``(facts, notices)``. Tier resolution, ordering and ``log_source`` live in
    ``delivery_log.py``, shared with ``prep_planner`` so the classification cannot drift between the
    writer's prep and the reader's.

    ``present`` keeps its established meaning — *the epic has a log* — and is deliberately NOT
    redefined as "this story has an entry". Silently repurposing it is how a re-record ends up
    writing a second record for a story already logged; the story-scoped answer is its own key.
    """
    thread = _load_thread(envelope)
    log, decision = delivery_log.collect(thread)
    # The log comments an untrusted author wrote were skipped by `collect` (pipelib.trust, #179).
    note = trust.untrusted_notice(log["untrusted"], delivery_log.MARKER_FAMILY, "epic #%s" % epic_number)
    untrusted_notices = [note] if note else []

    if decision is not None:
        # A duplicate — the #34 wreckage itself, or a hand-posted second copy. NOT forwarded as a
        # decision: an evaluation judged on its own gates must not stall on the epic's log. Under per-story comments this no longer blocks the whole epic: the
        # resolved half still comes back from `collect`, so a duplicate on story A leaves story B
        # recordable, and `duplicated_stories` says which stories are actually affected.
        context = decision.get("context") or {}
        ids = context.get("comment_ids") or []
        scope = (
            "name story #%s" % context["story"] if context.get("story") else "match the legacy marker"
        )
        return (
            {
                "present": True,
                "ambiguous": True,
                "comment_ids": ids,
                "comment_urls": context.get("comment_urls") or [],
            },
            untrusted_notices + [
                "%d epic-delivery-log comments on #%s %s — expected one; what they record does not count, and "
                "the merger adds nothing to them, until the stale one is deleted "
                "(skills/_shared/epic-delivery-log.md)" % (len(ids), epic_number, scope)
            ],
        )

    if not log["present"]:
        # Exactly the two keys, so an absent log stays a two-key fact: there is no tier to name and
        # no record to point at, and `present: False` already says so.
        return {"present": False, "ambiguous": False}, untrusted_notices

    facts = {
        "present": True,
        "ambiguous": False,
        "log_source": log["log_source"],
        "entry_count": log["entry_count"],
        # Every resolved record, always — not just the one for `story_number`, which is null when the PR
        # names no story of the epic (below).
        "entries": [
            {
                "story": e["story"],
                "tier": e["tier"],
                "comment_id": e.get("comment_id"),
                "comment_url": e.get("comment_url"),
            }
            for e in log["entries"]
        ],
    }
    if log["duplicated_stories"]:
        facts["duplicated_stories"] = log["duplicated_stories"]

    notices = list(untrusted_notices)
    # Which story this PR delivers. A PR that names none of the epic's stories has no record to look
    # up — so say so rather than guessing a sibling.
    facts["story_number"] = story_number
    if story_number is not None:
        tier, record = delivery_log.record_for_story(log, story_number)
        facts["story_recorded_in"] = tier
        if tier == delivery_log.SOURCE_ENTRIES:
            facts["entry"] = {
                "comment_id": record["comment_id"],
                "comment_url": record["comment_url"],
            }
    else:
        facts["story_recorded_in"] = None
        notices.append(
            "this PR's closing issues and branch name none of epic #%s's stories, so the merger "
            "records and closes no story for it (skills/_shared/epic-delivery-log.md)" % epic_number
        )

    if log["legacy"] is not None:
        # The legacy body can be as long as a comment gets, so it is staged like every other section.
        facts["legacy"] = {
            "comment_id": log["legacy"]["comment_id"],
            "comment_url": log["legacy"]["comment_url"],
        }
        facts["legacy"].update(
            spill_bytes(
                log["legacy"]["body"].encode("utf-8"),
                "body",
                scratch_dir,
                filename="epic-%s-delivery-log-legacy.md" % epic_number,
            )
        )
    return facts, notices


def _story_waits(envelope, scratch_dir, epic_number, pr_number, story):
    """``({"plan_listed", "waits_on"}, notices)``: what the epic plan makes ``story`` wait for (#290).

    ``waits_on`` is ``concurrency.waits_on``'s list, ``[]`` when nothing waits (no epic plan, a story it does not list,
    no story), and ``None`` when the plan cannot be read because the epic carries two. The two are opposites to a
    merge, so an unread one is never ``[]``. ``plan_listed`` is ``None`` with no plan that could be read. A story has shipped when the delivery log
    records it; one with a duplicated record has not, while every other story's still counts."""
    plan, notices = _build_plan_facts(envelope, scratch_dir, epic_number, pr_number)
    # Its other notices are about judging a PR against the plan, which nothing does with an epic's.
    notices = [note.replace("closing issue #", "epic #") for note in trust.untrusted_notices(notices)]
    if not plan["present"]:
        return {"plan_listed": None, "waits_on": []}, notices
    if plan.get("ambiguous"):
        return {"plan_listed": None, "waits_on": None}, notices + [
            "epic #%s carries %d plan comments, so what its stories wait for cannot be read"
            % (epic_number, len(plan["comment_ids"]))]
    read = concurrency.read(Path(plan["body_path"]).read_text(encoding="utf-8"))
    shipped = {entry["story"] for entry in delivery_log.collect(_load_thread(envelope))[0]["entries"]}
    return {"plan_listed": any(entry["number"] == story for entry in read["stories"]),
            "waits_on": concurrency.waits_on(read, story, shipped)}, notices


def _build_epic_facts(pr_envelope, repo, scratch_dir, envelope=None):
    """``facts.epic`` for a story PR: the parent epic plus its story set and progress, the ``story`` this PR delivers
    (``branching.story_for_pr``, ``None`` when it names none of them), and what that story waits for
    (:func:`_story_waits`). ``envelope`` is the epic's gather when the caller already holds it.

    The epic number comes from the PR's own base ref (``epic/<N>-<slug>``) — no search needed. The
    story set resolves per ``skills/_shared/epic-story-hierarchy.md`` and ``stories_source`` reports
    which source answered (``sub-issues`` / ``checklist`` / ``mixed``). A ``mixed`` epic is unioned,
    never halved — dropping either half would under-count the siblings a handoff's ``Epic:`` line reports.

    The delivery log (``skills/_shared/epic-delivery-log.md``) rides on the SAME gather as
    ``delivery_log``: what the epic has recorded and where this story stands in it. Nothing here writes it: the
    merger is the log's one writer, through its own read (``merge_route.py``, #290).

    It is read by scanning the gather's own already-paginated thread, not through a
    ``marker_prefix``. Two reasons, both structural (#41): a per-story log is a SET of comments and
    ``marker_prefix`` is a single-match lookup that calls more than one hit ``MARKER_AMBIGUOUS``;
    and an exact per-story lookup would need a story number this function does not have — it is
    built from the base ref alone, and a PR's closing-issue set can be empty (the ``Plan override``
    case) or plural. Scanning also keeps the LEGACY tier visible. The thread is in the
    envelope either way, so this costs zero extra ``gh`` calls — and removes one, since the old
    ambiguity path re-gathered the whole issue a second time.

    Returns ``(epic_facts_or_None, notices)``. A gather failure here is **non-fatal**: the evaluator reads this as
    routing context, so it must never take down the session. The merger does gate on ``waits_on``, which a failed
    gather leaves ``None``.
    """
    match = _EPIC_BRANCH_NUMBER_RE.match(pr_envelope.get("baseRefName") or "")
    if match is None:
        return None, []
    epic_number = int(match.group(1))

    envelope = _gather_epic(epic_number, repo, scratch_dir, envelope)
    if envelope is None:
        return dict(_unavailable_story_set(epic_number), story=None, plan_listed=None, waits_on=None), []
    facts = _story_set_facts(epic_number, envelope)
    story = branching.story_for_pr(pr_envelope, {entry["number"] for entry in facts["stories"]})

    # Name it `delivery_log_facts`, never `delivery_log`: a local of that name shadows the imported
    # module for this whole scope, so a later `delivery_log.collect(...)` here would raise
    # UnboundLocalError rather than resolve the import.
    delivery_log_facts, log_notices = _build_delivery_log_facts(
        envelope, scratch_dir, epic_number, story
    )
    waits, plan_notices = _story_waits(envelope, scratch_dir, epic_number, pr_envelope["number"], story)
    facts.update(waits, story=story, delivery_log=delivery_log_facts)
    return facts, list(log_notices) + plan_notices + list(envelope.get("notices") or [])


def _gather_epic(epic_number, repo, scratch_dir, envelope=None):
    """The epic's gather envelope — ``envelope`` when the caller already holds it (the integration
    route's closing issue IS the epic), else one ``gh_gather`` run. ``None`` on a failed gather: the
    epic facts are routing/judgment context, never a gate, so the caller degrades rather than exits."""
    if envelope is not None:
        return envelope
    exit_code, envelope = gh_gather.run(
        str(epic_number),
        repo,
        scratch_dir=scratch_dir,
        stream=_DiscardStream(),
    )
    if exit_code != 0 or envelope is None or envelope.get("status") != "ok":
        return None
    return envelope


def _unavailable_story_set(epic_number):
    return {
        "number": epic_number,
        "stories_source": "unavailable",
        "stories": [],
        "sub_issues": [],
        "sub_issues_summary": {},
        "subissues_available": None,
    }


def _story_set_facts(epic_number, envelope):
    """The epic's story set from its gather envelope, per ``skills/_shared/epic-story-hierarchy.md``'s
    two-tier read — shared by the story route and the epic-integration route. `stories_source` reads
    the checklist half as every filed bullet, and an epic with no stories as `checklist`."""
    sub_issues = envelope.get("sub_issues") or []
    read, _decision = story_set.read(sub_issues, _issue_body(envelope))
    stories = story_set.closed_view(read)
    stories_source = (
        story_set.source(read["native"], story_set.filed(read["checklist_raw"]))
        or story_set.SOURCE_CHECKLIST
    )

    return {
        "number": epic_number,
        "title": envelope.get("title"),
        "state": envelope.get("state"),
        "stories_source": stories_source,
        "stories": stories,
        "sub_issues": sub_issues,
        "sub_issues_summary": envelope.get("sub_issues_summary") or {},
        "subissues_available": envelope.get("subissues_available"),
    }


# ---------------------------------------------------------------------------
# The epic's story residue, for an epic-integration PR.
# ---------------------------------------------------------------------------

# Non-blocking notice (open notice vocabulary, architecture.md §3): the merged-story-PR list could
# not be read — no auth, no network, an older `gh`. The integration verdict is judged without the
# stories' residue and says so; never a decision, since the merge is always operator-gated and the
# gap is visible on the card (the `attention` line names it).
EPIC_RESIDUE_UNAVAILABLE = "EPIC_RESIDUE_UNAVAILABLE"

# `gh pr list` defaults to 30 — an epic with more merged story PRs would silently lose the rest, so the
# story-PR listing asks for up to 500.
_STORY_PR_LIST_LIMIT = 500
_STORY_PR_FIELDS = "number,title,url,headRefName,body,closingIssuesReferences,mergedAt"
# Follow-up states are read in one GraphQL query per chunk of this many references, never one
# `gh issue view` each (an epic's follow-ups run to dozens). `issueOrPullRequest`, because a PR linked
# under `## Follow-ups` is not an issue: `gh issue view` fails on it, and an unreadable reference is
# judged open — a PR must read as a PR, never as an open deferral.
_FOLLOW_UP_QUERY_CHUNK = 50
_FOLLOW_UP_NODE = (
    "i%d: issueOrPullRequest(number: %d) { __typename "
    "... on Issue { number title state url } ... on PullRequest { number title state url } }"
)
# Ledger dispositions left unsettled on a merged story PR: an `open` one nobody decided and an `apply` one decided but
# never fixed, both merged around its story evaluation's backstop (every `open` goes to the operator, and an unfixed
# `apply` soft-rejects); an `unasked` one (#198) was recorded on purpose at a rigor level that asked no `Polish` card.
_UNDECIDED_POLISH = frozenset({"open", "apply", "unasked"})


def _follow_up_query(repo, numbers):
    owner, _, name = repo.partition("/")
    return "query { repository(owner: %s, name: %s) { %s } }" % (
        json.dumps(owner), json.dumps(name), " ".join(_FOLLOW_UP_NODE % (n, n) for n in numbers)
    )


def _read_follow_up_states(repo, numbers, cwd=None):
    """``{number: node_or_None}`` for every referenced follow-up — ``None`` when unreadable (no such
    number, or the query failed). One ``gh api graphql`` call per chunk. GraphQL reports a missing
    number as an error beside the data that did resolve, and ``gh`` then exits non-zero, so a
    non-zero exit still reads whatever data the response carries."""
    nodes = {}
    for i in range(0, len(numbers), _FOLLOW_UP_QUERY_CHUNK):
        chunk = numbers[i:i + _FOLLOW_UP_QUERY_CHUNK]
        result = process.run(
            ["gh", "api", "graphql", "-f", "query=" + _follow_up_query(repo, chunk)], cwd=cwd
        )
        try:
            repository = ((json.loads(result.stdout or "null") or {}).get("data") or {}).get(
                "repository"
            ) or {}
        except (ValueError, AttributeError):
            repository = {}
        for number in chunk:
            node = repository.get("i%d" % number)
            nodes[number] = node if isinstance(node, dict) else None
    return nodes


def _build_epic_residue(epic_branch, epic_number, stories, repo, scratch_dir, cwd=None):
    """``facts.epic.residue`` — what the epic's merged story PRs left behind: each one's `## Polish`
    entries (everything but `applied`) and the issues its `## Follow-ups` section filed
    (skills/_shared/follow-ups-section.md), plus the live state of every such follow-up. Read from
    the story PR bodies themselves (the ledgers' and weaves' single home), so it covers every epic
    retroactively and copies nothing.

    A `file` ledger entry a `Filed: … · covers <id>` line ties to its issue is read through that
    issue, once: listed under the follow-up's `covers`, never again in `file_polish`, and resolved
    when the issue closes or the slicer adopts it as a story (it then leaves the follow-ups, being in
    the story set). Only an unlinked `file` entry — a story PR merged before the contract — is listed
    on its own, for the evaluator to re-check at head.

    Returns ``(residue_or_None, notices, attention)``. Facts only: whether a deferral maps to an
    epic `## Definition of done` bullet is the evaluator's judgment (epic-integration.md).
    """
    result = process.run(
        [
            "gh", "pr", "list",
            "--repo", repo,
            "--base", epic_branch,
            "--state", "merged",
            "--limit", str(_STORY_PR_LIST_LIMIT),
            "--json", _STORY_PR_FIELDS,
        ],
        cwd=cwd,
    )
    prs = None
    if result.returncode == 0:
        try:
            prs = json.loads(result.stdout)
        except ValueError:
            prs = None
    if not isinstance(prs, list):
        return None, [EPIC_RESIDUE_UNAVAILABLE], [
            "the epic's merged story PRs could not be listed — story residue (deferred follow-ups, "
            "polish ledgers) is not evaluated; say so in the review"
        ]

    notices, attention = [], []
    if len(prs) >= _STORY_PR_LIST_LIMIT:
        notices.append(
            "%d merged PRs listed against %s — the list limit; older story PRs may be missing from "
            "the residue" % (len(prs), epic_branch)
        )
    story_numbers = {s["number"] for s in stories if s.get("number") is not None}
    pr_numbers = {pr.get("number") for pr in prs}
    # A story PR's `## Follow-ups` may name the epic, a sibling story or a sibling PR in passing —
    # none of those is a deferral. An adopted follow-up IS a story now, so it leaves here too.
    not_follow_ups = story_numbers | pr_numbers | {epic_number}

    story_prs, referenced, covers_by_issue = [], [], {}
    for pr in sorted(prs, key=lambda p: p.get("number") or 0):
        body = pr.get("body") or ""
        scan = parse.scan_follow_ups(body, repo)
        linked = {
            ledger_id: issue for issue, ids in scan["covers"].items() for ledger_id in ids
        }
        polish = []
        for entry in parse.scan_polish(body)["entries"]:
            if entry["disposition"] == "applied":
                continue
            entry = dict(entry)
            if entry["id"] in linked:
                entry["issue"] = linked[entry["id"]]
                covers_by_issue.setdefault(linked[entry["id"]], []).append(
                    {"pr": pr.get("number"), "id": entry["id"]}
                )
            polish.append(entry)
        follow_ups = [n for n in scan["issues"] if n not in not_follow_ups]
        for number in follow_ups:
            if number not in referenced:
                referenced.append(number)
        story_prs.append(
            {
                "number": pr.get("number"),
                "title": pr.get("title"),
                "url": pr.get("url"),
                "head": pr.get("headRefName"),
                "merged_at": pr.get("mergedAt"),
                "story": branching.story_for_pr(pr, story_numbers),
                "polish": polish,
                "follow_ups": follow_ups,
                # What the approval left to file and nothing has filed: the merger replaces a line when it files it.
                "to_file": [{"type": entry["type"], "item": entry["item"]} for entry in scan["to_file"]],
            }
        )

    nodes = _read_follow_up_states(repo, referenced, cwd=cwd)
    follow_up_facts, unreadable = [], []
    for number in referenced:
        node = nodes.get(number)
        if node is None:
            unreadable.append(number)
            node = {}
        typename = node.get("__typename")
        follow_up_facts.append(
            {
                "number": number,
                # `pull_request`: a PR linked under `## Follow-ups` — context, never a deferral.
                "kind": {"Issue": "issue", "PullRequest": "pull_request"}.get(typename),
                "title": node.get("title"),
                # `null` = unreadable: unknown, never "closed" — judge it as possibly open.
                "state": node.get("state"),
                "url": node.get("url"),
                "from_prs": [p["number"] for p in story_prs if number in p["follow_ups"]],
                "covers": covers_by_issue.get(number, []),
            }
        )
    if unreadable:
        notices.append(
            "follow-up reference(s) %s could not be read — their state is null (unknown, not closed)"
            % ", ".join("#%s" % n for n in unreadable)
        )

    undecided = [
        {"pr": p["number"], "id": e["id"], "disposition": e["disposition"]}
        for p in story_prs
        for e in p["polish"]
        if e["disposition"] in _UNDECIDED_POLISH
    ]
    if undecided:
        attention.append(
            "%d undecided polish entr%s on merged story PRs (%s) — each merged around its story's "
            "evaluation, or was recorded `unasked` where the story's level asked no `Polish` card; judge it "
            "as a deferral"
            % (
                len(undecided),
                "y" if len(undecided) == 1 else "ies",
                ", ".join("#%s %s" % (u["pr"], u["id"]) for u in undecided),
            )
        )

    residue = {
        "story_pr_count": len(story_prs),
        "follow_ups": follow_up_facts,
        "open_follow_ups": [
            f["number"]
            for f in follow_up_facts
            if f["kind"] != "pull_request" and (f["state"] or "OPEN").upper() == "OPEN"
        ],
        # Only `file` entries no `Filed:` line covers: a covered one is its issue's deferral.
        "file_polish": [
            {"pr": p["number"], "id": e["id"]}
            for p in story_prs
            for e in p["polish"]
            if e["disposition"] == "file" and "issue" not in e
        ],
        "undecided_polish": undecided,
        # The PRs still carrying a `To file:` line (#290): its author was not trusted, its filing failed, or the
        # merger never finished that PR. The lines are the PR's `to_file` in the detail below.
        "to_file": [p["number"] for p in story_prs if p["to_file"]],
    }
    # The per-PR detail carries every ledger line, so a long epic crosses the inline threshold:
    # spill it as one JSON file (the summary keys above stay inline either way).
    detail = json.dumps(story_prs, indent=2, ensure_ascii=False).encode("utf-8")
    if len(detail) > resolve_threshold():
        path = Path(scratch_dir) / ("epic-%s-story-prs.json" % epic_number)
        path.write_bytes(detail)
        residue.update({"story_prs_mode": "path", "story_prs_path": str(path)})
    else:
        residue.update({"story_prs_mode": "inline", "story_prs": story_prs})
    residue["story_prs_bytes"] = len(detail)
    return residue, notices, attention


def _build_epic_integration_facts(
    head_ref_name, repo, scratch_dir, gathered_envelopes, cwd=None
):
    """``facts.epic`` for an epic-integration PR: the epic's story set (the same read the story
    route makes, from the PR's own HEAD ref) plus ``residue``. No delivery log — that is the story
    route's write. Reuses the closing issue's envelope when the epic is it (the normal
    ``Fixes #<epic>`` case), so the epic is gathered once.

    Returns ``(facts_or_None, notices, attention)``; never a decision.
    """
    match = _EPIC_BRANCH_NUMBER_RE.match(head_ref_name or "")
    if match is None:
        return None, [], []
    epic_number = int(match.group(1))
    envelope = _gather_epic(
        epic_number, repo, scratch_dir, envelope=gathered_envelopes.get(epic_number)
    )
    if envelope is None:
        facts = _unavailable_story_set(epic_number)
        notices = []
    else:
        facts = _story_set_facts(epic_number, envelope)
        notices = [] if epic_number in gathered_envelopes else list(envelope.get("notices") or [])
    facts["branch"] = head_ref_name
    residue, residue_notices, attention = _build_epic_residue(
        head_ref_name, epic_number, facts["stories"], repo, scratch_dir, cwd=cwd
    )
    facts["residue"] = residue
    return facts, notices + residue_notices, attention


# ---------------------------------------------------------------------------
# Health-cache marker SHA compare (docs/specs/evaluator.md "Health-cache marker (self-read)").
# ---------------------------------------------------------------------------

_CACHE_SHA_LINE_RE = re.compile(r"^SHA:\s*([0-9a-f]+)\s*$", re.MULTILINE)
_CACHE_TIER_LINE_RE = re.compile(r"^TIER:[ \t]*(.*?)[ \t]*$", re.MULTILINE)


def _health_cache_fact(pr_envelope, head_sha, viewer):
    """Build the ``health_cache`` fact from the PR envelope's marker-comment fields (populated by
    ``gh_pr_gather.run`` when called with ``marker=HEALTH_CACHE_MARKER``). ``hit`` iff a marker
    comment is present, its embedded ``SHA:`` line equals the current PR head SHA, and the checks it reports still cover
    the PR (architecture.md §4). A ``full`` run does at that head, and so does a comment with no ``TIER:`` line, which reads
    as one. A ``targeted`` run's tests were picked from the diff against one branch, which the comment does not name and
    its frozen schema has no room for: it counts only while an approval of this head for the PR's current branch, posted
    after it, says which branch that was (#290). ``sha`` is reported on a miss too.
    """
    if not pr_envelope.get("marker_comment_present"):
        return {"sha": None, "hit": False}

    marker_body = pr_envelope.get("marker_comment") or pr_envelope.get("marker_comment_body")
    if marker_body is None and pr_envelope.get("marker_comment_mode") == "path":
        marker_body = Path(pr_envelope["marker_comment_path"]).read_text(encoding="utf-8")
    match = _CACHE_SHA_LINE_RE.search(marker_body or "")
    cached_sha = match.group(1) if match else None
    hit = cached_sha is not None and cached_sha == head_sha
    tier = _CACHE_TIER_LINE_RE.search(marker_body or "")
    if hit and tier and tier.group(1) != "full":
        record = carry_forward.approved_record(_load_thread(pr_envelope), viewer, pr_envelope["baseRefName"])
        hit = (record is not None and record["head"] == head_sha
               and (record["comment_id"] or 0) > pr_envelope["marker_comment_id"])
    return {"sha": cached_sha, "hit": hit}


# ---------------------------------------------------------------------------
# Repo merge config + self-review (new prep-owned gh calls — no existing executor covers these;
# architecture.md §1 permits any script to spawn `git`/`gh` directly via pipelib.process.run).
# ---------------------------------------------------------------------------

_AUTH_REQUIRED_OPTIONS = ["run: gh auth login"]


def _auth_decision(result):
    from pipelib.decisions import AUTH_REQUIRED

    return needs_decision(
        AUTH_REQUIRED,
        summary="gh authentication required",
        context={"stderr": result.stderr, "returncode": result.returncode},
        options=_AUTH_REQUIRED_OPTIONS,
    )


def _fetch_repo_merge_config(repo, cwd):
    """``gh api repos/<owner>/<repo>`` — the five merge-capability booleans
    (docs/specs/evaluator.md "Repo merge config") plus the repo's ``default_branch``.

    The default branch rides on THIS call, not on ``workspace.default_branch``, because it is
    needed by ``_detect_pr_type`` on **every** run including ``--refresh`` — whose contract is
    "never requires a root", so nothing it needs may come from git. GitHub's REST payload is also the
    authoritative answer, and this call was already unconditional, so it costs nothing extra. It is
    returned SEPARATELY rather than inside the config dict: ``merge_config`` is a published facts
    key whose documented shape is the five booleans, and consumers compare it whole.
    Returns ``(config_dict_or_none, default_branch_or_none, decision_or_none)``."""
    result = process.run(["gh", "api", "repos/%s" % repo], cwd=cwd)
    if result.auth_required:
        return None, None, _auth_decision(result)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        sys.exit(1)
    data = json.loads(result.stdout)
    return {
        "allow_squash_merge": data.get("allow_squash_merge"),
        "allow_merge_commit": data.get("allow_merge_commit"),
        "allow_rebase_merge": data.get("allow_rebase_merge"),
        "delete_branch_on_merge": data.get("delete_branch_on_merge"),
        "allow_auto_merge": data.get("allow_auto_merge"),
    }, data.get("default_branch"), None


def _fetch_current_user(cwd):
    """``gh api user`` -> login (docs/specs/evaluator.md "Self-approval pre-check").
    Returns ``(login_or_none, decision_or_none)``."""
    result = process.run(["gh", "api", "user"], cwd=cwd)
    if result.auth_required:
        return None, _auth_decision(result)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        sys.exit(1)
    return json.loads(result.stdout).get("login"), None


# Non-blocking notice (open notice vocabulary, architecture.md §3): the PR author's association could
# not be read, so the `## Security review` record's dismissals are not trusted and S4.5 re-asks them,
# and the `## Polish` ledger's dispositions are not trusted and S5.5 puts every entry to the operator.
PR_AUTHOR_ASSOCIATION_UNAVAILABLE = "PR_AUTHOR_ASSOCIATION_UNAVAILABLE"


def _fetch_pr_author_association(repo, pr, cwd):
    """The PR author's ``author_association`` (REST — ``gh pr view --json`` has no PR-level field),
    or ``None`` on a failed, empty or ``null`` read. Never a decision and never fatal: the caller fails
    closed on ``None`` (#139). An ``auth_required`` result degrades the same way, since the
    ``api user`` call earlier in this run has already proved authentication."""
    result = process.run(
        ["gh", "api", "repos/%s/pulls/%s" % (repo, pr), "--jq", ".author_association"], cwd=cwd
    )
    if result.returncode != 0:
        return None
    value = (result.stdout or "").strip()
    return value if value and value != "null" else None


# ---------------------------------------------------------------------------
# The merge guard (#93): the merge lands only the gated head, and only when that head contains the
# base tip as of the last refresh. Both halves are facts so the spine compares nothing itself (CLAUDE.md "facts by script,
# meaning by model"); `gh pr merge --match-head-commit` covers the head in the window
# after the last refresh — nothing covers the base there.
# ---------------------------------------------------------------------------

# The compare reduced to the four values the guard reads. `--jq` keeps the multi-KB commit/file
# payload off stdout.
_BASE_COMPARE_JQ = "{status, ahead_by, behind_by, sha: .base_commit.sha}"

# `skip_reason` values — members of the closed `merge: skipped (<reason>)` set in
# skills/_shared/handoff-format.md, spelled exactly as the handoff renders them.
SKIP_HEAD_MOVED = "head-moved"
SKIP_BASE_MOVED = "base-moved"


def _fetch_base_compare(repo, base_ref, head_sha, cwd):
    """``gh api repos/<repo>/compare/<base>...<head>`` — whether the head contains the base tip.

    An ancestry fact, deliberately not ``mergeStateStatus == BEHIND``: BEHIND is reported only when
    the base's branch protection requires up-to-date branches, which an `epic/<N>-<slug>` branch
    never has, so a gate keyed on it would not fire where the pipeline runs. ``behind_by > 0``
    means the base gained commits the head lacks, however the base moved.

    A failed read FAILS CLOSED — ``AUTH_REQUIRED``, else a hard exit with no envelope — never a
    notice with a null fact: this guards a merge, and a missed read must never read as clear.
    Needs no checkout, so it runs on ``--refresh`` too — on an OPEN PR only (``build_facts``). Returns ``(base, decision_or_none)``.
    """
    # A ref may carry `#`, `?` or `%`, which would otherwise end or corrupt the REST path.
    result = process.run(
        [
            "gh", "api",
            "repos/%s/compare/%s...%s" % (repo, urllib.parse.quote(base_ref, safe="/"), head_sha),
            "--jq", _BASE_COMPARE_JQ,
        ],
        cwd=cwd,
    )
    if result.auth_required:
        return None, _auth_decision(result)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        sys.exit(1)
    base = _parse_base_compare(result.stdout, base_ref)
    if base is None:
        sys.stderr.write(
            "prep_evaluator: the base compare for %s returned no ahead_by/behind_by counts: %r\n"
            % (base_ref, result.stdout)
        )
        sys.exit(1)
    return base, None


def _parse_base_compare(stdout, base_ref):
    """The compare's reduced JSON as the ``merge_guard.base`` dict, or ``None`` when the counts are
    not integers — a response the guard cannot read must stop the run, never read as "base current"
    (a null ``behind_by`` would otherwise make ``base_moved`` false: fail open)."""
    try:
        data = json.loads(stdout)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    counts = (data.get("ahead_by"), data.get("behind_by"))
    if not all(isinstance(n, int) and not isinstance(n, bool) for n in counts):
        return None
    return {
        "ref": base_ref,
        "sha": data.get("sha"),
        "ahead_by": counts[0],
        "behind_by": counts[1],
        "status": data.get("status"),
    }


def _base_changed(gated_base_file, base_ref_name):
    """Whether a refresh finds the PR into another branch than the one its run judged it for. ``gated_base_file`` is that
    run's own ``carry_forward.base_path``, passed back like the gated head: never looked up in the scratch dir, which other
    sessions on the PR write too. With none, or one that cannot be read, the branch counts as changed."""
    try:
        judged = Path(gated_base_file or "").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return True
    return judged != base_ref_name + "\n"


def _merge_guard(gated_head, head_sha, base, base_changed=False):
    """The ``merge_guard`` fact. ``gated_head`` is the opening run's ``pr.headRefOid`` — the SHA
    the workspace was asserted at and the health gate keyed on — passed back as ``--gated-head`` on
    every later refresh; comparing it here, not in prose, is what lets the offline suite pin it.

    ``head-moved`` wins over ``base-moved``: a moved head needs a fresh session whatever the base
    did. DIRTY/BLOCKED stay on ``pr.mergeStateStatus``; the spine ranks the guard ahead of DIRTY, and BLOCKED is only
    a flag to it.

    ``base_changed`` (#290) is whether the PR is into another branch than the one the run judged it for
    (:func:`_base_changed`). It is no ``skip_reason``: it says nothing about commits, and the evaluator alone reads it.
    """
    head_moved = gated_head != head_sha
    base_moved = base["behind_by"] > 0  # an int: _parse_base_compare refuses anything else
    if head_moved:
        skip_reason = SKIP_HEAD_MOVED
    elif base_moved:
        skip_reason = SKIP_BASE_MOVED
    else:
        skip_reason = None
    return {
        "gated_head": gated_head,
        "head_sha": head_sha,
        "head_moved": head_moved,
        "base": base,
        "base_moved": base_moved,
        "base_changed": base_changed,
        "skip_reason": skip_reason,
    }


# ---------------------------------------------------------------------------
# Closing-issue DoD (parse.py dod — a pure function; no redirect_stdout needed).
# ---------------------------------------------------------------------------


def _parse_closing_issue_dod(body_text, issue_number):
    """Compose ``parse.parse_dod_bullets`` directly (a pure function — architecture.md §2's
    cleanest composition case). Returns ``(dod_list, decision_or_none)`` — a
    ``parse._DodMalformed`` is caught here and turned into the same ``DOD_MALFORMED`` decision
    ``parse.py dod`` itself would emit as a subprocess, so composing in-process changes nothing
    about what the caller observes (S6 brief's single-envelope invariant: this decision, if any,
    becomes prep's own envelope, verbatim).
    """
    try:
        return parse.parse_dod_bullets(body_text), None
    except parse._DodMalformed as exc:
        from pipelib.decisions import DOD_MALFORMED

        decision = needs_decision(
            DOD_MALFORMED,
            summary=exc.reason,
            context={"issue": issue_number, "line_number": exc.line_number, "raw_line": exc.raw_line},
            options=[
                "fix the bullet's annotation by hand to match one of the closed-set forms in "
                "skills/_shared/dod-annotations.md, then re-run"
            ],
        )
        return None, decision


# ---------------------------------------------------------------------------
# suggested_playbook / attention / notices
# ---------------------------------------------------------------------------


def _suggested_playbook(pr_type, pr_state):
    """Map ``(pr_type, pr_state)`` to the suggested playbook filename (architecture.md §5: "Prep
    proposes (suggested_playbook); the router confirms against the table"). A closed/merged PR
    still gets a playbook name — the router, not prep, decides whether re-running evaluate on an
    already-closed PR makes sense; prep states the fact (`target.state`) and proposes the playbook
    matching what the PR type *would* need, since architecture.md §5's override rule exists
    precisely for "the router may override only on evidence the script cannot see."""
    if pr_type == "epic-integration":
        return "epic-integration.md"
    if pr_type == "story":
        return "story.md"
    return "standard.md"


def _catalogue_check(gate_root, base_ref_name):
    """The write-side check's facts for the PR head (``doc_catalogue.build_check``), trimmed to what
    the evaluator acts on. A ``DOC_CATALOGUE_MALFORMED`` decision there is a finding here, not a
    stop: the PR is already written, and the evaluator's job is to judge it. An unreadable base
    leaves ``confirm`` as ``None`` (not measured) and adds no notice — the read-side notices already
    describe the catalogue, and the base is the PR's own, so a miss means a sandbox or a
    shallow fetch, not something the operator can act on."""
    payload, _notices, _decision = doc_catalogue.build_check(gate_root, base_ref="origin/%s" % base_ref_name)
    return {
        "marker_status": payload["marker_status"],
        "malformed_lines": payload["malformed_lines"],
        "confirm": payload["confirm"],
    }


def _catalogue_check_attention(catalogue_check):
    """Attention lines for the backstop check: markers or lines readers would skip, and every change
    that stops or starts a document grounding the work (skills/_shared/doc-catalogue.md "Keeping it
    current"). Missing paths are not repeated here; `_catalogue_attention` already names them."""
    if not catalogue_check:
        return []
    attention = []
    if catalogue_check["marker_status"] in ("dup", "open"):
        attention.append(
            "doc catalogue in the PR head has %s markers — every reader treats it as absent"
            % ("duplicate" if catalogue_check["marker_status"] == "dup" else "unterminated")
        )
    for bad in catalogue_check["malformed_lines"]:
        attention.append(
            "doc catalogue line %d in the PR head is skipped by readers (%s)" % (bad["line"], bad["reason"])
        )
    for change in catalogue_check["confirm"] or []:
        if change["kind"] == "authority_changed":
            what = "changes '%s' from %s to %s" % (change["path"], change["from"], change["to"])
        elif change["kind"] == "binding_added":
            what = "adds '%s' as binding" % change["path"]
        else:
            what = "removes binding entry '%s'" % change["path"]
        attention.append("this PR's doc catalogue %s — the operator confirms it before approval" % what)
    return attention


def _catalogue_attention(grounding_docs, catalogue_absent):
    """The doc-catalogue attention lines, prep_planner's three-state shape: `grounding_docs` is `None`
    on --refresh (no checkout read), `[]` when the catalogue was read and declares nothing, a list
    otherwise. The evaluator proceeds ungrounded on an absent catalogue (S4's doc-grounding dimension
    is skipped; skills/_shared/doc-catalogue.md), so these are attention, never a decision."""
    if grounding_docs is None:
        return []
    attention = []
    if catalogue_absent:
        attention.append(
            "no doc catalogue in the PR head — doc grounding is skipped; run /ctrl-freaq:setup "
            "to declare this repo's grounding docs in docs/README.md"
        )
    elif not grounding_docs:
        attention.append(
            "doc catalogue declares no documents — doc grounding is skipped until it names some"
        )
    for missing in doc_catalogue.missing_entry_paths(grounding_docs):
        attention.append(
            "doc catalogue names '%s', absent in the PR head — a stale entry, or a doc this PR "
            "removes" % missing
        )
    return attention


def _blocker_attention(blocked_by_by_issue, what):
    """One line per issue with an open native blocker, ``what`` naming how the PR reaches the issue."""
    lines = []
    for issue_number, blockers in (blocked_by_by_issue or {}).items():
        open_blockers = [b for b in blockers if (b.get("state") or "").upper() == "OPEN"]
        if open_blockers:
            lines.append(
                "%s #%s has %d open native blocker(s) — docs/specs/evaluator.md: "
                "any open blocker holds the merge" % (what, issue_number, len(open_blockers))
            )
    return lines


def _build_attention(workspace_envelope, pr_envelope, blocked_by_by_issue=None, merge_guard=None,
                     sensitive_paths_fact=None, pr_type=None):
    attention = []
    if workspace_envelope is not None:
        setup = workspace_envelope.get("setup") or {}
        if setup.get("succeeded") is False:
            first_failure = setup.get("first_failure") or {}
            attention.append(
                "work worktree setup hook failed at step %s (`%s`) — worktree exists but is not "
                "ready" % (first_failure.get("step"), first_failure.get("command"))
            )
        if workspace_envelope.get("dirty"):
            attention.append("work worktree has uncommitted changes")
        unpushed = workspace_envelope.get("unpushed_commits") or 0
        if unpushed:
            attention.append("work worktree has %d unpushed commit(s)" % unpushed)
    guard = merge_guard or {}
    if guard.get("head_moved"):
        attention.append(
            "PR head moved to %s after it was gated at %s — the merge will skip as head-moved; a "
            "fresh session re-gates the new head"
            % ((guard.get("head_sha") or "")[:7], (guard.get("gated_head") or "")[:7])
        )
    if guard.get("base_moved"):
        base = guard.get("base") or {}
        attention.append(
            "%s is %s commit(s) ahead of this PR's head — %s" % (
                base.get("ref"), base.get("behind_by"),
                "nothing approves or merges this PR until the epic branch is updated and evaluated again"
                if pr_type == "epic-integration" else
                "the evaluation brings it in at its opening, and after that the merger does")
        )
    if pr_envelope.get("mergeStateStatus") == "DIRTY":
        attention.append("Branch has conflicts — resolve before merging.")
    if pr_envelope.get("mergeStateStatus") == "BLOCKED":
        attention.append("Merge blocked by branch protection — check status checks.")
    if pr_envelope.get("reviewDecision") == "REVIEW_REQUIRED":
        attention.append("Awaiting review from another reviewer — approval will still post, but merge may be gated.")
    if pr_envelope.get("isDraft"):
        attention.append("PR is a draft — the evaluator does not evaluate a DRAFT-state PR.")
    attention.extend(_blocker_attention(blocked_by_by_issue, "closing issue"))
    attention.extend(_sensitive_paths_attention(sensitive_paths_fact))
    return attention


def _sensitive_paths_fact(gate_root, base_ref):
    """``config.sensitive_paths`` (#96): the head's declaration, the PR's changed paths against
    their merge base, and the matched ``(pattern, path)`` pairs. ``forced_ask`` is its own fact —
    ``merge_policy`` stays the configured per-type policy, and S7 reads the two side by side. A failed
    read (any git failure, a failed fetch included, an unreadable merge base, a merge-base candidate
    that is not UTF-8 text, a list item in the block no pattern can be read from, or a block reached
    outside the repo, whose patterns are not read) reports ``forced_ask: true`` with its ``error``: ``ask`` is the merge
    gate's known-safe value, so the evaluation continues — unlike ``merge_guard``, whose null would
    read as "clear". A head candidate that will not read fails the earlier hook and gate-config
    discovery first (behaviour that predates #96); ``assess``'s head-side catch is defence only. The
    read itself is ``sensitive_paths.assess``, the one the resolver's ``blast_radius.py`` also calls.
    """
    fact = sensitive_paths.assess(gate_root, base_ref=base_ref)
    return {
        "present": fact["present"],
        "source": fact["source"],
        "patterns": fact["patterns"],
        "base": fact["base"],
        "matches": fact["matches"],
        "forced_ask": bool(fact["matches"]) or fact["error"] is not None,
        "error": fact["error"],
    }


def build_highlights(plan_text, pr_body, is_draft, threads_fact):
    """``facts.highlights`` (#257): the evaluator's backstop for a highlighted phase that shipped with no highlight
    thread. ``{available, phases: [{phase, title, category, commit, thread, reviewed, retired}]}``, one entry per plan
    phase that is highlighted and shipped. Pure but for reading the conversation file ``threads_fact`` names.

    - **Highlighted**: a `code-shipping` phase whose normalised ``checkpoint`` is `highlight` (a `highlight` or legacy
      `pause` line, `parse.parse_phases`), or ``None`` (no key, read as `highlight`) on a phase that is not the last
      code-shipping one, which ends the session rather than highlighting. An operator or decision-only phase ships no
      code to look at, so it is never listed.
    - **Shipped**: a checked main row of the PR body's `## Phase tracker`, or, on a ready PR, every phase.
    - ``category`` is the phase's ``checkpoint_category``; ``commit`` its tracker row's commit, else ``None``.
    - ``thread`` is the ref (`F<n>`, else the root URL) of the live `highlight:<P>` chain head — a pipeline thread
      carrying that key that no successor names and no trusted review retired, a `superseded` one included, since
      `flags` posts its successor — else ``None``.
    - ``reviewed`` is whether a trusted, marked review stamped with phase ``<P>`` exists (a phase review, a pre-#257
      review pause's included). It is the plan's migration rule: a pre-#257 pause review, answered on a `Review` card,
      already had the look a highlight asks for, and a backstop would re-gate it. A post-#257 phase review stops no
      one, so it does not show a person looked; its highlight thread is what gates, and the resolver's phase review
      reports a highlight it could not post (`HIGHLIGHT_UNPOSTED`).
    - ``retired`` is the ref of a `highlight:<P>` pipeline head a trusted review stamp retired, when ``thread`` is
      ``None``, else ``None``. A highlight head retires only `path-left-diff` (its file left the PR's diff, a later
      phase review or an earlier evaluator run retiring it), which leaves the phase owed a highlight whatever
      ``reviewed`` reads: a retired highlight exists only on a post-#257 PR, so it re-gates no pre-#257 pause.

    S4.6 writes a `--highlights` site for each phase with ``thread`` null and either ``reviewed`` false or ``retired``
    set; picking the site is its judgment. ``available`` is false when the thread read failed or did not run, and every ``thread`` /
    ``reviewed`` / ``retired`` is then ``None`` / false / ``None``, never evidence. No plan, an unreadable ``## Phases`` or none: ``phases``
    is ``[]``."""
    available = bool((threads_fact or {}).get("available"))
    try:
        phases = parse.parse_phases(plan_text or "") if plan_text else []
    except parse._PhasesMalformed:  # noqa: SLF001
        phases = []
    code = [ph.get("number") for ph in phases if ph.get("kind") == "code-shipping"]
    last_code = code[-1] if code else None
    rows = {row["phase"]: row for row in parse.scan_phase_tracker(pr_body or "").get("rows") or []
            if row.get("checked") and row.get("sub_label") is None}
    threads = list((threads_fact or {}).get("threads") or []) if available else []
    reviews = []
    conversation_path = (threads_fact or {}).get("conversation_path") if available else None
    if conversation_path:
        try:
            reviews = json.loads(Path(conversation_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            reviews = []
    reviewed_phases = {c.get("phase") for c in reviews if isinstance(c, dict) and c.get("kind") == "review"
                       and c.get("marked") and c.get("phase") is not None}
    out = []
    for ph in phases:
        number = ph.get("number")
        if ph.get("kind") != "code-shipping":
            continue
        checkpoint = ph.get("checkpoint")
        if not (checkpoint == "highlight" or (checkpoint is None and number != last_code)):
            continue
        if is_draft and number not in rows:
            continue
        key = "highlight:%d" % number
        carrying = [t for t in threads if t.get("origin") == "pipeline" and key in (t.get("flags") or [])]
        head = next((t for t in carrying if t.get("superseded_by") is None and not t.get("retired")), None)
        gone = None if head else next((t for t in carrying if t.get("retired")), None)
        out.append({
            "phase": number,
            "title": ph.get("title"),
            "category": ph.get("checkpoint_category"),
            "commit": (rows.get(number) or {}).get("commit_sha"),
            "thread": ("F%d" % head["f"] if head.get("f") is not None else head.get("url")) if head else None,
            "reviewed": number in reviewed_phases,
            "retired": ("F%d" % gone["f"] if gone.get("f") is not None else gone.get("url")) if gone else None,
        })
    return {"available": available, "phases": out}


def _highlights_plan(issues, plans_by_issue):
    """The plan text ``facts.highlights`` reads: the first issue in ``issues`` (``_design_source``'s order, the branch
    issue first) with a present, unambiguous plan; ``None`` with none."""
    for issue in issues or []:
        plan = plans_by_issue.get(str(issue.get("number"))) or {}
        if plan.get("present") and not plan.get("ambiguous") and plan.get("body_path"):
            return Path(plan["body_path"]).read_text(encoding="utf-8")
    return None


def _rigor_record_fact(scan, polish_entries, trusted):
    """The level the PR was built at (#198): its body's `Rigor:` line (`parse.scan_rigor`), and the `## Polish`
    entries whose phase's counted level (`parse.rigor_of_phase`: the lowest level any of its passes ran, a pass on
    `full` rules counting as `full`) lists polish in the loop rather than fixing it (`rigor.STEPS[...]
    ["polish_in_loop"]` `list`). S5.5 reads `listed_entries` for its "resolver miss" note, which names a miss only
    where the loop fixed polish by design. `facts.rigor` cannot answer it: it is the level this evaluation runs
    at, which a label raised since the build, or a forced `ask`, moves.

    The line is body text, so — like the ledger's dispositions — it counts only on a trusted PR (this account's,
    or a trusted author's). Untrusted, or with no line, every phase reads as built at `full` and `listed_entries`
    is empty: the note it gates is advisory, and an unread line must not excuse it.

    ``scan`` is ``parse.scan_rigor`` of the PR body — the one parse the association read's trigger also reads: it
    calls this with ``trusted`` true, so the read runs only when the line could list an entry, and the two never
    read the line differently."""
    counted = scan if trusted else None
    listed = [entry["id"] for entry in polish_entries
              if counted is not None and entry.get("id")
              and rigor.STEPS[parse.rigor_of_phase(counted, entry.get("phase"))]["polish_in_loop"] == "list"]
    return {
        "present": scan is not None,
        "trusted": bool(trusted),
        "level": parse.rigor_of_phase(counted, None),
        "listed_entries": listed,
    }


def _sensitive_paths_attention(fact):
    if not (fact or {}).get("forced_ask"):
        return []
    if fact.get("error") is not None:
        return ["sensitive-path read failed (%s) — merge gate forced to `ask`" % fact["error"]]
    first, more = fact["matches"][0], len(fact["matches"]) - 1
    if first["pattern"] == sensitive_paths.SELF_EDIT_PATTERN:
        what = "the sensitive-path declaration changed (`%s`)" % first["path"]
    elif first["pattern"] == sensitive_paths.RIGOR_SELF_EDIT_PATTERN:
        what = "the rigor block changed (`%s`)" % first["path"]
    elif first["pattern"] == sensitive_paths.UI_PROTOTYPE_SELF_EDIT_PATTERN:
        what = "the ui-prototype block changed (`%s`)" % first["path"]
    else:
        what = "`%s` matched `%s`" % (first["pattern"], first["path"])
    return ["merge gate forced to `ask`: %s%s" % (what, " (+%d more)" % more if more else "")]


# ---------------------------------------------------------------------------
# Facts-block assembly
# ---------------------------------------------------------------------------


def _reread_until(read, pr_envelope, pr_notices, satisfied, tries, delay):
    """``(pr_envelope, pr_notices, decision, satisfied)`` — re-read the PR with ``read()`` (a
    ``gh_pr_gather.build_pr_facts`` call) while ``satisfied(pr_envelope)`` is false, at most ``tries``
    times, sleeping ``delay`` seconds before each re-read (#255). A re-read's decision stops the loop and
    is returned for the caller to forward. Never raises past ``read``."""
    for _ in range(tries):
        if satisfied(pr_envelope):
            return pr_envelope, pr_notices, None, True
        time.sleep(delay)
        pr_envelope, pr_notices, decision = read()
        if decision is not None:
            return None, pr_notices, decision, False
    return pr_envelope, pr_notices, None, satisfied(pr_envelope)


def _issue_body(envelope):
    """An issue gather envelope's body text, inline or spilled; ``""`` when absent."""
    body = envelope.get("issue_body")
    if body is None and envelope.get("issue_body_mode") == "path":
        body = Path(envelope["issue_body_path"]).read_text(encoding="utf-8")
    return body or ""


def _carry_forward_issues(issues, plans_by_issue, issue_envelopes):
    """The judged issues for the inputs digest (#255): ``[{number, body, plan_body}]`` over
    ``_design_source``'s issue set — the closing issues, or with none on a non-default base the branch's
    own issue — from the envelopes and plans already read. ``plan_body`` is the assembled plan, ``None``
    when it is absent or ambiguous. An issue whose envelope was not read, or whose plan file cannot be read, is
    left out, so the digest fails closed."""
    out = []
    for issue in issues or []:
        number = issue.get("number")
        envelope = issue_envelopes.get(number)
        if number is None or envelope is None:
            continue
        plan = plans_by_issue.get(str(number)) or {}
        plan_body = None
        if plan.get("present") and not plan.get("ambiguous") and plan.get("body_path"):
            try:
                plan_body = Path(plan["body_path"]).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                # Unreadable: leave the issue out, so the digest cannot match a record judged with its plan
                # and the fact fails closed (`inputs-changed`, or `no-inputs`), never the whole prep.
                continue
        out.append({"number": number, "body": _issue_body(envelope), "plan_body": plan_body})
    return out


def assemble_facts(pr_number, repo, root=".", scratch_dir=None, refresh=False, cwd=None, gated_head=None,
                   after_push=None, expect_ci=False,
                   gated_base_file=None):
    """Assemble the evaluator's complete facts block: ``(facts | None, notices, decision | None)``, the pure,
    non-emitting core (architecture.md §2). Nothing reaches stdout: a composed core's ``decision`` comes back
    as it is, with the notices its envelope carries and ``facts`` ``None``, and a hard failure still writes its stderr
    and exits. ``facts`` never holds ``notices``. :func:`build_facts` is its emitting wrapper; ``merge_route.py``
    (#287) composes this core in-process, so the merger and the evaluator read each live gate the same way.

    ``refresh`` re-derives PR state + CI classification + health-cache hit/miss + ``merge_guard``
    (against ``gated_head``) + ``review_threads`` (#145: the hunk check of each thread `derive_state` checks — a
    trusted resolution, a standing `accept` / `dismiss` decision, an unreviewed pipeline thread, #169 — is the
    only ``git`` a refresh runs, in the ambient checkout; outside a checkout it
    cannot run, and such a thread reads ``superseded``, the conservative side — a refresh still never
    requires a root) without
    re-`ensure`-ing the work worktree (so setup hooks are not re-run) and without re-reading gate
    config (config is pinned at the root SHA already recorded on a prior run's facts, per
    architecture.md §4: "prep supports --refresh and is re-run at the points where currency
    matters" — the "matters" set for the evaluator is PR state and CI, not the gate config or
    workspace setup, per this step's Work list: "--refresh re-derives volatile facts without
    re-running hooks").
    """
    # Normalize to the MAIN checkout: under v3 the session — and therefore any relative --root —
    # sits inside the PR-head worktree. NOT on --refresh: its contract is "never requires a root", so
    # it must not spawn the normalizing rev-parse either (only the review-threads hunk check runs git
    # there, and it degrades rather than fails outside a checkout).
    root = str(Path(root).resolve()) if refresh else str(workspace._resolve_main_root(root))
    if scratch_dir is None:
        scratch_dir = "/tmp/gh-evaluator-%s" % pr_number
    Path(scratch_dir).mkdir(parents=True, exist_ok=True)

    # 1) PR facts (+ thread + the health-cache marker) — compose gh_pr_gather's pure core
    #    directly; its returned decision (AUTH_REQUIRED / MARKER_AMBIGUOUS) becomes prep's own.
    def read_pr():
        return gh_pr_gather.build_pr_facts(
            pr_number,
            repo,
            marker=HEALTH_CACHE_MARKER,
            scratch_dir=scratch_dir,
            cwd=cwd,
        )

    pr_envelope, pr_notices, pr_decision = read_pr()
    if pr_decision is not None:
        return None, trust.untrusted_notices(pr_notices), pr_decision
    # 1b) After a base update (#255): wait, bounded, for GitHub to report the pushed head, then for any
    #     check to register on it. Neither wait gives up loudly: a head still behind reaches the
    #     workspace assertion below, whose WORKSPACE_MISMATCH says so; an empty rollup reads `pending`
    #     with CI_NOT_REGISTERED at step 6.
    ci_registered = True
    head_reported = True
    if after_push is not None:
        pr_envelope, pr_notices, pr_decision, head_reported = _reread_until(
            read_pr, pr_envelope, pr_notices, lambda env: env.get("headRefOid") == after_push,
            AFTER_PUSH_TRIES, AFTER_PUSH_DELAY,
        )
        if pr_decision is not None:
            return None, trust.untrusted_notices(pr_notices), pr_decision
    # A head GitHub never reported is refused by the workspace assertion next, so its checks are not waited for.
    if expect_ci and head_reported:
        pr_envelope, pr_notices, pr_decision, ci_registered = _reread_until(
            read_pr, pr_envelope, pr_notices, lambda env: bool(env.get("statusCheckRollup")),
            EXPECT_CI_TRIES, EXPECT_CI_DELAY,
        )
        if pr_decision is not None:
            return None, trust.untrusted_notices(pr_notices), pr_decision

    # 2) Workspace ASSERTION on the PR head branch (v3) — the operator opened the worktree
    #    (workspace-open) and started this session inside it; prep verifies the ambient checkout
    #    IS that worktree, at exactly the PR's head OID (require_exact: the evaluator must never
    #    health-check, diff-read, or cache against code the checkout doesn't contain — a stale or
    #    diverged checkout is WORKSPACE_MISMATCH(stale_checkout), a decision, never a silent
    #    proceed), and re-runs the setup hooks from that worktree's own working tree — the same
    #    checkout the gate config below is read from.
    config_attention = []
    grounding_docs, catalogue_notices = None, []
    catalogue_check = None
    if not refresh:
        workspace_envelope, _ws_notices, ws_decision = workspace._build_attach(
            cwd if cwd is not None else ".",
            pr_envelope["headRefName"],
            base_for_unpushed=pr_envelope["baseRefName"],
            run_hooks=True,
            expected_remote_sha=pr_envelope["headRefOid"],
            require_exact_remote_sha=True,
        )
        if ws_decision is not None:
            return None, [], ws_decision
        # A setup-hook failure is a partial-but-honest payload (setup.succeeded == False) that the
        # evaluator playbook reads off `workspace.setup` + an `attention` line — never a hard exit.
        # A hard git failure already sys.exit(1)'d inside the core with faithful stderr and no
        # envelope (§3), so there is nothing to guard for here anymore.

        # 3) Gate config, read from the PR-head worktree just asserted.
        gate_root = workspace_envelope["path"]
        gate_config, config_notices = _read_gate_config(gate_root)
        gate_config["source"] = workspace._hook_source_facts(gate_root, None)
        gate_config["source"].pop("file", None)  # per-block *_source names the file; this is the tree
        if gate_config["source"].get("dirty"):
            config_attention.append(
                "gate config was read from a checkout with uncommitted changes (%s) — this PR is "
                "being judged by the checks in that working tree" % gate_root
            )

        # 3b) Grounding docs (skills/_shared/doc-catalogue.md), read at the same PR-head worktree,
        #     so a PR that edits a doc — or its catalogue entry — is judged against its own copy
        #     (S4's doc-grounding dimension). `None` on --refresh, which reads no checkout.
        grounding_docs, catalogue_notices = doc_catalogue.read_catalogue(gate_root)

        # 3c) The sensitive-path declaration (#96), computed once here at the gated head and never
        #     on --refresh — a moved head already skips the merge as head-moved and is re-gated by a
        #     fresh session. Only on an OPEN PR: any other state has no merge to gate.
        gate_config["sensitive_paths"] = (
            _sensitive_paths_fact(gate_root, pr_envelope["baseRefName"])
            if pr_envelope.get("state") == "OPEN"
            else None
        )

        # 3d) The write-side catalogue check, re-run here as the backstop (#123): any session may
        #     edit the catalogue, and one that never ran `doc_catalogue.py check` — an ordinary
        #     session, a hand-edit — lands its change in this PR. Measured against the merge-base
        #     with the PR's own base, so `confirm` is exactly what this PR changes. Attention, never a decision: the
        #     evaluator's spine turns it into a finding and a consent card.
        catalogue_check = _catalogue_check(gate_root, pr_envelope["baseRefName"])
    else:
        # --refresh: re-derive only PR state + CI + health-cache hit/miss + merge_guard. Root freshness,
        # workspace ensure (and its setup hooks), and gate config are NOT re-run/re-read — the S6
        # brief and this step's DoD are explicit that --refresh must not re-run hooks. A caller
        # that needs a workspace/config fact on a --refresh run is expected to hold onto the
        # prior full run's facts block (this is what "the router confirms against the table"
        # sessions already do — the facts block from the first prep call stays in context).
        workspace_envelope = None
        gate_config, config_notices = {}, []

    # 4) The closing issue's DoD (parse.py dod, composed as a pure function) — for each issue in
    #    closingIssuesReferences. gh_gather.run is the accepted-reference emit-through-a-stream
    #    executor (S8 retro §5): it returns (exit, envelope) and emits into a discard sink so its
    #    envelope never reaches prep's own stdout — no io.StringIO/redirect_stdout capture.
    closing_issues = pr_envelope.get("closingIssuesReferences") or []
    dod_by_issue = {}
    blocked_by_by_issue = {}
    deps_available_by_issue = {}
    plans_by_issue = {}
    issue_envelopes = {}
    # The PR gather's own notices are not forwarded, except a skipped untrusted health cache (#179).
    issue_gather_notices = trust.untrusted_notices(pr_notices)
    for closing_issue in closing_issues:
        issue_number = closing_issue.get("number")
        if issue_number is None:
            continue
        issue_exit, issue_envelope = gh_gather.run(
            str(issue_number), repo, scratch_dir=scratch_dir, stream=_DiscardStream()
        )
        if issue_envelope is not None and issue_envelope.get("status") == "needs_decision":
            return None, issue_envelope.get("notices") or [], issue_envelope["decision"]
        if issue_exit != 0:
            sys.stderr.write(
                "prep_evaluator: gh_gather on closing issue #%s failed (exit %d)\n"
                % (issue_number, issue_exit)
            )
            sys.exit(1)
        issue_gather_notices.extend(issue_envelope.get("notices") or [])
        issue_envelopes[issue_number] = issue_envelope
        dod_list, dod_decision = _parse_closing_issue_dod(_issue_body(issue_envelope), issue_number)
        if dod_decision is not None:
            return None, [], dod_decision
        dod_by_issue[str(issue_number)] = dod_list
        # Native issue dependencies (docs/specs/evaluator.md "Artifacts read": "Any open blocker
        # holds the merge — soft-reject") — gh_gather's base payload already carries these; the
        # evaluator playbook (not prep) decides the soft-reject, prep only surfaces the fact.
        blocked_by_by_issue[str(issue_number)] = issue_envelope.get("blocked_by") or []
        deps_available_by_issue[str(issue_number)] = issue_envelope.get("deps_available")
        plan_facts, plan_notices = _build_plan_facts(
            issue_envelope, scratch_dir, issue_number, pr_envelope["number"]
        )
        plans_by_issue[str(issue_number)] = plan_facts
        issue_gather_notices.extend(plan_notices)

    # 4b) `facts.epic`. A story PR: the parent epic's story set, for the handoff's `Epic:` line, and what
    #     this story still waits on, which the merger gates on. An epic-integration PR: the
    #     epic's story set plus the residue its merged story PRs left (deferred follow-ups, polish
    #     ledgers), which the integration verdict re-adjudicates against the epic's DoD
    #     (skills/evaluator/playbooks/epic-integration.md). Built after PR-type detection (step 6).
    epic_facts = None
    epic_attention = []

    # 5) Repo merge config + self-review (new prep-owned gh calls).
    merge_config, root_branch, merge_decision = _fetch_repo_merge_config(repo, cwd)
    if merge_decision is not None:
        return None, [], merge_decision
    current_user, user_decision = _fetch_current_user(cwd)
    if user_decision is not None:
        return None, [], user_decision
    pr_author_login = (pr_envelope.get("author") or {}).get("login")
    self_review = pr_author_login is not None and pr_author_login == current_user

    # 5b) The merge guard (#93), on the full run AND on --refresh — it is the pre-merge currency
    #     fact. Without --gated-head the gated head IS this run's head (the opening run). Only on an
    #     OPEN PR: any other state has no merge to guard (every merge-reaching step stops on state
    #     first), and its base branch may be gone — a compare there would turn a readable merged PR
    #     into a hard failure. `merge_guard` is then null, never a partial guard reading "clear".
    pr_open = pr_envelope.get("state") == "OPEN"
    merge_guard = None
    if pr_open:
        head_sha = pr_envelope.get("headRefOid")
        base, compare_decision = _fetch_base_compare(
            repo, pr_envelope.get("baseRefName"), head_sha, cwd
        )
        if compare_decision is not None:
            return None, [], compare_decision
        # Only an ABSENT pin means "this run's head": an empty or other present value is compared.
        merge_guard = _merge_guard(head_sha if gated_head is None else gated_head, head_sha, base,
                                   refresh and _base_changed(gated_base_file, pr_envelope["baseRefName"]))

    # 6) CI rollup classification, PR-type detection, health-cache SHA compare.
    ci_class, ci_fail_checks = _classify_ci_rollup(pr_envelope.get("statusCheckRollup"))
    ci_notices = []
    if not ci_registered:
        # `--expect-ci` and still no check after the last read (#255): `pending`, never `none`, so a head
        # whose checks have not registered yet never sends the session to the local gate.
        ci_class = "pending"
        ci_notices.append(
            "%s: no CI check registered on %s after %d re-reads; the rollup reads `pending`, not `none`"
            % (CI_NOT_REGISTERED, pr_envelope.get("headRefOid"), EXPECT_CI_TRIES)
        )
    # `root_branch` came from the repo API fetched above — never `workspace.default_branch`, which
    # would spawn git on the --refresh path whose contract is "never requires a root".
    pr_type = _detect_pr_type(
        pr_envelope.get("baseRefName"), pr_envelope.get("headRefName"), root_branch
    )
    health_cache = _health_cache_fact(pr_envelope, pr_envelope.get("headRefOid"), current_user)

    if pr_type == "story":
        epic_facts, epic_notices = _build_epic_facts(
            pr_envelope, repo, scratch_dir
        )
        issue_gather_notices.extend(epic_notices)
    elif pr_type == "epic-integration" and not refresh:
        # Not on --refresh: its contract is PR state + CI, and the residue costs a list call plus a
        # view per follow-up. The first run's facts block stays in context.
        epic_facts, epic_notices, epic_attention = _build_epic_integration_facts(
            pr_envelope.get("headRefName"), repo, scratch_dir, issue_envelopes, cwd=cwd
        )
        issue_gather_notices.extend(epic_notices)

    # 6b) The rigor level (#198), at the PR-head worktree the gate config was read from. Every closing issue
    #     counts, or with none the branch's own issue; each resolves on its own (its labels and its
    #     ancestors'), the strictest issue winning. A PR that changes the block against its base is `full`,
    #     and a forced `ask` (a sensitive match or a failed read over the PR's range) runs the steps on
    #     `full` rules, as does a level below `full` on another author's PR not trusted (SEC-1, below). An epic-integration PR is always `full`. On a story PR the base branch's epic is the
    #     legacy-checklist fallback for the PR's story alone. Not on --refresh, which reads no checkout: the first run's facts block
    #     carries it.
    rigor_fact, rigor_notices = None, []
    branch_issue = branching.issue_for_branch(pr_envelope.get("headRefName"))
    if not refresh:
        rigor_issues = [issue["number"] for issue in closing_issues if issue.get("number") is not None]
        if not rigor_issues and branch_issue is not None:
            rigor_issues = [branch_issue]
        first_issue = issue_envelopes.get(rigor_issues[0]) if rigor_issues else None
        # The base branch's epic is the fallback for the PR's story only (`story_for_pr`, else the head branch's
        # issue): another issue the PR closes must not inherit the epic's label.
        story_fallback = None
        if pr_type == "story":
            story_numbers = {s.get("number") for s in (epic_facts or {}).get("stories") or []}
            story = branching.story_for_pr(pr_envelope, story_numbers) or branch_issue
            epic_number = branching.issue_for_branch(pr_envelope.get("baseRefName"))
            if story is not None and epic_number is not None:
                story_fallback = {story: epic_number}
        rigor_fact, rigor_notices = rigor.build_rigor(
            gate_root, repo, rigor_issues, epic_integration=pr_type == "epic-integration",
            subissues_available=(first_issue or {}).get("subissues_available") is not False,
            base_ref=pr_envelope.get("baseRefName"),
            fallback_parent=story_fallback,
            full_rules=bool((gate_config.get("sensitive_paths") or {}).get("forced_ask")), cwd=cwd,
        )
        story_set_unread = epic_facts is None or epic_facts.get("stories_source") == "unavailable"
        if pr_type == "story" and story_fallback is None and story_set_unread and rigor_issues:
            # The story set could not be read and the head branch names no issue: which closing issue is the
            # epic's story is unknown, so the epic's own label was read for none of them. Say so.
            rigor_notices.append(
                "%s: the epic's story set could not be read and the head branch names no issue, so epic #%s's "
                "`rigor:*` label was not read for %s" % (
                    rigor.RIGOR_ANCESTORS_UNSUPPORTED, branching.issue_for_branch(pr_envelope.get("baseRefName")),
                    ", ".join("#%d" % n for n in rigor_issues)))

    # 7) Assemble the facts block (architecture.md §4 common core + evaluator extensions).
    vector = {"type": pr_type, "mode": "continue", "pr_state": "open-by-you" if self_review else "open"}
    if not pr_open:
        vector["pr_state"] = pr_envelope.get("state", "unknown").lower()

    facts = {
        "repo": repo,
        "scratch": scratch_dir,
        "root": {"path": root, "default_branch": root_branch, "fresh": not refresh},
        "target": {
            "kind": "pr",
            "number": pr_envelope["number"],
            "title": pr_envelope["title"],
            "state": pr_envelope["state"],
            "labels": pr_envelope.get("labels") or [],
        },
        "vector": vector,
        "suggested_playbook": _suggested_playbook(pr_type, pr_envelope["state"]),
        "pr": {
            "headRefName": pr_envelope["headRefName"],
            "baseRefName": pr_envelope["baseRefName"],
            "headRefOid": pr_envelope["headRefOid"],
            "isDraft": pr_envelope["isDraft"],
            "author": pr_envelope.get("author"),
            "additions": pr_envelope.get("additions"),
            "deletions": pr_envelope.get("deletions"),
            "changedFiles": pr_envelope.get("changedFiles"),
            "commit_count": pr_envelope.get("commit_count"),
            "mergeStateStatus": pr_envelope.get("mergeStateStatus"),
            "mergeable": pr_envelope.get("mergeable"),
            "reviewDecision": pr_envelope.get("reviewDecision"),
            "url": pr_envelope.get("url"),
            "closingIssuesReferences": closing_issues,
        },
        "pr_type": pr_type,
        "review_issue": branch_issue,
        "ci": {"class": ci_class, "fail_checks": ci_fail_checks},
        "health_cache": health_cache,
        "merge_guard": merge_guard,
        "self_review": self_review,
        "current_user": current_user,
        "config": gate_config,
        # The rigor level and its step values (#198, scripts/rigor.py); null on --refresh.
        "rigor": rigor_fact,
        "merge_config": merge_config,
        "dod": dod_by_issue,
        "blocked_by": blocked_by_by_issue,
        "deps_available": deps_available_by_issue,
        "plans": plans_by_issue,
        "grounding_docs": grounding_docs if grounding_docs is not None else [],
        "catalogue_check": catalogue_check,
        "attention": _build_attention(
            workspace_envelope, pr_envelope, blocked_by_by_issue, merge_guard,
            gate_config.get("sensitive_paths"),
            pr_type=pr_type,
        )
        + config_attention
        + _catalogue_attention(grounding_docs, DOC_CATALOGUE_ABSENT in catalogue_notices)
        + _catalogue_check_attention(catalogue_check)
        + epic_attention,
        "notices": list(config_notices) + list(issue_gather_notices) + catalogue_notices + rigor_notices
        + ci_notices,
    }
    if epic_facts is not None:
        facts["epic"] = epic_facts
    if workspace_envelope is not None:
        # v3: the OBSERVED ambient checkout (attach), asserted at exactly pr.headRefOid.
        # `base_ref` is the PR's own baseRefName — a derived fact (attach cannot observe a base).
        facts["workspace"] = {
            "path": workspace_envelope["path"],
            "branch": workspace_envelope["branch"],
            "expected_branch": workspace_envelope.get("expected_branch"),
            "base_ref": pr_envelope["baseRefName"],
            "sha": workspace_envelope.get("sha"),
            "dirty": workspace_envelope.get("dirty"),
            "unpushed_commits": workspace_envelope.get("unpushed_commits"),
            "source": "ambient",
            # Carried through so a failed setup hook is visible to the evaluator playbook (also
            # surfaced as an `attention` line, per _build_attention) rather than silently
            # dropped — `sha`/`dirty`/`unpushed_commits` are null on this path (workspace.py
            # itself skips computing them when setup fails, since they describe a workspace
            # ready for use).
            "setup": workspace_envelope.get("setup"),
        }

    # Threshold-spill sections gh_pr_gather already staged (body/thread/reviews/marker_comment)
    # are surfaced by field name pass-through, per architecture.md §4's "sections{...}" example —
    # every *_mode/*_bytes/*_path (or bare inline field) gh_pr_gather produced rides through
    # unchanged, so the evaluator playbook reads them exactly as gh_pr_gather itself documents.
    sections = {}
    for key, value in pr_envelope.items():
        if key.startswith(("body", "thread", "reviews", "marker_comment", "diff", "line_comments")):
            sections[key] = value
    facts["sections"] = sections

    # The `## Polish` ledger (skills/_shared/polish-ledger.md) — the adjudication input
    # (references/polish-adjudication.md). Scanned from the same PR body, so no extra call; the scan
    # never raises (an unparseable line is `unparsed`, rewritten on the evaluator's disposition write).
    # Its `dispositions_trusted` is set below, from the association read it shares with security.
    pr_body = read_section(pr_envelope, "body")
    polish = parse.scan_polish(pr_body)

    # The `## Security review` record (skills/_shared/security-review.md) — S4.5's input. The record
    # is self-declared body text, so a `Reviewed:` line at head lets S4.5 skip its pass only on a PR
    # this account opened (the resolver's); on anyone else's PR, one edited line would skip the gate.
    # The skip also needs a MARKED record (#151, `record.basis == "marker"`): a consuming repo's
    # lookalike is unmarked by definition, so even one the legacy fallback reads as the record (an
    # exact-heading section in the pipeline's grammar) can never switch the pass off. A record written
    # before #151 costs one rerun pass, whose write marks it. And the pass read the diff against one branch (#290):
    # changing the PR's base moves no commit but widens that diff, so a record for another branch, or one that names
    # none, never covers the head.
    #
    # The same reasoning covers its `dismissed` entries (#139): whoever can edit the body can plant
    # one, so a dismissal counts as the operator's answer only on this account's PR or a PR whose
    # author is trusted (`pipelib.trust`, the #99 rule). Per PR, never per entry — a body has no
    # per-line authorship.
    #
    # The ledger's dispositions are the same kind of text (#144): an `apply` / `file` / `drop` (or a
    # planted `applied`) counts as the operator's answer on the same terms, from the same read. The
    # association is read only when it can change S4.5, S4.6, S5.5 or `facts.rigor.steps`: another author's PR whose record holds
    # a dismissal, whose ledger holds an entry that is not `open` or an `unparsed` line, or whose
    # `## Out-of-plan changes` carries a reason, or whose `## Decided deviations` records one (#181), or whose
    # `## Design departures` declares one (#241), or whose
    # `Rigor:` line qualifies a ledger entry, or whose rigor level is below `full` (#198). Unread or
    # unreadable, it is `None`, and the dismissals and dispositions are re-asked.
    security = parse.scan_security(pr_body)
    security["covers_head"] = bool(
        security["reviewed_sha"]
        and security["reviewed_sha"] == pr_envelope.get("headRefOid")
        and security["reviewed_base"] == pr_envelope["baseRefName"]
        and self_review
        and security["record"] is not None
        and security["record"]["basis"] == "marker"
    )
    has_dismissal = any(e.get("disposition") == "dismissed" for e in security["entries"])
    has_disposition = bool(polish["unparsed"]) or any(
        e.get("disposition") != "open" for e in polish["entries"]
    )
    # The `## Out-of-plan changes` reasons S4.6 quotes into a review thread posted under this account
    # (#145, skills/_shared/review-threads.md §8) are body text too: quoted only on the same terms.
    out_of_plan = parse.scan_out_of_plan(pr_body)
    has_reason = bool(out_of_plan["entries"])
    # The `## Decided deviations` record (#181, skills/_shared/review-threads.md §12): a deviation the
    # operator decided on a resolver card, which S4 item 5 leaves out of `plan-threads.txt`. Planted text
    # would suppress a thread, so it counts on the same terms as the reasons above.
    decided_deviations = parse.scan_decided_deviations(pr_body)
    has_decided_deviation = bool(decided_deviations["entries"])
    # The `## Design departures` record (#241, skills/_shared/design-check.md "The departures section"): a departure
    # the build session declared from a recorded state, which design-check step 3.2 may classify a difference as
    # explained by — moving it into the one summary thread. Planted text would clear a gating design thread, so it
    # counts on the same terms as the records above, and a parsed entry is one more trigger of the one read.
    design_departures = parse.scan_design_departures(pr_body)
    has_design_departure = bool(design_departures["entries"])
    # The `Rigor:` line (#198) is body text too, read on the same terms as the ledger it qualifies: it moves
    # S5.5's "resolver miss" note only when it would list an entry, so only then is the association read for it.
    # A `Rigor: full` line (the resolver writes one on every full PR) lists none and reads nothing, as before #198.
    rigor_scan = parse.scan_rigor(pr_body)
    has_rigor_line = bool(_rigor_record_fact(rigor_scan, polish["entries"], True)["listed_entries"])
    # The rigor level (#198, SEC-1 on PR #199): another author's PR chose the issues whose labels set it (`Fixes #N`,
    # its branch names), so a level below `full` counts only when that author is trusted. Read only then, so a repo
    # at `full` — every repo with no block — reads nothing new.
    rigor_below_full = bool(rigor_fact and rigor_fact["level"] != "full" and not rigor_fact["full_rules"])
    author_association = None
    if not self_review and (has_dismissal or has_disposition or has_reason or has_decided_deviation
                            or has_design_departure or has_rigor_line or rigor_below_full):
        author_association = _fetch_pr_author_association(repo, pr_envelope["number"], cwd)
        if author_association is None:
            facts["notices"].append(PR_AUTHOR_ASSOCIATION_UNAVAILABLE)
    facts["pr"]["author_association"] = author_association
    trusted = bool(self_review or trust.is_trusted(author_association))
    if rigor_below_full and not trusted:
        rigor.on_full_rules(rigor_fact)
        facts["notices"].append(
            "%s: PR #%s is another author's (association %s), and it names the issues whose labels set the level, so "
            "its `%s` runs on `full` rules" % (rigor.RIGOR_UNTRUSTED_PR, pr_envelope["number"],
                                              author_association or "unread", rigor_fact["level"]))
    security["dismissals_trusted"] = trusted
    polish["dispositions_trusted"] = trusted
    out_of_plan["reasons_trusted"] = trusted
    decided_deviations["trusted"] = trusted
    design_departures["trusted"] = trusted
    # `explain --pr-body` reads the body from this path (design-check step 3.1): staged on every PR prep, so the
    # step never re-serialises a body across the prompt boundary.
    body_file = Path(scratch_dir) / ("pr-%s-body.md" % pr_envelope["number"])
    body_file.write_text(pr_body or "", encoding="utf-8")
    design_departures["body_path"] = str(body_file)
    facts["polish"] = polish
    facts["security"] = security
    facts["out_of_plan"] = out_of_plan
    facts["decided_deviations"] = decided_deviations
    facts["design_departures"] = design_departures
    # The level the PR was built at (#198), from its `Rigor:` line, on the same trust terms.
    facts["rigor_record"] = _rigor_record_fact(rigor_scan, polish["entries"], trusted)

    # The PR's review threads (#145, skills/_shared/review-threads.md), judged at the gated head, on the
    # full run and on --refresh: the operator resolves and replies on GitHub, so a re-check must see it.
    # Only on an OPEN PR, as `merge_guard`. The hunk check runs `git` in the asserted worktree, or on
    # --refresh in the ambient checkout; where that is no checkout at all, the hunk of each thread it checks
    # (an accepted or an unreviewed pipeline one, #169) reads as changed — the conservative side: a successor, never a wrong acceptance.
    # A failed read is a notice and `available: false`, never a stop.
    if pr_open:
        git_dir = workspace_envelope["path"] if workspace_envelope is not None else cwd
        review_threads_fact, thread_notices = review_threads.read_threads(
            repo, pr_envelope["number"], git_dir, merge_guard["gated_head"], scratch_dir, cwd=cwd
        )
        facts["notices"].extend(thread_notices)
    else:
        review_threads_fact = review_threads.absent_review_threads()
    # The design check's facts (#206): `null` on an epic-integration PR (each story checked its own build) and with
    # no planned issue — the closing issues, or with none (every story PR into an epic branch) the branch's own issue.
    # An `accepted` design thread gates nothing, like any other (#270); `design_clearance` marks the design threads.
    design_fact = None
    highlights_plan = None
    judged_issues = []
    if pr_type != "epic-integration":
        # The branch's issue first; with no closing reference, it falls back only on a non-default base (every story
        # PR, and one the operator opened onto another branch, which the resolver continues).
        source, design_decision = _design_source(
            closing_issues, plans_by_issue, issue_envelopes, branch_issue,
            pr_envelope.get("baseRefName") != root_branch, repo, scratch_dir, pr_envelope["number"], facts["notices"],
        )
        if design_decision is not None:
            return None, design_decision.get("notices") or [], design_decision["decision"]
        design_issues, design_plans, design_envelopes = source
        if not closing_issues and design_envelopes:
            # GitHub recorded no closing reference, so the branch's own issue is the PR's (#290): its plan and its
            # blockers count like a closing issue's. `facts.dod` does not: the `Issue link` card owns that choice.
            facts["plans"] = design_plans
            facts["blocked_by"] = {str(n): e.get("blocked_by") or [] for n, e in design_envelopes.items()}
            facts["deps_available"] = {str(n): e.get("deps_available") for n, e in design_envelopes.items()}
            facts["attention"] += _blocker_attention(facts["blocked_by"], "this branch's issue")
        highlights_plan = _highlights_plan(design_issues, design_plans)
        design_fact = _build_design_facts(
            design_issues, design_plans, design_envelopes, scratch_dir,
            workspace_envelope["path"] if workspace_envelope is not None else None, facts["notices"],
        )
        judged_issues = _carry_forward_issues(design_issues, design_plans, design_envelopes)
    facts["design"] = design_fact
    # The base-only-update fact (#255): on the full run of an open PR only — `--refresh` reads no checkout,
    # and any other state has no merge to gate. Its issue set is the design read's (the closing issues, or
    # with none on a non-default base the branch's own issue: every story PR), so there is no second read.
    # An epic-integration PR still has its record looked up, with no git call, so it can be replaced.
    carry_fact = None
    if pr_open and workspace_envelope is not None:
        binding_paths = carry_forward.binding_paths_from(
            grounding_docs, doc_catalogue.catalogue_hosts(workspace_envelope["path"])
        )
        carry_fact, carry_notices = carry_forward.build_carry_forward(
            workspace_envelope["path"], pr_envelope["baseRefName"], pr_envelope.get("headRefOid"), pr_type,
            pr_envelope["number"], _load_thread(pr_envelope), current_user, judged_issues,
            binding_paths, rigor_fact, security, self_review, scratch_dir,
        )
        facts["notices"].extend(carry_notices)
    facts["carry_forward"] = carry_fact
    # Every PR annotates its threads, so `threads[].design` is always present: `{target, summary}` on a design thread or
    # a design summary, `None` on any other (#206, #241). It reads the threads alone (#270): an `accepted` design thread
    # clears whatever record the plan now cites.
    review_threads_fact = review_threads.design_clearance(review_threads_fact)
    facts["review_threads"] = review_threads_fact
    # The highlighted phases still owed a highlight thread (#257): S4.6's backstop. An epic-integration PR has none of
    # its own (each story PR carried its phases), so its list is empty.
    facts["highlights"] = build_highlights(highlights_plan, pr_body, bool(pr_envelope.get("isDraft")),
                                           review_threads_fact)
    # A thread-cited dismissal counts only when the thread it cites confirms it (#145,
    # skills/_shared/review-threads.md §9): each entry's `thread` is re-derived from the threads just read,
    # on --refresh too. A dismissal citing no thread keeps `dismissals_trusted` (#139).
    facts["security"] = review_threads.confirm_dismissals(security, review_threads_fact)

    notices = facts.pop("notices")
    return facts, notices, None


def build_facts(pr_number, repo, root=".", scratch_dir=None, refresh=False, cwd=None, gated_head=None,
                after_push=None, expect_ci=False,
                gated_base_file=None):
    """:func:`assemble_facts`'s thin emitting wrapper: the facts block, its ``notices`` under that key, WITHOUT
    printing it (``main`` does), or ``None`` once a decision has been emitted as prep's one envelope."""
    facts, notices, decision = assemble_facts(
        pr_number, repo, root=root, scratch_dir=scratch_dir, refresh=refresh, cwd=cwd, gated_head=gated_head, gated_base_file=gated_base_file,
        after_push=after_push, expect_ci=expect_ci,
    )
    if _forward_decision(decision, notices=notices):
        return None
    return dict(facts, notices=notices)


def main(argv):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("pr", help="PR number")
    parser.add_argument("repo", help="owner/repo")
    parser.add_argument("--root", default=".", help="project root (architecture.md §6 vantage)")
    parser.add_argument(
        "--scratch-dir",
        default=None,
        help="scratch dir for spilled sections (default: /tmp/gh-evaluator-<pr>)",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="re-derive volatile facts (PR state, CI, health-cache hit, merge_guard) without re-running hooks",
    )
    parser.add_argument(
        "--gated-base-file", default=None,
        help="with --refresh --gated-head: the same full run's facts.carry_forward.base_path, the branch it judged",
    )
    parser.add_argument(
        "--gated-head",
        default=None,
        help="the opening run's full 40-character pr.headRefOid; merge_guard.head_moved compares the "
        "current head to it",
    )
    parser.add_argument(
        "--after-push",
        default=None,
        help="the full 40-character head a base update just pushed (#255): re-read the PR, bounded, "
        "until GitHub reports it",
    )
    parser.add_argument(
        "--expect-ci",
        action="store_true",
        help="checks should register on this head (#255): re-read an empty rollup, bounded, and read "
        "one still empty as `pending` with CI_NOT_REGISTERED",
    )
    parser.add_argument("--cwd", default=None, help="explicit cwd for the repo-merge-config/user gh calls")
    args = parser.parse_args(argv)
    if args.after_push is not None and not re.fullmatch(r"[0-9a-f]{40}", args.after_push):
        parser.error(
            "--after-push takes the pushed head's full 40-character SHA, got %r" % args.after_push
        )
    # Only the full run asserts the checkout, which is what reports a give-up (WORKSPACE_MISMATCH); a refresh
    # would go on silently with the head GitHub still reports.
    if args.after_push is not None and args.refresh:
        parser.error("--after-push is the full run's (a base update's re-prep), never --refresh's")
    # The re-prep after a base update is the new opening run, so its own head is the gated head: an old pin passed
    # with it would read every head as moved.
    if args.after_push is not None and args.gated_head is not None:
        parser.error("--after-push is the new opening run's: pass no --gated-head with it")
    # The guard compares by exact string equality, so a short or empty SHA would read every head as
    # moved, or (empty) slip past the pin — refuse it as a usage error, before any gh call.
    if args.gated_head is not None and not re.fullmatch(r"[0-9a-f]{40}", args.gated_head):
        parser.error(
            "--gated-head takes the opening run's full 40-character pr.headRefOid, got %r"
            % args.gated_head
        )
    if args.gated_base_file is not None and not args.refresh:
        parser.error("--gated-base-file goes with --refresh")
    if args.refresh and args.gated_head is not None and args.gated_base_file is None:
        parser.error("--refresh --gated-head needs --gated-base-file: the facts.carry_forward.base_path of the same full run")

    facts = build_facts(
        args.pr,
        args.repo,
        root=args.root,
        scratch_dir=args.scratch_dir,
        refresh=args.refresh,
        cwd=args.cwd,
        gated_head=args.gated_head,
        gated_base_file=args.gated_base_file,
        after_push=args.after_push,
        expect_ci=args.expect_ci,
    )
    if facts is None:
        # A needs_decision envelope was already emitted by build_facts (via a composed executor's
        # forwarded decision, or a directly-raised one) — nothing left to print.
        return EXIT_OK
    # pipelib.envelope.build_ok reserves "notices" as its own top-level envelope key (populated
    # via emit_ok's notices= kwarg, never inside payload) — pop it out of the logical facts dict
    # build_facts assembled so the wire shape stays architecture.md §4's flat
    # {"status": ..., ...facts-fields..., "notices": [...]}, not a nested "notices" collision.
    notices = facts.pop("notices", [])
    emit_ok(payload=facts, notices=notices)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
