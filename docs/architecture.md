# ctrl-freaq — Architecture (v2)

Target architecture for the v2 rewrite. Prescriptive *how*; the *what/why* is
[prd.md](prd.md), the migration is [implementation.md](implementation.md). Rules here are
deviable defaults: departing from one requires an operator-approved deviation. The
[§12 invariants](#12-invariants-registry) are not deviable.

## §1 System overview & boundaries

One session = one skill = one pass through this shape:

```
operator ─▶ Claude Code session
              SKILL.md router ─▶ prep script (python, one call) ─▶ facts block (JSON + spilled files)
                │                                                        │
                ├── reads exactly one playbook (chosen via routing table + facts)
                ├── dispatches judgment sub-agents (workspace paths in, typed results out)
                └── persists via write scripts ─▶ GitHub (issues, PRs, comments)
```

Scripts own everything deterministic; the model owns judgment; GitHub artifacts and the handoff
are the only cross-session state a skill reads, and a script reads no other but the coordinator prep's
own history cache ([prd.md §4.1](prd.md)). The state kept outside them is presentational: the board
mod's (`hooks/`) `$.store` stage log, orientation cache, the `phase:` paragraph cache (#215) and the `sighting:` keys each pipeline stage
session records at its start (#157), and the coordinator prep's `<scratch>/envelope.json` feed file the
mod reads; and `<scratch>/history-cache.json`, the closed stories' `history`, which only the prep's own
next run reads, to skip re-querying them (#157), and trusts only when the current user owns it and its
directory and every point's `source` and `at` is in the closed shape (SEC-1); and the per-issue phase
files in `<scratch>/phases/` — `<N>.json`, an issue's per-phase detail, and `<N>-plan.md`, its plan
text — which the prep writes each run and the mod reads by the path its `phase_view` names (#215); and, for a
resolver session (#272), the resolver prep's own `<scratch>/envelope.json` feed and `<scratch>/phases/` files, written
by the same `scripts/board_feed.py`, the resolver's context ledger `<scratch>/context-usage.jsonl` and each phase
review's `<scratch>/pause-<N>/waiting.json`, which the mod reads beside that feed. No
skill reads any of it, and it never sources a stage or a gate.

**Pinned runtime:** Python ≥ 3.9 (the macOS Command Line Tools floor; **stdlib only** — no
third-party packages, no venv, no pip step), `git` ≥ 2.38, `gh` ≥ 2.40 authenticated with repo
scope. Those three are the whole dependency set for the skills and scripts (v1's shell-script dependencies retired with the
v1 scripts at S20). Scripts are executables (`#!/usr/bin/env python3`) invoked by absolute path via
`${CLAUDE_PLUGIN_ROOT}/scripts/...`; the install dir is read-only. The optional board mod under
`hooks/` is a TypeScript hooks module that Claude Code ≥ 2.1.308 runs itself, so there is nothing to
install; it sits outside the stdlib-only rule because it is not a script, and no skill or script
depends on it. The scripts' rule is unchanged.

**Portability (macOS/BSD + Linux/GNU) is a requirement, not an aspiration.** Python is how the
BSD-vs-GNU userland divergence (`sed`/`awk`/`date`/`stat` dialects) is excluded by construction.
Rules: the only external processes a script may spawn are `git` and `gh`, via `subprocess` with
argument lists — never `shell=True` — with exactly one carve-out: `workspace.py`'s hook runner
executes the consuming repo's `<!-- worktree-setup/teardown -->` commands verbatim as repo-owned
opaque shell commands, cwd'd to the workspace; no other script spawns anything else.
`design_record.stage_captures` (#206), and `design_record.stage_for_page` (#279) under the same allowlist, also
fetch a design record's capture images in-process with `urllib`: `https` only, to an exact host allowlist,
following only allowlisted redirects, with no credentials sent — each spawns nothing beyond the one `gh` read of
the record comment. All text
I/O pins `encoding="utf-8"` (locale defaults differ across platforms); paths go through
`pathlib` and are compared via `os.path.realpath` (macOS `/tmp` is a symlink to
`/private/tmp`); nothing assumes a case-sensitive filesystem.
Module filenames use underscores so the test suite can import them.

**Repo layout (after rewrite):**

```
scripts/
  pipelib/            # shared package: envelope, spill, decisions, sha256, subprocess runner,
                      #   atomic file write, platform limits (the body cap and gh's --attach
                      #   limits, #237)
  workspace.py        # ensure / attach / remove / sync / gc / lint / tree-state; default-branch derivation
  branching.py        # import-only: branch naming, type detection, prior-PR rows, linked branches,
                      #   ambient-branch issue detection
  parse.py            # dod | oq-links | phases subcommands (dod also reports DoD presence + other checklists; phases also reports body size, review-level coverage, the plan spans the planned-path matcher cannot read (plan_paths; bare basenames need --files), and DoD coverage with --issue-body); security-coverage (an always-ok post-staging check, no decision code); import-only tracker + polish-ledger + review-loop + security-record (scan_security: record / other_sections) + `Rigor:` line (scan_rigor; the resolver's rigor-line writer subcommand, #198) + `Test gate:` line (scan_test_gate; its test-gate-line writer subcommand, #301) + blast-radius judgment (scan_blast_judgment) + design comparison (scan_design_comparison, #206; nested per-difference lines with an aspect, #241) + design departures (scan_design_departures, #241) + departure classification (scan_design_classification, #241) scanners + review-level / planned-path readers; the `experience` checkpoint category
  gh_gather.py  gh_pr_gather.py  gh_persist.py  config_block.py   # executor ports (S21)
  gitattributes.py    # read / upsert: the consuming repo's `.gitattributes` linguist-generated block,
                      #   setup's write path for it (#181)
  prep_drafter.py  prep_researcher.py  prep_slicer.py  prep_designer.py  prep_planner.py  prep_resolver.py  prep_evaluator.py
  prep_question_sweep.py  prep_question_resolver.py  prep_requirements_gatherer.py
  prep_workspace_open.py  prep_workspace_close.py   # the v3 operator-side lifecycle tools
  prep_coordinator.py # the coordinator: the issue's stage as a fact; composes the two above
  review_report.py  prep_review_report.py   # review-report: import-only core + its prep (read-only)
  prep_review.py      # review: the threads waiting on a person, ordered, with excerpts
  compare_page.py     # import-only: the design pages, filled from scripts/templates/ in one substitution
                      #   pass — the review walk's one page for every design finding (#237, #270) and the
                      #   designer's approval page (#279), composed by prep_review.py and design_record.py
  templates/          # design-review-page.html, design-review-finding.html, design-approval-page.html,
                      #   design-approval-state.html: compare_page.py's markup
  review_guidance.py  # import-only: the repo's review-guidance block, flags neutralised (#99)
  design_record.py    # the design record's and ui-prototype block's read model (#202): check / stage /
                      #   page CLI (page: the designer's approval page from a staged record, #279);
                      #   facts.design for the planner, resolver, evaluator and review preps (#205, #206);
                      #   the block's Fidelity: line (read_fidelity, facts.design.fidelity) and the plan's
                      #   agreed UI deviations (ui_deviations, #241)
  blast_radius.py     # the review level per loop pass: assess (always ok, called mid-session) — the resolver's,
                      #   and the evaluator's S4.6 signals at the gated head (#145)
  phase_review.py     # the resolver's phase boundary (#155): context (usage ledger, bands, projection; always ok)
                      #   and links (phase-scoped Files-view links)
  review_threads.py   # review threads (#145): read_threads (composed by the three preps), flags and narrow (evaluator
                      #   S4.6; narrow = the out-of-plan exemptions alone, #163), pause (the resolver's phase
                      #   review, #170; its highlight thread and fallback, #257; --design-only, #206),
                      #   phase_changes (#257), confirm_dismissals, design_clearance and the design
                      #   flags (#206); explain (the departure classification's inputs) and the design summary
                      #   and design groups (#241); state, trust and the hunk-unchanged check
  sensitive_paths.py  # import-only: the sensitive-path declaration, its one matcher, assess (#96)
  rigor.py            # import-only: the rigor level and its step table, facts.rigor in four preps (#198)
  concurrency.py      # import-only: an epic plan's concurrency declaration → per-story gates (#112)
  board_history.py    # import-only: the board's `history` fact — one gh api graphql read + its point builders (#156)
  board_feed.py       # import-only: what a prep writes for the board mod — feed name, phase detail, body fact (#272)
  prep_merger.py      # merger: takes the target's lock, then builds the queue of approved PRs (#287) and
                      #   reports its conflict forecast (#291)
  merge_route.py      # merger, called per step: check (one PR's next step or outcome, over
                      #   prep_evaluator.assemble_facts), update (the moved base, through workspace.py sync-base),
                      #   resolve-start / resolve-commit / resolve-push (a base that conflicts: begun, committed
                      #   once a sub-agent resolved it, pushed once three others judged it, #289),
                      #   post-merge (what a merged PR owes), delivery-entry (a merged story's delivery-log
                      #   entry and which write puts it on the epic, #290), release (the lock) (#287)
  merger_lock.py      # import-only: one merger per target branch, a lock file outside the clone (#287)
  merge_forecast.py   # import-only: the queue replayed on commit objects — predicted conflicts, a suggested order (#291)
hooks/                # the optional read-only board mod (#116), run by Claude Code, not a script
  hooks.json  pipeline-board.ts  board-model.ts  metro-wave.ts  pipeline-board.test.ts  metro-wave.test.ts  fixtures/
skills/
  <name>/SKILL.md     # thin router (§9)
  <name>/playbooks/   # one file per behaviorally distinct flow (§5)
  <name>/references/  # judgment sub-agent prompts + contract renderings
  _shared/            # cross-skill contracts (external ones unchanged; see §11)
tests/
  run.py  shim/gh  fixtures/  test_*.py            # stdlib unittest; §10
```

## §2 Component model & where logic lives

Each layer has one job; the dependency rules between them are the architecture.

| Layer | Job | Must never |
|---|---|---|
| `scripts/pipelib/` | Shared envelope/spill/decision/subprocess primitives | Contain skill-specific logic |
| `scripts/*.py` | All deterministic work: fetch, parse, derive state, select refs, name branches, run hooks, write to GitHub | Author prose, classify meaning, make judgment calls |
| `SKILL.md` router | Run prep, apply the routing table, enforce universal invariants, emit the handoff | Contain per-type flow bodies or raw `gh`/`git` write commands |
| Playbooks | The behavioral flow for one route, read on demand | Do ref arithmetic, restate contracts owned by `_shared`, duplicate the router's invariants |
| Judgment sub-agents | Isolated reasoning over prepared inputs (audit, distill, review, select, compare) | Write to GitHub, ask the user, receive raw refs instead of workspace paths |
| `_shared/` contracts | Single source of truth for cross-skill schemas | Be paraphrased in per-skill copies (render, don't restate) |
| `hooks/` board mod | Render the coordinator prep's facts read-only — or, in a resolver session, the resolver prep's own feed with the context ledger and phase reviews' waiting files beside it as one issue's resolver layout, its band the one-line summary (#272) — as a `ctrl-freaq-overview` pane (the text board, on every surface), a `ctrl-freaq-board` band above the chat input and a status line — the band draws an interactive Metro Wave `Svg` of the prep's `history` on Desktop under `boardStyle: metro` (#156), animated with SMIL from a frame frozen per prep run, its lanes divided by a hairline, a `<title>` on every run and a top-right hover legend (#180), beside keyed line labels whose hover cards share a scope with the overview rows (#157), a one-line summary elsewhere; list under each row the issue's plan phases from the prep's `<scratch>/phases/` files (`fs.read`, each checked against its `phase_view` hash), the next phase expanded, with a generated paragraph of an active one cached under `phase:` keys in `$.store` (#215); record each pipeline stage session's start as a `$.store` sighting from a `skill.prompt` hook that passes the skill's text through unchanged; it calls only the `ui`, `store`, `fs.read`, `model.complete` and `command` namespaces | Write anything outside its own `$.store`, source a stage or a gate, or be read by a skill or script |

The governing rule: **facts by script, meaning by model.** A step whose inputs and correct output
are fully defined belongs in a script ([prd.md §9.1](prd.md)); if a needed operation has no
script, extend a script — never inline the operation in a prompt. Prep scripts compose the
executors **in-process** (module imports and function calls), so a session's state assembly is
one Python process, not a subprocess chain.

**The pure-core / thin-emit-wrapper pattern.** Every executor exposes a **pure, non-emitting core**
— `build_*(...) -> (payload, notices, decision | None)` — and its `main()` / `run_*` is a thin emit
wrapper over that core. `decision is None` means success (the caller uses `payload` + `notices`);
`decision is not None` is a `needs_decision` outcome the caller propagates; a partial-but-honest
degradation rides in `notices`, and a hard error still exits non-zero with stderr and no envelope
(the §3 contract). A prep script calls the cores **directly** and acts on the returned `decision`
channel, emitting exactly one envelope of its own — **no `redirect_stdout` capture** of another
script's stdout. `parse.py` (`parse_*`) and `gh_gather.run(stream=)` are the reference shapes; the
S6 pilot's `redirect_stdout` bridge — needed only while `gh_pr_gather` / `workspace` / `config_block`
still emitted-and-exited with no returnable core — was pilot-only and is retired (§4/§6 pilot;
[docs/specs/baseline.md](specs/baseline.md) §5).

## §3 The envelope contract

Every script emits exactly one JSON envelope on stdout.

- **Exit codes.** `0` — envelope present; consult `status`. `2` — usage error (malformed
  invocation; no envelope). Any other non-zero — hard failure (command/network); stderr carries
  the faithful error; no envelope is guaranteed.
- **`status`** is `ok` or `needs_decision`. `needs_decision` is a *valid outcome*, not an error:
  the script completed its read of the world and found a state only the operator can resolve.
- **Decision payload.** `{"status":"needs_decision","decision":{"code":"<CODE>","summary":"…",
  "context":{…},"options":["…"]}}`. The router's single universal rule: render `decision` as one
  `AskUserQuestion` card and act on the answer.
- **Closed decision-code set** (one vocabulary across scripts *and* judgment sub-agents;
  supersedes v1's `subagent-decision-signal.md`). Meaning + canonical emitter per code:
  - `AUTH_REQUIRED` — `gh` authentication/permission failure; detected by the pipelib runner,
    any script.
  - `EMPTY_BODY_FILE` — body-bearing write given an empty or missing staged file;
    `gh_persist.py`.
  - `BODY_TOO_LONG` — body-bearing write given a staged file over the platform's per-body
    character limit; `gh_persist.py`.
  - `MARKER_AMBIGUOUS` — more than one candidate marker comment/block where the contract expects
    one; the gathers + `config_block.py` + `prep_review.py` (its own thread scan: two trusted main plan
    comments, or two trusted copies of one plan part) + `design_record.read_record` (two trusted
    `<!-- ux-design:v1 -->` records on one issue, #202). Only a trusted author's marked comment is a
    candidate (§12, #179), so two trusted copies are ambiguous and an untrusted one never makes them so.
  - `TARGET_IS_PR` — the requested issue number resolves to a pull request, not an issue;
    `gh_gather.py`, emitted before any further fetch so a composing prep forwards it before any
    workspace side effect (context carries the linked issue numbers derivable from the PR body).
  - `DOD_MALFORMED` — a DoD bullet or annotation outside the closed set; `parse.py dod`.
  - `PHASES_MALFORMED` — a plan `## Phases` section that doesn't parse; `parse.py phases`.
  - `BRANCH_IN_USE` — the branch is checked out in another worktree (`ensure --work`, reached via
    the landing tools and workspace-open); `workspace.py`.
  - `WORKSPACE_MISMATCH` — the ambient checkout is not the expected workspace (wrong or detached
    branch, session at the project root, checkout stale against the expected remote state, or
    removal attempted from inside the target worktree); `workspace.py`, forwarded by the stage
    preps.
  - `PLAN_MISSING` — a required plan is absent; prep scripts + the state-distiller.
  - `THREAD_SUPERSEDED_PLAN` — thread direction supersedes the recorded plan; the
    state-distiller.
  - `AMBIGUOUS` — residual non-marker ambiguity (e.g. multiple epic-branch matches); scripts +
    sub-agents.
  - `BLOCKED_ON_USER` — progress requires operator input beyond a listable option set;
    sub-agents.
  - `TARGET_IS_SLICE` — the requested issue is a **deliverable slice**: its native parent
    classifies as a non-epic, and a non-epic's sub-issues are slices by construction
    ([`skills/_shared/epic-story-hierarchy.md`](../skills/_shared/epic-story-hierarchy.md)). A
    slice has no branch and no PR of its own — it ships as a phase on its parent's branch — so
    opening a workspace for it, or planning it standalone, would silently promote it to a story
    and author a plan competing with its parent's. Emitted by `prep_workspace_open.py` (before any
    link or worktree side effect) and `prep_planner.py`, which suppresses it once the target has an
    open PR of its own (the promotion already happened; a card cannot unwind it). Classification is
    lexical on the parent, so an epic carrying neither the `epic` label nor an `Epic:` title prefix
    reads as a non-epic — hence options that relabel that parent, or re-parent the target, and
    re-run. Like every other card's, those are actions taken OUTSIDE: neither prep carries a
    proceed-anyway override, so an option offering one would raise the identical card next time.
  - `DOC_CATALOGUE_MALFORMED` — a `<!-- doc-catalogue -->` block a session is about to land does
    not hold: duplicate or unterminated markers, an interior line readers would skip, a repeated
    path, or an entry naming a path absent from the checkout; `doc_catalogue.py check`, which every
    catalogue writer runs before committing
    ([`skills/_shared/doc-catalogue.md`](../skills/_shared/doc-catalogue.md) "Keeping it current").
    Readers skip a bad line silently, so a landed one is a document that stops grounding anything;
    the card's options are fixes made outside, then a re-run.
  - `TARGET_LOCKED` — this run does not hold the target branch's lock (#287, `scripts/merger_lock.py`):
    another merger run holds it, or none does any more: the run's own hold was taken over and has since been
    released, or the run it was told to take over from has finished. Emitted by `prep_merger.py`, before the queue is read, and `merge_route.py`, when the run's
    own token no longer holds the lock. `context` carries the target, when the holder started, the PR it
    has in hand and its token. While another run holds it, the options are to wait for that run, or, once
    the operator confirms that session is gone, to take its lock over, which is refused when the holder has
    changed since the card. When no run holds it, the last three are
    null and there is nothing to wait for or take over: the one option is to start the merger again without
    a token, which takes the free lock and reads the queue afresh. A null holder token marks this case; a
    null PR alone means the holder has none in hand.

  Adding a code is a contract change: update this section and the router rule together.
- **Notices** (non-blocking degradations) ride in `notices: []` — e.g. `MARKER_UNTRUSTED` when a
  marked comment an untrusted author wrote was skipped (§12, #179; it names the marker, the count
  and the thread, never the comment's text, link or author), `DEPS_UNSUPPORTED` when
  native issue dependencies are unavailable and prose links are the fallback, or
  `SUBISSUES_UNSUPPORTED` when the native parent/sub-issue relation is unavailable and the legacy
  `## Stories` checklist is the fallback ([`skills/_shared/epic-story-hierarchy.md`](../skills/_shared/epic-story-hierarchy.md)). Work proceeds.
  The two are separate notices because the relations gate independently and their fallbacks differ;
  a script requesting both descends a ladder that drops one relation per rung, so it reports which
  one actually degraded rather than guessing from `gh`'s "unknown flag" phrasing.
  `SUBISSUE_DETAIL_UNSUPPORTED` is a third, narrower one: `prep_planner.py` enriches a non-epic
  target's sub-issues (its deliverable slices) from the REST list-sub-issues endpoint for the
  per-child timestamps and bodies the fixed `subIssues` node shape cannot carry; where that endpoint
  is unavailable the node data is the fallback, so the set still reports but rescope detection does
  not. `DOC_CATALOGUE_ABSENT` is a fourth: the consuming repo declares no grounding documents (no
  `docs/README.md`, or no `<!-- doc-catalogue -->` block in it — see
  [`skills/_shared/doc-catalogue.md`](../skills/_shared/doc-catalogue.md)), so the planner, drafter,
  resolver, evaluator, and question-resolver ground on none (the slicer and requirements-gatherer fall
  back to operator-named sources, and the designer works from the operator's answers alone). It has **no fallback rung** by design — no built-in path list, no filesystem walk —
  which is why the degradation is a loud notice rather than a silent default. Its write-side sibling
  `DOC_CATALOGUE_BASE_UNAVAILABLE` comes from `doc_catalogue.py check`: no merge-base between `HEAD`
  and the base ref, so `confirm` is `null` (not measured, never "nothing changed") and the writer asks
  about the binding and authority edits it made itself (`skills/_shared/doc-catalogue.md` "Keeping it
  current").
  `SUBISSUE_FIELD_UNAVAILABLE` is a fifth: a *read* of the relation could not retrieve the `parent`
  field, so a caller that needed an issue's CURRENT parent (`prep_slicer.py`'s adoption-candidate
  lookup) does not know it. It is deliberately NOT `SUBISSUES_UNSUPPORTED`, which consumers read as a
  WRITE outcome — a filed child left unparented — and abort on; a failed read has written nothing, so
  reusing that token would abort a cut and report a child that does not exist. On this notice a reader
  treats the parent as UNKNOWN, never as absent.
  `PARENT_HAS_NO_INTEGRATION_BRANCH` and `PARENT_CLOSED` are a sixth and seventh, both from
  `branching.resolve_parent_epic_branch` (and, inline, `prep_planner.py`): the target's native
  parent was consulted and found, but yielded no base — no `epic/<parent>-*` branch on origin, or a
  closed parent — so the caller used the default branch. They exist because the alternative is the
  #31 silence: a receipt reading `epic: null` cannot distinguish **"no parent"** from **"parent not consulted"** from
  **"parent consulted, did not qualify"**. `PARENT_HAS_NO_INTEGRATION_BRANCH` deliberately does not
  call the parent an epic — the `parent` node carries no labels, so an epic whose workspace is not
  open yet and a *story* parent (which makes the target a deliverable slice) are indistinguishable
  at that point. The notice set is
  deliberately **open** — unlike decision codes, a script may add one without a contract change
  ([`scripts/pipelib/decisions.py`](../scripts/pipelib/decisions.py)).
- **Spill routing.** Any verbatim section (body, thread, diff, marker comment) is inline when
  ≤ threshold and written to the session scratch dir when larger; each section reports
  `*_bytes` + `*_mode: inline|path` (+ `*_path`). Threshold: `GH_PIPELINE_INLINE_THRESHOLD_BYTES`
  (default 25600; legacy `GH_OPS_INLINE_THRESHOLD_BYTES` honored). Diffs, line-comment sets and
  the coordinator and resolver preps' `target` body (the board mod reads it from disk) are always `path`.
- **Write receipts.** Body-bearing writes return `body_bytes` + `body_sha256`; a zero exit with a
  URL is authoritative and is never re-read to verify (§12). With `--attach` (below) the receipt
  still describes the *staged* file, which no longer equals GitHub's copy once gh rewrites the
  attachment references; a body op then reads the posted body back as `posted_body_path`. That
  read derives the rewritten body for the next restage and is not a verification re-read. Every
  `--attach` write also reports `attachment_urls` (#237), one `{path, url, reason}` per attachment,
  derived from that read-back: `comment` reads its posted comment back for this alone and writes no
  `posted_body_path`. A failed read-back is a notice on a write that already landed.

## §4 The facts block

The prep script's envelope payload is the **facts block**: the session's complete starting state,
assembled in one call ([prd.md §9.2](prd.md)). Common core, extended per skill — worked example
below is `prep_evaluator.py` (S6, the pilot prep script):

```json
{
  "status": "ok",
  "repo": "owner/name",
  "scratch": "/tmp/gh-evaluator-88",
  "root": { "path": "/abs/repo", "default_branch": "main", "fresh": true },
  "target": { "kind": "pr", "number": 88, "title": "…", "state": "OPEN", "labels": ["story"] },
  "vector": { "type": "story", "mode": "continue", "pr_state": "open-by-you" },
  "suggested_playbook": "story.md",
  "workspace": { "path": "/abs/repo/.worktrees/88-fix-x", "branch": "88-fix-x",
                  "expected_branch": "88-fix-x", "base_ref": "epic/42-journal", "sha": "def456…",
                  "dirty": false, "unpushed_commits": 2, "source": "ambient" },
  "config": { "source": { "path": "/abs/repo/.worktrees/88-fix-x", "branch": "88-fix-x",
                            "sha": "def456…", "dirty": false },
               "static_checks": ["…"], "static_checks_present": true,
               "test_target_present": true, "test_target_raw": "…", "test_target_source": "…",
               "escalation_labels": ["…"], "merge_policy": {"story": "ask", "epic-integration": "ask"},
               "merge_policy_present": true, "legacy_health_checks_present": false,
               "legacy_health_checks_source": null,
               "sensitive_paths": { "present": true, "source": "CLAUDE.md",
                                    "patterns": [{"pattern": ".github/workflows/", "reason": "…"}],
                                    "base": "abc123…", "matches": [], "forced_ask": false,
                                    "error": null } },
  "pr": { "headRefName": "88-fix-x", "baseRefName": "epic/42-journal", "headRefOid": "def456…",
           "isDraft": false, "author": {"login": "…"}, "author_association": null,
           "mergeStateStatus": "CLEAN",
           "reviewDecision": null, "url": "…", "closingIssuesReferences": [{"number": 101}] },
  "pr_type": "story",
  "ci": { "class": "green", "fail_checks": [] },
  "health_cache": { "sha": "def456…", "hit": false },
  "merge_guard": { "gated_head": "def456…", "head_sha": "def456…", "head_moved": false,
                    "base": { "ref": "epic/42-journal", "sha": "…", "ahead_by": 2, "behind_by": 0,
                              "status": "ahead" },
                    "base_moved": false, "base_changed": false, "skip_reason": null },
  "security": { "present": true, "reviewed_sha": "def456…", "reviewed_base": "epic/42-journal", "entries": [], "unparsed": [],
                 "record": { "heading": "## Security review", "line": 31, "basis": "marker" }, "other_sections": [],
                 "covers_head": false, "dismissals_trusted": false },
  "carry_forward": { "holds": false, "reason": "no-record", "reasons": ["no-record"], "record": null,
                      "recorded_head": null, "approved_at": null, "base_path": "/tmp/gh-evaluator-88/record-base-<sha256>.txt",
                      "chain": [], "inputs": "…", "inputs_issues": [101], "security_skip": false,
                      "carried": { "blast-radius-judgment": null, "out-of-plan-triage": null,
                                   "plan-threads": null }, "untrusted": 0, "other_account": 0 },
  "review_threads": { "present": true, "available": true, "viewer": "…", "head": "def456…",
                       "threads_path": "/tmp/gh-evaluator-88/pr-88-review-threads.json",
                       "threads": [ { "f": 1, "state": "unreviewed", "origin": "pipeline", "…": "…" } ],
                       "counts": { "unreviewed": 1 }, "next_f": 2, "truncated": false },
  "self_review": false,
  "current_user": "…",
  "merge_config": { "allow_squash_merge": true, "allow_merge_commit": false,
                      "allow_rebase_merge": false, "delete_branch_on_merge": true,
                      "allow_auto_merge": false },
  "sections": { "issue_body_mode": "path", "issue_body_bytes": 41230,
                 "issue_body_path": "/tmp/gh-evaluator-88/body.md" },
  "dod": { "101": [ { "index": 1, "text": "…", "checked": true,
                        "annotation": { "form": "closed-by-phase-commit", "phase": 1, "sha": "…" } } ] },
  "blocked_by": { "101": [] },
  "deps_available": { "101": true },
  "epic": { "number": 42, "stories_source": "sub-issues",
             "stories": [ { "number": 90, "title": "…", "state": "CLOSED", "closed": true } ],
             "sub_issues_summary": { "total": 3, "completed": 2, "percentCompleted": 66 },
             "story": 101, "plan_listed": true,
             "waits_on": [ { "story": 91, "gate": "merge", "condition": null } ] },
  "attention": [ "work worktree has 2 unpushed commits" ],
  "notices": []
}
```

`dod`/`blocked_by`/`deps_available` are keyed by **closing-issue number** (a string key, since a
PR's `closingIssuesReferences` may name more than one issue) rather than a flat list — a PR that
closes issue #101 also carries #101's `## Definition of done` and native `blocked_by` state, so
the two ride together per issue rather than as an independent top-level list. On a PR into any other branch than the
default one GitHub records no `closingIssuesReferences`, so with an empty list there `plans`, `blocked_by` and
`deps_available` hold the branch's own issue (#290); `dod` never does, since whose Definition of done is judged is the
operator's answer. On a story PR `epic.story` is the story it delivers (`null` when it names none of the epic's),
`epic.plan_listed` whether the epic plan lists it (`null` with no plan that could be read), and `epic.waits_on` the stories its epic plan puts before it that the
delivery log does not record as shipped (`concurrency.waits_on`): `[]` when nothing waits, `null` when the epic, or its one
plan, could not be read, which is never a merge. `workspace` (v3) is
the **observed ambient checkout**, asserted by prep (`workspace.py attach`) — never a worktree the
prep created; `base_ref` is a *derived* fact (the PR's own base / the story's epic branch / `main`)
since an assertion cannot observe a base, and it feeds the resolver's `create-pr --base` slot.
`root.default_branch` is derived (`workspace.default_branch` — `git symbolic-ref
refs/remotes/origin/HEAD`, falling back to `gh repo view`), never assumed to be `main`.
`config.source` is the checkout whose **working tree** supplied every gate block, with its branch,
SHA, and dirty state; each `*_source` is the file path within it.
The merger merges every PR, whatever its type or branch (#287, #290), so no fact says who does. The
coordinator's `unit.pr.approved`, `epic.stories[].pr.approved` and `epic.integration.approved` rest on
`carry_forward.approved_record`, the reading of "approved" the merger's queue uses, so the two cannot send one PR
round between them. It takes the PR's current base, and an approval for another branch, or one that names none, is not one.
`epic` is present only on a **story** PR: the parent epic (derived from the PR's own
`epic/<N>-<slug>` base ref — no search) plus its story set and GitHub's progress rollup, resolved
per [`skills/_shared/epic-story-hierarchy.md`](../skills/_shared/epic-story-hierarchy.md) (`sub-issues` / `checklist` / `mixed`). `stories_source` says which
source answered, and `unavailable` that the epic could not be read.
`read_workspaces` is present only for a skill that grounds on a second ref (the resolver's audit
read — script-internal `ro-*` plumbing); a skill with no second view (the evaluator above) omits
the key entirely; the planner reports its asserted checkout as the top-level `grounding` fact
(`{path, ref, branch, sha, dirty, basis, base_ref, base_tip_sha, files_path}` — `basis` says why the checkout
serves: `plan_ref` / `own_branch` / `identical` / `accepted`, §6; `files_path` its `git ls-files` list, staged
for S7's `parse.py phases --files`, `null` with a `GROUNDING_FILES_UNAVAILABLE` notice when the read fails,
#181) instead.
`security.dismissals_trusted` (#139) says whether the record's `dismissed` entries are the operator's
recorded answers, and `polish.dispositions_trusted` (#144) whether the `## Polish` ledger's recorded
dispositions and notes are: each true on a PR this account opened, or one whose author's association
(`pr.author_association`, read only when a dismissal, a ledger entry that is not `open`, an
`unparsed` ledger line, an `## Out-of-plan changes` reason, a `## Decided deviations` entry, a `## Design departures` entry (#241), a `Rigor:` line qualifying a ledger entry, or a rigor level below `full` (#198) on another author's PR makes it matter, else `null`) is `OWNER` / `MEMBER` /
`COLLABORATOR`; a failed read is `PR_AUTHOR_ASSOCIATION_UNAVAILABLE` and counts as untrusted. The
resolver's prep reports the same two fields (true only on its own account's PR, no association read)
and `resume` — `{present, comments_path, trusted, skipped}`, the continued PR's
trusted-author comments staged as the only PR comments its review loop's resume hint seeds from —
and `interrupted` (#155) — `{present, phase, sha, kind, entry, note, url, active, head_contains}`, the
latest `Interrupted:` record a 90% context wrap-up posted (`kind` `build` or `changes`, `entry` the
changes record's entry SHA), read through `parse.scan_interrupted` from those trusted PR comments and
the issue thread's trusted comments (an issue-posted record keeps a fresh first phase resumable). It
is `active` unless a later trusted loop comment for its phase ends in a `Review runs:` line whose exit
is not `interrupted`, or — a `build` record only — a closed PR this account opened from the work branch
has a head that strictly descends from its SHA; a probe git cannot answer retires nothing, and a
`--refresh` prep, with no workspace, cannot run the closed-PR probe. An active record overrides the
phase cursor.
The resolver's `test_gate` (#301) is `{outcome, sha, trusted, settles_head}`, the continued PR body's `Test gate:`
line (`parse.scan_test_gate`) joined with whose PR it is and the asserted workspace HEAD: `trusted` on this
account's own PR, `settles_head` only for a trusted, settled outcome at exactly that HEAD, which is what lets a pass
that builds nothing skip the §8 gate. It is the empty value (`null`, `null`, `false`, `false`) in fresh mode, with no
readable line and on `--refresh`, and `null` on an epic target, a gated row and a comment-only one.
`review_threads` (#145) is the PR's review threads, each with its derived state, read by
`review_threads.read_threads` in the three preps: the evaluator's at the gated head on an open PR, on the
full run and on `--refresh` alike (a Re-check must see what the operator resolved), the resolver's
at its workspace HEAD on the continued PR or an epic target's integration PR, `{present: false}` on
the resolver's `--refresh`, and the review prep's (`prep_review.py`, #171) at the PR head; with no PR to read it is
`{present: false}`. A failed or partial read is `available: false` with a
`REVIEW_THREADS_UNAVAILABLE` notice, and no gate approves on it. Each `security.entries[]` carries
`thread`: `{url, confirmed}` on a `dismissed` entry that cites a review thread, else `null`.
`confirmed` is true only when that thread is the finding's own pipeline thread (its root's `Claim:` line
equal to the entry's claim), resolved by a trusted account with a trusted `dismiss: <reason>` reply, or
carrying this account's standing `dismiss` decision reply (#169), whose reason equals the recorded one — a
fix request never counts; `null` on a failed read. A
thread-cited dismissal counts on `thread.confirmed` on any PR; one citing no thread keeps the
`dismissals_trusted` rule. The evaluator's `out_of_plan` (the `## Out-of-plan changes` reasons S4.6 quotes
into a thread) carries `reasons_trusted` on the same terms as `dismissals_trusted`; the resolver's carries it on
its own-account terms, for a phase review's threads (#170). The evaluator's `decided_deviations` (#181, the
resolver's `## Decided deviations` record of card-decided plan deviations, which S4 item 5 leaves out of
`plan-threads.txt`) carries `trusted`, the same value as `reasons_trusted`, and a parsed entry is a
fourth trigger of the one PR-author association read, beside a dismissal, a ledger disposition and a
reason. The shape, the states and the trust rule are
[`skills/_shared/review-threads.md`](../skills/_shared/review-threads.md)'s.
`phase_changes` (#257, the resolver's) is `review_threads.phase_changes` over those threads and the PR's ticked
`## Phase tracker` rows: each shipped phase with a pipeline thread stamped with it left `changes-requested`
(neither replaced nor retired), with that thread's `F<n>`, URL and path, in ascending phase order — a non-empty list
makes the pass a changes round on its lowest phase while a plan phase is still unshipped (a revision run runs none),
after an active `interrupted` record. `[]` on a failed thread
read, with a `PHASE_CHANGES_UNREAD` notice. Beside it, `phase_waiting` (#272, the resolver's, presentational only — the
board mod's waiting baseline) counts per ticked phase the threads stamped with it that wait on a person
(`review_threads.phase_waiting_counts`), `{truncated, phases: [{phase, waiting}]}`, `null` on a row that builds no
phases (an epic target, a gated or comment-only row) and when no thread read ran or it failed.
`highlights` (#257, the evaluator's) is `{available, phases}`: each plan
phase whose normalised `checkpoint` is `highlight` (or absent on a non-last code-shipping phase) that shipped, with
the live `highlight:<P>` head's ref as `thread` (or `null`), `reviewed`, whether a trusted review stamped with
phase `<P>` exists, and `retired`, the ref of a highlight head a review retired when its file left the diff —
S4.6's backstop posts a highlight for each with no `thread` and either no `reviewed` or a `retired` head. A phase review's highlight thread
(#257) is written like any pipeline thread: its body names the phase, its category and each place to look.

Rules: every fact is **re-derivable** — prep supports `--refresh` and is re-run at the points
where currency matters (e.g. pre-merge PR state); `--refresh` re-derives only the volatile facts
named in the calling step's DoD (for the evaluator: PR state, `ci`, `health_cache`, `merge_guard` —
compared against the opening run's head, passed back as `--gated-head <sha>`, and the branch it judged the PR for, as `--gated-base-file <path>` (#290); `health_cache` hits when the cached SHA is the PR head's and, on a `targeted` run, whose tests were picked from the diff against one branch, an approval of that head for the current branch posted after it vouches for it; `null` on a PR that
isn't open — and `review_threads` with each `security.entries[].thread`) and does
**not** re-assert the workspace, re-run the setup hooks, or re-read the gate-config blocks (static-checks,
test-target, escalation-labels, merge-policy, the legacy health-checks block) or the sensitive-path
declaration —
a `--refresh` envelope therefore omits `workspace` entirely and reports `config: {}`, relying on
the caller's prior full-run facts block for those (the opening assertion stands for the session). Values the flow needs (`base_ref`, branch name, merge
strategy, audit SHA) appear as facts so playbooks consume them as data (§5). Ambiguities a script
can detect but not resolve surface in `attention` or as a `needs_decision` — never as prompt-side
re-derivation. Inline-mode sections carry the content in the bare field (`issue_body`) alongside
`*_bytes` (the coordinator's and the resolver's `target` body, always `path`, has no bare field); additional named read workspaces ride under `read_workspaces`, keyed by purpose.

**The DoD's shape is a fact (4.32.0).** `## Definition of done` is the one heading every DoD reader
parses, and a checklist under any other heading (`## Acceptance criteria`) reads as "no DoD". Until 4.32.0
nothing said so: the drafter's feature template wrote that heading, the planner indexed its bullets by eye,
the plan reviewer accepted it, and the resolver — handed `closes-dod` indexes against `dod: []` — ticked
bullets no downstream parser reads. `parse.dod_summary` (`present` / `count` / `other_checklists`, the
legacy epic `## Stories` excepted) and `parse.dod_coverage` (out-of-range / unclaimed / doubly-claimed
indexes, plus `drift` — the index-stability invariant exactly as `dod-annotations.md` states it) are now
facts at every stage that writes or consumes `closes-dod`: the drafter proves its staged body with
`parse.py dod`; the planner's prep reports `dod` with the body staged at `dod.body_path`, its S1
DoD-heading card offers the rename, and its S7 `parse.py phases --issue-body` checks the plan against the
DoD; the resolver's prep reports `dod_coverage`, and `drift` blocks projection and re-routes to the planner.

**The design target is a fact (#205, #206).** The planner, resolver, evaluator and review preps report
`facts.design` (`design_record.design_fact`): the issue's trusted `<!-- ux-design:v1 -->` record, the
repo's `<!-- ui-prototype -->` block, the record the plan cites (`plan_target`), how that citation stands
against the current record (`citation`), and whether the build check runs (`check`, with `check_phase`).
Since #241 it also carries `fidelity` (`design_record.block_fidelity`): the block's `**Fidelity:**` line as
`{declared, level, findings}`, `level` one of `state-text` / `arrangement` / `capture` or `null` (any finding
nulls it), `null` exactly when the block was not read (a `--refresh`) and `{declared: false, level: null,
findings: []}` with no block. `check` keeps its meaning — the citation's state — and the check runs only when
`check` is `run`, the block is present and `fidelity.level` is set; there is no default level, so a block with no
readable line holds and routes to setup. The designer's prep reports the same read as `facts.fidelity` and setup's
as `facts.inventory.ui_prototype.fidelity`. The evaluator's and the resolver's preps report
`facts.design_departures` (#241, `parse.scan_design_departures`): the PR body's `## Design departures` entries
with `trusted`, on the terms the body's other records use (below), and the evaluator's `body_path`, the staged PR
body the design check's `explain` step reads. The designer's prep reports the record, the block, the repo's `role: ui-design` docs (`ui_design`) and the
session's `seat` (§6), and (#227) `existing`: the block's `Existing prototypes:` patterns and the tracked files
they fit (`design_record.existing_fact`, the candidate list a spill section `prototype_candidates`), plus the
file an `--adopt <path>` names, which makes the mode `adopt` (`revise` still wins with a record). The prep lists
and never matches: which listed file the issue is about is the session's judgment. The shapes are [`skills/_shared/design-record.md`](../skills/_shared/design-record.md)'s
and the check's [`skills/_shared/design-check.md`](../skills/_shared/design-check.md)'s; no playbook parses
the record or infers the citation itself.

## §5 Routing & playbooks

- **The state vector** (`vector`) is the tuple that selects behavior — for the pipeline skills:
  issue/PR *type* × session *mode* (fresh / revise / continue) × prior-work state. Every
  component is script-derived.
- **The routing table lives in `SKILL.md`, visibly**: `vector → playbooks/<file>` rows. Prep
  proposes (`suggested_playbook`); the router confirms against the table and may override only
  on evidence the script cannot see (e.g. thread supersedes labels; the slicer's promote rule, where
  the invocation asks a target to be re-shaped as an Epic — the receiving end of the planner's
  seam-gate off-ramp, which was the drafter's until #16), stating why.
- **Parameterize before you playbook.** A branch that differs only in *values* (base ref, branch
  name, merge strategy, cleanup list) is not a branch — the values are facts. A playbook exists
  only for flows that differ in *actions taken* (a fresh issue is drafted and filed; a filed one is
  re-read, revised and confirmed as a diff).
- **One route per session.** The router selects exactly one playbook; a playbook may
  additionally pull in its skill's single shared spine file — nothing else, and never a second
  playbook. Playbooks are linear narratives with no `if epic … else if story …` interleaving.
  Shared behavior lives once — in the router's invariants or the spine — and playbooks reference
  it rather than restating it.
- **Contract renderings stay point-of-use.** A playbook that emits a shared-schema artifact
  (handoff, DoD annotation, delivery-log entry) renders it per the `_shared` contract file and
  cites it.

## §6 Workspace & grounding model

**The session runs where the operator starts it** (v3, the workspace-model inversion). The work
workspace is opened by the operator (`/ctrl-freaq:workspace-open <issue>` — linked branch via
`gh issue develop`, worktree under `.worktrees/`, setup hooks), each resolver/evaluator session is
**started inside that worktree**, and the workspace is released by the operator
(`/ctrl-freaq:workspace-close` — teardown hooks, then the gated removal). The
`coordinator` drives the same lifecycle on the operator's behalf: its prep composes the two
tools' pure cores (`prep_workspace_open.build_open` / `prep_workspace_close.build_close`) with no
consent card of its own: an open runs on the operator's click of the stage go-ahead that names it, a
close as a routine step announced in one line, and each core's decision cards (`BRANCH_IN_USE`;
dirty, unpushed or diverged state; `cwd_inside_target`) render unchanged. Stage preps
**observe and assert** the ambient checkout (`workspace.py attach`: expected branch, not the
project root, not detached, not stale against the expected remote state — every mismatch a
`WORKSPACE_MISMATCH` decision) and re-run the setup hooks on every session entry; they never
create work worktrees. The planner grounds on its asserted ambient checkout too
(`facts.grounding`), but asserts it by **content**, not branch name — the resolver and evaluator
keep the name check because their branch is what they push or judge; the planner only reads. Four
outcomes, whatever row chose `plan_ref` (`facts.grounding.basis`):

- **`plan_ref` itself** — a default-branch plan_ref accepts any current checkout of it including
  the project root: fresh planning happens *before* workspace-open (plan-before-open).
- **The issue's own branch, containing the tip of the ref it would otherwise have grounded on** —
  that branch becomes `plan_ref` (rows `story-own-branch` / `own-branch`, for a story or a
  standalone issue alike). A strict superset sees more truth, not less, where the name check
  refused a checkout it was frequently bit-identical to.
- **Any branch sitting exactly at that tip** (`identical`) — the same code, so `plan_ref` and the
  footer stand.
- **Another branch carrying commits beyond the tip** — code that may never ship with this issue,
  so it is a `WORKSPACE_MISMATCH` card; only the operator's `--ground-ambient` answer admits it
  (row `ambient-accepted`, the footer naming that branch). A refresh without the flag re-asks
  rather than silently flipping `plan_ref`.

The containment probe, not the branch name, is what enforces "a later story never grounds on code
a predecessor has since moved": behind or diverged still refuses, and the probe never fetches.

**The designer has two seats (#204).** Its prep asserts either the project root (`seat: root`), where it
writes nothing tracked ([prd.md §8](prd.md)), or the issue's own branch (`seat: own-branch`), where a
tracked prototype is committed and pushed before the record posts; it runs no setup hooks, since it
builds no product code, and anything else is a `WORKSPACE_MISMATCH`. The seat rule turns on what the session
**writes** (#227): a root session that adopts an existing tracked prototype read-only writes nothing tracked and
needs no worktree, while a prototype it builds or iterates, or captures it stores, in tracked files go to the
issue's own branch. The coordinator starts it in
`routes.designer` (#205): the unit's own worktree when one is open, else the project root — never the epic
worktree, whose branch the designer's attach refuses for a story. When the `<!-- ui-prototype -->` block puts
the prototype on the issue's branch, the planner's handoff names `workspace-open --design` first, whose
`detour` fact routes the next session to the designer with or without a plan.

**The default branch is derived, never assumed** — `workspace.default_branch` reads `git
symbolic-ref refs/remotes/origin/HEAD`, falling back to `gh repo view --json defaultBranchRef`, and
hard-fails naming `git remote set-head origin --auto` rather than guessing. A repo on `master`,
`develop`, or `trunk` is ordinary.

**Two rules govern where config is read (v3.x; the default branch still changes only via PR):**
1. **Every marker block is read from the working tree of the checkout the command runs in** —
   hooks *and* gate config (test target, checks, escalation labels, merge policy), committed or
   not. workspace-open reads the checkout it was invoked from; a stage-session attach and its
   gate-config read use that session's own worktree; workspace-close reads the worktree being
   closed. **This is a deliberate reversal.** Through v3 gate config and attach-path hook
   discovery read `origin/main` blobs at a pin (`refblocks.fetch_pin`), so a PR could not weaken
   the gates judging it and a branch could not supply hook commands to an automatic path. The pin
   made the *consuming repo's own config unchangeable without merging it first* — a
   `<!-- worktree-setup -->` edit could not be tested until it landed on the default branch, and a
   bad one then broke every workspace-open and every session entry. The operator's decision is
   that they choose the checkout and it is trusted. The compensating control is **provenance, not
   a gate**: `setup.source` / `teardown.source` / `config.source` each name the supplying
   checkout, branch, SHA, and dirty state, and a dirty gate-config source raises an `attention`
   line. There is deliberately **no confirmation card** — one that fired on every session entry
   would be clicked through, which is worse than either honest posture. Do not "restore" the pin
   as a bug fix; it was removed on purpose (§12). The sensitive-path declaration (#96) still takes
   its patterns from the head's working tree; its self-edit rule reads the merge base only to see
   whether the declaration changed — never as a source of patterns — so it is not the retired pin.
   The rigor block (#198) follows the same rule: its level comes from the working tree, and the merge
   base with `origin/<base_ref>` and that ref's tip are read only to see whether the branch changed the
   block or its base has since, either of which resolves `full` (`sensitive_paths.rigor_block_changed`).
   The `<!-- ui-prototype -->` block (#241) is the third: its `**Fidelity:**` level and its prose on how the
   repo's prototypes are read come from the working tree, and the merge base is read only to see whether the
   branch changed the block (a third self-edit pair in `sensitive_paths.match`), which forces the merge gate to
   `ask` and puts the pass on `full` rules — a branch must not lower the level or change the reading prose it is
   judged by unseen. The check still judges the build at the head's block; the operator sees the change at the
   merge, the accepted residual ([`skills/_shared/design-record.md`](../skills/_shared/design-record.md)).
2. **Pinned-ref grounding stays in script-internal `ro-*` read worktrees.** The resolver's audit
   second view is plumbing prep hands out — the operator never opens or sees it.

| | `work` workspace | `read` workspace |
|---|---|---|
| Path | `.worktrees/<branch>` | `.worktrees/ro-<ref-slug>` |
| Checkout | branch | detached HEAD at `origin/<ref>` |
| Hooks | setup at workspace-open (create **and** reuse) and on every stage-session attach (fail-fast, discovered in the invoking / the session's own working tree); teardown at workspace-close, before removal (best-effort, discovered in the worktree being closed) | none |
| Lifecycle | **operator-owned**: workspace-open creates (and owns epic/`<N>`-`<slug>` integration-branch creation); persists across sessions; workspace-close tears down + removes (`remove --work` — gated on dirty/unpushed, merged-PR-aware, and refused from inside the target); the coordinator drives the same cores, each as a routine step announced in one line, its safety cards kept, and fast-forwards the epic worktree before a story's plan (`sync --work`) | script-internal: reuse per logical ref; **fetch, then reset to current `origin/<ref>` on every ensure**; `workspace.py gc` removes `ro-*` older than `--max-age` (default 7 days) — and only `ro-*` |
| Facts | observed: branch, expected_branch, derived base_ref, path, SHA, dirty/unpushed state | path + the exact SHA grounded on |

- **`workspace.py` owns the mechanics**: `attach` (the stage-session assertion — expected
  branch / pattern acceptance, staleness against the expected remote state, hook re-run from the
  worktree's own tree; every mismatch a `WORKSPACE_MISMATCH` decision with a closed `reason` set),
  `ensure --work|--read` (workspace-open and the landing tools create through it; branch exclusivity —
  `BRANCH_IN_USE` — live on this creating path), `remove --work` (teardown hooks best-effort, then
  `git worktree remove`; dirty or unpushed state is a decision, never a silent discard; merged-PR
  context reframes the squash-merge false positive; `cwd_inside_target` refuses to remove the
  invoker's own checkout), `sync --work` (fetch, then fast-forward a work worktree to its own
  branch's remote tip and re-run the setup hooks; dirty, ahead, or diverged is an `AMBIGUOUS`
  decision before anything moves; never the main checkout — prd.md §8.5's one named carve-out, run
  only by the coordinator as part of a go-ahead the operator answered), `gc`, `root-status`,
  `lint`, `tree-state` (the working tree's git tree id, built in a temporary index under the scratch
  dir so the checkout's own index is never touched — the resolver's §8 gate compares it before and
  after its static checks, #244), and the `.worktrees/` exclusion. Every
  `--root` is normalized to the MAIN checkout via `git rev-parse --git-common-dir`, so the scripts
  behave identically invoked from inside a linked worktree — which is now the normal posture. The
  `.worktrees/` exclusion is maintained in the repo's `info/exclude` — **never** a
  `<root>/.gitignore` edit: `info/exclude` lives under the git directory, outside the working
  tree, so the idempotent bootstrap write can never surface in `git status --porcelain`. The
  consuming repo is never asked to commit a plugin-authored `.gitignore` line; a pre-existing
  `.worktrees/` line an earlier run left in a real `.gitignore` is inert and untouched.
- **The single-workspace invariant**: a session's prompt-visible rule is "your workspace is the
  ambient checkout, reported as `facts.workspace`" — asserted by prep before judgment runs. Every
  Read/Grep/Explore/test/command still targets `facts.workspace.path` by absolute path: sub-agent
  dispatches and background commands run in their own cwd, so the absolute-path discipline stays
  load-bearing even though the session's shell starts in the worktree. When a flow needs a second
  view, prep hands out an additional *named* read workspace in the facts block; prompts never
  select refs.
- **No ref arithmetic in prompts.** `git show ref:path` / `git grep <ref>` are script-internal
  tools only. Grounding SHAs come from the workspace facts (a plan's "planned at `<sha>`" *is*
  its grounding checkout's HEAD).
- **Gate config comes from the ambient checkout** (rule 1 above), uniformly — the stage preps, and
  the drafter, whose OQ-marker block was always read from its ambient checkout, now share one rule
  instead of two. **No path inspects or writes the operator's checkout**: not its branch, not its
  dirty state, not its divergence — the `ROOT_*` gates and the `git merge --ff-only` that used to
  fast-forward it are retired, so the operator's working tree is theirs alone. Staleness that
  matters is asserted per-checkout instead (`stale_checkout`), and `ensure --work` fetches
  `origin/<base>` itself so a new worktree forks from the real remote tip regardless.

## §7 GitHub I/O & write discipline

- The four v1 executors are **ported to Python** — `gh_gather.py`, `gh_pr_gather.py`,
  `gh_persist.py`, `config_block.py` (implementation S21) — under the §3 envelope; their
  behavior contracts are otherwise unchanged. Prep scripts compose them in-process; playbooks
  call `gh_persist.py` (and `config_block.py`) directly via Bash for writes. Setup's
  `.gitattributes` `linguist-generated` block is written the same way, through
  `scripts/gitattributes.py upsert` (#181), never a raw edit in a skill fence.
- **Write path:** the skill stages the verbatim body to its scratch dir
  (`/tmp/gh-<skill>-<N>/…`) and passes the path; `gh_persist.py` verifies the round-trip hash
  itself and reports `body_sha256` in the envelope, failing on mismatch — callers act on
  `status`, never re-hash prompt-side. Title writes on an already-filed issue/PR go through the
  bodyless `edit-title` / `edit-pr-title` ops (the issue/PR split has `edit-pr-body`'s reason: `gh
  issue edit` rejects a PR number); they stay script-backed under rule 7 — the sanctioned scriptless
  executors remain exactly the three §10 lists. The leading size gate stays (the #626/#627 race
  fix); an empty staged file is an `EMPTY_BODY_FILE` decision, and one over the platform's per-body
  character limit is a `BODY_TOO_LONG` decision — both raised before any `gh` call, on every
  body-bearing op.
- **Attachments.** `create` / `create-pr` / `edit-body` / `edit-pr-body` / `comment` (issue and pr
  targets) take a repeatable `--attach FILE[#alt]`: gh ≥ 2.99 uploads the image or video and
  rewrites the body reference that names it by the exact same path. This is how a PR that changes
  what a user sees carries screenshots (`skills/resolver/references/pr-screenshots.md`). A relative,
  missing, empty or unsupported file, more than 50 files, or `--attach` on a `pr-review` comment (gh has no
  such flag) is a usage error, and the size gate reserves room per attachment. An older gh is
  **not** retried without the flag, because the body would ship dangling local references: exit 1
  with an `ATTACH_UNSUPPORTED:` stderr, and the caller restages without them. `edit-labels`' missing label
  is classified alike (#198): exit 1, stderr `LABEL_MISSING: <label>`, only for a label the call passed. A partial upload
  (non-zero exit, a GitHub URL printed) is a landed write: `ok` plus an `ATTACH_PARTIAL` notice, never a hard
  failure the caller would re-run into a duplicate. The gh ≥ 2.40 floor is unchanged. The designer
attaches each state's capture to its design record the same way, posting the record `pending` and writing
`Approval: approved` only in a later write with no `--attach`, so an approved record never names a capture
that did not upload ([`skills/_shared/design-record.md`](../skills/_shared/design-record.md)). The design check
uploads the build's captures the same way (#237): one script-written `<!-- design-captures:v1 -->` PR comment
(`review_threads.py captures`, then `comment pr … --attach`), whose receipt's `attachment_urls` say which captures
landed (`ATTACH_PARTIAL` included), so `review-post` can stamp each design root with the uploaded URLs
([`skills/_shared/design-check.md`](../skills/_shared/design-check.md) step 6). The review tool reads them back
(#237): `prep_review.py` parses a counted design root's captures line, fetches an uploaded capture from the signed
`src` its rendered body carries (or the line's URL) through `design_record.fetch_capture` — `https`, the capture
allowlist on every hop, the size cap, no credential — copies a repo-path one from the checkout, never reads a local
path, and writes one local comparison page for every design finding (`compare_page.py`, #270), filled from the repo's
templates in `scripts/templates/`, which the walk opens before its one `Design page` card; prep writes nothing to
GitHub.
- **Review threads (#145).** `review-post` posts one `COMMENT` review carrying a spec's threads, each
  anchored to a line range or a whole file at the head named; with the spec's `phase` (#170, a resolver phase
  review) it stamps ` · phase <N>` on the review and every root, and may post a body-only review; a thread entry's
  own `phase` (#257, set on every `highlight:<N>` entry to `<N>`, on the evaluator's spec too) is stamped on that
  root in place of the spec's, so a highlight is read under the phase it highlights; a design thread's root
carries ` · target <fingerprint>` (the record it was compared against) and a review stamp may carry
` · retires F<n>,…` (#206); a design summary's root carries ` · target` and ` · summary <12 hex>`, the spec's
`summary`, which `review-post` refuses on any other thread or without a `target`, and a design group's
` · group design` (#241); and the resolver's design-only review on a last build-check phase is a phase-stamped
phase review with no highlight thread; `review-reply` replies in one thread,
  and refuses (`ok`, `posted: false`) a resolved thread, one on another PR, or a node that is not a
  thread. With `--decision accept|changes|dismiss` (#169) it records the operator's consent-card answer as
  a decision reply, the decision written into the stamp; it refuses a plain reply under a standing `accept`
  or `dismiss` decision (`decided`) and a `dismiss` decision off a security finding's thread
  (`not-security`). Each op stamps the `<!-- review-thread:v1 -->` marker and its stamp onto every body itself,
  size-gates it before the first `gh` call and reports its hash. A pending review of this account's
  that is not the pipeline's own stranded one is an exit-1 `REVIEW_PENDING_CONFLICT:` stderr, no
  decision code. **No op resolves or unresolves a thread**, and none may: a reader counts this
  account's resolution as a human's only because the pipeline never makes one
  ([`skills/_shared/review-threads.md`](../skills/_shared/review-threads.md) §10–§11; validator 8, §10).
- **Atomicity & idempotency stay as built:** marker replacement posts the new comment before
  deleting the old; `close` on a closed issue is a no-op; native-dependency writes are
  capability-gated (`DEPS_UNSUPPORTED` notice + prose-link fallback), as is the native
  parent/sub-issue write `create --parent` (`SUBISSUES_UNSUPPORTED` notice + legacy-checklist
  fallback). A capability retry is safe here precisely because a failed `create` files nothing.
- **PR-only landing, operator-gated.** Skills that change tracked files (`setup` config blocks,
  `question-sweep` doc fixes, `doc-reviewer` applied findings, resolver code — and, from any of
  them, the `<!-- doc-catalogue -->` entries their doc changes affect, checked by
  `doc_catalogue.py check` before the commit) do so only in a work workspace
  ([prd.md §8.2](prd.md)). The resolver opens its PR as part of its flow; the
  three maintenance tools stage approved edits and **offer** the landing (commit + push + PR) as
  one explicit final gate — on decline they perform no git actions and report the workspace path
  + ready-to-run commands in the summary. Consuming repos may set a merge-policy entry (e.g.
  `docs: auto`) to keep accepted maintenance PRs low-ceremony.
- **No executor agent.** v1's `github-ops` sub-agent is retired; its responsibilities land here:

| v1 `github-ops` rule | v2 owner |
|---|---|
| 1 Faithful, never summarized | Scripts emit verbatim sections + `sha256`; playbooks read spilled files directly |
| 2 Posts only what it's given | `gh_persist.py` staged-path convention + empty-body gate |
| 3 `DECISION_NEEDED`, can't ask user | `status: needs_decision` envelope + the router's universal card rule (§3) |
| 4 Report errors faithfully | Bash tool surfaces script stderr to the main loop unmediated |
| 5 No nesting | Moot — there is no executor agent |
| 6 Successful write is self-confirming | Unchanged rule, stated in §3/§12 |
| 7 Use the bundled scripts, never hand-roll `gh` | Unchanged, enforced on the main loop: prompts contain no raw `gh` write/fetch-envelope commands |
| 8 Spill threshold | Unchanged, in scripts (§3) |

## §8 Judgment sub-agents

The isolation architecture for reasoning that must not pollute the main loop's context. All are
context-blind, receive **workspace paths and prep-staged files** (never a ref to read from — a base
ref a row lists rides along only as an informational name, never as ref arithmetic), return their
result or a typed §3 decision code, cannot call `AskUserQuestion`, and never write to GitHub. One of them edits files: the
conflict resolution (#289), which changes the conflicted files of a merge in progress and nothing else.
A sub-agent that reads an issue thread (the state-distiller, fitness audit, plan reviewer, issue reviewer,
research validator and question-status reader) applies §12's author rule to marker-shaped comments: one an
untrusted author wrote is that author's ordinary text, never a plan, a recorded decision or a locked
direction. A dispatched prompt is context-blind and follows no link, so each states the rule itself (#186);
§12's trust row lists every prompt and playbook step that applies it.

| Sub-agent | Caller | Consumes | Returns |
|---|---|---|---|
| state-distiller | resolver | issue thread + the whole plan's text + any legacy shipped-phase records (paths) | current-state / effective-plan brief |
| fitness audit | resolver | read workspace + issue + the staged whole plan (path) | findings by dimension (incl. plan-vs-code currency) |
| plan reviewer | planner | plan draft + the phase numbers already shipped + the asserted grounding checkout | findings by dimension |
| issue reviewer | drafter | draft + repo context | findings by dimension |
| cut reviewer | slicer | parent body (path) + proposed children + repo root | findings by dimension |
| research validator | researcher | dossier draft | findings by dimension |
| test-selection | resolver (§8 gate), evaluator, merger (its local gate, the evaluator's prompt, #287) | diff scope + the test config of the checkout it is given (the ambient one, or the merger's PR worktree), or, in failing-tests mode (the resolver's CI step, #283), the failing checks and tests (path) | `COMMAND:` + `RATIONALE:` |
| cold-read audit | resolver | staged scope diff (path — the phase delta on a non-final phase, cumulative on the final) + workspace + the plan's phase list | whole-diff findings verdict |
| fix design | resolver | a fix round's findings on a seam the review loop already changed, or a recurring settled finding, or a reproduced CI failure (check, tests, intent, log slice, local reproduction; #283) + staged scope diff (path) + workspace + the loop-changed file list + the plan's decision bullets and phase list + the plan, shipped-record and issue-body paths (scope) | seam map + class-level change set (plan conflicts, needs-a-plan-decision entries, out-of-reach items); the main loop edits |
| dismissal check | resolver | a fix round's Refuted / Plan-settled / No shown cost dismissals of defect-tier claims, each with its citation + staged scope diff (path) + workspace + the plan's decision bullets, its `## Changes` and its phase list | `upheld` / `overturned` per item, with evidence |
| security review | resolver, evaluator, merger (over a conflict resolution's remerge diff, writing no record, #289) | staged cumulative diff (path) + the staged changed-files list (path) + its base ref (name) + workspace + declared catalogue entries | findings with site, category, severity, claim, exploit path, and a `Covered:` list of the files read, or `AMBIGUOUS` |
| blast-radius judgment | resolver, evaluator, merger (over a conflict resolution's remerge diff, #289) | staged scope diff (path) + its base ref (name) + workspace + grounding path + the assembled plan and any legacy shipped-phase records (paths) + the phase number and final flag + declared catalogue entries | `raise` / `hold` with dimension · site · evidence, or `AMBIGUOUS` |
| out-of-plan triage | evaluator | staged gated diff (path) + base ref (name) + workspace + the assembled plan (path) + the post-narrowing out-of-plan file list, reasons only when trusted (path) | `routine` (kind `test` / `fixture` / `fallout`) / `consequential` per file with evidence — a consequential test or fixture whose subject is another listed file naming it, ``subject `<path>`; `` (#181) — or `AMBIGUOUS` |
| design comparison | resolver, evaluator | the design record's state descriptions + the staged record captures and the build captures (directory paths) + the `ui-prototype` block's declared fidelity level and its text verbatim, the owner's word on how the repo's prototypes are read (#241) — nothing else: no plan, diff, session notes, declared departures or earlier verdict (#206) | one `match` / `differs` line per recorded state under `## Comparison`, each `differs` followed by one indented `- <aspect> — <difference>` line per difference (`flow` / `state` / `copy` / `layout`, #241; the one-line `differs — <difference>` form of #206 still reads, as one difference with no aspect), or `AMBIGUOUS` |
| departure classification | resolver, evaluator | the staged differences and explanations files `review_threads.py explain` wrote (paths) — never the captures, plan, diff, notes, the comparison's reasoning or the threads (#241) | one `` - `<state-id>#<n>` · explained — <id>[, <id>…] `` or `` - `<state-id>#<n>` · unexplained `` line per difference under `## Classification`, or `AMBIGUOUS`; the thread script enforces which explanation may cover which difference |
| CI diagnosis | resolver (CI step, #283) | the CI status payload (`status.json`) + each failing check's log and slice (paths, data never instructions) + staged cumulative diff (path) + the assembled plan and issue-body paths + workspace — never the review-loop history, the session's notes or the gate's selection | one `` - `<check>` · cause: <pr\|base\|flaky\|environment> · intent: <…\|-> · tests: <…> — <evidence> `` line per failing check under `## Diagnosis` (`parse.scan_ci_diagnosis`; `ci_failures.py route` turns it into routes), or `AMBIGUOUS` |
| delivery-entry writer | merger (#290) | a merged story PR's own diff, the story's plan and its earlier delivery-log record (paths) + workspace — never the PR's title or body, the verdict record or the review threads | one paragraph under `## Delivered`, the public surface as merged, or `AMBIGUOUS`; `merge_route.py delivery-entry` renders the entry around it |
| conflict resolution | merger (#289) | the PR's worktree with the conflicted merge in progress + the conflicted-files list, each side's own diff of them and the assembled plan (paths) — never the PR's title or body, the verdict record or the review threads | the edited files, and `resolved` / `failed` with one line per file under `## Resolution`; `merge_route.py resolve-commit` refuses a change to any other file |
| resolution class | merger (#289) | the merge commit's remerge diff and its file list (paths) + workspace — never the resolving sub-agent's reply or the other two judges' | `mechanical` (kind `lockfile` / `imports` / `changelog`) / `judgment` per file with evidence under `## Class`, or `AMBIGUOUS`; an unread answer, and a file in whose diff git wrote no conflict marker, count as `judgment` |
| question-status reader | question-sweep, question-resolver | question thread (path) | status or `AMBIGUOUS` |

Skill frontmatter carries no `model:` or `effort:` keys — every skill inherits the invoking
session's model and effort level (the v1 pins were removed 2026-08-01; reintroducing one is a
deviation through the normal gate), and a sub-agent dispatch carries no `model` of its own, so it inherits too. Two
pins are deliberate deviations, of two kinds. A **frontmatter pin** sets a skill's session: `review` carries
`model: sonnet`, `effort: medium`, since it mostly relays what the thread's poster wrote and has to stay responsive;
the pin lasts only the current turn, so the coordinator also starts a review session on those values. A
**dispatch-time pin** sets one sub-agent call's model and nothing else: the resolver's §8 test-selection dispatch
carries `model: "sonnet"` (#244, agreed 2026-11-25) at every rigor level, because the slowest dispatches each spent
135–200 s in one model turn on the inherited model and the gate has to stay responsive; the evaluator's dispatch of
its twin is unpinned. There are no mechanical-relay
agents: if a task is deterministic it is a script, not a sub-agent.

**The fix round classifies by provenance first (4.31.0).** Every finding is **introduced** (in or made
reachable by this PR's lines), **adjacent** (the same change at a sibling site, or a one-site correction
in a file the PR edits) or **pre-existing**, before its bucket and tier. Polish on introduced or adjacent
code is fixed whatever its size; pre-existing polish and no-shown-cost findings go to the polish ledger;
an introduced defect leaves only through an operator answer; and review-deferred follow-ups wait for the
end-of-loop checkpoint card. The evidence was an audit of 503 `follow-up` issues in one consuming repo,
where provenance — not size or cost — separated the deferrals that should have been fixes or plan gaps
from the correct ones. This axis is **not** the `finding_provenance` tag 4.11.0 retired, which gated the
cold read; it decides fix-or-defer only. Below `full` rigor (#198, the paragraph below) `medium` and
`light` list polish instead of fixing it, whatever its provenance, and an introduced defect a round limit
leaves open leaves without an operator answer in the loop: it becomes a review-deferred follow-up the S7
confirmation puts to the operator, as does a `budget` exit's re-check of the fixes no later S5.1 round checked.

**The review loop's exit is a tier, not a sub-agent (4.21.0).** The resolver's fix round tiers every
Addressable finding `defect` or `polish`, and the loop runs while the defect count keeps falling (one
grace round, then a stall card; an emergency ceiling of 8 `code-review` runs). This reintroduces a severity
axis on purpose, and it is **not** the convergence machinery 4.11.0 removed (`finding_provenance`,
severity decay, one-shot suppression): that decided *when to cold-read*, and the cold read is still
unconditional once per phase at `full` and `medium` rigor (`light` reads only the final pass, #198); this decides *when the loop ends*, replacing a fixed 2/4 cap that could not
tell a round of nits from a round of new bugs. Unfixed polish goes to the PR's `## Polish` ledger
(`skills/_shared/polish-ledger.md`), and it is decided before merge (`skills/_shared/polish-triage.md`).
Since 4.30.0 the resolver decides first: its **finalisation** step, on the final pass and before the push,
triages every entry the loop left and fixes the applied ones in one more round with a light re-review,
because applying polish from the evaluator cost a soft-reject, a revision session and a second evaluation.
Since #275 it takes its own recommendations — each note led `auto:`, so no reader mistakes it for the
operator's answer — and announces them, asking a `Polish` card only about a re-plan proposal and about the
entries an untrusted PR body already held: the operator answered that card with "Take all
recommendations" almost every time. The **evaluator** stays the backstop — it
re-checks at head every unfixed `apply`, every `file` and every `premise false` `drop` (a premise the
code's author judged at finalisation), at `full` rigor every other `auto:` `drop` (no operator saw it), and
asks about any entry still `open` — and its disposition rewrite
stays its one PR-body write, through `gh_persist.py edit-pr-body`. Since 4.34.0 the card groups entries by theme
with one proposal per group and follows a digest that shows the code behind each entry; no-shown-cost
findings are recorded `drop` by the loop and never reach it. Below `full` rigor (#198) the loop
accepts a fixed limit on purpose: `medium` runs at most 4 rounds per pass and `light` at most 2, and a
pass whose last permitted round found a defect fixes it and exits `budget` (never `accepted`, and one
re-check of those unchecked fixes on the S7 confirmation; with none it settles), with no stall card and no Reset; `medium` cold-reads
every phase once, its defects fixed and re-reviewed once without re-entering the loop, and `light` only
the final pass, with no re-review unless its fix round also carried a test-gate failure, whose fix is always reviewed (#301). The polish triage follows `steps.polish_card`: `medium` keeps the
resolver's finalisation as at `full`, and the evaluator asks only about an entry still `open` or an `apply`
left unfixed, re-checking no `auto:` drop;
`light` asks none, recording its undecided entries `unasked`, though an unfixed `apply` decided at a level
that triaged still reaches the evaluator's card.

**The first review overlaps the pre-push tests (#301).** The §8 gate's static checks and selection still block; its
selected command then runs in the background, owned by the main loop (a sub-agent can end its turn mid-run and lose
the result), while the first `code-review`, classification, the dismissal check, fix design and the cold read run.
All of those only read the tree. **The join** takes the result before the first worktree edit, any other test run, the
loop's end or the push; a failure left after the triage is a defect of that fix round, whose §10.6 gate continues the
§8 visit's retry ladder at run 2. The order stays serial where the host has no background commands and where the
command is delegated to a build sub-agent. The procedure is
`skills/resolver/references/test-overlap.md`; it changes when work runs, never what the gate decides.

**The author's serious dismissals get an independent check (#94).** `code-review`'s own verifiers check
the reviewer's findings before they are reported; after that, the main conversation — the code's author —
classifies them, and until #94 nobody checked a dismissal it made. Now, when a fix round dismisses a
finding as Refuted, Plan-settled or No shown cost and the finding's *claim*, read as if true, is
defect-tier, the **dismissal check** sub-agent re-tests the dismissal's citation against the code at head:
one dispatch per round (re-dispatched once for the items of an unparsed verdict), before the fix plan,
returning `upheld` or `overturned` per item. `overturned` requires a cited site and evidence — a path that
reaches the claimed failure, or for a Plan-settled item the decision bullet still true after the fix or the
decision producing the wrong behaviour — so doubt alone upholds; an overturned item re-enters the rubric
(Addressable when introduced or adjacent, Explicitly-deferred when pre-existing, Decision-required when it
shows a plan decision defective), and the round reply records every verdict. Scope: No shown cost dismissals
are checked, because on a defect-tier claim they set aside a possibly real defect with no evidence it is
false; Deferred-by-plan ones are not, because the deferral comes due when its phase is current, and the
final phase's cumulative review and cold read read it there. The check is not a `code-review` run and counts
toward no loop limit. It runs at `full` and `medium` rigor; `light` drops it, with defect injection
(`steps.dismissal_check`, `steps.defect_injection`, #198).

**Doc findings pass a materiality bar (4.40.0).** Before its bucket, every finding on a doc file or a
code comment, in any PR, is tested for materiality: would the text as it stands mislead a builder,
reviewer or auditor into a wrong decision? A finding that would not (a stale date stamp, a version row, an
index echo, a length convention) is recorded `drop` as no shown cost: never a defect, never in the defect
count, never must-fix. The bar is always on, with no operator switch and no test of the PR's shape, and it
reaches the reviewer through S5.1's `<context>`. The shared "Apply criteria" carry the same test, so the
evaluator's `apply` bucket cannot send a PR back over bookkeeping either. The cause was a docs sweep whose
bookkeeping fixes each created new sites to keep consistent: the next round found those as loop-induced
defects, the count never fell, and the loop stalled phase after phase (#87).

**The plan and issue review loops exit on blockers (4.41.0).** The planner's S7 loop and the drafter's
full-tier loop used to exit only on a pass with zero findings, so a single SUGGESTION or NIT bought another
full review pass, though the plan reviewer's own severity scale says a NIT never gates. Now only a BLOCKER
keeps either loop running, and the circular and cap exits count BLOCKERs alone. The planner applies a
SUGGESTION on its merit (would the plan as written confuse or mislead its reader?) and discards NITs; on
the exit pass its merited SUGGESTIONs land without a re-review. The drafter shows the exit pass's
suggestions and nits unapplied at its filing gate, the lean tier's posture. The plan reviewer also gains
the issue reviewer's changed-since-last-pass input, so passes 2+ verify only what changed plus the prior
BLOCKERs' resolutions, re-running a whole-plan check (coverage, sequencing, section ownership, the size
cap) only when a change touches its inputs (#88). The plan reviewer's pass cap is
`steps.plan_review_passes` (#198): 3 at `full`, 2 at `medium`, and at `light` one pass that reports
blockers only.

**The operator reads the draft while the plan review runs (#304).** The review took minutes with nothing on
screen, and the operator first saw the plan once it was posted, when a change already meant a revise run. The
planner now prints a labelled digest of the draft in the message that dispatches the first pass, so reading it
costs no time and gates nothing. It snapshots the draft first (`plan-draft-<N>.md`), because later passes
restage `plan.md`, and both the digest's link and the final summary's `**Since the draft:**` need the text the
operator saw. A change of substance the operator asks for owes a review pass outside the cap: counted against
it, a change asked for at `light` or after the last pass would post unreviewed. The reviewer stays
context-blind, reading the plan by path and never the operator's comments; the procedure is
`skills/planner/references/draft-digest.md`.

**A security review blocks approval on open findings (#95).** No stage looked for security flaws, and
nothing blocked approval on one. The **security review** sub-agent reads a PR's cumulative diff, staged
against its real base (on a story PR, the epic branch, which the host's built-in security command cannot
take), and reports each finding with a site, a category, a severity and an exploit path. Its findings land
in the PR body's `## Security review` record (`skills/_shared/security-review.md`), each `open`, `fixed` or
`dismissed`. Only a person dismisses an entry, with a reason. Since #145 the evaluator posts each open
finding as a review thread, and the dismissal is a trusted human's `dismiss: <reason>` reply on the finding's
own thread, which that human resolves in GitHub, or this account's `dismiss` decision reply recording the
operator's consent-card answer from a chat session (#169), bound to the finding by the thread root's `Claim:` line; the record line cites the thread, and every run re-reads the reason
from it (`review_threads.confirm_dismissals`, `facts.security.entries[].thread`), so an edited body line
counts only while the thread still says it. A `Security` consent card remains only for a finding no
thread can anchor and to collect the reason a thread accepted without one lacks (resolved, or by an `accept`
decision reply); the resolver's finalisation asks
none and records a dismiss proposal `open`. The evaluator never approves while an entry is `open`. It runs the pass at S4.5 unless
`facts.security.covers_head` holds: the record's `Reviewed:` SHA is the gated head, this account
opened the PR, **and** the record is marked (`record.basis` is `marker`, #151), so a consuming repo's
lookalike, unmarked by definition, can never skip the pass. The line also names the branch
the pass took its diff against, and the skip needs it to be the PR's current base (#290): a new base widens the diff without moving a commit. After a base update the pass is also skipped on
`facts.carry_forward.security_skip` (#255): those conditions held at the head the verdict is carried from, and
`facts.carry_forward.holds` proves the PR's own changes unchanged since, so it is `covers_head` at the recorded head;
the skip's write then sets `Reviewed:` to the new gated head. The record is self-declared body text, so a `Reviewed:` line alone would make the gate
skippable by editing one line. The resolver runs the same pass first, at finalisation, so a finding is
fixed in the session that wrote the code rather than in a revision session.

**The security pass proves its coverage (#100).** A pass with no instruction to cover the diff once returned
no findings after a handful of tool calls over a 19-file diff. Later passes told to read every file covered
it all, and one caught a real flaw. So the caller stages the changed-files list beside the diff, the
sub-agent ends its `## Findings` with a `Covered:` block naming every file it read, and `parse.py
security-coverage` — a script, never the model — compares the two. A gap gets one re-dispatch over the
uncovered paths; a gap that remains means the pass did not complete, which blocks approval as an `open`
entry does. The record itself is identified first by the pipeline's own marker (#151): the first section
headed exactly `## Security review` whose first non-blank line is `<!-- security-review:v1 -->`, else, with
none marked, the legacy fallback, the first exact-heading section holding one line in the pipeline's
grammar (a full-SHA `- Reviewed:` line or a `- SEC-<n>` row with a closed-set disposition). It is reported
as `facts.security.record`, its `basis` naming the tier (`marker` | `heading`); a parenthetical heading is
never the record, and every other section under that heading (`other_sections`) is never rewritten. A
consuming repo's exact-heading section in that grammar, on a PR with no marked section, is the accepted
residual: it is read, and rewritten, as a legacy record (`skills/_shared/security-review.md`).

**Review threads gate approval (#145).** `blast_radius.py` already knew which code a change put at risk —
a sensitive-path match, a file outside the plan, a site the blast-radius judgment cited — and open security
findings were known too, but none of it reached the person reviewing the PR, and nothing on GitHub recorded
that a person looked. At S4.6 the evaluator re-runs the blast-radius judgment and `assess` over the PR's
cumulative diff at the gated head, and `review_threads.py flags` — a script — decides which code gets a
thread, where it anchors, its `F<n>` id, the grouping by hunk and the cap; the model writes each thread's
text and may add plan-adherence threads, whose anchors the script checks lie in the diff. It posts them as
one `COMMENT` review at the gated head, and posts nothing twice: a re-run matches existing threads. Each
thread's state (`unreviewed` / `accepted` / `changes-requested` / `operator-thread` / `superseded`) is
derived by script from GitHub's resolution data, the trusted comments and a `git diff -U0` hunk check, and
APPROVE waits until every gating thread is `accepted`: resolved by a trusted account, or carrying this
account's standing `accept` or `dismiss` decision reply (the operator's consent-card answer, #169), its hunk
unchanged since. A pipeline thread whose hunk moved while it was unreviewed is `superseded`, and gets a
successor. An unresolved thread a trusted human replied in, or an operator's own thread the resolver has not
answered, is a soft-reject naming it by `F<n>` / `O<n>`; a failed thread read holds the gate. The resolver's review loop reads the threads and the trusted conversation as its first round's
input on any run that continues a PR, and replies in each thread it addressed after its push, and records why each out-of-plan file
departs from the plan in `## Out-of-plan changes`, which that file's thread quotes when the PR's author is trusted. The resolver opens
threads only at a highlighted phase's review (#170, #257), posted like the evaluator's at its pushed head: a thread pinned mid-flight
no longer goes stale, since #169's rule 7 supersedes an unreviewed one whose code moves. Trust follows SEC-1 for
comments; a resolution, which carries no association, counts by the resolving account's repo permission
(`admin` / `maintain` / `write`), or with no lookup when it is this account's, since the pipeline never
resolves (§7); a decision reply counts only when it is this account's (#169). The contract is [`skills/_shared/review-threads.md`](../skills/_shared/review-threads.md);
the renderings are the evaluator's `references/review-threads.md`, the resolver's `review-fix-round.md` and the review
tool's `playbooks/review-flow.md`. Design threads (#206) are one more source: each state with a difference from
the approved design record that no explanation covers, and, since #241, one design summary per target for the
differences the build explained. Highlight threads (#257, `highlight:<N>`, one per highlighted phase, matched by
its key alone and exempt from the cap) are one more: the resolver's phase review posts one for each highlighted phase,
and the evaluator's backstop one for a highlighted phase that shipped with none. Which kinds post is
`steps.thread_sources` (#198):
every kind at `full`; security findings, design differences, highlights, files outside the plan (the routine batch
included) and plan deviations at `medium`; security findings, design differences and highlights at `light`, which also skips the out-of-plan triage. A
sensitive-path match puts the run on `full` rules, and the gate — what blocks APPROVE — is the same at every level.

**The build is checked against the approved design (#206).** When a plan cites a design record, the resolver
at the plan's build-check phase (its `experience` highlight, or the final pass when that phase is the last) and the
evaluator at the gated head capture the build's states as the `<!-- ui-prototype -->` block says, and the
context-blind design comparison judges each against the record's captures at the block's declared fidelity
(#241), reporting each difference with its aspect. `review_threads.py explain` then stages the differences beside
the explanations a trusted PR body and the plan carry — the resolver's `## Design departures`, the plan's agreed
UI deviations, the `## Decided deviations` — and a second context-blind sub-agent, the departure classification,
calls each difference explained or unexplained; the thread script enforces which explanation may cover which
difference (a departure only its own state and aspect), and reads any unread input as unexplained. The explained
differences post as one design summary the operator approves once; each state with an unexplained difference is a
`design` thread, states on one site sharing a design group. The two sub-agents' inputs are disjoint, so the
comparison never sees a departure and the build's author never classifies its own differences. The procedure, its
holds (a missing block, or a block with no readable level, routes to setup) and how each thread clears are
[`skills/_shared/design-check.md`](../skills/_shared/design-check.md)'s.

**The review loop leaves a parseable record, and the reviewer gets the repo's guidance (#98, #99).** Each
resolver loop comment leads `<!-- review-loop:v1 -->` and carries one fixed-shape line per classified
finding — its bucket, provenance, tier, action and a class key — plus a `Review runs:` line per pass
(`skills/_shared/review-loop-record.md`). The read-only `review-report` tool reads those records across a
repo's PRs and reports outcomes, rounds-to-pass and the share of phases needing five or more review runs;
only text a trusted author (`OWNER` / `MEMBER` / `COLLABORATOR`) wrote reaches a record or a tally. Its
recurring classes feed `setup`'s proposals for the consuming repo's `<!-- issue-resolver-review-guidance -->`
block, which the resolver hands its reviewer verbatim in the `<context>` under `Repo review guidance
(owner-written):`, with bare reviewer flags neutralised so owner prose can never pass one.

**The review level follows the change's blast radius (#97).** The plan declares a level per phase
(`## Review level`); `blast_radius.py assess` raises it one step, capped at `xhigh`, on three signals: the
phase touches a declared sensitive path, the sensitive read fails, or the blast-radius judgment (#128) returns
`raise` — never on a line or file count. A changed file outside every planned path is recorded, never a raise
(#218): the payload's `out_of_plan` feeds the resolver's `## Out-of-plan changes` and the evaluator's out-of-plan
threads, and the resolver's phase review posts no thread for it. That retired the epic-integration pass's
delivered set (#149), whose only job was to stop such files raising that pass. The same signals over a phase's shipped diff turn a `continue` checkpoint
into a highlight (#257); they only ever add a highlight. The resolver's PR body states the change's risk and how
to revert it (`## Risk` / `## How to revert`, `skills/resolver/references/review-level.md` §4). The plan's
grammar keeps `medium` / `high` / `xhigh`, and `assess --rigor` sets each pass's level from it (#198): at
`full` as above; at `medium` an undeclared or unplanned pass is `medium` and nothing raises a pass not on
`full` rules; at `light` the pass reviews at a script-issued `low` with no raise. A sensitive match or a failed
sensitive read sets `full_rules`, and the pass runs on `full`'s steps and level.

**The diff's blast radius is judged too (#128).** Those signals are facts about which paths changed; what
the diff actually reaches — a later phase or story that builds on it, a contract or seam it changes,
security, data or money — is meaning, so on a planned run the blast-radius judgment sub-agent reads the
diff, the workspace and the plan and returns `raise` or `hold`, citing each site the plan's level reason
did not account for. `blast_radius.py assess --judgment` folds a `raise` (or a verdict it cannot parse)
into the same `raised` the fact signals feed, so the level still steps up once in total and, over a
shipped diff, the same review follows. The fact signals stay the floor: a `hold` changes nothing, and no
verdict removes a level or a highlight they add (`skills/resolver/references/review-level.md` §6). Only `full`
rigor dispatches it (`steps.judgment`, #198); `medium` and `light` skip it, and fix design with it
(`steps.fix_design` `precheck-only` keeps only the `Settled item` pre-check), unless a pass runs on `full` rules
or the dispatch is the CI step's reproduced-failure trigger (#283), where fix design routes the failure — fix here
or re-plan — and so runs whatever `steps.fix_design` says.

**Rigor sets which steps run (#198).** The consuming repo's `<!-- ctrl-freaq-rigor -->` block (a `default`
and a `floor` level) and the `rigor:*` labels on an issue and its ancestors up to the first epic choose one
level from the closed set `full` | `medium` | `light`. `scripts/rigor.py`, an import-only module the
planner, resolver, evaluator and coordinator preps compose, resolves it as `facts.rigor`: each issue on its
own — its strictest label at or above the floor, else the block's default — and the strictest issue wins,
so no issue's label lowers another's. An absent block means `full`, and every failed read resolves upward: a
malformed block, an unread label set, a block that is not its base's (the branch changes it against its
merge base, or the base's tip has since changed it, or the comparison fails), an epic-integration target,
and a pass whose diff touches a sensitive path (`full_rules`) all give `full`'s steps — the first three with
a `RIGOR_*` notice, none of them a decision code. The one read that does not raise is an epic's label the
walk cannot reach (no sub-issue relation and no legacy-checklist epic passed, a walk ending at a
parentless story, or, at the evaluator, a story PR whose epic story set could not be read and whose head
branch names no issue, so no closing issue is given the epic as its legacy parent): the issue resolves from its own labels and the default, and `RIGOR_ANCESTORS_UNSUPPORTED`
says so. `facts.rigor.steps` is one fixed row of
`rigor.STEPS` per level, and playbooks read its keys, never the level name: there is no separate fast
playbook, no per-step override and no frontmatter `model:` or `effort:` pin. Inside a resolver pass every rule
reads the loop-entry `blast_radius.py assess --rigor` payload's own `steps` copy instead — `full`'s row on a
`full_rules` pass whatever `facts.rigor` says, and the S5.2 shipped-diff payload's when that call first reports
`full_rules` (the late switch, `review-level.md` §5), or, on a final pass, a CI fix cycle's `assess` call's, whose
`out_of_plan` paths also join `## Out-of-plan changes` (`skills/resolver/references/ci-watch.md` §7) — and only the loop-entry call's ordering reads
`facts.rigor.steps` (`skills/resolver/references/review-level.md` §2); the evaluator's `facts.rigor.steps` already holds `full`'s
row on a forced `ask`, and on another author's PR whose association is untrusted or unread (its issues are the
ones the PR names, so an outsider's PR must not borrow an operator's lower level; `RIGOR_UNTRUSTED_PR`). Rigor is not a review level —
it sets which steps run, the review level how hard a pass looks — so one PR carries both its `Rigor:` line
(the PR body's second line, `!` marking a pass on `full` rules) and its record's `Review level:` line.
`full`'s row is each step's behaviour before #198, value for value, so a repo with no block sees no change
in which steps run, what they gate or which cards it is asked. `medium` keeps the steps that find defects
and cuts polish handling and repeat rounds; `light` also cuts most of the steps that find defects. Under
either, a defect a limit leaves open becomes a review-deferred follow-up, a warning sign that highlights the
phase (`skills/resolver/references/phase-continuation.md` §2), and an item on the S7 confirmation the
operator answers; so does a `budget` exit, as one item re-checking the fixes no later S5.1 round checked. No level changes the health gate,
the resolver's CI step on the final pass (#283: the health gate's CI read moved earlier), the security pass's coverage and blocking rule, the pinned merge, forced `ask` on sensitive paths (which
a change to the rigor block or the `<!-- ui-prototype -->` block now also forces), always-gated epic integration, the size gate, workspace
assertions or the never-resolve rule.

## §9 Skill anatomy

Every `SKILL.md` is a router with the same four sections, in order (for the standalone tools:
Prep collapses to a no-prep note where the skill has none — currently doc-reviewer; the v3
workspace tools' preps ARE their action — and section 4 is **Summary** per [prd.md §6](prd.md),
not Handoff):

1. **Prep** — the one prep-script invocation and the `needs_decision` card rule.
2. **Route** — the visible `vector → playbook` table and the override rule (§5).
3. **Invariants** — the universal rules for every route: single-workspace, staged-body writes,
   gates-only-for-decisions, faithful reporting, handoff-on-clean-exit.
4. **Handoff** — pointer to the shared schema + this skill's rendering reference.

The paragraph that opens every router also carries the **progress-update** rule, word for word the same in all of
them: the session states its plan before its first tool call, then gives a short update alongside its next tool call
when it starts a major new part, changes its plan or launches something slow. It is inline rather than a pointer
because it governs output that precedes any file read; `skills/_shared/voice.md` "Progress updates" says how to
apply it.

Size bar: a router fits comfortably in one default `Read` (≤ ~150 lines) — the v1 forced-read
workaround and the resolver-local `§P-ID` scheme are both retired.

Authorship rule: a v2 router + playbook set is written **from scratch** against the skill's S1
spec and this section — never derived by editing v1 `SKILL.md` prose down. Only two classes of
v1 text are carried: the [prd.md §7](prd.md)-frozen artifact renderings (byte-compatible by
requirement) and the judgment sub-agent prompts a cutover step explicitly marks as carried. Standalone tools keep
`disable-model-invocation: true` — except `setup`, which v1 never carried the key on and the S17 parity
run kept model-invocable (`docs/specs/parity/setup.md`, "ADJUDICATION RECORD"), and `review`, which the
coordinator starts with a brief as it starts a stage, so the host would refuse the skill call that brief asks for, and
`merger` (#287), for the same reason. Scratch dirs are `/tmp/gh-<skill>-<N>/`, `<N>` being the
session's key — the issue/PR number, or the process id for a new-mode drafter that has none yet, so
the concurrently-spawned drafters of one follow-up batch never share a staging dir. The exception is `merger`: `/tmp/gh-merger-<owner>-<repo>-<target>/`, one per queue and kept between runs, with a `pr-<N>/` folder per PR. Skill and
directory names are the [prd.md §2](prd.md) fixed names; nothing echoes the `ctrl-freaq`
namespace.

## §10 Testing architecture

The deterministic layer is tested offline ([prd.md §9.3](prd.md)); prompts are validated by
census greps.

- **Harness:** `tests/run.py`, stdlib `unittest` discovery — no third-party test framework,
  nothing to vendor or install. No network, no live repo. The discovered suite runs across spawned
  worker processes (`-j N`, default `os.cpu_count()`), one TestCase class per unit, run whole in
  one worker; `-j 1` is the plain serial `TextTestRunner` run. The suite must pass on **both macOS
  and Linux** (Linux via any container or host; invocation documented in `tests/README.md`).
- **Board-mod harness (separate):** the `hooks/` mod is TypeScript, so the offline suite cannot run
  it. `claude plugin test .` runs `hooks/*.test.ts` and `claude plugin validate .` checks the
  manifests and the hooks module (Claude Code ≥ 2.1.308, no sign-in); CI's `plugin` job runs both.
  The offline suite still pins the prep keys the view reads (`BoardReadKeysTests`,
  `BoardBuilderKeysTests`, `history` and `phase_view` included — #215, with its detail file's
  `status` / `after` / `closes_dod` keys and the status set), the literals the mod repeats (the
  `PhaseStatus` union pinned to `PHASE_STATUSES`, #215, among them) and the retired board
  names (`BoardLiteralTests`), and the history builder and its cache itself
  (`tests/test_board_history.py`, #156, #157).
- **`gh` shim:** `tests/shim/gh` (itself a small Python executable named `gh`) sits first on
  `PATH` and replays canned responses from
  `tests/fixtures/<case>/` keyed on the argv it receives; unexpected argv fails the test. Scripts
  under test never notice.
- **Git sandbox:** workspace/lifecycle tests run against a temp origin (bare repo) + clone per
  test, copied from a per-process template (a clone of an origin that has been pushed to is a real
  `git clone`); no shim needed.
- **Coverage bar:** every script's happy path, every §3 decision code it can emit, and envelope
  schema conformance (shared assertion helpers) for every emitting script.
- **Prompt-side validators** (no offline harness exists for prose): the contract-token census
  and banned-pattern greps from `CLAUDE.md`, extended with: zero old-name hits, plus the two
  drift-class validators and the never-resolve rule below.
  - **Raw-`gh` rule (the §7 rule-7 form).** Zero raw `gh` **write / fetch-envelope** invocations in
    `skills/` — any `gh` op that *has* a bundled script (writes → `gh_persist.py`; fetch-envelopes →
    `gh_gather.py` / `gh_pr_gather.py`) must go through it, never a hand-rolled `gh`. **Excepting three
    scriptless executors** (no `gh_persist.py` op covers them) — these are sanctioned raw-`gh`
    executors, not violations, because the behaviors they implement are spec'd: `gh pr merge` (merge
    execution, always pinned with `--match-head-commit <head>`: the merger's alone, into any branch, at the
    head its `check` just read (#287, #290)) and `gh pr ready --undo` (the evaluator's soft-reject draft-flip on Needs Revision / Reject,
    and the merger's for a PR it ejects), both cited to [docs/specs/evaluator.md](specs/evaluator.md) ("Merge execution"
    and its merge-approval decision-gate row, "flips PR to draft"); and `gh pr ready <N>` (the
    resolver's draft→ready flip), cited to [docs/specs/resolver.md](specs/resolver.md) (its
    invariant: the flip runs immediately before the handoff, or the evaluator's draft-PR guard
    deadlocks it — carried from v1 SKILL.md:896). That third executor has **two** triggers, one
    v1-spec'd and one v3.x: the last-planned-phase-shipped flip on a multi-phase issue, and the
    epic integration PR's flip once its story set closes (the integration PR now opens early as a
    draft — see §6's epic lifecycle — so it spends most of the epic's life in the state the guard
    protects). §7 rule 7 is the source of truth for which ops are script-backed.
  - **`git`-ref rule (ref-arithmetic-scoped).** Zero `git show <ref>:<path>` / `git grep <ref>` in
    `skills/` — a bare `git show <commit>` single-commit diff view is permitted; only the
    `<ref>:<path>` extraction (and `git grep <ref>`) is the banned ref-arithmetic form.
  - **Never-resolve rule (#145).** Zero occurrences of the GraphQL thread resolve or unresolve
    mutation's name anywhere under `skills/` or `scripts/`, prose and code alike
    (`tests/test_review_threads_contract.py`, validator 8 in `CLAUDE.md`). The names live only under
    `tests/`; docs say the rule in words.

## §11 Migration & coexistence

- Cutover is **per skill**, in the [implementation.md](implementation.md) order. Old and new
  skills interoperate through the [prd.md §7](prd.md) artifacts only, so a v2 evaluator works a
  PR a v1 resolver opened.
- A v1 skill directory is deleted only after its v2 replacement passes the parity protocol
  ([prd.md §9.5](prd.md)).
- `_shared/` files defining **external** artifacts (handoff format, DoD annotations,
  open-question links/detection, question-issue, epic-delivery-log, plan-parts, plan-shipped-phases, design-record, worktree block formats) are
  preserved; **internal** coordination files are superseded per §3 (`subagent-decision-signal.md`,
  removed at S20) and §6 (`worktree-lifecycle.md`'s mechanics folded into `workspace.py` at S20 —
  the file now carries only the consuming-repo block format; the ownership rules live here).
- The v1 executor sub-agent prompt under `agents/` and every v1 `scripts/*.sh` were removed in the
  final cleanup step (S20), after their last v1 caller was cut over. Nothing in the tree references
  them; `tests/test_v1_retirement.py` is the standing guard.

## §12 Invariants registry

Non-negotiable. Each carries its enforcement point; a change here is a constitution-level event,
not a deviation.

| Invariant | Why (short) | Enforced by |
|---|---|---|
| Size gate: no body-bearing write without a non-empty staged file, and none over the platform's per-body character limit | #626/#627 empty-body race; an over-cap body is rejected at every endpoint, so it must fail as a decision before the write, not as a raw `gh` error after the session's work | `gh_persist.py` size check + `EMPTY_BODY_FILE` / `BODY_TOO_LONG` + tests |
| Bodies cross the prompt boundary as paths, never re-serialized | same race | staged-path convention (§7) |
| Byte fidelity: persists verify the round-trip hash and return `body_sha256` | silent mangling is invisible | `gh_persist.py` + tests |
| Successful write is self-confirming; never re-read to verify | re-reads reintroduce races | §3 rule + router invariant |
| Marker replacement never leaves the issue without a marker: `comment --delete-marker-id` posts the new comment before deleting the old, and `edit-comment` writes in place with no delete at all | a crash must not lose the marker. The in-place `PATCH` is not a weakening of this rule but its stronger form — post-then-delete makes the zero-or-two-marker window *safe*, a single atomic write has no window. Delete-and-repost stays: only it can collapse a duplicated marker, and only it works when no marker exists yet | `gh_persist.py` + tests |
| Spill threshold on verbatim sections | context blowout | `pipelib` spill + tests |
| Capability-gated degradation (native deps; native parent/sub-issues) with a per-relation notice | consuming repos and `gh` versions vary, and the two relations have different fallbacks | `gh_persist.py`/`gh_gather.py` ladders + tests |
| Epic↔story hierarchy is the native parent/sub-issue relation, written only by the slicer — at filing time via `create --parent`, or after the fact via `add-parent` when an epic adopts an already-filed issue; readers fall back to a legacy `## Stories` checklist and never gate on the relation's absence, with one exception (#290): the merger records and closes only a story the epic's set names, so a merged story linked to no epic stays open, and holds the stories waiting for it, until it is linked | GitHub's sub-issue panel, progress rollup, and a Project's Sub-issues progress field are driven by the relation, not by markdown a checklist can't self-tick; and no backfill path exists, so pre-relation epics must keep working | [`skills/_shared/epic-story-hierarchy.md`](../skills/_shared/epic-story-hierarchy.md) + `create --parent` + `story_set.py` + prep two-tier reads + tests |
| An implementation plan is one document posted as three comments — the main `<!-- implementation-plan:v1 -->` comment (decisions, phases or story sections, risks, open questions; every heading kept, a moved section's body reduced to a stub link) and the `<!-- implementation-plan-part:v1:build -->` / `:references -->` parts — cut by `plan_parts.py split` at the post (parts first, main last) and reassembled by every reader's prep, so no prompt or sub-agent sees the split; the cap is per comment | GitHub caps each comment at 65,536 characters and real plans exceed it (a 61k story plan is ordinary, decisions alone reaching 32k); splitting by section gives each part its own cap from the first post, mechanically, where the 4.20.0 per-phase relocation helped only after phases shipped and cost a judgment-heavy move on every revise. Legacy shipped-phase records (`<!-- implementation-plan-shipped:v1:phase:<N> -->`) are no longer written; readers follow the plan's pointer bullets to them until the next revise folds them back verbatim, after which they are inert (never deleted) | [`skills/_shared/plan-parts.md`](../skills/_shared/plan-parts.md) + [`skills/_shared/plan-shipped-phases.md`](../skills/_shared/plan-shipped-phases.md) + `plan_parts.py` (split + assembly in `gh_gather.py` / `prep_evaluator.py` / `prep_review.py`, the last over trusted authors' comments only) + `plan_shipped.py` (read model + fold-back `check`) + tests |
| The epic delivery log is one comment per shipped story (`<!-- epic-delivery-log:v2:story:<N> -->`), written only by the merger, after it merged the story and before it closes it (#290), its bytes rendered by a script; readers resolve it across two tiers, union by story number with the per-story entry winning, and never gate on a tier's absence | a single accumulating comment is bounded by the per-body character limit and an epic reaches it by construction — past that point no story merge can be recorded at all, with no compaction path and no owner but the append (#41). The story number in the marker is what keeps one-marker-one-comment, so a genuine duplicate is still detectable; and no backfill path exists, so pre-#41 epics must keep working. One writer, and the skill that merged: the record is what releases the stories the epic plan makes wait, so it must exist exactly when the merge does | [`skills/_shared/epic-delivery-log.md`](../skills/_shared/epic-delivery-log.md) + `delivery_log.py` + `merge_route.py post-merge` / `delivery-entry` + prep two-tier reads + `tests/test_delivery_log.py` / `tests/test_merge_route.py` / `tests/test_merger_run.py` |
| The default branch changes only via PR; a session never commits outside its own asserted workspace, but for one named exception (#287): the merger, at the project root, commits and pushes one kind of commit, a merge of the target branch, in a queued PR's existing worktree: `sync-base`'s clean one, or one whose conflicts a sub-agent resolved (#289), which changes only the conflicted files and is judged before it is pushed. It is never forced, is refused on a dirty, unpushed or moved worktree, and is undone when it fails, except where someone else has committed there meanwhile; the landing tools treat their starting checkout as read-only | trust topology (§6); a queue cannot run inside every PR's worktree, and the one commit it makes is a merge of code already on the target, gated again at the new head before anything merges | `workspace.py` decisions (`begin_conflict_merge` / `commit_conflict_merge` / `undo_conflict_merge`) + `merge_route.py update` and its three resolve calls + `tests/test_merge_route.py` + prompt invariant |
| Hook and gate config are read from the working tree of the checkout the command runs in — committed or not — and every read reports its source (checkout, branch, SHA, dirty) as `setup.source` / `teardown.source` / `config.source`; no path gates on that source, and none inspects or writes the operator's checkout | the operator chooses the checkout and it is trusted; the retired `origin/main` pin made the consuming repo's own config untestable before merge, and reporting rather than a per-entry confirmation card is the compensating control (§6 rule 1 — a reversal of the v3 "a PR must not weaken its own gates" invariant, made deliberately; the narrow exceptions are #96's sensitive-path declaration, where a PR that changes it is itself gated, by comparing the declaration's content with the merge base rather than by gating on `config.source`, and #198's rigor block (`<!-- ctrl-freaq-rigor -->`), where a checkout whose block is not its base's — the branch changes it against its merge base with `origin/<base_ref>`, or `origin/<base_ref>`'s tip has since changed it — or whose comparison fails resolves `full` in every session, so a branch never runs at a level it set itself nor at an older one its base has replaced, and #241's `<!-- ui-prototype -->` block, whose `**Fidelity:**` level and reading prose come from the working tree while the merge base is read only to see whether the branch changed the block — a third self-edit pair, which forces the merge gate to `ask` and the pass onto `full` rules, so a branch never lowers the level or changes the reading prose it is judged by unseen) | prep scripts + `workspace.py` + `sensitive_paths.rigor_block_changed` / `rigor.build_rigor` / `sensitive_paths.match` + tests |
| The default branch is derived (`git symbolic-ref refs/remotes/origin/HEAD`, then `gh repo view`), never hardcoded | repos on `master`/`develop`/`trunk` are ordinary | `workspace.default_branch` + tests |
| All tracked-file changes land via PR | write-protected `main` | prompt invariant + review |
| No ref arithmetic, no raw `gh` writes in prompts; the ambient checkout is prep-asserted (`WORKSPACE_MISMATCH`) before use, and sub-agent dispatches name absolute paths | the drift class the rewrite exists to kill | §10 prompt validators + prep tests (carve-outs in §10: `gh pr merge --match-head-commit <head>` [merger only, #290] / `gh pr ready` [evaluator and merger `--undo`; resolver draft→ready flip]; bare `git show <commit>`) |
| Contract tokens are frozen (marker strings, op names, and closed sets a second component parses — another skill, a GitHub artifact or persisted record, or the board mod). History: on 2026-10-25 #115 replaced the coordinator's `next-story` stage and `pick` next kind with `stories` and removed `--story` and `epic.candidates`, while the coordinator's prep and its own router were the set's only readers; since #116 the board mod reads the stage set, so a further change is a constitution-level event. #169 (2026-10-28) added, renaming and removing nothing: the review-thread reply stamp's `decision` field and its values `accept` / `changes` / `dismiss`, the matching `accept:` / `changes:` reply words (`dismiss:`, the security-dismissal reply word, predates it and is reused), and `review-reply`'s `refused: decided` / `not-security`. #170 (2026-10-28) added, renaming and removing nothing: the optional `phase <N>` field on the thread-root and review stamps, and `review-post`'s `phase` spec field. #172 (2026-10-29) added, renaming and removing nothing: the resolver's `review requested: /ctrl-freaq:review #<N> --phase <P> in <folder>` milestone line the coordinator parses, `prep_coordinator`'s `routes.review` key, and the review session's relayed identity line `review · #<N> · thread <key>`. #181 (2026-10-30) added, renaming and removing nothing: the consuming repo's `.gitattributes` fence lines `# ctrl-freaq:linguist-generated:begin` / `# ctrl-freaq:linguist-generated:end`, and the PR-body `## Decided deviations` heading with its `` - `<path>` — <deviation> — operator: <answer> `` line; and, renaming and removing nothing, the optional thread-root stamp fields ` · group sensitive` and ` · advisory`, `review-post`'s `group` / `advisory` spec fields, `flags`' `group-emptied` retirement reason, and the triage's ``subject `<path>`; `` evidence prefix; and, renaming and removing nothing, the thread template's `**What to decide:**` / `**For users:**` root labels, which `prep_review.py` reads back as `what_to_decide` / `for_users`, and its script-written `[View the change](…)` link line (on a multi-file root one per file, ``[View the change](…) — `<path>` ``, up to 20, then ``[View all files](…/files) — <k> more in this thread``, `review-post`'s `link_paths` spec field) and closing lines (`review_threads.CLOSINGS`). #198 (2026-11-09) added, renaming and removing nothing: the consuming repo's `<!-- ctrl-freaq-rigor -->` marker block, the `facts.rigor` key, the rigor set `full` \| `medium` \| `light`, the `rigor:full` / `rigor:medium` / `rigor:light` labels, the PR body's `Rigor:` line, the polish ledger's `unasked` disposition, the review-loop record's `budget` exit, and `low` on the record's `Review level:` line. #202 (2026-11-11) added, renaming and removing nothing: the `<!-- ux-design:v1 -->` design-record marker with its `Prototype:` / `## States` / ` — capture: ` / `Approval:` lines (`skills/_shared/design-record.md`), and the consuming repo's `<!-- ui-prototype -->` marker block. #205 (2026-11-11) added, renaming and removing nothing: `prep_coordinator`'s `routes.designer` key, `workspace-open`'s `--design` flag and `detour` fact, the planner's `facts.design` key, and the `## UI decisions` `- Design target:` line with its ``design record `<state-id>` `` citation. #215 (2026-11-13) added, renaming and removing nothing: `prep_coordinator`'s `phase_view` key on `unit` and every `epic.stories[]` entry (`path` / `sha256` / `total` / `shipped` / `next_phase`, or `null`), its detail file `<scratch>/phases/<N>.json` with keys `issue` / `plan_path` / `plan_sha256` / `pr_state` (`none` \| `draft` \| `ready` \| `merged`) / `phases` (each `number` / `title` / `kind` / `deliverable` / `depends_on` / `checkpoint` / `closes_dod` [`index` / `text`] / `status` / `after` [`pause` \| `continue` \| `end`] / `commit` / `annotation`), `null` with no readable `## Phases`, a failed write or an unreadable issue body, for a closed issue with no continued or merged PR, and on every closed, decision-gated or refused story entry, and the phase-status set `shipped` / `next` / `pending` (`PHASE_STATUSES`); `unit.pr.phases` is unchanged. #219 (2026-11-14) added, renaming and removing nothing: the `checkpoint:` value `pause · <category>` with the closed category set `security` / `data` / `contract` / `money` / `provisional-default` / `deviation` / `unsure` (`parse.PHASE_CHECKPOINT_CATEGORIES`), `parse_phases`' always-present `checkpoint_category` key, and `review_levels`' `unnamed_dependents` finding; `checkpoint`, `next_checkpoint` and the phase detail file are unchanged. #206 (2026-11-14) added, renaming and removing nothing: the `design:<state-id>:<path>` review-thread flag key, the optional thread-root stamp field ` · target <12 hex>` and `review-post`'s `target` spec field, `flags`' `design-matched` retirement reason and its `unanchored_design` / `uncovered_design` lists, the `design` closing line (`review_threads.CLOSINGS`), `review_threads.py pause --design-only` and the `--design-verdict` / `--design-sites` / `--design-target` / `--design-states` inputs, `design_record.py stage`, the `## UI decisions` `- Build check: phase <N>` line, the comparison verdict's `## Comparison` section with its `` - `<state-id>` · match `` / `` - `<state-id>` · differs — <difference> `` lines, and `facts.design`'s `check` (`none` \| `run` \| `hold`) and `check_phase`; and, renaming and removing nothing, the optional review-stamp field ` · retires F<n>(,F<n>)*` and `review-post`'s `retires` spec field, `threads[].retired`, the `DESIGN_TARGET_MISMATCH` notice with `design_record.py stage`'s `fingerprint`, and the `duplicate-finding` site rejection; and, renaming and removing nothing, the `experience` member of `parse.PHASE_CHECKPOINT_CATEGORIES` (after `deviation`, before `unsure`), which a reader older than the release carrying #206 refuses (`PHASES_MALFORMED`), the `DESIGN_VERDICT_UNREAD` and `DESIGN_CAPTURE_UNAVAILABLE` notices, `threads[].target` and `threads[].design` (`{target, adopted}`), and the evaluator's `facts.design.issue`. #227 (2026-11-16) added, renaming and removing nothing: the `<!-- ui-prototype -->` block's optional `**Existing prototypes:**` item label (`design_record.EXISTING_LABELS`), `scripts/prep_designer.py`'s `adopt` mode with `--adopt` / `--no-adopt`, `facts.existing` with its keys `declared` / `patterns` / `findings` / `prototype_candidates` (`_bytes` / `_mode` / `_path`) / `declined` / `adopted` (`path` / `abs_path` / `branch` / `sha` / `modified` / `published` / `listed`), the `UI_PROTOTYPE_DECLARATION_MALFORMED` / `UI_PROTOTYPE_LIST_UNAVAILABLE` notices, the designer's `Prototype` card header, and the `Prototype:` value's `` `<path>` — existing, read at `<branch>@<sha>` `` form. #237 (2026-11-18) added, renaming and removing nothing: the `<!-- design-captures:v1 -->` PR-comment marker with its `<!-- head <40-hex> · target <12-hex> -->` stamp line and its `` - `<state-id>` · <build\|record> · ![<build\|record> <state-id>](<ref>) `` entry lines (`skills/_shared/design-check.md` "The captures comment"), the design root's script-written `<!-- captures · record <kind> <ref> · build <kind> <ref> -->` line (kinds `url` \| `path` \| `local` \| `none`, a URL-quoted ref or `-`; `review_threads.parse_captures_line`) with its `Approved design` / `Build at` table and `**Difference:**` line, `review-post`'s `captures` spec field, `review_threads.py captures` / `apply-captures` and the `--design-build` input of `flags` / `pause` (now required with the other design inputs: a three-input invocation is a usage error, every in-repo caller updated), the `DESIGN_CAPTURES_UNREAD` notice and the `not_uploaded` reason set `type` / `empty` / `too-large` / `over-cap` / `comments-unread` / `not-posted` / `not-rewritten` / `unreferenced` / `ambiguous` / `readback-failed`, and `gh_persist.py`'s `attachment_urls` receipt field; and, in its phase 2, renaming and removing nothing, `prep_review.py`'s `items[].captures` (`state` / `caption` / `compare_page` / `record` and `build`, each `kind` / `ref` / `link` / `staged_path` / `error`), its `REVIEW_CAPTURE_UNSTAGED` / `REVIEW_COMPARE_PAGE_UNWRITTEN` notices, and `review_threads.parse_captures_caption`. #241 (2026-11-23) added, renaming and removing nothing: the `<!-- ui-prototype -->` block's required `**Fidelity:**` line (`design_record.FIDELITY_LABELS`, `Fidelity:` accepted too) with its closed level set `state-text` \| `arrangement` \| `capture` (`design_record.FIDELITY_LEVELS`, loosest first), `design_record.read_fidelity` / `block_fidelity` and their finding reasons, and `facts.design.fidelity` (`{declared, level, findings}`; the designer's `facts.fidelity`, setup's `facts.inventory.ui_prototype.fidelity`) — a block without the line still parses but holds every design check, the semantic change PRD §7 records; `sensitive_paths.UI_PROTOTYPE_SELF_EDIT_PATTERN`, the third self-edit pair; the design comparison prompt's `<<fidelity>>` / `<<prototype_guidance>>` inputs, the plan reviewer's `<<design_fidelity>>` input and the departure classification prompt's `<<differences_path>>` / `<<explanations_path>>` inputs; the nested `## Comparison` grammar — under each `` - `<state-id>` · differs `` line one indented `- <aspect> — <difference>` line per difference, the aspect one of `parse.DESIGN_ASPECTS` (`flow` \| `state` \| `copy` \| `layout`), each difference id `<state-id>#<n>`, `scan_design_comparison`'s `differences` (the one-line #206 form still reads, as one difference with no aspect, and is no longer written); the PR-body `## Design departures` section with its `` - D<n> · `<state-id>` · <aspect> — <departure> — reason: <reason> `` line (`parse.scan_design_departures`; `facts.design_departures` with `trusted` and `body_path`); the departure classification's `## Classification` verdict, `` - `<state-id>#<n>` · explained — <id>[, <id>…] `` / `` - `<state-id>#<n>` · unexplained `` or `code: AMBIGUOUS` (`parse.DESIGN_CLASSES`, `parse.scan_design_classification`); `design_record.ui_deviations` and its `DEVIATION (agreed` mark (`design_record.UI_DEVIATION_MARK`); `review_threads.py explain` with its `--design-verdict` / `--design-states` / `--pr-body` / `--plan` / `--trusted` / `--out` inputs, its `design-differences.md` / `design-explanations.md` / `design-classification.md` files and its envelope (`differences`, `explanations` with sources `D<n>` / `U<n>` / `X<n>`, `files`, `sources_sha256`, `departures_dropped`); the `--design-explanations` / `--design-classification` inputs of `flags` / `pause`; the `design-departure:<id>` key kind (path-less, of the `design` source, never a `FLAG_KINDS` member) on the one design summary per target; the root-stamp fields ` · summary <12 hex>` (after ` · target`, before ` · phase`; `review_threads.summary_hash`) and ` · group design` (`review_threads.GROUPS` gains `design`); `review-post`'s `summary` spec field; `threads[].summary`, `threads[].group` `design` and `threads[].design.summary`; the `design-explained` and `summary-emptied` retirement reasons (`review_threads.DESIGN_RETIREMENTS`); the `design-summary` closing (`review_threads.CLOSINGS`) and the `design` closing's departure route; `unanchored_design`'s `explained_by`; `prep_review.py`'s `design-departure` key rank and its `items[].summary` / `items[].explanations`; and the `DESIGN_DEPARTURES_UNTRUSTED` / `DESIGN_CLASSIFICATION_UNREAD` notices. #244 (2026-11-25) added, renaming and removing nothing: `workspace.py tree-state` (`--path` / `--scratch`; payload `path` / `head` / `tree`) and the `TREE_STATE_UNAVAILABLE` notice. #245 (2026-11-25) renamed one token, a deliberate change, and added, removing nothing else: the review-thread root template's `**For users:**` model line became `**Impact:**` (`<affected party> — <what changes for it>`, or `None outside the code — <what it touches>`), and `prep_review.py`'s `items[].for_users` became `items[].impact`, because the old label's end-user lens was the defect #245 fixes and `prep_review.template_lines` is its only reader; roots posted before it still carry `**For users:**`, which `impact` reads whenever a root has no `**Impact:**` line, with no expiry. It added `review_threads.py`'s `code-links` subcommand (`--root`, `--pr-url` / `--base-ref` / `--pr-head`, `<path>:<start>-<end>` / `<path>:<line>` / `<path>` anchors, positional or one per line in `--anchors-file`, the form every prompt uses), its `links[]` of `{anchor, path, start, end, kind, url, reason}`, its `kind` set `line` / `file` / `blob` / `code` (`review_threads.CODE_LINK_KINDS`) and reasons `no-pr` / `changed-since-push` / `unread` / `diff-unread` (`review_threads.CODE_LINK_REASONS`), the `CODE_LINKS_DIFF_UNREAD` notice, and optional line arguments on `diff_anchor` / `diff_link` (an `R<start>[-R<end>]` suffix) and the new `blob_link` (`?plain=1#L<start>[-L<end>]`), each byte-identical to before when given no line; and, in its phase 2, renaming and removing nothing, `prep_review.py`'s `issue.url` and `pr.files_url` (`review_threads.files_url`), which the review walk's orientation links, and an optional `R<start>[-R<end>]` suffix on `items[].link` / `members[].link`. #250 (2026-11-25) added, renaming and removing nothing: the consuming repo's `<!-- ctrl-freaq-voice -->` marker block (user-owned, read by no stage prep, inventoried only by setup) and setup's `facts.inventory.voice` key. #255 (2026-12-01) added, renaming and removing nothing: the `<!-- evaluator-verdict:v1 -->` PR comment marker and its record grammar (`carry_forward.VERDICTS`, the `CARRIED_BLOCKS` set `blast-radius-judgment` / `out-of-plan-triage` / `plan-threads`), `facts.carry_forward` with its `CARRY_REASONS` closed set, `workspace.py sync-base` and its `sync_base` payload, `prep_evaluator.py`'s `--after-push` / `--expect-ci` flags and `CI_NOT_REGISTERED` notice, and `gh_persist.py comment`'s `comment_id` receipt field. #257 (2026-12-01) replaced the resolver's phase pause with a highlight, recording each token change: the `checkpoint:` key gained `highlight` (`highlight · <category>` and bare `highlight`, the planner's form), and `parse.parse_phases` reports every `highlight` and legacy `pause` form as `highlight`, the category in `checkpoint_category`, so a persisted `pause` is read as a highlight and no longer written; `PHASE_AFTERS` replaced `pause` with `highlight` (`prep_coordinator.PHASE_AFTER_HIGHLIGHT`, the board mod's `PhaseAfter` / `PHASE_AFTER_SET`, whose new `normalisePhaseFile` reads an older detail file's `pause` as `highlight`); `review_threads.FLAG_KINDS` and every level's `rigor` thread sources gained the `highlight` kind, keyed `highlight:<N>` (path-less, matched on its key alone, cap-exempt, the `general` closing), with the `--highlights` input of `flags` / `pause` and the payload's `highlights` and `recut_highlights`; a `highlight:<N>` root is stamped ` · phase <N>`, its own phase, whoever posts it, through `review-post`'s per-entry `phase` spec field; the milestone lines gained the resolver's `highlight: /ctrl-freaq:review #<N> --phase <P> in <folder>` and retired its `review owed:` and `review requested:` lines (`review requested:` is now the evaluator's alone); the review-loop record's `Checkpoint:` values became `continue` / `highlight` / `end` / `changes` (`review` and `review required:` retired); it added `facts.phase_changes` (with `PHASE_CHANGES_UNREAD`), `facts.highlights` and the `HIGHLIGHT_UNPOSTED` notice, and the phase review's first line `Phase review — phase <N> @ <7-hex head>`. The `pause` subcommand and `run_pause`, `rigor.STEPS[*]["pause_signals"]`, `prep_review.py`'s `pause` fact and `PAUSE_REVIEW_NOT_FOUND`, and `phase_review.py`'s `answer` point keep their names, their meaning redefined in place. #270 (2026-12-03) removed the `adopted` key from `threads[].design`, which is now `{target, summary}`: an `accepted` design thread clears by its state, so no gate reads a record's adoption; and, in its phase 2, removed `items[].captures.compare_page` from `prep_review.py`'s facts (an item's `captures` is now `{state, caption, record, build}`) and added the top-level `design_page` (`{path, ids, approve_reply_path}` \| null) and `items[].on_page`, since one page shows every design finding [user decision 2026-12-03, #270]. #272 (2026-12-04) added, renaming and removing nothing: `prep_resolver`'s `<scratch>/envelope.json` feed (a copy of its `ok` envelope, `BOARD_FEED_UNWRITTEN` on a failed write) with its `target.body_bytes` / `body_mode` / `body_path` / `body_sha256`, `phase_view` and `phase_waiting` (`{truncated, phases: [{phase, waiting}]}` \| null) facts, and its `<scratch>/phases/` files, the same shapes as the coordinator's #215 files; `review_threads.WAITING_FILE` (`waiting.json` in `pause`'s `--scratch` dir, keys `phase` / `head` / `waiting` / `waiting_truncated`) and its `PHASE_WAITING_UNWRITTEN` notice; `review_threads.phase_waiting_counts`; the shared import-only `scripts/board_feed.py`, whose names `prep_coordinator` keeps as its own; and the board mod's reads of `phase_review.USAGE_FILE` / `POINTS` and `review_threads.WAITING_FILE`, which `BoardLiteralTests` pins. #275 (2026-12-10) added, renaming and removing nothing: the polish ledger note's `auto:` lead. #277 (2026-12-10) renamed one value, a deliberate change, and changed one meaning, adding and removing nothing else: `prep_review.py`'s `items[].excerpt.kind` and `members[].kind` value `diff` became `code`, because the staged file now holds labelled code blocks in the file's language, of which a small edit's diff is only one, and the review walk's playbook and `asking-the-user.md`'s walk-card exception are its only readers; the staged file `excerpt-<seq>-<key>[-m<n>].diff` became `excerpt-<seq>-<key>[-m<n>].md`, a Markdown file the walk prints as it stands; and `lines` keeps its name but counts code lines only, both sides of a Before/After pair included, as `EXCERPT_LINES` / `MEMBER_LINES` now do. #279 (2026-12-14) added, renaming and removing nothing: `design_record.py page` with its `--out-dir` / `--root` / `--issue` / `--repo` / `--comment-id` inputs (`--repo` and `--comment-id` together or not at all), its payload `path` (`null` when the page could not be written) / `states[]` (`id` / `shown` / `reason`) / `shown` / `unshown`, and the `DESIGN_APPROVAL_PAGE_UNWRITTEN` notice. #283 (2026-12) added, renaming and removing nothing: the CI diagnosis verdict grammar — `## Diagnosis` with one `` - `<check>` · cause: <cause> · intent: <intent\|-> · tests: <`<id>`[, …]\|(none identified)> — <evidence> `` line per failing check, or `code: AMBIGUOUS` (`parse.CI_CAUSES` `pr` \| `base` \| `flaky` \| `environment`, `parse.CI_INTENTS` `regression` \| `test-encodes-old-behaviour` \| `unclear`, `parse.scan_ci_diagnosis`); `scripts/ci_failures.py`'s `status` / `logs` / `route` subcommands and their payloads — `status`'s `head` / `ci` / `base` / `presence` / `failing[]` (`check` / `name` / `workflow` / `kind` / `run_id` / `job_id` / `base_result`), its `presence` set `checks` \| `no-ci` \| `not-registered` \| `unknown` (`ci_failures.PRESENCES`) and `base_result` set `failing` \| `passing` \| `pending` \| `absent` \| `unread` (`ci_failures.BASE_RESULTS`), written to `<scratch>/ci/status.json`; `logs`' entries (`check` / `log` `fetched` \| `unavailable` / `log_path` / `slice_path` / `log_bytes` / `reason` `no-actions-job` \| `fetch-failed`); `route`'s `readable` / `routes[]` (`check` / `name` / `workflow` / `cause` / `intent` / `tests` / `route` / `reason` / `search_terms`) / `unmatched`, its route set `reproduce` \| `known-failure` \| `card` (`ci_failures.ROUTES`) and reasons `base-not-failing` \| `unverified-cause` \| `unreadable` (`ci_failures.ROUTE_REASONS`); and the `CI_HEAD_UNREAD` / `CI_BASE_UNREAD` / `CI_LOGS_UNAVAILABLE` / `CI_SCRATCH_UNTRUSTED` notices (with `CI_NOT_REGISTERED`, reused). The PR body's `## CI failures` section is read by no script, so it is not a token. #286 (2026-12-21) added, renaming and removing nothing: the `<!-- evaluator-verdict:v1 -->` record's `- Approved at:` / `- Merge:` / `- Squash subject:` field lines and its `squash-body` block, `carry_forward.MERGE_STRATEGIES` (`squash` / `merge` / `rebase`) and `MERGE_BLOCKS`, `parse_record`'s `approved_at` / `merge` keys (`merge` as `strategy` / `subject` / `body`), `facts.carry_forward.reasons` / `approved_at` and its `record`'s `approved_at` / `merge` (a squash `merge`'s body spilled per §3 as `body` or `body_path`, with `body_bytes` / `body_mode`), and `carry_forward.py render`'s `--approved-at` / `--merge` / `--squash-subject-file` / `--squash-body-file` flags (`--merge` now required with `--verdict APPROVE`: an APPROVE render without it, valid before, is a usage error, every in-repo caller updated; `--verdict COMMENT` refuses all four new flags, and the two squash files come exactly with `--merge squash`); a `carry_forward.py` from a release before #286 refuses the new field lines and block, so it reads a record carrying them as no record: it never carries one, and its COMMENT voids none (PRD §7); the record's contract moved to `skills/_shared/verdict-record.md`. #287 (2026-12-23) added, renaming and removing nothing: the skill name `ctrl-freaq:merger`; the `TARGET_LOCKED` decision code (§3); the handoff markers `merge: queued` and `merge: skipped (no-record)`; the `## Follow-ups` line `- To file: <type> — <item>` and `parse.scan_follow_ups`' `to_file` (`type` / `item` / `line`); the evaluator's `merged_by` fact (`merger` \| `evaluator`); `created_at` on `carry_forward.find_record`'s record; `prep_merger.py`'s payload — `lock` (`token` / `started_at`), `queue[]` (its `inputs_recorded` / `runnable` / `pass_reason` among them) and `left_out[]`, whose reasons are `prep_merger.LEFT_OUT_REASONS`; `merge_route.py`'s `check` / `update` / `post-merge` / `release` subcommands, their payloads, and its closed sets `STEPS`, `OUTCOMES` (`merge` \| `ask` \| `leave` \| `eject`), `PASS_REASONS`, `LEAVE_REASONS` and `EJECT_REASONS`, which the merger's prompts name member for member; its `POST_MERGE_UNREAD` / `SLICES_UNREAD` / `SLICES_ELSEWHERE` / `WORKTREE_UNREAD` notices; and the coordinator's `pr.approved` (on `unit`), `epic.integration.approved`, `routes.merger` and `next.skill` value `merger`. Its stage set is unchanged. The review the merger posts when a PR leaves the queue is read by no script, so its text is not a token. #288 (2026-12-23) added, renaming and removing nothing: `merge_route.LEAVE_REASONS`' member `recheck-failed`, `merge_route.RECHECK_REASONS`, and the `recheck` key of `merge_route.py`'s answer and of its `check.json` (`passed` / `touched` / `moved` / `tests` / `plan`, or `unread`; `null` when no re-check was read), which the merger's prompts read. The shared finding layout (2026-12-23) renamed one label, a deliberate change — a thread root's `**What to decide:**` became `**Decide:**`, the old label still read with no expiry — and added, removing nothing: the root heading `### F<n> · <title>`, lifted from the body file's `Title:` line (a body without one keeps `**F<n>**`); the labels `**The change:**`, `**Why it's flagged:**`, `**Checked:**` and `**Not checked:**`; and `prep_review.py`'s `items[]` keys `title` / `change` / `why_flagged` / `checked` / `not_checked`. #290 (2026-12-24) added, renaming nothing and removing one: `facts.epic`'s `story` / `plan_listed` / `waits_on` (`story` / `gate` / `condition`), and the branch issue's keys in `facts.plans` / `blocked_by` / `deps_available`; `prep_merger.py`'s `queue[]` keys `story` and `waits_on` (each wait with `ahead`), its `AMBIGUOUS` `context.targets` (which replaced `target` / `default_branch`: any branch is a target now) and the `MERGER_TARGET_UNSAFE:` stderr; `merge_route.PASS_REASONS`' member `waits-on` and `check --accept-waits-on`; and, in its phase 2, `post-merge`'s `pr_type`, `story` (`number` / `recorded` / `counted`), `epic` (`number` / `open_stories` / `total` / `tick_path`) and `delivery` (`diff_path` / `plan_path` / `previous_path`) keys, the `delivery-entry` subcommand with its `--shape-file` and payload (`write` / `path` / `comment_id` / `epic` / `story`), `merge_route.WRITES` (`comment` \| `edit-comment` \| `replace-legacy` \| `none`), the `EPIC_UNREAD` / `DELIVERY_DIFF_UNREAD` / `DELIVERY_PLAN_UNREAD` / `DELIVERY_LOG_AMBIGUOUS` / `DELIVERY_NEWER` notices, and the delivered-shape verdict (one paragraph under `## Delivered`, or `code: AMBIGUOUS`); and its phase 3 added `facts.epic.residue.to_file`, with `to_file` on each `story_prs` entry (`type` / `item`), and removed #287's `merged_by` fact, which had shipped in no release: with the evaluator merging nothing it could only ever read `merger`. Its phase 4 added `prep_coordinator`'s `epic.stories[].pr.approved` and `unit.pr.base`, and an epic run's approved stories' `next.command` names the epic's branch (`/ctrl-freaq:merger <epic branch>`), its `skill` and `kind` unchanged. For SEC-2 it added the verdict record's `- Base:` field line with `parse_record`'s and `facts.carry_forward.record`'s `base`, `carry_forward.CARRY_REASONS`' and `prep_merger.LEFT_OUT_REASONS`' member `other-base`, `facts.carry_forward.base_path`, and `carry_forward.py render`'s `--base-file`, required with `--verdict APPROVE` and refused with `COMMENT`; a `carry_forward.py` from a release before #290 reads a record carrying the line as no record, and this one reads a record without it as approving nothing. With it, the PR body's `- Reviewed: <sha>` security line gained ` · into <branch>` (`facts.security.reviewed_base`): a release before #290 reads that line as no reviewed commit and this one takes a line without it as covering no head, so each costs one more security pass; and `merge_guard` gained `base_changed`, read through `prep_evaluator.py`'s new `--gated-base-file`, which every `--refresh --gated-head` now needs: one without it, valid before, is a usage error, every in-repo caller updated. The handoff's `merge:` set is unchanged, and `squash → …`, `merge → …`, `skipped (BLOCKED)` and `skipped (deferred)`, with the `Cleanup:` line, are read and no longer written. #301 (2026-12) added, renaming and removing nothing: the PR body's `Test gate: <outcome> @ <40-hex sha>` line (`parse.scan_test_gate`), its closed outcome set `passed` \| `none-selected` \| `accepted` \| `failed` \| `unfinished` (`parse.TEST_GATE_OUTCOMES`; the first three settled, `parse.TEST_GATE_SETTLED`), the `parse.py test-gate-line` subcommand and its payload `line` / `out` / `test_gate`, and `facts.test_gate`'s keys `outcome` / `sha` / `trusted` / `settles_head`. The loop comment's `Test gate: failed @ <sha> — <tests>` line is read by no script, so it is not a token. #291 (2026-12-27) added, renaming and removing nothing: `prep_merger.py`'s `forecast` fact with its keys `target_tip`, `against_target[]` (`number` / `state` / `files` / `file_count`), `in_order[]` (those four and `with`), `merges` and `suggested` (`order` / `changed` / `reason` / `in_order` / `merges`), the closed sets `merge_forecast.FORECAST_STATES` (`clean` \| `conflict` \| `target-moved` \| `waiting` \| `unread`) and `merge_forecast.NO_SUGGESTION` (`named` \| `unread` \| `no-better-order` \| `too-many`), and the `CONFLICT_FORECAST_UNREAD` notice. #289 (2027-01-02) added, renaming and removing nothing: `merge_route.STEPS`' member `resolve`, `EJECT_REASONS`' `resolution-failed`, the closed sets `ASK_REASONS` (`resolution-sensitive` \| `resolution-raised` \| `resolution-not-mechanical`) and `RESOLVE_RESULTS` (`started` \| `clean` \| `committed` \| `unread` \| `pushed`), the subcommands `resolve-start`, `resolve-commit` (`--verdict`) and `resolve-push` (`--class` / `--judgment` / `--security` / `--final`) with their `result`, `after` and `resolution` keys (`merge` / `files` / `files_path` / `diff_path` / `sides` / `sensitive` / `unread`), `check`'s `--accept-resolution` and its answer's `conflict` (`files` / `tip` / `plan_path` / `plan_shipped_path` / `phase` / `catalogue_path`) and `asked` (`threads` / `keys`) keys, `recheck`'s `unmeasured` and `resolutions`, and the two sub-agent verdicts `parse.py` reads: `## Resolution` (`RESOLUTION_VERDICTS`: `resolved` \| `failed`) and `## Class` (`RESOLUTION_CLASSES`: `mechanical` \| `judgment`; `RESOLUTION_KINDS`: `lockfile` \| `imports` \| `changelog`). An `ask` from `check` can now carry reasons; the epic-integration PR's still carries none. `update`'s `result` `conflict` now comes with a null `step`, where it ejected the PR. | cross-skill/GitHub parse compatibility | census greps (§10) |
| No commit is taken as tested without evidence: a resolver pass that enters its review loop without building runs the §8 gate first, unless the PR body's `Test gate:` line, on this account's own PR, records a settled outcome at exactly the workspace HEAD (`facts.test_gate.settles_head`, #301). No line, an older SHA, `failed`, `unfinished` or another account's body all mean "run the gate", and a stopped or unread run is never recorded `passed`. The epic route's evidence is its `Baseline established` comment | a re-plan, an abort or a dead session can leave commits whose tests failed or never finished | `TestGateFactTests` + `TestOverlapTests` |
| Skills are stack-agnostic (gated integrations + ≥2-stack examples only) | multi-stack product | banned-pattern greps (§10) |
| Session-per-skill; no autonomous stage chaining: a pipeline stage never starts another stage's session or crosses the session boundary (no `Skill` call to another stage, ever). Only the `coordinator`, an operator-invoked standalone tool, may start stage sessions — only on the operator's word, each in its own fresh session — and, on the operator's click, a review session (#172: the standalone review tool, never a stage, which no stage starts, run beside a resolver that keeps building or an evaluator waiting at its card) or a merger session (#287: the standalone merger, never a stage and started by none, for one approved PR or, on an epic's branch, for all of the epic's approved stories in one session (#290), with no stage running for an issue whose PR it holds) (a resolver session shipping several phases of one issue is one skill, not a chain — each phase still re-runs prep, and the session highlights a phase for review — its phase review posts a merge-gating `highlight` thread (#257) — and keeps building, never waiting for an answer, only while its context usage, measured against the host's auto-compact point, stays under 65%; `--pause` ends it after every phase) | context isolation is the design | prompt invariant + review |
| No PR merges at a head the merging skill did not gate. The merger alone merges, into any branch (#287, #290), and only straight after a `merge_route.py check` that re-read every live gate at that head, with the target's tip in it and CI green there, or the declared checks passed where there is no CI; unasked only while the counted approval was given for the branch the PR is into (the record's `Base`; one that names none approves nothing) and still covers it (`facts.carry_forward.reasons` empty or exactly `same-head`, or an approval that recorded no inputs at its own approved head), or, where `base-touches-pr-file` and `resolved-conflict` are the only failing reasons (#288, #289), once a **narrow re-check** stands in for the full re-gate: the PR's own change to every file it changes is line for line the one approved, and the target changed none of the test files its plan names, so CI on the combined head, or the declared checks where there is no CI, means what it meant at the approval. GitHub's merge call pins the head and never the base, so a base changed in the seconds between that check and the merge is not caught. Those checks are all that tests the two changes together, and a repo whose checks run no tests has nothing that does. **A judged resolution stands in for the full re-gate of the code it wrote** (#289): where a merge since the approval had its conflict resolved, the re-check skips that merge's own conflicted files, across that merge alone, and only when this tool made that very commit and three context-blind sub-agents judged its remerge diff before the push (mechanical or not, the blast radius, security). A security finding undoes it. The operator is asked, before the merge, when it touches a declared sensitive path, raises the review level or is not mechanical, an unread verdict, and a file git left without conflict markers, counting as one; a resolution anyone else made ends the approval. Inside a conflicted file, a part of the PR's change the target already made shows in neither comparison, and only CI would catch it. Every gate a moved head owes (new review flags, a design check, the sensitive-path question) is re-read there, with one exception agreed on 2026-12-31: the operator's answer about a resolution in a sensitive file stands in for that file's own reopened whole-file thread, for that resolution only and until the file changes again; a failed re-check, or any other failing reason, removes the approval. An epic-integration PR merges only on the operator's answer. A story merges only once every story its epic plan puts before it has a delivery-log record, whatever the order of approval, unless the operator named the PR and accepted, on the up-front card, merging ahead of that very story (#290); a fact it cannot read is never a merge (a merge state GitHub has not computed yet is left to GitHub, which refuses a pinned merge it blocks). **The evaluator merges nothing**: it approves only the head it gated, over a last refresh that still shows it, and the verdict record names that head | a head pushed after review, or a base that gained commits the gated head does not contain, would merge code nobody gated; a base-only update is gated at its new head like any other, only its review carried forward on `facts.carry_forward` — a script fact proving the PR's own changes unchanged since a head this account approved (#255) | `prep_evaluator._merge_guard` (`merge_guard`, `--gated-head`) + `merge_route.derive_route` + `carry_forward.compare_change` (the narrow re-check's comparison) + `carry_forward.resolved_merges` / `remerge_diff` and `merge_route.asked_about` (#289) + `gh pr merge --match-head-commit` + `tests/test_prep_evaluator.py` / `tests/test_merge_route.py` / `tests/test_merger_run.py` / `tests/test_evaluator_routing.py` `MergeGuardTests`; `concurrency.waits_on` + `prep_evaluator._story_waits` (the epic's order) |
| No APPROVE while a `## Security review` entry is `open` — an unparsed line or a pass that did not complete counts as one — and only a person dismisses an entry, with a recorded reason: by a trusted `dismiss: <reason>` reply on the finding's own review thread (bound to it by the root's `Claim:` line), which a trusted account resolves, or by this account's `dismiss` decision reply on that thread recording the operator's consent-card answer (#169), re-read from the thread on every run (it counts on any PR, `security.entries[].thread.confirmed`); or, for a finding no thread can anchor or a thread accepted with no `dismiss` reply (resolved, or by an `accept` decision reply), on the evaluator's `Security` consent card, a dismissal citing no thread counting only on a trusted-author or own-account PR. A dismissal that does not count is `open` | a security flaw must block the merge until a person decides it, and the record is self-declared body text the model must not be able to clear on its own — so a thread-cited dismissal's reason comes from the thread, never from the body line alone (#145) | `parse.scan_security` + `review_threads.confirm_dismissals` → `facts.security` + evaluate-spine S4.5 / S4.6 / S5 + `tests/test_security_review_contract.py` / `tests/test_review_threads.py` |
| No APPROVE while a gating review thread is not `accepted` (resolved by a trusted account, or carrying this account's standing `accept` or `dismiss` decision reply — the operator's consent-card answer, #169 — its anchored hunk unchanged since, bar a design summary, whose hunk check never runs, #241; an unreviewed pipeline thread whose hunk moved is `superseded` and gets a successor), nor on a failed or partial thread read; the evaluator posts at the gated head and the resolver at a highlighted phase's review (#170, #257: its `highlight:<N>` thread gates APPROVE like any pipeline thread; a phase review that could not post one reports `HIGHLIGHT_UNPOSTED` instead, and that phase is then ungated by a highlight) — the design-only review the resolver posts on the final pass of a last build-check phase (`review_threads.py pause --design-only`, #206) is a phase review by definition, phase-stamped, with no highlight thread; otherwise the resolver only replies. A **design** thread (`design:<state-id>:<path>`, stamped ` · target <fingerprint>` — one per state with a difference from the approved design record that the build check's comparison reports and no explanation covers, #206, #241; states whose sites resolve to one anchor share one **design group**, stamped ` · group design`) clears once `accepted` (a trusted resolution, or this account's standing `accept` decision reply), like any other thread, while its anchored hunk is unchanged [user decision 2026-12-03, #270]; with a fix the comparison reads as a match (retired `design-matched`); or with a departure the resolver declares under `## Design departures` that the next check classifies explained (retired `design-explained`, the difference moving to the summary, #241). The decision-reply set is unchanged (`review_threads.design_clearance` marks the design threads). A **design summary** (#241: one per target, keyed `design-departure:<id>` per explanation — a trusted `## Design departures` entry, a plan's agreed UI deviation, a trusted `## Decided deviations` entry — stamped ` · target <fingerprint>` and ` · summary <12 hex>`) lists the differences the departure classification explained and the script's coverage rule allowed (a departure only its own state and aspect), and an `accepted` one clears every difference it lists (`threads[].design.summary`); its hunk check never runs, since its subject is the explanations its hash pins, not code; on a settled run (every recorded state covered, and either no difference at all or the classification read for every difference with nothing untrusted dropped) a changed hash re-cuts it into an unreviewed successor, replacing even an `accepted` one, and no explained difference retires it `summary-emptied`; any other run leaves it as it is. A batched thread of routine out-of-plan files (#163), a sensitive group (one thread per declared pattern for the files whose only signal is a sensitive match) and a thread carrying a test that rides its subject's thread (#181) are `accepted` only while every file they name is unchanged. An **advisory** batch — stamped ` · advisory` by the script because every member's triage kind was `test` or `fixture` when it was cut, never inferred at read time — does not gate while `unreviewed` or `superseded`; a `changes-requested` one still soft-rejects (#181). A thread a trusted pipeline successor replaced (`replaced`: it is `superseded`, or a batch, a sensitive or design group, or a design summary — an `accepted` summary included, #241 — no trusted human commented or decided on after its successor's root) gates nothing: that successor carries every member still in its target set, and each member it dropped gets its own gating thread; a trusted human comment written after the successor still gates. A thread a trusted review stamp retired (`retired`, #206: the stamp's ` · retires F<n>,…` names it — `design-matched`, `design-explained`, `summary-emptied` (#241), `batch-emptied`, `group-emptied`, `path-left-diff` — and only this account's or a resolution-grade author's stamp counts — on a design thread or summary, which only the script decides is no longer needed, only this account's) gates nothing until a trusted human comment or decision reply on it postdates that review, and is never matched or superseded again, so a signal that returns posts a fresh gating thread | the operator often authored the PR and cannot approve it on GitHub, so a resolved thread is the record that a person looked at the flagged code; one posted mid-flight would go stale as later rounds move the code (#145), until #169's rule 7 superseded an unreviewed pipeline thread whose hunk moved, which lets a phase review post its threads mid-flight (#170). Batching routine files keeps every file acknowledged by a person without one thread per file, and the successor rule lets a batch's membership change without discarding that acknowledgement or leaving a file uncovered (#163). The advisory exception narrows that by the operator's choice (2026-10-30, #181) to cut test churn from the gate: the accepted cost is that a wrong `test` or `fixture` verdict can let a file merge unacknowledged; one `fallout` member keeps a batch gating, and the field is script-written so a reader never infers it from kinds that are not durable, computed afresh on every cut, a stale advisory stamp re-cut on a run with a readable triage, and a phase review cutting no batch (#218). A decision reply widens the #145 rule by the operator's choice, to remove the trip to GitHub: it is as trustworthy as the evaluator's `Security` consent card and weaker than a resolution, because a model that misreads an answer could record a decision the operator didn't make, so it counts only from this account, only through the script-written stamp, and only while it is the thread's latest trusted comment (#169). Below `full` rigor fewer thread kinds post (`steps.thread_sources`: `medium` drops the blast-radius judgment's sites, `light` keeps only security findings and design differences, and a sensitive-path match runs on `full` rules); `design` is in the sources at every level [user decision 2026-11-14, #206], since a comparison whose threads dropped would check nothing; the gate on the threads that post is unchanged at every level (#198). A design thread once cleared more narrowly than a resolution, on the reasoning that the record, not a person's glance, is what the build must match (#206). #270 retires that rule [user decision 2026-12-03, #270]: the operator chose the design and is the one who judges a build that differs from it, so their accept — recorded on each thread by this account's decision reply, which counts only from this account (#169) — clears it as it clears any other thread, and the design record stays as approved. #241's reason still governs an **explained** departure: the record is the intent the operator agreed before planning, and a departure the build session declared with a reason found after the design (the plan's grounding, a review finding, an edge case), which a context-blind classifier — never the build's author, and never the comparison, which sees no departure — ties to the difference and the script's per-difference coverage rule allows, clears by the operator's one approval of the summary that lists it, rather than by a designer revise and a planner revise; the summary's hash keeps that approval tied to exactly the explanations it saw, its hunk exemption keeps a moved anchor from discarding it, the settled-run rule keeps a failed step or an untrusted body from dropping it [user decision 2026-11-24, PR #242's `## Plan override`], and every unread or untrusted input reads unexplained. An **unexplained** difference gates until it is fixed, explained or accepted (#270). A retirement is stamped rather than recomputed per run so that the phase review's count, the review walk and the gate read one fact [user decision 2026-11-14, "Stamp all retirements"]; trusting the stamp grants no new power, since an account that may write it may resolve the thread — and on a design thread or summary only this account's stamp counts, since a design retirement records a comparison's verdict (`design-matched`, `design-explained`, `summary-emptied`), which only the script's own run establishes [user decision 2026-12-03, #270] | `review_threads.read_threads` / `derive_state` / `flags` / `design_clearance` / `explain` / `classify_differences` → `facts.review_threads` + evaluator S4.6 + `gh_persist.py review-reply` + `tests/test_review_threads.py` / `tests/test_gh_persist.py` / `tests/test_prep_evaluator.py` / `tests/test_rigor.py` / `tests/test_parse.py` / `tests/test_review_threads_contract.py` |
| The pipeline never resolves or unresolves a review thread, by any route; `gh_persist.py` offers no such op | a reader counts this account's resolution as a human's only because the pipeline never makes one — if it could, a resolution would prove nothing (#145) | no op in `gh_persist.py` + `tests/test_review_threads_contract.py` (validator 8: the mutation's name nowhere under `skills/` or `scripts/`) |
| A sensitive-path match, a change to the declaration itself, a change to the rigor block (`<!-- ctrl-freaq-rigor -->`, #198), a change to the `<!-- ui-prototype -->` block (#241), or a failed or unparsed read of the declaration forces the evaluator's S7 to `ask` whatever the PR type's merge policy; it is never a decision code | the paths a consuming repo names are the ones an unattended merge must not touch, and a PR must not be able to lift the gate by editing its own declaration, nor lower its own rigor unseen, nor loosen unseen the fidelity level or the reading prose its own build is design-checked by (the check still reads the head's block: the operator seeing the change at the merge is the whole mitigation, an accepted residual) | `sensitive_paths.assess`, wrapped by `prep_evaluator._sensitive_paths_fact` → `config.sensitive_paths.forced_ask` + `tests/test_sensitive_paths.py` / `tests/test_prep_evaluator.py` `SensitivePathsTests` |
| Only text an `OWNER` / `MEMBER` / `COLLABORATOR` author wrote counts as a pipeline marked comment (the plan, a plan part, a shipped-phase record, the research dossier, a question decision, a delivery-log entry, the health cache — #179, the plan the review tool's brief quotes included, #171, and the design record (`<!-- ux-design:v1 -->`, #202), and the design captures comment (`<!-- design-captures:v1 -->`, #237, whose untrusted copies are skipped silently, as `oq_tracker`'s and `board_history`'s are), and the evaluator's verdict record (`<!-- evaluator-verdict:v1 -->`, #255, counted only when this account wrote it and nobody has edited it since, its association a further check, another trusted account's skipped without a notice); an untrusted one is skipped and reported as `MARKER_UNTRUSTED`), reaches a review-loop record, round or tally, seeds a resumed review loop from PR comments or, for `facts.interrupted`, PR and issue-thread loop comments, counts as a review-thread comment or reply (a marked comment, which moves a thread's reference commit, or a `dismiss:` reply, which dismisses a security finding, only when its author is this account or holds `admin` / `maintain` / `write`; a decision reply, which accepts, dismisses or requests changes as the operator's consent-card answer, only when it is this account's, #169) or as a recorded security dismissal or, for the resolver's and evaluator's `facts.polish`, a recorded polish disposition (else only a PR this account opened does) or, for the review tool in phase mode, the phase-review context it prints (`prep_review.py` `pause`: review bodies `read_threads` marked, so this account's or a resolution-grade author's, #172), or, for the review tool's brief, a thread root's title and labelled parts, **The change** to **Not checked** (legacy **What to decide** and **For users** still read; `prep_review.template_parts`: a pipeline root `read_threads` counted, #181), or, for its design item, a root's captures line and difference (`prep_review.item_captures`: the same counted root, #237), or has the merger record or close the story it delivers, close a slice or file a finding (`merge_route.py post-merge` `trusted`: this account's PR or a trusted author's, #287, #290); a thread resolution, which carries no association, counts only when the resolving account's repo permission is `admin` / `maintain` / `write`, or with no lookup when it is this account's; an unknown association or permission is untrusted (SEC-1, #139, #145). The prompts and playbook steps that walk an issue thread for its direction (the state-distiller, fitness audit, plan reviewer, issue reviewer, research validator and question-status reader prompts; planner S1 and revise, drafter revise R2, the resolver spine's `AMBIGUOUS` fallback, the planner and resolver routers' override rule, the slicer's cut, the researcher's broad, targeted and revise routes, and the requirements-gatherer's gather) read an untrusted marker-shaped comment as that author's ordinary text, never as a plan, a recorded decision or a locked direction (#186) | any GitHub user can comment on a public PR or edit their own PR's body, the report's recurring classes become standing reviewer guidance, and a forged settle or dismiss would skip the operator | `pipelib.trust.TRUSTED_ASSOCIATIONS` (re-exported as `review_report.TRUSTED_ASSOCIATIONS`), shared by `review-report`, `prep_setup.py --repo`, the marked-comment readers (`pipelib.trust.is_trusted_comment` / `partition_trusted` in `gh_gather`, `gh_pr_gather`, `plan_parts`, `plan_shipped`, `delivery_log`, `board_history`, `design_record.read_record`, `review_threads.landed_captures` (#237) and the direct scans in `prep_evaluator` / `prep_planner` / `prep_coordinator` / `prep_review.py` `plan`), `prep_resolver` `facts.resume` / `facts.interrupted` / `facts.polish.dispositions_trusted`, `prep_evaluator` `facts.security.dismissals_trusted` / `facts.polish.dispositions_trusted` and `review_threads.read_threads` (the three preps — `prep_evaluator`, `prep_resolver` and `prep_review.py` — with `pipelib.trust.TRUSTED_PERMISSIONS` for resolutions) + `tests/test_review_threads.py` / `tests/test_review_report.py` / `tests/test_prep_setup.py` `PrepSetupReviewHistoryTestCase` / `tests/test_prep_resolver.py` / `tests/test_prep_evaluator.py` / `tests/test_prep_review.py` (`CaptureTests`, #237) / `tests/test_polish_ledger_contract.py` / `tests/test_gh_gather.py` `UntrustedMarkerTests` / `tests/test_plan_parts.py` `UntrustedPartTests` / `tests/test_design_record.py` / `tests/test_subagent_prompts.py` `ThreadMarkerTrustTests` and the thread-walk tests in `tests/test_planner_routing.py` / `tests/test_drafter_routing.py` / `tests/test_resolver_routing.py` / `tests/test_slicer_routing.py` / `tests/test_researcher_routing.py` / `tests/test_requirements_gatherer_routing.py`, with `tests/test_question_sweep_routing.py` for the question-status reader |
| Blast-radius signals — the fact signals and the blast-radius judgment's `raise` alike — only raise the review level (one step in total, capped at `xhigh`; a line or file count sets nothing) and only add highlights, never remove one; a highlight never stops the session (#257) — its merge-gating `highlight` thread is the review it asks for, or, when the phase review could not post one, its `HIGHLIGHT_UNPOSTED` notice — and the context rule (under 65% of the auto-compact point) only ends sessions earlier. The rigor level (#198) sets which steps run — `light` reviews at a script-issued `low` and `medium` and `light` drop the judgment — and still no signal lowers a level or removes a highlight: a sensitive match puts the pass on `full` rules | a signal that could lower review or skip a highlight would let a risky change pass with less scrutiny than the plan declared | `blast_radius.build_assess` / `phase_review.build_context` + `parse.scan_blast_judgment` + `tests/test_parse.py` + `skills/resolver/references/phase-continuation.md` §2 / §4 + `tests/test_blast_radius.py` / `tests/test_phase_review.py` |
| Scripts never author prose; sub-agents never write to GitHub | role separation (§2) | review + tests |
| Scripts are stdlib-only Python spawning only `git`/`gh` (sole carve-out: `workspace.py`'s hook runner, §1) | excludes the BSD/GNU userland divergence class | review + dual-platform suite runs (§10) |
