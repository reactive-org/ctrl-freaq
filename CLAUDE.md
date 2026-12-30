# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

This is a **Claude Code plugin** (`ctrl-freaq`), not an application. There is no compiled
artifact and no package manager. The "source" is:

- **Skill prompts** — `skills/<name>/SKILL.md` (a thin router) plus `playbooks/` (one file per
  behaviorally distinct flow, read on demand) and `references/` (judgment sub-agent prompts +
  contract renderings).
- **Stdlib-only Python scripts** — `scripts/*.py`: the four GitHub/git executors (`gh_gather.py`,
  `gh_pr_gather.py`, `gh_persist.py`, `config_block.py`), `gitattributes.py` (setup's `.gitattributes`
  `linguist-generated` block, #181), `carry_forward.py` (the evaluator's `<!-- evaluator-verdict:v1 -->` verdict
  record and `facts.carry_forward`, the base-only-update fact; its `render` CLI writes the record's bytes, and
  `prep_evaluator.py` composes its core, #255), `workspace.py` (worktree mechanics:
  ensure/attach/remove/sync/sync-base/gc/lint/tree-state — `sync-base` the evaluator's merge of a moved base into a PR
  branch, #255 — plus the derived-default-branch helper) and `branching.py` (branch
  naming / type detection / prior-PR rows / linked branches — import-only), `parse.py` (DoD /
  open-question-links / phases / review levels / the security record / the design comparison, the design departures and the departure classification, plus the `security-coverage` check), the seventeen `prep_*.py`
  state-assembly scripts (including `prep_workspace_open.py` / `prep_workspace_close.py`, whose
  prep IS the tool's action, and `prep_coordinator.py`, which composes their pure cores;
  `prep_review_report.py`, whose prep is the action too; `scripts/prep_designer.py`, the designer
  stage's, #204; and `prep_merger.py`, which locks the target branch and builds the merger's queue, #287), `merge_route.py`
  (the merger's per-PR script, called once per step: `check` answers one queued PR's next step or outcome over
  `prep_evaluator.assemble_facts`, `update` brings a moved base in, `post-merge` lists what a merged PR owes, `release`
  gives the lock back, #287), `merger_lock.py` (one merger per target branch, a lock file outside the clone —
  import-only, #287), `scripts/design_record.py` (the `<!-- ux-design:v1 -->` design record's and the
  `<!-- ui-prototype -->` block's one read model, with its `check` / `stage` / `page` CLI (`page`, #279: the
  designer's approval page from a staged record, through `compare_page.py`) — composed by the
  designer, planner, resolver, evaluator, review and setup preps, #202, #206 — plus the block's
  `Existing prototypes:` declaration read and the tracked files it lists, `read_declaration` /
  `list_existing` / `existing_fact`, which the designer prep reports as `facts.existing`, #227, and the
  block's required `**Fidelity:**` line, `read_fidelity` / `block_fidelity` into `facts.design.fidelity`, and the
  plan's agreed UI deviations, `ui_deviations`, #241), the `oq_tracker.py`, `doc_catalogue.py` and `story_set.py` helpers the preps compose
  (the open-question tracker search and the open-question gate the resolver and coordinator share;
  the consuming repo's declared grounding docs — plus `doc_catalogue.py check`, the write-side
  catalogue check every catalogue writer runs; an epic's two-tier story set), `plan_parts.py`
  (one plan, three comments: the planner's `split`, every reader's assembly), `plan_shipped.py`
  (the legacy shipped-phase records' read model + the planner's fold-back `check`), `review_report.py`
  (the review-loop record read across a repo's PRs — the `review-report` tool's import-only core, which
  `prep_setup.py --repo` also composes for #99's recurring-class proposals), `sensitive_paths.py` (the sensitive-path declaration and its one
  matcher — import-only), `compare_page.py` (the design pages: the review walk's one page for every design finding, each item's two
  captures side by side, #237, #270, and the designer's approval page, one section per agreed state with its capture, #279 — filled from `scripts/templates/` in one substitution pass; import-only, composed by `prep_review.py` and by `scripts/design_record.py`'s `page`), `rigor.py` (the rigor level `full` / `medium` / `light` and its step table,
  `facts.rigor` — import-only, composed by the planner, resolver, evaluator and coordinator preps, #198), `review_guidance.py` (the consuming repo's owner-written
  `<!-- issue-resolver-review-guidance -->` block, its reviewer flags neutralised — composed by
  `prep_resolver.py` for the reviewer's `<context>` and by `prep_setup.py`), `blast_radius.py` (the review level per loop pass — the resolver's, and the evaluator's S4.6 signals), `phase_review.py` (the resolver's context-usage rule and its phase-end line's per-file links, #155), `ci_rollup.py` (the shared CI check-rollup classifier, `classify` / `classify_entry` — import-only, composed by `prep_evaluator.py` and `ci_failures.py`, so the evaluator and the resolver cannot disagree about a rollup, #283), `ci_failures.py` (the resolver's CI step's facts, `skills/resolver/references/ci-watch.md`: `status` — whether checks registered on the pushed head, how they ended and each failing check's result on the base tip, `presence` telling "no CI" from "not registered yet" — `logs`, the failed jobs' logs fetched into the scratch dir and reported by path, never inline, and `route`, the CI diagnosis verdict turned into one route per failing check; always `ok`, called mid-session, #283), `review_threads.py` (the PR's review threads: the read the three preps compose — the evaluator's, the resolver's and `prep_review.py`'s — the evaluator's `flags`, the resolver's phase-review `pause`, #170, with the waiting count it leaves in its `--scratch` dir as `waiting.json` for the board mod, #272, its highlight threads and `phase_changes`, #257, and the thread-cited security dismissal check, #145), `concurrency.py` (an epic plan's concurrency declaration read into per-story gates — import-only, composed by `prep_coordinator.py`), `board_history.py` (the board's `history` fact: one batched `gh api graphql` read per coordinator prep and the pure builders that order its points, the `workspace-opened` point read from the branch's local reflog, and the scratch-dir `history-cache.json` that serves closed stories' lines so a repeat prep queries only open stories and their PRs, read back only when the current user owns the file and its directory and every point's `source` is in the closed `SOURCES` set and its `at` in GitHub's shape (SEC-1 on PR #175: the scratch dir is a fixed `/tmp` path) — import-only, composed by `prep_coordinator.py`, #156, #157), `board_feed.py` (what a prep writes for the board mod: the feed file name and its `BOARD_FEED_UNWRITTEN` notice, the per-issue phase detail file and plan text under `<scratch>/phases/`, and the issue-body fact the orientation paragraph hashes — import-only, one copy composed by `prep_coordinator.py` and `prep_resolver.py`, #272), and `scripts/pipelib/` (envelope, the atomic text-file write both `write_envelope` and `board_history.save_cache` go through (#183), spill, decision codes, platform limits, hashing, the locked-down subprocess
  runner, the hook runner, the thread read-back, and `trust` — the one `OWNER` / `MEMBER` / `COLLABORATOR`
  author rule shared by the loop-comment readers, the resolver's resume seed and the security-dismissal
  check, #139, by every reader of a pipeline marked comment — plan, plan part, shipped-phase record,
  dossier, question decision, delivery log, health cache — through `is_trusted_comment` /
  `partition_trusted`, an untrusted one skipped and, where a prep reports it, a `MARKER_UNTRUSTED`
  notice (`oq_tracker` and `board_history` skip silently), #179, and the
  `admin` / `maintain` / `write` permission rule for a review-thread resolution, #145).
- **An optional read-only board mod** — `hooks/` (`hooks.json`, `pipeline-board.ts`, the pure
  `board-model.ts` and `metro-wave.ts`, `pipeline-board.test.ts`, `metro-wave.test.ts`, `fixtures/`;
  #116, #156, #157, #272): a TypeScript Claude Code hooks module that reads the coordinator prep's
  `<scratch>/envelope.json` after each prep call and draws two surfaces and a status line. The
  `ctrl-freaq-overview` pane is the #116 text board on every surface and style; under each issue's row
  it lists that issue's plan phases from the detail file its `phase_view` names, read again on a feed
  read only when its hash moves and drawn only when its bytes match that hash (#215), with the first unshipped phase expanded — headed `Active phase` at `resolving`, else
  `Next phase` — and, while that phase is active, a generated paragraph cached in `$.store` under
  `phase:<repo>#<target>:<issue>` per prompt version, plan version and phase, pruned with the board log at terminal (an
  epic story not at `resolving` draws one counts line, a closed story nothing). The
  `ctrl-freaq-board` band above the chat input draws Metro Wave on Desktop, with the `boardStyle`
  setting at its default `metro`: one interactive `Svg` of every story's `history` on a time axis,
  animated with SMIL from a frame frozen per prep run (a moving now-line with its one date, a marker on
  each in-flight line, new work growing in; long idle stretches compressed and marked; lanes divided by
  a hairline, a `<title>` on every run and a top-right hover legend, none costing a row, #180), beside a
  column of keyed line labels whose hover cards share each line's hover scope with its overview row.
  Each pipeline stage session's start is recorded as a `sighting:` key in `$.store` (a `skill.prompt`
  hook that passes the skill's text through unchanged), and the band starts that stage's segment
  there. A sighting is pruned after `SIGHTING_TTL_DAYS` (90) at session start, while the history cache
  keeps closed stories' lines with no expiry, so an older stage start draws as a wait. The terminal's band, `boardStyle: text`, a null `history` and a drawing over the `Svg` source
  limit draw a one-line summary there; VS Code and mobile have no band. `/ctrl-freaq-overview` and
  `/ctrl-freaq-board` show and hide each. In a resolver session (#272) the same pane draws one issue's
  resolver layout from the resolver prep's own `<scratch>/envelope.json`: a `#<N> <title> · rigor <level>`
  header, the PR line, the orientation paragraph, a `Now: phase <K> of <M> · round <r>` line, the phase list
  drawn as the coordinator's (or the epic, comment-only, gated or no-`## Phases` route's lines), and a line per
  shipped phase whose phase review left threads waiting, with its `/ctrl-freaq:review #<N> --phase <P>` command
  and folder; the status line reads `#<N> · phase <K>/<M> · round <r>`, and the band draws only its one-line
  summary. It re-reads after each `prep_resolver.py`, `phase_review.py context` and `review_threads.py pause` run:
  the context ledger beside the feed counts only after this session's first context run (prep runs before it,
  so until then the ledger is the last session's), an `end` reading marks its phase shipped, and a phase's
  `pause-<P>/waiting.json` overrides the feed's `phase_waiting` count only after this session saw that phase's
  `pause` run since the last full prep that counted it, and only when the file carries a count. The pane shows the last feed read, coordinator or resolver. Only text whose SHA-256 matches the
  feed's `body_sha256` or the detail file's `plan_sha256` reaches the model, for either feed; the ledger and
  waiting files are shape-guarded and drawn as numbers only. A resolver-only board keeps no `board:` log, so its
  orientation and phase-paragraph entries carry `at` and are pruned at session start after `CACHE_TTL_DAYS` (90).
  It is presentational only — no skill or script reads its state, and it never sources a stage or a gate.
- **An offline test harness** — `tests/` (stdlib `unittest`, a fixture-replaying `gh` shim, a git
  sandbox); `python3 tests/run.py` is the one command.
- **Shared contracts** — `skills/_shared/*.md`.
- **Plugin manifests** — `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`.
- **The design docs** — `docs/prd.md` (what/why), `docs/architecture.md` (how; §12 is the
  non-deviable invariant registry), `docs/implementation.md` (the v1→v2 migration), and
  `docs/specs/` (the frozen v1 behavior specs + the parity records).

Editing this repo means editing prompts and Python. The README is the user-facing overview; this
file is for someone *modifying the plugin*.

Runtime dependencies: `python3` (≥ 3.9, **stdlib only** — no third-party packages, no venv, no pip
step), `git` (≥ 2.38), and `gh` (≥ 2.40, authenticated — `gh auth status`; `--attach` needs ≥ 2.99
and is gated). Nothing else for the skills and scripts, which stay stdlib-only. The optional board
mod needs Claude Code ≥ 2.1.308 to run and to test (the Desktop band above the chat input); no skill or script depends on it. Its
state outside GitHub — its `$.store` stage log, orientation cache, phase-paragraph cache and stage-session sightings, the
coordinator prep's `<scratch>/envelope.json` feed, `<scratch>/history-cache.json` and the per-issue
phase files in `<scratch>/phases/` (#215), and the resolver prep's `<scratch>/envelope.json` feed and
`<scratch>/phases/` files, the resolver's context ledger `<scratch>/context-usage.jsonl` and each phase review's
`<scratch>/pause-<N>/waiting.json` as the board reads them (#272) — is presentational only. Scripts
are executables (`#!/usr/bin/env python3`) invoked by absolute path via
`${CLAUDE_PLUGIN_ROOT}/scripts/...`.

## Commands

There is no build step. Validation is the offline suite plus a set of prompt-side greps
(prose has no compiler — the greps are the compiler), and the Claude Code CLI's own checks for the
board mod:

```bash
python3 -m compileall -q scripts/                       # every script parses
python3 tests/run.py                                    # the whole offline suite, parallel; must exit 0
python3 tests/run.py -j 1                               # the same suite, serial (default -j: CPU count)
python3 -m json.tool .claude-plugin/plugin.json         # manifests parse
python3 -m json.tool .claude-plugin/marketplace.json
claude plugin validate .                                # manifests + the board mod's hooks module
claude plugin test .                                    # the board mod's hooks/*.test.ts

# One skill's gates, or one script's behavior, without the full suite:
python3 -m unittest tests.test_resolver_routing tests.test_v1_retirement
```

The suite must pass on **both macOS and Linux** (architecture.md §9.6); the container invocation is
documented in `tests/README.md`. Live behavior is exercised by the parity scenarios in
`docs/specs/parity/<skill>.md` against the sandbox repo recorded in `tests/SANDBOX.md` — never by
an offline test, which is hermetic (no network, no live repo).

CI (`.github/workflows/ci.yml`) runs the mechanical part on every PR and push to `main`: compileall,
the two manifest parses, validator 6, and the suite on Linux and macOS; its `plugin` job installs a
pinned Claude Code CLI and runs `claude plugin validate .` and `claude plugin test .` over the board
mod. Validators 1, 3, 4 and 5
stay manual — the census needs a baseline, 3 and 4 hit descriptive prose (their fence-scoped
routing tests run in the suite), and 5 needs judgment.

The prompt-side validators are listed under "Validators" at the end of this file. Run them after
any prompt edit; they are cheap and they are the only regression net prose has.

## Architecture

### Eighteen skills: seven pipeline stages, eleven standalone tools

```
draft ──▶ research ──▶ slice ──▶ design ──▶ plan ──▶ resolve ──▶ evaluate
```

The **pipeline stages** are `drafter`, `researcher`, `slicer`, `designer`, `planner`, `resolver`, `evaluator`; the
**standalone tools** are `setup`, `question-sweep`, `question-resolver`, `doc-reviewer`,
`requirements-gatherer`, `workspace-open`, `workspace-close`, `coordinator`, `review-report`, `review`, `merger` ([prd.md §2](docs/prd.md)).
`review-report` (#98) is read-only: one prep call reads a repo's PRs and reports how the review loop
behaved, from the record [`skills/_shared/review-loop-record.md`](skills/_shared/review-loop-record.md)
defines. `review` (#171) runs in an issue's worktree and walks the operator through the PR's review
threads still waiting on a person, one at a time, after a linked orientation and agenda (#245): each item a titled heading,
the poster's own labelled parts (**The change**, **Why it's flagged**, **Decide**, **Impact**, **Checked**, **Not checked**) and links first — the thread, and its change in the Files
view, line-anchored where the thread's lines are in the diff — then its script-cut excerpt, rendered by the script as
labelled code blocks in the file's language, Before and After for changed code, each linked to its change, which the
walk prints as they stand (#277) (`scripts/prep_review.py` reads and orders them and builds both links, an advisory batch after every gating item; it
takes each item's parts verbatim from a pipeline root's thread template (`template_parts`), #181 — an older root carries **What to decide** and, before #245, **For users**, both still read — and shows every
file a batch, a sensitive group or a file with its riders covers, one link each; for a design item, #237, it reads both captures from
the counted root's captures line, stages them — an uploaded one through `design_record.fetch_capture`'s allowlist, a
repo path from the checkout, a local path never — and writes one page for every design finding, each side by side with Flip and Overlay controls, through
the import-only `scripts/compare_page.py`, reported as `design_page` with each item's `on_page`, #270). The walk opens
that page once in the host's browser pane or names it, and answers every finding on it with one `Design page` consent
card, **Build approved** or **Changes required** (its `Notes cover` cards pick the findings the notes cover); a design
item the page does not show keeps its own `Thread` card. Its writes are
card answers only: each card answer at once as a decision reply per thread (`gh_persist.py review-reply --decision`), a **File as
follow-up** answer's issue through the drafter proxy, and — on a design item or any item of the build-check phase's
`--phase` walk — a reusable UX convention the operator states, filed on its `Convention` consent card as the ui-design doc
follow-up (#257, `playbooks/review-flow.md` §2a); it never resolves a thread, and ends with a plain summary.
`merger` (#287) runs from the project root and merges approved PRs into the default branch from a queue: its prep locks
the branch and reads each PR's verdict record, one up-front card shows the order, and then `merge_route.py` answers
each PR's next step, so the prompt never chooses one. A PR it cannot act on is passed over with its approval kept;
one whose approval no longer holds has its record voided, with the reason posted on the PR.
`--phase <P>` (#172) scopes it to one resolver phase review: the threads whose root stamp carries that phase (a
`highlight:<P>` thread wherever posted, #257), with that review's body as context, and a summary that points a change
request at the resolver's next pass, whose changes round reads it. Its prep accepts a checkout at or ahead of the PR
head (#257: it runs beside a resolver still building and pushing) and still judges at the PR head.
The two workspace tools are the
v3 operator-owned lifecycle: the operator runs `workspace-open <issue>` between planning and
resolving (linked branch + worktree + setup hooks), **starts the resolver and evaluator sessions
inside that worktree** (their preps assert the checkout — `WORKSPACE_MISMATCH` on the wrong one —
and re-run the setup hooks each entry), and releases it with `workspace-close` after the merge
(the evaluator's terminal handoff hands the exact command; nothing removes a worktree
automatically).

The **`coordinator`** (#83) drives that whole sequence from one session, from the project root: its
`prep_coordinator.py` derives the issue's `stage` (a closed set — `derive_stage` is a pure function,
so the offline suite pins every row) from GitHub state and the local worktree list, never from a
session's note, and names the next command and the absolute folder it runs in. It starts each stage
in its **own fresh session** in that folder, only on the operator's word in its own chat (a host
rule: a session start is refused on a turn another session's event started, so every start is the
operator's click); where the host has no session-start tool it prints the command and folder
instead. A resolver's `highlight:` milestone update (#257: it highlighted a phase and kept building) and a **Review
with Claude** answer on an evaluator's `Threads` card, which sends a `review requested:` update, each become the same
one-click start for a review session (#172) in `routes.review`, that stage's worktree: the standalone review tool,
never a stage, so `STAGES` and `derive_stage` are unchanged. A highlight's button is non-blocking — the resolver never
waits for it, each update gets its own and none is held (`review owed:` retired with the Review card), and when the
resolver ends with the resolver its next step again, that restart's button carries every highlight review of the issue
not yet started, never advising the operator to hold the resolver for one (coordinate-spine §4) — while the
evaluator's review runs beside its waiting card and holds that issue's next stage. Either counts for the close guard
and the archive point, and gets its own brief (`stage-brief.md` "The review brief"). A ready PR into the default branch whose verdict record approves it
(`unit.pr.approved` / `epic.integration.approved`, through `carry_forward.approved_record`, #287) stays at `pr-ready` with the merger
as its `next`, from the project root (`routes.merger`): no stage either, with its own brief, and nothing starts for that issue while it runs. A planner handoff that names `/ctrl-freaq:designer` is a re-route the
relay carries, like the researcher's: the coordinator starts the designer in `routes.designer` (#205) — the
unit's own worktree when one is open, else the project root, never the epic worktree. When the
`<!-- ui-prototype -->` block puts the prototype on the issue's branch, the planner's handoff names
`workspace-open <N> --design` first, and the coordinator runs that open as part of the designer go-ahead;
`STAGES` is unchanged. It opens, syncs and closes worktrees by composing the workspace tools' pure cores
(`prep_workspace_open.build_open` / `prep_workspace_close.build_close` / `workspace.py sync --work`)
as routine steps with no consent card of their own, each announced in one line: an open and the
epic sync run on the operator's click of the stage go-ahead that names them, a close as a routine
announced step, and the cores' own safety cards (`BRANCH_IN_USE`; dirty, unpushed or diverged state;
`cwd_inside_target`) still render (#113). The cores act immediately, so state derivation never calls
them. Everything that waits on the operator is a card or a one-click button, never only running
output, and each stage relays its human-readable summaries (the planner's draft digest, planner and resolver `## Plan summary`,
the resolver's Polish digest, with finalisation's announcement in a milestone update when no card renders, and `## Session summary`, the evaluator's verdict and merge plan) into
the coordinator's chat verbatim (#113); the operator's comment there on a draft plan is forwarded word for word
to the planner session (#304). For an epic, every `epic.stories[]` entry carries its own
`stage` and `next` (#111) plus its concurrency gates (`set` and `start` / `build` / `merge` edges, with the
reader's own result as `epic.concurrency`, read through `scripts/concurrency.py` from the epic plan's
declaration); the epic sits at the `stories` stage,
which replaced single-story focus (#115), while the coordinator drives several in-flight stories at
once, merges serial, and starts the evaluator on a ready story PR whose base moved, which brings the base in
itself (#255). After a unit's worktree closes
it offers, as a one-click button where the host has an archive tool, to archive that unit's stage
sessions, at a point where the host's cascading archive loses no history an in-flight unit needs
(#115). A run's first open of a work worktree points the operator at the workspace-trust guidance
(#114). The read-only board mod (#116) draws `<scratch>/envelope.json`, a best-effort copy of each
envelope `prep_coordinator.py` emits (a failed write is the `BOARD_FEED_UNWRITTEN` notice). Every
`epic.stories[]` entry and `unit` of a target that is not refused carry `history`, and the epic
`integration_history` (#156): timed
points from one `gh api graphql` read per prep (`scripts/board_history.py`), `null` with
`BOARD_HISTORY_UNAVAILABLE` when the read fails, `BOARD_HISTORY_TRUNCATED` when a drawn line runs
past a page; the mod draws them as an animated Metro Wave in the `ctrl-freaq-board` band on Desktop, or as a one-line summary under `boardStyle: text`, beside its `ctrl-freaq-overview` text pane (#157). Every
`epic.stories[]` entry and `unit` also carry `phase_view` (#215): the path, hash and counts
(`total` / `shipped` / `next_phase`) of the issue's per-phase detail file `<scratch>/phases/<N>.json`
(each phase's status from the closed `PHASE_STATUSES` set `shipped` / `next` / `pending`, its commit or
annotation, DoD texts and after-it value, all decided by the prep), `null` with no readable `## Phases`,
a failed write or an unreadable issue body, for a closed issue with no PR the pipeline continues or
merged, and on every closed, decision-gated or refused story entry; the overview pane draws them. A stage's relayed `## Handoff` that disagrees with the derived stage is
a card; the relay carries re-routes that leave no GitHub trace (resolver → planner, planner →
researcher/slicer/designer). The pipeline skills stay unaware of it: everything a stage must do differently
lives in the brief it is started with (`skills/coordinator/references/stage-brief.md`) and in
`asking-the-user.md`'s "Relayed cards".

**That is the conceptual order, not the handoff topology:** the drafter forwards to the
**planner**, and `research` is a conditional detour off `plan` — the planner re-routes to the
researcher only when the issue has no dossier and the plan turns on external truth with genuine
currency risk, and the researcher hands **back to the planner**, which ingests the dossier (a
declined research run hands back too, with `research: ✗`). The planner also re-routes **backward to
the slicer** when its seam gate finds a standard issue epic-shaped (most seams outside the issue's
DoD): it aborts with a lean seam-analysis comment and the slicer promotes #N into an Epic in place and
cuts its stories (`skills/planner/references/seam-dispositions.md`). That arm pointed at the drafter
until #16 moved decomposition to the slicer at both altitudes; before v2 it was the drafter's, and the
S15 parity record's Scenario 4(b) preserves that older topology.

`design` is the **third** conditional detour off `plan` (#205): for an issue with a user-facing surface, no
approved design record and no plan, the planner asks on a consent card before drafting whether to detour to
the **designer** (`skills/planner/references/design-detour.md`); on yes its handoff names
`/ctrl-freaq:designer #<N>`, and the designer agrees the interface with the operator on a working prototype —
or, when the block declares where the repo's existing prototypes live, adopts the one the session matches to the
issue from its prep's list (`--adopt`, the `adopt` route, #227) — records the approved target as a `<!-- ux-design:v1 -->` record on the issue
([`skills/_shared/design-record.md`](skills/_shared/design-record.md)), and hands **back to the planner**,
whose `## UI decisions` cite it as the design target. The record is the intent agreed before planning
(#241): each state line is the agreement, its capture illustrating it to the fidelity the repo's
`<!-- ui-prototype -->` block declares (`state-text` / `arrangement` / `capture`, no default). The build is
checked against it at that fidelity at the plan's build-check phase and at the evaluator; a departure the build
session declares with its reason is explained and joins one summary thread the operator approves once, and any
other difference gates as a design thread ([`skills/_shared/design-check.md`](skills/_shared/design-check.md)).

`slice` is the **second** conditional detour off `plan`, and the planner's seam gate picks between two
off-ramps on one criterion — the independence bar the seams clear. **Both land on the slicer** (#16):
it is one operation at two altitudes, so the gate picks the altitude, not the skill. Seams
*shippable*-independent (each wants its own branch and PR) → the slicer promotes #N to an Epic and cuts
**stories**; two or more milestones only *demonstrable*-independent (sharing one branch) → the gate
**recommends planning the issue multi-phase** and offers slicing beside it, for an operator who wants
each milestone tracked on the board as a **deliverable slice** carrying its own acceptance criteria —
the only things a slice buys over a phase. Either way it hands **back** to the planner, whose phases
then map onto the children via `sub-issue:` (or, when the slicer finds one milestone and files nothing —
its *no cut* exit — plan the issue multi-phase), and it is also operator-invocable directly. A slice is
a **milestone, not an increment**: one slice per increment re-files the plan's phase list as issues,
which is the over-slicing `slicing-method.md` §4.1 exists to stop. The off-ramps stay
asymmetric in what the planner posts: the promoting one leaves a lean seam-analysis comment (a promotion
argues from the seam inventory), the slice-in-place one posts **nothing** — that cut re-derives from the
repo's declared grounding docs, so a planner-authored proposal would be a competing, staler
decomposition. The stage/tool split is load-bearing, not cosmetic:

- A pipeline stage runs in **its own Claude Code session** and ends with a `## Handoff` — a
  cold-readable summary plus the copy-pasteable command that starts the next session. There is no
  shared runtime state; the handoff and the GitHub artifacts are the only bridge. Re-routes (e.g.
  resolver → planner when the plan didn't survive contact with the code) point the handoff at a
  *prior* stage but **never** cross the session boundary by calling the `Skill` tool —
  session-per-skill is the deliberate context-isolation choice, and the handoff's `Why:` line is
  the load-bearing carrier of *why* the regression happened. Only the operator-invoked
  `coordinator` may start a stage session, on the operator's word, each in its own fresh session
  (architecture.md §12; a stage never does) — and, on the operator's click, a review session (#172) or a merger session (#287),
  neither of them a stage.
- A standalone tool runs only on explicit invocation, is report-then-apply (nothing changes without
  the operator seeing the proposal), and ends with a **plain summary**, not a handoff. Tools that
  edit tracked files (`setup`, `question-sweep`, `doc-reviewer`) stage edits in a workspace and
  **offer** the landing (commit + push + PR) as one final gate; on decline they perform zero git
  actions and print the workspace path plus the ready-to-run commands ([prd.md §8.2](docs/prd.md)).
- The split also scopes the [prd.md §10](docs/prd.md) prompt-economy metric: "router + the one
  playbook ≤ half the v1 `SKILL.md` line count" is a **pipeline-stage** bar. The standalone tools
  are measured and recorded, never force-trimmed — the leanest v1 tools had no fat to cut and v2
  added the §8.2 landing gate, so a tool legitimately exceeds half (the S19 doc-reviewer ruling:
  record the metric, never trim a tool to hit it).

`skills/_shared/handoff-format.md` is the single source of truth for the handoff schema, the
omission rules, and the **closed-set state-marker vocabulary** (don't invent synonyms for
`open`/`closed`, `APPROVE`/`COMMENT`, `squash`/`merge`). Per-skill renderings live in each skill's
`references/handoff-renderings.md`; the schema lives only in `_shared`.

### One session = router + prep + one playbook

Every `SKILL.md` is a router with the same four sections, in order
([architecture.md §9](docs/architecture.md)):

1. **Prep** — the one prep-script invocation, plus the universal `needs_decision` rule (or an
   explicit no-prep note where a skill genuinely has nothing to gather — currently only
   `doc-reviewer`, where the operator names the doc).
2. **Route** — the visible `vector → playbooks/<file>` table and the override rule.
3. **Invariants** — the rules that hold for every route (single workspace, staged-body writes,
   gates only for genuine decisions, faithful reporting, handoff on clean exit).
4. **Handoff** (pipeline) or **Summary** (standalone tools).

The governing rule is **facts by script, meaning by model**. A step whose inputs and correct output
are fully defined — fetching, parsing, state derivation, ref selection, branch naming, hook
execution, writing — is a script. The model classifies, drafts, plans, reviews, and judges. If a
needed operation has no script, **extend a script**; never inline the operation in a prompt. There
is no intermediary agent between a skill and its scripts (v1's mechanical executor sub-agent, which
lived under `agents/`, was retired at S20 — its eight rules landed on the scripts and the router,
per [architecture.md §7](docs/architecture.md)'s mapping table).

- **The resolver's first review overlaps its pre-push tests** (#301,
  `skills/resolver/references/test-overlap.md`, a main-loop procedure). The §8 gate's static checks and selection
  block; the phase is committed; the selected command then runs in the background, owned by the main loop, while the
  first `code-review` and other read-only work run. The **join** takes the result before the first worktree edit, any
  other test run, the loop's end or S5.2's push. A no-background host and the Apple builder delegation keep the serial
  order. The outcome is the PR body's script-written `Test gate:` line.
- **The facts block.** `prep_<skill>.py` assembles the session's entire starting state in **one
  call** and emits it as the envelope payload ([prd.md §9.2](docs/prd.md)): repo, scratch dir, root
  SHA, target, the state `vector`, `suggested_playbook`, workspaces, pinned config, parsed DoD,
  native `blocked_by`, `attention`, `notices`. Preps compose the executor cores **in-process**
  (module imports, not a subprocess chain). Values the flow needs are **facts**, so playbooks
  consume them as data instead of re-deriving them.
- **The envelope** ([architecture.md §3](docs/architecture.md)). Every script emits exactly one
  JSON envelope on stdout. `status` is `ok` or `needs_decision`; `needs_decision` is a *valid
  outcome*, not an error — the router's single universal rule is to render `decision` as one
  `AskUserQuestion` card, its brief printed before it and its compact core in its question, and act on the answer. Exit `0` = envelope present, `2` = usage error, any
  other non-zero = hard failure (stderr carries it, no envelope). The **closed decision-code set**
  lives in §3 and spans scripts *and* judgment sub-agents (it supersedes v1's
  `subagent-decision-signal.md`); adding a code is a contract change — amend §3 and the router rule
  together. Non-blocking degradations ride in `notices` (e.g. `DEPS_UNSUPPORTED` when native issue
  dependencies are unavailable and prose links are the fallback).
- **Spill routing** (~25 KB). Any verbatim section (body, thread, marker comment, diff) is inline
  when small and written to the session scratch dir when large; each reports `*_bytes` +
  `*_mode: inline|path` (+ `*_path`). Diffs, line-comment sets and the coordinator and resolver preps'
  `target` body (the board mod reads it from disk) are always `path`. Threshold:
  `GH_PIPELINE_INLINE_THRESHOLD_BYTES` (legacy `GH_OPS_INLINE_THRESHOLD_BYTES` still honored).
  This is what keeps a 130 KB diff out of the session's context.
- **Judgment sub-agents** ([architecture.md §8](docs/architecture.md)) isolate reasoning that would
  otherwise pollute the main loop: the resolver's state-distiller (thread + plan *text*) and
  fitness audit (*code and docs* at a pinned ref), the planner's plan reviewer, the drafter's issue
  reviewer, the researcher's dossier validator, the test-selection sub-agent (the resolver's §8 gate and the
  evaluator; the resolver's §10.6 gate selects in the main conversation, #244; and, in its failing-tests mode, the
  resolver's CI step, mapping a failing CI check's tests to a local command, #283), the cold-read audit, the
  resolver's fix design (a fix round's seam re-derivation, before the edit, or a reproduced CI failure's routing —
  fix here or re-plan — run whatever `steps.fix_design` says, #283), the CI diagnosis (#283: each failing CI check's
  cause `pr` / `base` / `flaky` / `environment`, from the status payload, the log paths, the cumulative diff and the
  plan, read by `parse.scan_ci_diagnosis`; `ci_failures.py route`, never the model, decides what a cause does), the resolver's dismissal
  check (a fix round's serious dismissals, re-derived at head), the security review (a PR's cumulative
  diff, read for exploitable flaws by the resolver's finalisation and the evaluator's S4.5), the
  resolver's blast-radius judgment (a pass's diff, read for the blast radius the plan's review level did
  not account for), the evaluator's out-of-plan triage (#163: the out-of-plan files left after the exemptions,
  each `routine` or `consequential`), the design comparison (#206: the build's captured states judged
  against the approved design record's at the `<!-- ui-prototype -->` block's declared fidelity, given the
  block's prose verbatim, #241, by the resolver's build check and the evaluator), the departure classification
  (#241: each difference the comparison reported, `explained` or `unexplained` against the staged explanations —
  never the captures, plan or diff, and never the build's author), and the
  question-status reader. All are
  context-blind, receive **workspace paths and prep-staged files** (never refs), cannot call
  `AskUserQuestion` (they return a §3 decision code instead), and never write to GitHub.

### The scripts encode the cross-skill contract

- `gh_gather.py` — the fixed issue-fetch envelope: body + full thread + labels + marker-comment
  lookup in one round-trip, with spill routing. A marked comment counts only when a trusted author
  wrote it (`pipelib.trust`, #179); the rest are `marker_untrusted_count` and a `MARKER_UNTRUSTED`
  notice, so a stranger's comment is never the plan or a part of it. Surfaces GitHub's **native issue dependencies**
  (`blocked_by` / `blocking` + a `deps_available` flag) and the **native parent/sub-issue relation**
  (`parent` / `sub_issues` / `sub_issues_summary` + a `subissues_available` flag). Both are
  capability-gated and gate **independently** — one ladder descends per-relation, so a host serving
  one but not the other still yields the one it serves, and the emitted notice
  (`DEPS_UNSUPPORTED` / `SUBISSUES_UNSUPPORTED`) names which fallback applies: prose linking for
  dependencies, the legacy `## Stories` checklist for epic hierarchy.
- `gh_pr_gather.py` — the PR-fetch envelope, with optional `--with-diff` / `--with-line-comments`
  (always spilled to disk) and the PR's own `labels`.
- `gh_persist.py` — the single write path (`create` / `edit-body` / `edit-pr-body` / `edit-title` /
  `edit-pr-title` / `edit-labels` / `link` / `comment` / `edit-comment` / `close` / `reopen` /
  `create-pr` / `close-pr` / `review-post` / `review-reply`; `edit-body` is `gh issue edit` and rejects a PR number, which is why the PR-body write
  — and, for the same reason, the PR-title write — is its own op. `edit-title`/`edit-pr-title` are
  the only ops that retitle an **already-filed** issue/PR; they are bodyless, so a title-only change
  never restages a body, and without them the drafter's revise mode and the slicer's promotion
  silently dropped an operator-confirmed title change). Its leading size check is the
  **size gate**: the caller stages the verbatim body to its scratch dir and passes the
  *path*, so nothing re-serializes a body across the prompt boundary; an empty or missing file is
  an `EMPTY_BODY_FILE` decision and one over `pipelib.limits.BODY_CHAR_LIMIT` a `BODY_TOO_LONG`
  decision, both **before** any `gh` write (the #626/#627 empty-body race; #38's unpostable plan).
  The cap is measured in **characters** — `body_bytes` runs ahead of it on non-ASCII text, so a byte
  gate would false-refuse a legal body. Returns
  `body_bytes` + `body_sha256` and verifies the round-trip itself. `close` on a closed issue is a
  no-op (safe for a reentrant caller like `question-resolver`); marker replacement never leaves the
  issue markerless — `comment --delete-marker-id` posts the new comment **before** deleting the old,
  and `edit-comment` rewrites one in place by numeric REST id with no delete at all (a stable URL
  and GitHub's own edit history as the supersession record — the planner's revise uses it; the
  delete-and-repost path stays, since only it collapses a duplicate marker); native-dependency writes
  are capability-gated with a `DEPS_UNSUPPORTED` notice and a prose-link fallback, and
  `create --parent` — the native parent/sub-issue write that makes an epic's stories real
  sub-issues — with a `SUBISSUES_UNSUPPORTED` notice. A create carrying both relations descends a
  rung-per-relation ladder, safe because a failed `create` files nothing. The body ops and the
  issue/pr `comment` take a repeatable `--attach FILE[#alt]` (gh ≥ 2.99, 4.41.0). That is how a PR
  that changes what a user sees carries screenshots (`skills/resolver/references/pr-screenshots.md`).
  gh rewrites a body reference only when it names the file by the **exact** path passed, so the
  path must be absolute (a relative one is a usage error). Unlike
  the relations, an old gh is never retried without the flag, since the body would ship dangling
  local paths: exit 1, stderr `ATTACH_UNSUPPORTED:`. `edit-labels` classifies one failure the same way
  (#198): a missing label the call passed exits 1 with stderr `LABEL_MISSING: <label>`. A partial upload (non-zero exit, a GitHub URL printed)
  is a landed write with an `ATTACH_PARTIAL` notice, never a hard failure the caller would re-run
  into a duplicate. A body op reads the rewritten body back as `posted_body_path` (`<stem>.posted.md`),
  and the next restage starts from that file, not the local copy. This derives the rewritten body,
  it does not verify the write, so §12 holds. Every `--attach` write also reports `attachment_urls`
  (#237): one `{path, url, reason}` per attachment from that read-back, `comment` reading its posted
  comment back for this alone (no `posted_body_path`), so a caller knows which attachments landed
  under `ATTACH_PARTIAL`. gh's `--attach` limits live in `pipelib.limits` (`ATTACH_MAX`,
  `ATTACH_TYPES`, `ATTACH_IMAGE_TYPES`).
- `config_block.py` — deterministic marker-block `read`/`list`/`upsert`/`remove`; the single
  execution path for `setup`, and the block reader `workspace.py` composes in-process.
- `gitattributes.py` (#181) — `read`/`upsert` of one block in the consuming repo's root `.gitattributes`,
  fenced by `# ctrl-freaq:linguist-generated:begin` / `:end` and holding only `<pattern>
  linguist-generated` lines (any other body line is exit 2; a malformed fence is `MARKER_AMBIGUOUS`;
  lines outside the fence stay byte-identical, bar a line ending added to an unterminated last line). Setup's write path for its generated-path proposal,
  which lets GitHub collapse those diffs and the evaluator's `generated` exemption apply;
  `prep_setup.py` composes `build_read` and reports `facts.generated` (the block's lines and the tracked
  files whose head carries a generator's marker, `GENERATED_SCAN_UNAVAILABLE` when its `git ls-files`
  scan fails; an unreadable or malformed `.gitattributes` is a `null` `block_lines` and an `attention` line).
- `workspace.py` — the worktree mechanics owner: `attach` (the v3 stage-session assertion —
  expected branch / pattern acceptance / staleness, hook re-run from the worktree's own working
  tree; mismatches are `WORKSPACE_MISMATCH` decisions with a closed `reason` set),
  `ensure --work|--read` (the creating path — branch exclusivity `BRANCH_IN_USE` lives here; used
  by workspace-open and the landing tools),
  `remove --work` (teardown best-effort before removal; dirty/unpushed gated, merged-PR-aware,
  `cwd_inside_target`-refusing; driven by workspace-close), `gc`, `root-status`, `lint`, `tree-state` (#244: the
  working tree's git tree id, built in a temporary index under the scratch dir, which the resolver's §8 gate
  compares before and after its static checks; a failure is `tree: null` and `TREE_STATE_UNAVAILABLE`), plus the
  import-only `list_work_branches` core (which branches currently have a work worktree — the local,
  gh-free evidence `prep_workspace_close.py` resolves an issue number against). Every
  `--root` normalizes to the MAIN checkout via `--git-common-dir`, so invocation from inside a
  linked worktree — the normal v3 posture — behaves identically. It runs the consuming repo's
  `<!-- worktree-setup/teardown -->` commands and maintains the `.worktrees/` exclusion in the
  repo's `info/exclude` — **never** a `.gitignore` edit, because `info/exclude` lives outside the
  working tree and so can never surface in `git status` on its own write.
- **`refblocks.py` is retired** (v3.x, and this is the one deletion to understand before touching
  this area). It held the v3 gate-config trust rule — pin `origin/main`, read marker blocks from
  that commit's blobs — so a PR-branch session could not weaken the gates judging it. It is gone by
  operator decision: pinning also made the *consuming repo's own config* untestable, since a
  `<!-- worktree-setup -->` or gate-block edit could not run until it merged, and a bad one then
  broke every workspace-open and every session entry. All block reads now go through
  `config_block.read_block_anywhere` against the ambient checkout's working tree — except the
  sensitive-path declaration, which `sensitive_paths.py` reads through `read_block_with` with an in-repo
  reader (#96). Two notes for a
  future editor: the v2 TOCTOU the pin also closed (a plain `open()` racing a freshness check) does
  **not** return — there is no freshness check left to race — and the security property genuinely
  is weaker, traded knowingly for provenance reporting (`config.source` / `setup.source`) instead of
  a confirmation card that would fire on every session entry. Don't reinstate the pin as a bug fix;
  see architecture.md §6 rule 1 and the §12 invariant.
- `branching.py` (import-only) — branch naming (`-vN` collision suffixing), issue-type detection,
  the 7-row prior-PR classification with its one exception, `is_epic_integration_pr` (an epic's own
  integration PR by another author on its `epic/<N>-<slug>` head in this repository — a fork's branch
  of that name is a claim like any other, read from the open-PR search's `isCrossRepository` —
  continues rather than gating; the rule `prep_resolver.py`, `prep_workspace_open.py` and `prep_coordinator.py` all call, #265),
  epic-branch discovery, parent-epic search (native `parent`, else
  the one epic whose `## Stories` checklist lists the story — a body mention is not membership), GitHub linked
  branches (`gh issue develop`, with the `ISSUE_LINK_UNSUPPORTED` degradation), and two precision
  helpers the loose `#<N> in:body` searches can't provide: `find_merged_pr_for_head` (an exact
  `gh pr list --head` merged lookup, non-fatal via `MERGED_PR_LOOKUP_UNAVAILABLE` so an offline
  close still works) and `branch_belongs_to_issue` (does `<N>-<slug>` / `epic/<N>-<slug>` name this
  issue — the guard that stops a sibling story's PR resolving as this issue's branch). (#149's
  `delivered_paths` and `facts.epic.delivered` are retired, #218.) Shared by
  `prep_workspace_open.py` (which mints branches) and `prep_resolver.py` (which only asserts —
  its ladder adopts linked/ambient branches and never re-runs collision naming against a branch
  workspace-open already pushed; recomputing would yield `-v2`, a guaranteed self-mismatch). Also
  `detect_ambient_issue` — the same two grammars read in the other direction ("which issue is *this
  branch's*?"), so a skill can notice it was invoked from inside `epic/<N>-<slug>` instead of filing an
  orphan. Deliberately **non-gating**: an unparseable branch, a detached HEAD, or a failed lookup yields
  no fact and at most an `AMBIENT_ISSUE_LOOKUP_UNAVAILABLE` notice, never a decision — a convenience
  fact must never break a session that files fine today. `prep_drafter.py` is its only consumer,
  surfacing it as `facts.ambient` for the drafter's ambient-issue relationship gate; the drafter still
  writes **no** parent edge (that stays the slicer's, per `_shared/epic-story-hierarchy.md`) — the
  "child of #N" answer routes the handoff to a slicer adoption run.
- `parse.py` — `dod` / `oq-links` / `phases`: the three contract parsers, each with a malformed
  decision code (`DOD_MALFORMED`, `PHASES_MALFORMED`). Apart from them, `security-coverage <changed-files>
  <findings>` (#100) is an always-`ok` post-staging check with no decision code: it compares the security
  pass's `Covered:` block with the staged `git diff --name-only` list and reports `covered` / `uncovered` /
  `extra`, so the model never does the set difference (`skills/_shared/security-review.md` step 1). Each phase
  `phases` parses carries `checkpoint` (`highlight` / `continue` / `None`) and, since #219, `checkpoint_category` — the
  category a `checkpoint: highlight · <category>` line names, from the closed `PHASE_CHECKPOINT_CATEGORIES`
  (`None` on a bare `highlight`; an unknown category is `PHASES_MALFORMED`). Since #257 the planner writes `highlight`,
  and a legacy `pause` / `pause · <category>` parses as `highlight` with its category, so no posted plan needs a revise;
  a `None` reads as `highlight` on a non-last code-shipping phase. `phases` also reports the staged body's `size`
  against `BODY_CHAR_LIMIT` (`pipelib.limits.body_size`) — the whole plan's, informational since 4.35.0:
  the cap is per comment, so the planner's size read is `plan_parts.py split`'s; never a decision. The DoD's **shape** is a fact too (4.32.0): `dod` also reports
  `present` and `other_checklists` (`dod_summary` — checkbox lists under any other `##` heading, the
  legacy epic `## Stories` excepted; the drafter's post-staging check), and `phases --issue-body <path>`
  adds `dod_coverage` (`dod_coverage` — out-of-range / unclaimed / doubly-claimed `closes-dod` indexes
  and `drift`, `dod-annotations.md`'s index-stability invariant as written). The planner's prep reports
  `facts.dod` (with the body staged at `dod.body_path`), the resolver's `facts.dod_coverage`. Never a
  decision: the heading is the contract, and a checklist under `## Acceptance criteria` is not the DoD. Plus two import-only scanners for renderings the
  pipeline rebuilds — the PR's `## Phase tracker` and `## Polish` ledger — which never raise (an
  unparseable line is rewritten, never a stop), so they have no subcommand and no decision code. And
  one import-only scanner for a contract it only reads: the legacy epic `## Stories` checklist
  (`parse_stories_section` / `stories_checklist_lists` — the planner's, slicer's and evaluator's
  story set and branching's legacy parent edge share this one copy; each prep carried its own, with
  diverging grammars, until 4.33.1). And `scan_follow_ups` — a PR body's `## Follow-ups` section
  (`skills/_shared/follow-ups-section.md`: `Filed:` lines with their ` · covers` ledger ids, `Note:`
  lines skipped, pre-contract bullets read leniently; never raising) — which `prep_evaluator` composes,
  with `scan_polish`, into an epic-integration PR's `facts.epic.residue`: every PR merged into the epic
  branch, its story, its ledger entries but `applied`, the follow-ups it filed with their live state and
  kind (one batched `gh api graphql` read), and the `file` entries no `Filed:` line covers (4.37.0). The
  stories' deferrals stay on their own PRs; the residue reads them there rather than copying them into
  the integration PR, which is why the evaluator's residual filing weaves `Filed:` lines into the body's
  `## Follow-ups` instead of a comment. And `scan_security` — a PR body's `## Security review` record
  (`skills/_shared/security-review.md`; `SECURITY_DISPOSITIONS`, a `Reviewed:` SHA that counts only at
  40 hex; never raising; the record is identified first by the pipeline's own marker (#151): the first
  section headed exactly `## Security review` whose first non-blank line is `<!-- security-review:v1 -->`
  (`SECURITY_RECORD_MARKER`), whatever it holds, else, with no section marked, the legacy fallback — the
  first exact-heading section holding a line in the pipeline's grammar (`_security_section_is_record`,
  narrowed to a full-SHA `- Reviewed:` line or a `- SEC-<n>` row with a closed-set disposition, so a person's
  `- Reviewed: <name>` no longer counts; one such line under the exact heading is enough, the accepted
  residual `security-review.md` states, read and rewritten as a legacy record) — reported as `record` with its `basis` (`marker` | `heading`), a parenthetical
  heading never the record, every other such section as `other_sections`, never rewritten; `review_report`'s tally reads `scan_security`'s choice, so the two share one rule; the
  writers mark every record and mark a legacy one in place on its next write; the walk is fence-blind, as `_find_section` is, and `_find_section` itself
  is untouched because `planned_paths` relies on its tolerance), which `prep_evaluator` emits as `facts.security` with `covers_head` (which needs a marked record, so no
  lookalike can skip S4.5; after a base update the carried skip, `facts.carry_forward.security_skip`, needs the same three
  conditions at the head it carries from, #255) and
  `prep_resolver` as `facts.security` (continue mode, from the PR body it already fetches; the epic
  route, from the staged integration-PR body). And `scan_review_loop` — one PR comment read for the
  review-loop record (`skills/_shared/review-loop-record.md`: the `<!-- review-loop:v1 -->` marker, the
  `R<phase>.<seq>` finding lines, the `Review runs:` line, the `REVIEW_*` closed sets), or, without the
  marker, leniently as a pre-contract `legacy` loop comment (its `Settled (not addressed):` entries,
  `Defect fixes:` lines and round counts, never its prose); never raising. `scripts/review_report.py`
  is its one reader, and only text a trusted author wrote reaches a record, round or tally (SEC-1, #99;
  an untrusted comment is only scanned for whether it looks like a loop comment, to count it): a loop comment whose
  `authorAssociation` is `OWNER` / `MEMBER` / `COLLABORATOR`, a PR body (ledger, security record) whose
  PR author's is, and an unknown association is untrusted. Any GitHub user can comment on a public
  repo's PR, and setup turns this record into standing reviewer guidance, so the rule lives in the core
  both consumers share; skips are reported as `skipped` counts, never as text. The rule itself is
  `pipelib.trust` (#139), which two preps apply too: `prep_resolver` stages only trusted comments as its
  review loop's resume seed (`facts.resume`), and reads its interrupted-pass record (`facts.interrupted`, #155) from
  the trusted PR and issue comments only, and `prep_evaluator` counts a `## Security review` dismissal
  that cites no review thread only on an own-account or trusted-author PR (`facts.security.dismissals_trusted`;
  a thread-cited one counts on its thread, `review_threads.py`). Both preps read the
  `## Polish` ledger's dispositions as decided (the operator's answers, or finalisation's `auto:` choices) on the same terms
  (`facts.polish.dispositions_trusted`, #144; the resolver's own-account only, as for its dismissals), and
  the evaluator quotes a `## Out-of-plan changes` reason into a review thread on the same terms
  (`facts.out_of_plan.reasons_trusted`, #145; the resolver's, own-account only, for a phase review's threads, #170),
  and leaves a plan deviation the operator decided on a resolver card out of its plan threads on the same terms
  (`parse.scan_decided_deviations`, the PR body's `## Decided deviations`, as `facts.decided_deviations.trusted`,
  a parsed entry a fourth trigger of the one association read; #181, `skills/_shared/review-threads.md` §12),
  and lets a departure the resolver declared explain a design difference on the same terms
  (`parse.scan_design_departures`, the PR body's `## Design departures`, as `facts.design_departures.trusted`,
  the resolver's own-account only, a parsed entry a fifth trigger; untrusted, no departure and no decided
  deviation explains anything, so only the plan's agreed UI deviations still explain a difference and every other
  one gates on its own thread; #241,
  `skills/_shared/design-check.md` "The departures section").
  A third prep, `prep_review.py`, assembles the plan its brief quotes from trusted plan-marker and part comments only (`plan`,
  SEC-1 of #171; an untrusted one is the `MARKER_UNTRUSTED` notice).
  And `parse_review_levels` / `planned_paths` / `review_level_coverage` (#97) — a
  plan's `## Review level` lines (`- phase <N> · <medium|high|xhigh> — <why>`; `low`/`max` and a
  duplicated phase are findings, never a decision) and the literal backticked paths and `dir/` prefixes (no `*` / `?` / `[` span) under its `## Changes
  (file-level)` and `## Test plan`; the `phases` subcommand reports the coverage as `review_levels`,
  informational like `size`, its `unnamed_dependents` (#219) listing, per phase P with a valid line, each later
  phase whose `depends-on` lists P and which P's own `<why>` does not name (the blast-radius judgment reads a named
  one as accounted for), and
  `scripts/blast_radius.py` reads the other two. And
  `scan_blast_judgment` (#128) — the blast-radius judgment's `## Judgment` verdict (`verdict: raise|hold`,
  `- <dimension> · <path>:<line> — <evidence>` lines over the closed `BLAST_JUDGMENT_DIMENSIONS`, or
  `code: AMBIGUOUS`); never raising, a verdict it cannot read is `None`, and `blast_radius.py` its one
  reader. And `scan_out_of_plan_triage` (#163) — the out-of-plan triage's `## Triage` verdict (`- routine ·
  <path> — <test|fixture|fallout>: <evidence>` or `- consequential · <path> — <evidence>` lines, the closed
  `OUT_OF_PLAN_TRIAGE_CLASSES` / `OUT_OF_PLAN_ROUTINE_KINDS`, or `code: AMBIGUOUS`); never raising, a routine
  line with no valid kind, a conflicting duplicate or an omitted file reads consequential, and
  `review_threads.py flags` its one reader. And `scan_rigor` / `rigor_of_phase` (#198) — the PR body's `Rigor:`
  line (`Rigor: <level>[ · phase <N> <passes>…]`, `!` marking a pass on `full` rules; never raising), which
  `review_report.py` and `prep_evaluator`'s `facts.rigor_record` read — plus `rigor-line`, the resolver's S5.2
  writer subcommand for it, always `ok`. And `scan_test_gate` (#301) — the PR body's `Test gate: <outcome> @ <40-hex
  sha>` line under it (`TEST_GATE_OUTCOMES`; `TEST_GATE_SETTLED` the three a push may carry on a normal exit; never
  raising, a line off the grammar is no line), which `prep_resolver`'s `build_test_gate` joins with own-account trust and
  the workspace HEAD into `facts.test_gate` — `settles_head` false makes a pass that builds nothing run the §8 gate
  first — plus `test-gate-line`, its S5.2 writer, run after `rigor-line`. And `scan_design_comparison` (#206) — the design comparison's
  `## Comparison` verdict (`` - `<state-id>` · match `` / `` - `<state-id>` · differs `` lines over
  `DESIGN_VERDICTS`, each `differs` followed since #241 by one indented `- <aspect> — <difference>` line per
  difference, the aspect one of `DESIGN_ASPECTS` (`flow` / `state` / `copy` / `layout`), each reported in
  `differences` with the id `<state-id>#<n>`; or `code: AMBIGUOUS`; never raising, a conflicting state reads
  `differs`, a `differs` with no difference or a difference with no known aspect poisons its state, and the #206
  one-line `` - `<state-id>` · differs — <difference> `` form still reads, as one difference with no aspect, which
  no departure covers), which `review_threads.py` reads into design threads
  ([`skills/_shared/design-check.md`](skills/_shared/design-check.md)). And `scan_design_departures` (#241) — the
  PR body's `## Design departures` (`` - D<n> · `<state-id>` · <aspect> — <departure> — reason: <reason> ``, the
  reason after the last ` — reason: `, a repeated id `unparsed`), and `scan_design_classification` (#241) — the
  departure classification's `## Classification` verdict (`` - `<state-id>#<n>` · explained — <id>[, <id>…] `` /
  `` - `<state-id>#<n>` · unexplained `` over `DESIGN_CLASSES`, or `code: AMBIGUOUS`); both never raise, and
  `review_threads.py` is their reader.
  `PHASE_CHECKPOINT_CATEGORIES` gained `experience` with it: the highlight on a build-check phase.
  And `scan_ci_diagnosis` (#283) — the CI diagnosis's `## Diagnosis` verdict (`` - `<check>` · cause: <cause> ·
  intent: <intent|-> · tests: <`<id>`[, …] | (none identified)> — <evidence> `` over `CI_CAUSES` / `CI_INTENTS`, or
  `code: AMBIGUOUS`; never raising, a `pr` line with no valid intent, a non-`pr` line with one, or a `cause:` line
  outside the section `unparsed`), whose reader is `ci_failures.py route`.
- `plan_parts.py` — one implementation plan, three comments (`skills/_shared/plan-parts.md`): the
  main `<!-- implementation-plan:v1 -->` comment plus a `build` part (`## Changes` / `## Data model` /
  `## Test plan` / `## Coverage gap`) and a `references` part (`## Doc grounding` / `## External
  sources consulted`), each `<!-- implementation-plan-part:v1:<slug> -->`. The main comment keeps every
  heading, a moved section's body reduced to a stub link, so the cut is mechanical both ways. CLI
  `split <plan> --out-dir <dir> [--url <slug>=<url>]` writes the three bodies and reports each one's
  size — the planner's size fact, because the cap is per comment. Import cores `find_parts` (duplicate →
  `MARKER_AMBIGUOUS`) + `assemble` / `assemble_from_thread`, composed by **`gh_gather.py`'s plan-marker
  lookup** (so the planner, resolver and drafter preps all stage the whole plan, and `marker_parts`
  carries the part ids a revise edits), by `prep_evaluator`'s own thread scan, and by `prep_review.py`'s, over
  trusted authors' comments only (SEC-1 of #171). No prompt sees the
  split; a sub-agent that needs the plan gets the staged path, never a self-fetch of the main comment.
  Parts are reported even with no main comment, so a fresh post that failed half-way is retried in
  place rather than duplicated.
- `plan_shipped.py` — the **legacy** shipped-phase records (`skills/_shared/plan-shipped-phases.md`).
  Nothing writes one since 4.35.0 (the build part has its own cap); existing ones are read until a
  revise folds them back. Import core `collect(thread, pr)` (a thread scan, keyed (PR, phase), duplicate
  → `MARKER_AMBIGUOUS`) + `read_pointed` (every PR the plan's pointer bullets name — read leniently),
  composed by prep_planner (the fold-back source, `facts.plan.shipped`) / prep_resolver / prep_evaluator;
  CLI `check <plan> --restored <record>…`, which reports any pointer bullet left (`pointer_left`) and
  any record entry that did not land verbatim (`not_restored`). Always `ok` — findings are the
  planner's to fix, no decision code. `prep_evaluator` also thread-scans the closing issue's plan
  itself (`facts.plans`) and degrades a duplicated plan, part or record to a notice, never a stop, as it
  does for the delivery log.
- `sensitive_paths.py` (import-only, #96) — the `<!-- pr-evaluator-sensitive-paths -->` declaration:
  `read_declaration` (patterns from the checkout's working tree only), `changed_paths` (fetch,
  merge-base, `diff --name-only --no-renames`; never raises) and `match(root, changed_paths,
  base_rev=None)`. A change to the declaration itself is always a match, and so is a change to the
  `<!-- ctrl-freaq-rigor -->` block (#198) and to the `<!-- ui-prototype -->` block (#241, the third
  self-edit pair, `UI_PROTOTYPE_SELF_EDIT_PATTERN`: a PR must not be design-checked at a fidelity level or
  reading prose it changed unseen): each block's content is compared with
  the same discovery at `base_rev` (`config_block.read_block_with`, a reader-parameterised core, so
  there is one discovery loop), and an unrelated edit to its host file is not. Both sides follow
  in-repo symlinks the same way, so a `CLAUDE.md -> AGENTS.md` host compares like a plain file, and the
  patterns come from that same in-root discovery (SEC-1). A host outside the root (an absolute or `..`
  `@`-include, a symlink out of the repo, or one that leaves it and comes back in) supplies no patterns
  and is reported in `unparsed`, so the gate asks. Consumers pass
  `base_rev` = the merge base `changed_paths` returned; the two-argument call detects a change only as
  the host file being changed. `prep_evaluator` composes it into `config.sensitive_paths`, whose
  `forced_ask` (a match, or a failure of this read — any `unparsed` line counts) makes
  S7 `ask` whatever the type's policy — never a hard exit, never a decision code. That read is
  `assess(root, base_ref=… | since=…)` — the changed paths, the declaration and the matches, every failed
  read (an `unparsed` line included) folded into `error` — and it has two callers: `prep_evaluator`'s
  `_sensitive_paths_fact` (a wrapper that adds `forced_ask`) and `blast_radius.py`, so the merge gate and
  the resolver cannot disagree about one PR. `changed_paths_since` (a phase's range from a local commit,
  no fetch) and `pattern_matches` (the grammar's one test, public) serve the second.
- `rigor.py` (import-only, #198) — the rigor level a session runs at, from the closed set `full` |
  `medium` | `light`, and the step values it sets (`STEPS`, one fixed row per level; `full`'s row is the
  behaviour before #198, value for value). `build_rigor` reads the consuming repo's
  `<!-- ctrl-freaq-rigor -->` block (`- default: <level>` / `- floor: <level>`, from the working tree like
  every gate block; absent means `full`, and any malformed line makes the whole block malformed, so
  `full`), whether that block is its base's (`sensitive_paths.rigor_block_changed`: the branch changes it
  against its merge base with `origin/<base_ref>`, or that ref's tip has since changed it; either, or a
  failed comparison, is `full`), and the `rigor:*` labels on each issue and its ancestors up to the first
  epic (one `gh api graphql` read per issue, plus one for a legacy-checklist epic passed as
  `fallback_parent`). Each issue resolves on its own — its strictest
  label at or above the floor, else the block's default — and the strictest issue wins, so no issue's
  label lowers another's; an unread label set and an epic-integration target are `full`. Every
  degradation is a `RIGOR_*` notice, never a decision code. The four preps report it as `facts.rigor`
  (`level`, `source` with its `chosen_by`, `full_rules`, `steps`), playbooks read `facts.rigor.steps.<key>` and never the level name —
  no fast playbook, no per-step override, no frontmatter pin — and `blast_radius.py assess --rigor` and
  `review_threads.py flags|pause --rigor` take the level, a sensitive match putting the pass on `full`
  rules (`full_rules`); the evaluator's prep also puts another author's PR on `full` rules when the level is
  below `full` and the author's association is untrusted or unread (`RIGOR_UNTRUSTED_PR`, SEC-1 on PR #199:
  the PR names the issues whose labels set the level). The PR body's `Rigor:` line (`parse.scan_rigor`, `!` marking a pass on `full`
  rules) records what each pass ran, and `review_report.py` splits its figures by level. The coordinator's
  one GitHub write is the target's `rigor:*` label (`gh_persist.py edit-labels`), and setup creates the
  three labels on an approved landing that keeps the block.
- `blast_radius.py` (#97) — the resolver's review level for one loop pass
  (`skills/resolver/references/review-level.md`): an import-only `build_assess` core and a thin
  `assess <root> --plan <path> [--judgment <path>] [--rigor <level>] --phase <N> [--final] (--base-ref <branch> | --since <sha>)` CLI, always
  `ok`, called mid-session at S5.1 loop entry because prep runs before the diff exists. Every `high` default
  below is `full` rigor's; `--rigor` (#198) applies `rigor.STEPS[effective_rigor]` — `medium`'s undeclared level
  is `medium` with no judgment, `light`'s a fixed `low` no signal raises — and a sensitive match or failed read
  sets `full_rules` (payload `full_rules` / `effective_rigor` / `steps`). `--plan` is
  optional (no plan: `high`, only a sensitive path raises, since the judgment needs a plan) and repeatable (legacy shipped-phase records'
  spans count as planned). The plan's
  declared level (`high` when the phase has no valid line; the highest across phases on `--final`) is
  raised one step, capped at `xhigh`, by a sensitive match, a failed sensitive read, or (#128) the
  blast-radius judgment's `raise` (`--judgment`, the sub-agent's verdict file; an unparsed verdict counts as a
  raise) — all three OR into one `raised`, so the step is one in total and no verdict removes a level the fact
  signals add. A changed file no planned span matches is `out_of_plan`, a record and never a raise (#218): the
  resolver's `## Out-of-plan changes` and the evaluator's out-of-plan threads read it, and `why` does not name
  it; that retired #149's `--delivered` set, whose only job was to keep such files from raising the
  epic-integration pass. A line or file count sets nothing. Phase 2 of #97 added the phase-end half: S5.2
  re-runs `assess` over the phase's shipped diff, and its `raised` is a highlight trigger (#257,
  `skills/resolver/references/phase-continuation.md` §2). The look card's 55-minute clock (`look
  start|check`) is retired (#155): whether a session goes on to the next phase is the context rule's call
  (`phase_review.py`). Its second caller is the evaluator's S4.6, which re-runs `assess` (and the blast-radius
  judgment) over the PR's cumulative diff at the gated head to choose the code that gets a review thread.
  Its payload also reports `planned_spans` (#163), the span list `out_of_plan` was computed from (`null` with
  no plan), which `review_threads.py` reads for its basename exemption; it moves nothing in the raise.
- `phase_review.py` (#155) — the resolver's phase boundary (`skills/resolver/references/phase-continuation.md`
  §3–§4.2), always `ok`, exit 2 on a usage error. `context --scratch <dir> --phase <N> --point
  <start|round|end|answer> --used <int> --window <int> [--auto-compact-pct <num>] [--new-session]` appends one
  context-usage reading to the session's `context-usage.jsonl` ledger (`--new-session`, the session's first
  reading, empties it: the scratch dir outlives the session) and reports `share` of the host's auto-compact
  point, the `band` (`under` < `FINISH_SHARE` 0.65 ≤ `finish` < `WRAP_SHARE` 0.90 ≤ `wrap`; `unknown` with no
  auto-compact point, the no-usage path), each completed pass's growth, and `projected_share` /
  `projection_crosses_wrap` (current share plus the largest growth so far). The resolver reads its own usage
  at each milestone and applies the rule itself: under 65% it may start the next phase; from 65% it finishes
  the current one and ends; from 90% on a mid-phase reading it wraps up the phase — local commit, no push, a loop comment carrying an
  `Interrupted:` line that `prep_resolver` reads back as `facts.interrupted` (`parse.scan_interrupted`, trusted
  authors only) so the re-entry resumes the phase. That replaced the look card's 55-minute clock, and #257 retired
  the **Review** card that followed it: a highlighted phase posts its phase review and the session keeps building
  under the context rule, its phase-end line naming the thread count (`review_threads.py pause`'s `waiting` /
  `waiting_truncated`) and `/ctrl-freaq:review #<issue> --phase <N>` with its folder. The `answer` point has no
  caller left and stays in the CLI. `links --pr-url
  <url> [--entry <sha> --head <sha>] <path>…` builds the phase-scoped Files-view link and one per file
  (`#diff-<sha256 of the path>`). The thresholds' one source is `FINISH_SHARE` / `WRAP_SHARE` here; prose restates 65% / 90% (the
  coordinator's stage brief, `phase-continuation.md` §4.2, `docs/prd.md` §5.4 (f), this paragraph), and only the stage
  brief's restatement is test-pinned to the constants.
- `review_threads.py` (#145) — the PR's review threads (`skills/_shared/review-threads.md`). `flags` and `pause`
  take `--rigor <level>` (#198, `filter_sources`): every thread kind outside `rigor.STEPS[<level>]["thread_sources"]`
  drops unless the assess payload's `full_rules` holds; `full`, the default, drops none. `read_threads`
  is one paginated GraphQL read plus a repo-permission lookup per non-viewer resolver, marked-comment author or review-stamp author, composed by both
  preps as `facts.review_threads` (the evaluator's at `merge_guard.gated_head`, the resolver's at the
  workspace HEAD on the continued PR or an epic target's integration PR) and by `scripts/prep_review.py`
  at the PR head (#171; with `--phase <P>`, #172, only the threads whose `phase` is `<P>`, plus that phase review's marked review
  bodies from the conversation); `derive_state` gives each thread
  one of five states (`unreviewed` / `accepted` / `changes-requested` / `operator-thread` / `superseded`),
  from GitHub's resolution data, trusted comments and the hunk-unchanged check (a literal-pathspec
  `git diff -U0`, never GitHub's own outdated flag). Trust is `pipelib.trust`: a comment by its
  author's association (a marked one, which moves the reference commit, only from this account or a
  resolution-grade author, SEC-3), a resolution by the resolving account's repo permission (`TRUSTED_PERMISSIONS`:
  `admin` / `maintain` / `write`), or with no lookup when it is this account's — sound only because the
  pipeline never resolves or unresolves a thread (validator 8). A **decision reply** (#169) — a reply whose
  script-written stamp carries `decision accept|changes|dismiss`, which `gh_persist.py review-reply --decision`
  writes to record the operator's consent-card answer from a chat session — counts only from this account
  (`annotate_decisions`), and only while it is the thread's latest trusted comment (`standing_decision`, which
  the op's `decided` refusal shares): `accept` / `dismiss` read `accepted` while the hunk is unchanged since
  the reply, else `superseded`; `changes` reads `changes-requested`, its notes as `reply_reason`. That widens
  the #145 rule by the operator's choice, trading a GitHub resolution's strength for the trip it saves. An
  unreviewed pipeline thread whose hunk moved since its reference commit is `superseded` too (#169), never a
  `changes-requested` or `operator-thread` one. The `flags` subcommand (evaluator S4.6,
  always `ok`) turns the blast-radius signals and the open `## Security review` entries into the
  `review-post` spec — anchored on the gated diff's new-side hunks, grouped by hunk, capped
  (`THREAD_CAP` = 8), matched against existing chain heads so a re-run posts nothing twice — and the model
  writes each thread's text. Before any flag is built it narrows the out-of-plan list (#163,
  `narrow_out_of_plan`): a file whose basename equals a slash-free planned span that names no root-level entry
  and that no other changed file shares, or one `linguist-generated` at both the merge base and the gated head
  (read from the committed `.gitattributes` files through a temporary index, never the working tree or the
  user's or system attribute files), gets no out-of-plan thread and is reported in `exempt` — a thread-side
  exception only, so `blast_radius.out_of_plan` keeps it; a `.gitattributes` file is never
  exempt. The `narrow` subcommand applies the same exemptions alone and writes the files left as
  `out-of-plan-files.txt`, reasons appended only when `--reasons-trusted true`; a failed attribute read is the
  `OUT_OF_PLAN_GENERATED_UNREAD` notice and a failed root listing `OUT_OF_PLAN_ROOT_UNREAD`. The files left go
  to the evaluator's out-of-plan triage (`--triage`, read by `parse.scan_out_of_plan_triage`): every one it calls
  routine joins **one batch** thread, keyed `routine:<path>` per member and re-cut through `supersedes`
  successors as members join, leave (an operator's split, `--splits`) or turn consequential. A batch whose every
  member's kind is `test` or `fixture` is stamped ` · advisory` (#181, `_advisory` over the final target set) and,
  while `unreviewed` or `superseded`, gates nothing — the operator-agreed exception to "every routine file
  acknowledged", whose cost is that a wrong verdict can merge a file unacknowledged. A consequential test the
  triage gives a `subject` (another listed file) **rides** that file's thread as one more `out-of-plan:` key
  when that thread posts this run, and sensitive-only files share one **group** thread per first-matched declared
  pattern (` · group sensitive`, re-cut like the batch, retired `group-emptied`); a thread without the field is
  never a group, so old per-file heads keep gating. `read_threads` reports `group` / `advisory` only from a trusted
  root's stamp field, never inferred, and a pipeline `file` thread's hunk check ORs every path its anchor and keys
  name (batch and group members, riders). `read_threads` sets `replaced` on a successor-named thread it replaced
  (`superseded`, or a batch or group no trusted human commented or decided on after its re-cut), and every gate
  reads that fact, never `superseded_by`; a member leaves a batch only by a split, its own out-of-plan thread, or
  leaving the diff. The `pause` subcommand
  (#170, the resolver's phase review, `skills/resolver/references/phase-continuation.md` §2.2) reads the threads
  itself at the pushed head and runs the same flags over S5.2's shipped-diff `assess` signals bar the out-of-plan
  one (#218: `run_flags(out_of_plan=False)` — no exemption read, no out-of-plan, batch or rider thread of its own
  (a mixed head's successor keeps every key), and every
  head whose keys are all `out-of-plan:` or `routine:` left to the evaluator, its `F` id still reserved; the raw
  list only keeps such a sensitive file out of a group), anchored on the PR's whole merge-base diff so an earlier phase review's moved thread gets a successor rather than
  retiring; it always writes the spec, carrying `phase`, when the read and the diff succeed. `stamp_root` /
  `stamp_review` take an optional `phase` (` · phase <N>`, last on the stamp line; without it the stamp is
  byte-identical), `read_threads` reports `threads[].phase` and each review entry's `phase`, and `review-post`
  stamps a spec's `phase` and accepts an empty `threads` list only with it — and a spec thread entry's own `phase` in
  its place, which `run_flags` sets on every `highlight:<N>` entry to `<N>` (#257). The **highlight** kind (#257) is
  `highlight:<N>`, path-less, one thread per highlighted phase, matched on its key alone (a superseded head only on
  its own file), exempt from `THREAD_CAP`, closed `general`, and in every rigor level's sources; `flags` and `pause`
  take `--highlights <file>` (`<N> <path>:<line>[-<line>] — <what to look at>`), `pause` rejecting a site outside the
  phase's shipped diff (`not-in-phase`) and falling back to the phase's first shipped file with new-side lines (a
  `HIGHLIGHT_UNPOSTED` notice when none is found), `flags` with no fallback; the payload reports `highlights`, and
  `pause`'s `recut_highlights` names the earlier phases whose highlight successor it posted. The pure
  `phase_changes(threads, shipped)` lists each shipped phase with a phase-stamped pipeline thread left
  `changes-requested`, which `prep_resolver` reports as `facts.phase_changes` (`PHASE_CHANGES_UNREAD` on a failed
  read), and `prep_evaluator`'s `facts.highlights` lists each highlighted shipped phase with its live highlight head
  or none and any head a review retired when its file left the diff, the evaluator's backstop. No readable verdict
  (`OUT_OF_PLAN_TRIAGE_UNREAD`) batches nothing. Every root follows one **thread template** (#181,
  `skills/_shared/review-threads.md` §2): `stamp_root` writes the stamp and the heading (`### F<n> · <title>`, lifted from the body's `Title:` line; `**F<n>**` without one), a `file` thread's
  `[View the change](…)` link, one per file on a multi-file thread at its head name, up to `LINK_LINE_CAP` then one `LINK_REMAINDER` line to the Files view (`flags`' `link_paths`; `diff_link`, whose `diff_anchor` is the one formula `phase_review.build_links` also
  uses — its URLs byte-identical), and one closing line from `CLOSINGS` (`closing_kind`: security, group, batch,
  advisory batch, general), so the instruction always matches how the answer is read; the model writes the body
  between — `**The change:**`, `**Why it's flagged:**`, `**Decide:**`, `**Impact:**`, `**Checked:**`, `**Not checked:**`, which the review walk prints verbatim (`prep_review.py` still reads the legacy `**What to decide:**` and `**For users:**`). `review-post` builds the link from
  its own `<owner/repo>` and `<pr>` with no read, keeping the size gate ahead of the first `gh` call.
  `confirm_dismissals`, composed by both preps, sets `facts.security.entries[].thread`: a dismissal citing a
  thread counts only when that thread is the finding's own (its root's `Claim:` line equals the entry's claim,
  its path the entry's anchor path), resolved with trust and its reply a `dismiss: <reason>` reply by this
  account or a resolution-grade author, or carrying this account's standing `dismiss` decision reply (#169),
  whose reason (`dismiss_reason`) equals the recorded one, re-read
  on every run (a fix request never
  counts). A failed read is `available: false` (`REVIEW_THREADS_UNAVAILABLE`) and holds every gate; no decision
  code. `parse.scan_out_of_plan` reads the resolver's `## Out-of-plan changes` section (one
  `` - `<path>` — <reason> `` line per file `blast_radius.py` reported out of plan) as `facts.out_of_plan`.
  The `design` flag kind (#206, `design:<state-id>:<path>`, stamped ` · target <fingerprint>`) turns each state
  with a difference no explanation covers into a thread, posted at every rigor level, and `design_clearance` sets
  `threads[].design` (`{target, summary}`, from the threads alone): a design thread clears once `accepted`, like any
  other thread, while its anchored hunk is unchanged (#270, the operator's decision on 2026-12-03: the design record
  stays as approved), with a fix the comparison reads as a match (retired `design-matched`), or with a departure the
  next check classifies explained (retired `design-explained`, #241)
  ([`skills/_shared/design-check.md`](skills/_shared/design-check.md) "What the threads do"). Since #241
  `explain` (always `ok`, no `gh` call) stages the comparison's differences beside the explanations — `D<n>` the PR
  body's `## Design departures` and `X<n>` its `## Decided deviations`, both only with `--trusted true` (else the
  `DESIGN_DEPARTURES_UNTRUSTED` notice), and `U<n>` the plan's agreed UI deviations — for the departure
  classification, and `flags` / `pause` take its envelope and verdict as `--design-explanations` /
  `--design-classification`, together or not at all. `classify_differences` enforces the coverage, never the
  model: a `D` covers only its own state and aspect, a `U` a state it names, an `X` by existing, and a missing,
  unparsed, conflicting or disallowed verdict — or every difference, with no classification or an unread one
  (`DESIGN_CLASSIFICATION_UNREAD`, which a classification made over other differences or other body entries,
  `sources_sha256`, also reads as) — is unexplained. States whose unexplained differences sit on one anchor share a
  **design group** (` · group design`, one `design:` key per state), re-cut as a sensitive group is. The explained
  differences post as one **design summary** per target, one path-less `design-departure:<id>` key per explanation
  used, stamped ` · target` and ` · summary <12 hex>` (`summary_hash`: the target and the explanations with the
  (state, aspect) pairs they cover, never the comparison's wording), anchored on the first covered state's site,
  else any differing state's, else the first diff file (a `## Plan override` on PR #242). Its hunk check never runs;
  an `accepted` one clears every listed difference (`threads[].design.summary`); and it
  moves — a successor for a changed hash, replacing even an `accepted` one, or retirement `summary-emptied` —
  only on a **settled** run (every recorded state covered, and either no difference at all or every difference
  classified with nothing untrusted dropped),
  any other run leaving every summary head as it is (also a `## Plan override` on PR #242).
  Given `--design-build` (#237, design-check step 2's capture directory, never derived from `--scratch`), every
  design thread in the spec at this run's target carries `captures` (the record's and the build's capture). `captures` reuses what a trusted
  `<!-- design-captures:v1 -->` PR comment already holds at the same head and target, and stages one comment for
  the rest, which `gh_persist.py comment … --attach` posts. `apply-captures` then writes the receipt's
  `attachment_urls` into the spec, and `review-post` stamps each design root with a script-written
  `<!-- captures · … -->` line (read back by `parse_captures_line`) and a side-by-side table. A capture whose upload
  does not land keeps its labelled fallback and never holds a thread.
  `code-links` (#245, always `ok`, exit 2 on a usage error) decides which link each code anchor a decision card's
  supporting block names gets (`asking-the-user.md` "Supporting blocks": the `Polish` digest, the `Security` card's
  findings): `code-links --root <checkout> [--pr-url <url> --base-ref <branch> --pr-head <pushed head>]
  --anchors-file <file>` (one `<path>:<start>-<end>` per line, written with the file-write tool: an anchor is a path
  from the diff under review, never put on a shell line — SEC-1 on PR #247; positional anchors still parse), one `links[]` row per anchor whose `kind` is `line` (a line-anchored Files-view link, the range
  inside one new-side hunk), `file` (the file's diff, otherwise in the diff), `blob` (the file at the pushed head, outside
  the diff or the diff unread) or `code` (no link — no PR yet, or the checkout's file differs from the pushed head — so the
  caller prints the code). `diff_anchor` / `diff_link` take optional lines (an `R<start>[-R<end>]` suffix, byte-identical
  without them) and `blob_link` adds `?plain=1#L<start>[-L<end>]`, so every link still comes from the one formula.

Every executor exposes a **pure, non-emitting core** — `build_*(...) -> (payload, notices,
decision | None)` — with `main()` as a thin emit wrapper. A prep calls those cores directly and
emits exactly one envelope of its own; **no `redirect_stdout` capture** of another script's stdout
(the S8 pattern lock — `docs/specs/baseline.md` §5.1).

### Workspaces and the trust topology

The v3 model ([prd.md §8](docs/prd.md), [architecture.md §6](docs/architecture.md)): **the session
runs where the operator starts it.** A `work` workspace is `.worktrees/<branch>` — opened by
`workspace-open` (which also owns creating `epic/<N>-<slug>` integration branches), reused across
sessions, released by `workspace-close` (teardown hooks, then removal gated on dirty/unpushed
state, merged-PR-aware, refused from inside the target). Resolver/evaluator sessions start
**inside** it; their preps observe + assert the ambient checkout (`workspace.py attach` — wrong
branch / project root / detached / stale are `WORKSPACE_MISMATCH` decisions) and re-run the
`<!-- worktree-setup -->` hooks on every entry, discovered in that worktree's own working tree. The
planner grounds on its asserted ambient checkout (`facts.grounding`), asserted by **content**, never
branch name (`grounding.basis`): `plan_ref` itself (a default-branch plan_ref passes from any current
checkout of it including the project root — plan-before-open); the issue's own branch when it already
CONTAINS the tip of the ref it would otherwise have grounded on (rows `story-own-branch` /
`own-branch` — the containment probe standing in for the name check that refused a bit-identical
checkout, and refused every standalone issue's own worktree until 4.33.0); any branch exactly at that
tip (`identical`); and another branch carrying commits beyond it only on the operator's
`--ground-ambient` card answer (row `ambient-accepted`). Behind or diverged still refuses. A `read` workspace
is `.worktrees/ro-<ref-slug>` (detached HEAD at `origin/<ref>`, reset on every ensure, `gc`'d by
age — and only `ro-*` is ever gc'd): script-internal plumbing for the resolver's audit view.

Two rules govern config reads (the default branch still changes only via PR, and it is **derived**
via `workspace.default_branch`, never hardcoded): **every marker block — worktree hooks and gate
config (test target, checks, merge policy) alike — is read from the working tree of the checkout the
command runs in**, committed or not, with `setup.source` / `teardown.source` / `config.source`
reporting which checkout, branch, and SHA answered and whether it was dirty; and pinned-ref grounding
stays in the internal `ro-*` views. No path inspects or writes the operator's checkout any more —
the `ROOT_*` freshness gates and the `git merge --ff-only` that fast-forwarded it are retired with
the pin. The prompt-visible rule is: **your workspace is the ambient checkout, reported as
`facts.workspace`** — and every Read / Grep / Explore / test / command still names
`facts.workspace.path` by absolute path, because sub-agents and background commands run in their own
cwd. The drafter stays root-only and reads its OQ-marker hint from the ambient checkout, which is
now the same rule everything else follows rather than an exception.

### Shared contracts in `skills/_shared/`

- `handoff-format.md` — the cross-session `## Handoff` schema, omission rules, Epic/Story variants,
  terminal endings, re-route rules, the closed-set state-marker vocabulary, and the next-command
  argument rule (the evaluator takes a PR; every other skill, the resolver included, takes the issue —
  never `continue #<PR>`, which trips `TARGET_IS_PR`).
- `dod-annotations.md` — the closed set of `## Definition of done` checkbox annotation forms and
  the parser. Three skills share it: the **resolver** projects ticks as phases ship, the
  **evaluator** verifies and writes sticky-veto un-ticks, the **planner** reconciles during revise
  mode. Annotation form and checkbox state must always agree; a bullet never stacks two
  annotations. The heading is part of the contract: a checklist under any other heading is never
  indexed or projected onto — the drafter files criteria under `## Definition of done`, and the
  planner's DoD-heading card offers to rename one that isn't (a deliverable slice's
  `## Acceptance criteria` is the slicer's, deliberately outside it).
- `worktree-lifecycle.md` — the **external** `<!-- worktree-setup -->` / `<!-- worktree-teardown -->`
  block format a consuming repo declares, and what those commands must guarantee (setup idempotent
  because it runs at workspace-open *and* on every resolver/evaluator session entry, discovered in
  the working tree of the checkout the command runs in; teardown best-effort and before removal, run
  by workspace-close from the worktree being closed). The
  *mechanics* belong to `workspace.py` and architecture §6 — this file does not restate them.
- `doc-catalogue.md` — the **external** `<!-- doc-catalogue -->` block a consuming repo declares in
  its `docs/README.md`: the fixed home, the one-line entry grammar, the closed `binding` /
  `informative` authority pair, the open `role` set, the session-maintained ownership posture and its
  "Keeping it current" procedure (#123), and the absent-catalogue rule (including that a proceeding
  reader and a refusing reader are **both** correct responses to the same absent fact — don't "fix" one
  to match the other). The *read mechanics* and the write-side `check` belong to
  `scripts/doc_catalogue.py` and setup's *seeding flow* to `skills/setup/references/block-authoring.md`.
- `epic-story-hierarchy.md` — the **three-level** hierarchy `epic → story → deliverable slice`, both
  edges being GitHub's **native parent/sub-issue** relation. **Both edges are written only by the
  `slicer`** (#16 — the epic↔story edge was the drafter's until then): `gh_persist.py create --parent` at
  filing time on every path that files a child (fresh cut, promotion, a resume's new children), plus the
  one after-the-fact path, `gh_persist.py add-parent`, which adopts an already-filed issue so an epic can
  be drawn around stories authored upstream. Read by the **planner**, **resolver**, and **evaluator** through a two-tier read — native
  first, the legacy `## Stories` checklist second, `stories_source` reporting which answered
  (one read, `scripts/story_set.py`, which the slicer's and coordinator's preps compose too). A fresh
  epic body has **no** `## Stories` section (a checklist can't self-tick and can't drive GitHub's panel,
  rollup, or a Project's Sub-issues progress field). The fallback is load-bearing: there is **no
  backfill path**, so epics filed before 3.1.0 — and any host where `subissues_available: false` — live
  on the `checklist` source permanently; an epic with both reads as `mixed` and is unioned, never
  halved. No reader ever gates on the relation's absence. This file also defines **deliverable slice**
  once (the one-parameter difference from a story: *demonstrable* vs *shippable*, set by whether the
  child gets its own branch), the by-construction identification rule (a non-epic's sub-issues are
  slices) with its two constraints (slices only under non-epic targets; **never slice a slice**), the
  closing contract (the resolver closes on the *last* serving phase; the evaluator is a merge-time
  backstop), and the recorded gap that **reopen is unowned**. The slice edge has no checklist fallback
  and never will — slices postdate the relation.
- `epic-delivery-log.md` — the epic delivery-log contract and its writer/reader split. The log is
  **one comment per shipped story** (`<!-- epic-delivery-log:v2:story:<N> -->`), because a single
  accumulating comment is bounded by `BODY_CHAR_LIMIT` and an epic reaches it by construction —
  after which no merge can be recorded at all (#41). The story number in the marker is what keeps
  one-marker-one-comment, so a genuine duplicate stays detectable. The **evaluator** is the sole
  writer (one entry per story at merge, `edit-comment` for a re-record); the **planner** reads it
  (story planning once a story's `start` edges have merged + the "consumes only what's shipped" check) through a two-tier read
  — per-story entries first, the legacy `<!-- epic-delivery-log:v1 -->` monolith second, unioned by
  story number with the per-story entry winning, `log_source` reporting which answered. As with the
  epic hierarchy there is **no backfill**, so a pre-#41 epic keeps its monolith permanently. The
  shared read model is `scripts/delivery_log.py`, composed by both preps so the writer's view and
  the reader's cannot drift. It is *separate* from the verified `<!-- implementation-plan:v1 -->`
  epic plan precisely because it changes on every merge while the plan stays immutable.
- `plan-parts.md` — one plan posted as three comments: which section lives in the main comment, the
  `build` part and the `references` part (decisions, phases and risks stay in main; the work list and
  the citations move), the stub-link format, the parts-first-main-last persist order, and the rule that
  every reader gets the whole plan from its prep. Every plan is split this way, not only epics — it
  replaced the shipped-phase relocation as the answer to the per-comment cap.
- `plan-shipped-phases.md` — the **legacy** shipped-phase record contract. Between 4.20.0 and 4.35.0 a
  revise moved each shipped phase's `## Changes` / `## Data model / schema impact` / `## Test plan`
  entries verbatim into its own `<!-- implementation-plan-shipped:v1:phase:<N> -->` comment, keyed
  (PR, phase), leaving a pointer bullet. Nothing writes one now. Readers (the **resolver**'s distiller
  bundle, the **evaluator**'s `facts.plans`) still follow every PR the pointers name until the plan's
  next revise, where the **planner** folds every record back verbatim and drops the pointers
  (`skills/planner/references/shipped-phase-foldback.md`); the records then go inert, never deleted. A
  separate marker family, so no plan `startswith` lookup matches one.
- `open-question-detection.md` — how to **find** an open question in any project doc (the
  `<!-- drafter-open-question-markers -->` config-block hint + heuristic cues; OQs aren't
  centralized) and **match** it to a tracker issue (search before filing, `Read` to confirm).
  Shared by **`question-sweep`** (project-wide), the **drafter** (issue-scoped, thin), and the
  **planner** (grounding).
- `question-issue.md` — the `question`-issue body schema (`## Question` / `## Audience` /
  `## Constraints` / `## Context` / `## References` / `## Why this matters` / `## Tracked in`), the
  `audience:*` label rule, and the `## Tracked in` doc↔issue bridge. Shared by the **drafter** and
  **`question-sweep`**, which file identical question issues; each keeps its own orchestration.
- `open-question-links.md` — the `## Open questions` body section (marker
  `<!-- open-question-links:v1 -->`) a **build** issue carries when drafted from a source with
  unresolved open questions: the per-entry schema, the closed disposition set (`scoped-out` /
  `in-scope (blocked)` / `provisional-default`), the rule that `in-scope (blocked)` also sets a
  native `blocked by` dependency, and the **tiered status read** (an OQ's resolution comes from the
  *tracker* — Tier 1 issue `state` **or** a `<!-- question-decision:v1 -->` comment, Tier 2 the
  question-status reader — never a doc register field). **The registry of record is the set of
  `question` issues**; docs are sources. `question-sweep` owns the registry; `question-resolver`
  closes an entry (records the operator's decision, optionally closes the issue, *proposes* the doc
  fold-back — never deciding, never applying doc edits); the drafter is a thin writer; the planner
  reads and extends it, never resolving an OQ; the resolver and evaluator read the native
  `blocked_by` and hard-gate the in-scope-blocked case, treating the section as a
  tracked-dependency registry, not buildable scope or DoD.
- `follow-up-filing.md` — the drafter-proxy sub-agent protocol the resolver, the evaluator, the merger, the
  planner (seam-disposition follow-ups) and the designer use — the designer's spine D9 and the review tool's
  `Convention` card (#257, on a design item or a build-check `--phase` walk) for a reusable UX convention the operator states, filed as a follow-up that
  updates the repo's `role: ui-design` doc ("UX conventions — the ui-design doc follow-up", #207) — to file a follow-up issue (never a hand-crafted
  `gh issue create` body). Related items file as **one issue per group** (same type, same seam,
  ≤ ~5, one checkable bullet per item — the planner's seam follow-ups excepted; the resolver's **docs
  lane**, one issue per owning docs process, is uncapped), and one filing
  moment's approved groups are spawned as **one concurrent batch, in a single message** — the groups
  are independent, and serial spawning cost the drafter's full round-trip each in series; same-target
  `revise-existing` items are the one exception.
- `asking-the-user.md` — the `AskUserQuestion` card contract. **Consent** cards (a closed set: irreversible
  or outward acts, and decisions a contract reserves to the human) always render; a **judgment** card
  renders only when the genuine-choice test leaves two or more options a reasonable operator could pick
  here, and otherwise the choice is announced in one line (`Did X because Y; say if you'd rather Z`) and
  never recorded as the operator's decision. Every card follows the shared voice, `voice.md` (#250; the persona
  #245 gave cards, moved there), and says what it checked. Its short **brief** prints in the
  message before the card as formatted markdown — an opening paragraph, then `**Decide:**`, `**Why now:**`,
  `**Impact:**` (`<affected party> — <what changes for it>`, or `None outside the code — <what it touches>`; it
  replaced the end-user-only `For users:` line), `**Trade-off:**` and the clear/close call — and the card's plain-text
  question carries only a **compact core** (the identity line where relayed, `Decide:`, the card's own short
  lines, the clear/close call, the "more" line), so the card stays answerable when the dialog hides the message.
  Larger blocks — a digest, a diff, a link list — print after the brief in the same message; a block that pastes code
  at an anchor shows a one-line gist and the link `review_threads.py code-links` chose, the code on "more". "more" in
  Other renders the evidence there and re-asks the same card, brief and blocks reprinted. The review tool's `Thread`
  card is the recorded exception to the "more" line, the code-on-"more" rule and "More context", because its excerpt
  prints before it (#264), and its `Design page` and `Notes cover` cards to the "more" line and "More context", because
  the design findings page is their evidence (#270). The recommendation is
  reasoned per instance, marked with a `(Recommended)` suffix on option 1 whose description gives its reason, never
  a fixed label. Plus the
  card shape and the rule that a sub-agent returns a §3 decision code instead of asking. The routers'
  decision card rule renders "its brief printed before it and its compact core in the card's question" at the point
  of use, since a linked file is not guaranteed to be in context when a card renders. **Relayed cards**: a stage
  session started by the coordinator has its cards mirrored into the coordinator's chat (the host does this, text
  beside the card included, and accepts the answer in either session), so there the question opens with a
  `<stage> · #<N> · <step>` identity line before the compact core — and announced choices,
  which raise no card, ride in the stage's milestone updates.
- `voice.md` — the voice of every operator-facing output (#250): the default persona (a developer asking a busy
  senior colleague for a review, who knows the codebase but not this session), the fixed rules every such output
  follows whatever the persona (conclusion first; say what the operator must do or decide, or that nothing is
  needed; the operator's altitude; no undecoded pipeline vocabulary; every reference paired with its name;
  internals out of prose; link to the thing
  itself; say what was not checked), when a session gives a progress update (its plan before the first tool call, then a short
  update alongside the next one when a major new part starts, the plan changes or something slow is launched; from the
  Opus 5.6 prompting guide, and carried word for word in every router's opening paragraph because that first update
  precedes any read of `voice.md`), the rule that an output's own contract wins inside its ids, `file:line`
  evidence, quotes and parsed lines (proposed GitHub text shown for approval keeping its own template), and the
  precedence rule for the consuming repo's `<!-- ctrl-freaq-voice -->` block, which replaces the persona and
  nothing else. Its reach is every message a session writes to the operator in chat: all eighteen routers carry
  the clause, folded into an existing line (for example a stage's "Gates only for genuine decisions" or first
  invariant, a tool's summary line or the review tool's `## Voice` section), which `tests/test_voice_contract.py` checks by globbing the routers. Cards, the plan
  summary, the resolver's session summary, the evaluator's PR summary, review items and verdict, the handoff
  `**Why:**` line's prose, every standalone tool's summary, the slicer's approval presentation, the stage brief's
  milestone updates (through `<<voice_path>>`) and the coordinator's own reports also point at it where they are
  defined; GitHub artifacts (PR bodies, comments, threads) are out of scope.
- `plan-summary.md` — the `## Plan summary` block: the human-readable digest of an implementation
  plan, its fixed section set, its sourcing from the plan schema, the one `focus` parameter that
  varies between callers, and the planner-only invitation plus the **read-only after the handoff**
  rule that keeps a posted plan reviewer-verified. Rendered by the **planner** (before its
  `## Handoff`, whenever the session posted or refreshed a plan) and by the **resolver** (at session
  start, focused on the phase this run ships). It is never part of the `## Handoff` block. It also defines the
  planner's **draft digest** (#304, `## Draft plan summary — unreviewed, not posted`), printed as a plan's first
  review pass starts, and the final summary's planner-only `**Since the draft:**`; the procedure — the snapshot,
  comments settled before the post, the review pass a change owes — is `skills/planner/references/draft-digest.md`.
- `follow-ups-section.md` — the `## Follow-ups` PR-body section: one `- Filed: <ref> — <title>` line per
  filed issue (one per group), ` · covers <ledger ids>` when the group files `## Polish` entries, and
  `- Note:` lines for procedural notes, whose issue mentions are never deferrals, and
  `- To file: <type> — <item>` lines, findings an approval leaves for after the merge (#287). Written by the
  resolver's URL weave, the evaluator's residual filing and the merger, which files each `To file:` line and replaces it
  with its `Filed:` line; read by `parse.py` `scan_follow_ups` into the
  epic residue. The `covers` tie is what lets the epic-integration evaluation see a filed polish entry
  resolved when its issue closes or is adopted as a story, instead of re-blocking on it.
- `polish-ledger.md` — the `## Polish` PR-body section: the findings the resolver's review loop recorded
  instead of fixing — polish it left on the PR's own code, polish in code the PR does not change, and
  findings with no shown cost, a non-material doc or comment finding included (recorded `drop` without asking) — per its provenance-first rubric (the loop exits on
  **defect** progress alone, so polish never keeps it running). One line per item with a stable `P<phase>.<seq>` id and a closed disposition set
  (`open` / `applied` resolver-written; `apply` / `file` / `drop` the operator's answers, recorded by
  whichever skill asked, or the resolver finalisation's own proposals taken unasked, the note led `auto:`
  (#275), which a "note leads …" rule reads past). Entries are decided first at the **resolver's
  finalisation** — on the final pass, before the push, so an applied entry costs one fix round, not a
  revision session — which takes its recommendations and announces them, asking a `Polish` card only about
  a re-plan and the entries an untrusted body already held; the **evaluator** is the backstop: it re-checks
  at head every unfixed `apply`, every `file`, every `premise false` `drop` (that premise was judged by the
  code's author at finalisation) and, at `resolver+backstop`, every other `auto:` `drop` (`drop disputed`),
  and asks about any entry still `open` (never folded into the approval card). An `apply` it confirms →
  soft-reject to the resolver, or to the planner on a Re-plan or when applying it reverses a locked
  decision; a finalisation Re-plan re-routes the resolver's own handoff to the planner. An `apply` item is
  Addressable for the resolver whatever its tier, which is what stops a polish ping-pong. `file` entries
  file after the merge, whoever recorded them. `parse.py`'s `scan_polish` reads it for three preps; it
  never raises. A merged story PR's ledger is read once more by its epic's integration evaluation
  (`facts.epic.residue`) and judged as deferrals against the epic's DoD — never put back on a `Polish`
  card; a deferral that maps to it re-routes to the **slicer**, which adopts the deferred-to issue as a
  story (the only way work reaches the epic branch, and the only writer of that edge). The resolver's
  epic route keeps the integration PR's own ledger and `## Follow-ups` across its body refresh (S4.2
  re-renders only the sections it owns, from `integration_pr.body_path`).
- `polish-triage.md` — the one procedure both polish triages run (the resolver's finalisation, the
  evaluator's S5.5): re-check each entry's claim at head, propose a disposition, group by **theme** (one
  proposal per group, so one answer fits it), print a **digest** showing the code at each entry's anchor,
  take or ask — finalisation takes its proposals and announces them, asking only about a re-plan or an
  untrusted body's entries; the evaluator takes none — and record the dispositions. `file` entries carry a filing group computed apart from the card's themes and
  shown in the digest. Each caller supplies its entries, checkout, plan and write; the one proposal rule that differs is the **apply bar** —
  finalisation proposes `apply` for anything in scope, true at head and clearly right (applying costs a
  fix round), the evaluator only for the ledger's "Apply criteria" (applying costs a session). Never
  restate the card's options outside it.
- (`Rigor:` and `Test gate:`, the PR body's second and third lines, are the resolver's own: `review-level.md` §4 and
  `test-overlap.md` §7 in `skills/resolver/references/`, not `_shared` contracts.)
- `security-review.md` — the security pass's PR-body `## Security review` record (a `Reviewed:` SHA plus
  `SEC-<n>` entries, `open` / `fixed (commit <sha>)` / `dismissed`) and the one procedure both callers
  run: stage the cumulative diff, dispatch the sub-agent, match findings to entries, re-check at head. Only
  a person dismisses (#145): on the finding's own review thread — a trusted `dismiss: <reason>` reply, resolved by a trusted
  account, or this account's `dismiss` decision reply recording the operator's consent-card answer (#169), recorded `dismissed — … — operator: <reason> · thread: <url>` and counting only while
  `facts.security.entries[].thread.confirmed` holds, on any PR — or, for a finding no thread can anchor or
  a thread accepted with no `dismiss` reply (resolved, or by an `accept` decision reply), on the evaluator's `Security` consent card; a dismissal citing no thread
  counts only when `facts.security.dismissals_trusted` holds (an own-account or trusted-author PR). The
  resolver's finalisation asks no card: it records a dismiss proposal `open` with ` · proposed: <reason>`.
  The evaluator never approves while an entry is `open`, and skips its pass only when the record covers
  the gated head on a PR its own account opened, or covered an earlier head whose own changes a base-only update carried
  unchanged to the gated head (`facts.carry_forward.security_skip`, #255).
- `review-threads.md` — review threads (#145): the `<!-- review-thread:v1 -->` marker and the
  script-written stamp on every pipeline thread comment and review body, a design root's captures line and side-by-side
  table (#237), the design summary (` · summary`, its `design-departure:` keys and its hunk-check exemption) and
  design groups (` · group design`, #241), stable `F<n>` ids (`O<n>` for an
  operator's own thread), the five thread states and their precedence, whose comment counts (author
  association) and whose resolution counts (repo permission, or this account's), the decision reply that
  records an operator's consent-card answer and counts only from this account (#169), the hunk-unchanged rule,
  flags and the cap, the `## Out-of-plan changes` section, the `## Decided deviations` record (§12, #181), the
  thread-cited security dismissal, the two
  `gh_persist.py` ops, and the **never-resolve** rule (validator 8). Written by the evaluator (one
  `COMMENT` review at the gated head, S4.6, which gates APPROVE until every gating thread is `accepted`)
  and the resolver (one `COMMENT` review per phase review, #170, `phase`-stamped on the review and every root, with a
  `highlight:<N>` thread on a highlighted phase, #257;
  otherwise replies only; never a decision reply, and never resolves or unresolves a thread); a decision
  reply is written by any session that records an operator's consent-card answer — the `review` tool (#171)
  posts one per `Thread` card answer that records a decision (Skip for now posts none), and one per thread its page
  showed on a `Design page` card answer (#270); read by
  `review_threads.py` for the three preps (the evaluator's, the resolver's and `prep_review.py`). Rendered by the evaluator's
  `references/review-threads.md`, the resolver's `references/review-fix-round.md` and the review tool's
  `playbooks/review-flow.md`.
- `review-loop-record.md` — the review-loop record (#98): the `<!-- review-loop:v1 -->` marker on every
  loop comment the resolver posts, one fixed-shape `- R<phase>.<seq> · <bucket> · <provenance> · <tier>
  · <action> · <source> · class: <key> · site: <path>` line per classified finding, and one
  `Review runs:` line per loop pass. Written by the resolver (`review-fix-round.md` step 8, spine S5.2, or `phase-continuation.md` §4.2's wrap-up for an
  interrupted pass, on the PR or else the issue);
  read by `review-report`'s core and, through it, `setup`'s recurring-class proposals (#99), and by the resolver's own resume
  (the next `R` id, and the `Interrupted:` record it reads as `facts.interrupted`). It also owns the **outcome table** (fixed /
  wrong / intentional / didn't matter, the rest excluded by name), the lenient `legacy` read of
  pre-contract loop comments (a separate basis, never pooled), and rounds-to-pass. The class key is the
  model's word for the failure class; the script counts exact keys and never clusters them.
- `design-record.md` — the `<!-- ux-design:v1 -->` design record (#202): one issue comment holding the
  interface the operator approved — `Prototype:`, one `## States` line per agreed state with its capture, and
  `Approval:` — and the consuming repo's `<!-- ui-prototype -->` block, its own prose on how it prototypes.
  Written by the designer only, on the operator's approval; read through `scripts/design_record.py` by the
  planner, resolver, evaluator and review preps (`facts.design`), counted only from a trusted author (#179).
  It is the intent the operator agreed before planning (#241): each state line is the agreement on what users
  see and do (flows, states, copy, layout), its capture illustrating it to the fidelity the block's required
  `**Fidelity:**` line declares (`state-text` / `arrangement` / `capture`, `FIDELITY_LEVELS`; any finding leaves
  the level unread, and there is no default, so a block without a readable line holds every design check and
  routes to setup), never the prototype's code. A later stage may depart from a recorded state for a reason found
  after the design, never silently. The block's prose on how the repo's prototypes are read (annotations, sample
  data, undrawn shared components) is passed to the comparison verbatim, so no ctrl-freaq prompt carries a repo's
  conventions.
- `design-check.md` — the design check (#206): the procedure the resolver (at the plan's build-check phase,
  its `experience` highlight, or the final pass when that phase is the last) and the evaluator (at the gated
  head) run to capture the build's states, have the context-blind design comparison judge each against the
  record at the declared fidelity, classify each difference explained or unexplained (#241: steps 3.1 `explain`
  and 3.2 the departure classification), and post the unexplained ones as `design` review threads (design groups
  for states on one site) and the explained ones as one design summary; when it runs (`facts.design.check`, the
  block and `facts.design.fidelity.level`), the verdict grammar, the `## Design departures` section, what the
  threads do and how each clears (an `accepted` design thread or group clears like any other, #270), and what holds when a step fails. Its step 6 (#237) uploads the build's captures, and a
  repo-path record capture, through one `<!-- design-captures:v1 -->` PR comment before `review-post`, so
  each design root shows both captures side by side.

When changing behavior that touches handoffs, the voice of operator-facing output, the plan summary, the plan's parts, DoD annotations, the worktree block
format, the epic delivery log, the follow-ups section, the security-review record, the review-loop record, review
threads, the design record or design check, or the open-question contracts, edit the `_shared` file (the single
source of truth)
and keep the per-skill renderings consistent with it — **render, don't restate**.

### Coupling to a consuming repo is convention-driven

The skills degrade gracefully when conventions are absent, but key behaviors are driven by markers
the *consuming* repo provides — not by plugin config:

- **Marker comment blocks** in the consuming repo's `CLAUDE.md`/`COMMANDS.md` tell the resolver and
  evaluator how to test and gate: `<!-- issue-resolver-test-target -->`,
  `<!-- issue-resolver-fast-checks -->`, `<!-- issue-resolver-canonical-suite -->`,
  `<!-- pr-evaluator-health-checks -->` (legacy, split on migration),
  `<!-- pr-evaluator-static-checks -->`, `<!-- pr-evaluator-test-target -->`,
  `<!-- pr-evaluator-escalation-labels -->`. The evaluator also reads
  `<!-- pr-evaluator-merge-policy -->` (per-PR-type `ask | auto`) to decide whether its merge step
  gates on the operator — **default `ask`** when the block is absent — and
  `<!-- pr-evaluator-sensitive-paths -->` (#96), whose matched paths, a change to the block itself, or a
  failed or unparsed read of it force that gate to `ask` whatever the type's policy; a change to
  `<!-- ctrl-freaq-rigor -->` (#198) forces it too, and so does a change to `<!-- ui-prototype -->` (#241).
  Whatever the gate answers, the merge itself is
  pinned (#93): `prep_evaluator`'s `merge_guard` fact compares the current head with the head the run
  gated (passed back on `--refresh` as `--gated-head <sha>`) and checks that the head contains the base
  tip; a moved head or a base the head is behind is
  `merge: skipped (head-moved | base-moved)`, and every `gh pr merge` carries
  `--match-head-commit <gated head>`. The **drafter** (and the
  planner, for in-scope provisional markers) reads `<!-- drafter-open-question-markers -->` to
  learn how this repo marks unresolved open questions; it **degrades gracefully** to built-in
  heuristic cues when the block is absent. The **resolver** reads
  `<!-- issue-resolver-review-guidance -->` (#99) — owner-written prose on what failure looks like in
  this repo, what to skip, how many nits, what evidence a finding needs — and passes it verbatim to its
  reviewer's `<context>` (`facts.config.review_guidance`); absent, the reviewer gets no repo guidance.
  The planner, resolver and evaluator preps (and the coordinator's and setup's) read `<!-- ctrl-freaq-rigor -->`
  (#198, user-owned, setup asks for it and never infers it)
  through `scripts/rigor.py`: a `default` and a `floor` level that, with the issue's `rigor:*` labels,
  choose which review steps run; absent, every session runs at `full`, today's behaviour.
- **Worktree hooks** — `<!-- worktree-setup -->` / `<!-- worktree-teardown -->`, run by
  `workspace.py` inside the workspace.
- **How the repo prototypes** — the user-owned `<!-- ui-prototype -->` block (#202,
  [`skills/_shared/design-record.md`](skills/_shared/design-record.md)): prose saying where a prototype
  lives, what it is built with, how it runs and how each state is captured, which the designer builds and
  captures to and the resolver and evaluator capture the real build by. No prompt names a tool or location
  of its own; with no block the designer asks the operator. It has two machine-read lines. The required
  `**Fidelity:**` line (#241) names one backticked level, `state-text` / `arrangement` / `capture`, how closely a
  build must follow the design record, which the owner chooses on setup's `Fidelity` card and setup never infers;
  with no readable level every design check holds and routes to setup. The optional `**Existing prototypes:**`
  line (#227), with backticked git glob patterns, lists the tracked prototypes the designer may adopt. The rest is
  prose — including how the repo's prototypes are read (`**Prototype code:**`, `**Sample data:**`, `**Notes in
  prototypes:**`), which reaches the design comparison verbatim — and never sets a spec's authority. Setup
  proposes it for a repo with a user-facing UI and re-ingests the user's edits, like the stack profile.
- **Epic integration branches** named `epic/<N>-<slug>` — `workspace-open` creates them (v3 moved
  creation off the resolver, which now only adopts the branch its prep discovered — never
  recomputing the slug, per the #102 orphaned-commits incident); the resolver/evaluator classify
  Epic vs story PRs by this pattern.
- **Durable marker comments** the skills post and read: `<!-- implementation-plan:v1 -->`
  (planner) with its `<!-- implementation-plan-part:v1:build -->` / `:references -->` part comments
  (planner-written, assembled for every reader), `<!-- implementation-plan-shipped:v1:phase:<N> -->`
  (legacy: no longer written; resolver/evaluator-read until a revise folds it back), `<!-- issue-research:v1 -->` (researcher), `<!-- epic-delivery-log:v2:story:<N> -->`
  (evaluator-written, planner-read; `:v1` is its read-forever legacy tier), `<!-- pr-evaluator-health-cache:v1 -->` (evaluator, keyed on
  head SHA), `<!-- evaluator-verdict:v1 -->` (the evaluator's verdict record, #255: written at every APPROVE and
  rewritten to `COMMENT` when a later verdict voids it, or by the merger when the PR leaves its queue, #287; read by the
  evaluator and the merger through `scripts/carry_forward.py`, counted only when this account wrote it), `<!-- question-decision:v1 -->` (question-resolver-written; the tiered status read's
  Tier 1, so a marked question reads as resolved deterministically), the
  `<!-- open-question-links:v1 -->` build-issue body section (drafter-written;
  planner/resolver/evaluator-read), and `<!-- review-loop:v1 -->` (the resolver's loop comment,
  resolver-written; review-report-read, and resolver-read on resume — `facts.resume` and `facts.interrupted`; an interrupted fresh first phase's is on the issue), `<!-- review-thread:v1 -->` (the
  evaluator's review threads, the resolver's phase-review and highlight threads (#170, #257) and its replies in them;
  `review_threads.py`-read by both preps and `prep_review.py`),
  and `<!-- security-review:v1 -->` (the PR-body `## Security review` record's first line,
  resolver/evaluator-written; read by the resolver and evaluator preps and `review_report`, #151), and
  `<!-- ux-design:v1 -->` (the designer's design record, #202; planner/resolver/evaluator/review-read through
  `scripts/design_record.py`, trusted authors only). For an **epic**, the planner's plan comment pins the
  cross-story contracts (`## Story contracts`) and sequencing up front and stays verified and
  immutable — at coordination altitude only (plan-schema.md "Altitude": every section carries what no
  single story owns; signatures, shapes and rejected alternatives are the story plans') and declares
  its concurrency under `## Integration strategy`: `### Dependency graph` and `### Concurrent sets`,
  which `scripts/concurrency.py` reads (absent or malformed falls back to the serial story order),
  and `### File overlap`, which the plan reviewer and the story route read — a collision it finds
  must already be a graph edge, since every gate comes from the graph. A story is planned once the
  stories its `start` edges name have merged, against current epic HEAD, not fanned out — so a story
  never grounds on code a story it waits on has since moved, and stories with no gating edge between
  them plan and build concurrently.
- **Grounding docs the repo declares itself** — the `<!-- doc-catalogue -->` block in the consuming
  repo's `docs/README.md` ([`skills/_shared/doc-catalogue.md`](skills/_shared/doc-catalogue.md)), one
  line per document carrying its path, `role`, `authority` (`binding` = a conflict is a blocker |
  `informative` = context), and a summary. A line may name a **directory** instead — a document set
  under one role/authority/summary (an architecture hub's spokes); `doc_catalogue.py` reports it as
  `kind: dir` with its direct files as `members`, and readers cite the member file. Until 4.26.0
  presence was `is_file()`, so a directory read as missing and the planner/slicer skipped binding docs;
  listing a declared directory one level is not the filesystem walk the absent-catalogue rule
  forbids. **Any session keeps it current** (#123): `setup` seeds it (via a context-blind derivation
  sub-agent, re-ingesting an existing block as the base), and every session whose change adds, moves,
  removes or materially rewrites a listed document updates its entry in the same change — the
  resolver, doc-reviewer, question-sweep and setup run `doc_catalogue.py check --root <checkout>`
  before committing, and ordinary sessions follow the plugin-owned `<!-- doc-catalogue-upkeep -->`
  block setup writes into the consuming repo's `CLAUDE.md`. The check refuses a block readers would
  partly skip (`DOC_CATALOGUE_MALFORMED` — readers stay best-effort, so the refusal has to live on the
  write side) and lists in `confirm` every change that stops or starts a document grounding the work
  (a `binding` entry added or removed, any `authority` changed), which the operator confirms on a
  card; `prep_evaluator.py` re-runs it at the PR head against the PR's base as `catalogue_check`, the
  backstop for a writer that never ran it. The `prep_planner.py` / `prep_drafter.py` / `prep_slicer.py` /
  `prep_requirements_gatherer.py` / `prep_resolver.py` / `prep_evaluator.py` /
  `prep_question_resolver.py` readers consume it through `scripts/doc_catalogue.py`, as
  `grounding_docs`, at the same vantage as the docs themselves (as every config family now is — this
  was a deliberate exception while gate config was pinned): the resolver at its audit view (reported
  as `grounding_path`), the evaluator at the PR head. `scripts/prep_designer.py` reads it too, reporting only its
  `role: ui-design` entries, as `facts.ui_design`. Every sub-agent prompt that checks docs receives
  the entries as `<<catalogue_entries>>`. When it is absent
  the readers emit the
  `DOC_CATALOGUE_ABSENT` notice and ground on **nothing**: there is no built-in path list and no
  filesystem walk, because a guessed doc layout is exactly what the block removes. The plugin
  formerly hardcoded `docs/prd.md` / `docs/architecture.md` / `docs/constitution.md` / `CLAUDE.md` in
  two preps that disagreed with each other and with the prompts, and until 4.27.0 the resolver's audit,
  the evaluator's doc grounding, the drafter's issue reviewer, and the question-resolver's constraint
  audit still read that list in prose; don't reintroduce a default list.
- **Setup-authored operating guidance** (distinct from the machine-parsed blocks above): `setup`
  proposes a `<!-- claude-code-stack-profile -->` block in the consuming repo's `CLAUDE.md` —
  concise, currency-checked guidance on running that stack efficiently in a Claude Code session
  (background slow commands, log verbose output instead of flooding context). No skill parses it;
  *every* session consumes it via the CLAUDE.md auto-load, which is why it lives in `CLAUDE.md`,
  not `COMMANDS.md`. Because nothing parses it, it is **user-owned**: setup seeds it when absent and
  re-ingests the user's edits as the base on re-run, proposing only currency refinements — unlike
  the machine-parsed blocks, which it reconciles to canonical. The second user-owned block in the config
  file is `<!-- issue-resolver-review-guidance -->` (#99): the resolver reads it, but only to pass it
  to its reviewer verbatim, so it too has no canonical form — setup seeds it and re-ingests it the same way.
The third is `<!-- ui-prototype -->` (#203): the design stages read it as prose and parse only its two labelled
lines (`**Fidelity:**`, #241, and `**Existing prototypes:**`, #227), so setup seeds it for a repo with a
user-facing UI and re-ingests it the same way, keeping a readable `**Fidelity:**` line untouched and asking its
`Fidelity` card for a missing or malformed one (`skills/setup/references/block-authoring.md` "ui-prototype").
The fourth is `<!-- ctrl-freaq-voice -->` (#250, [`skills/_shared/voice.md`](skills/_shared/voice.md)): the repo's
persona for the pipeline's messages to the operator, in `CLAUDE.md` (or a file it `@`-includes). Like the stack
profile it is auto-loaded into every session and read by no stage prep — only `prep_setup.py` inventories it
(`facts.inventory.voice`) — and it gates nothing, so it has no sensitive-path self-edit pair. Setup never infers
it: it asks on a `Voice` consent card (**Keep the default** / **Customise**, neither recommended), writes the
block only on Customise, with the operator's text verbatim, and re-ingests an existing block unchanged.

## Editing conventions for this repo

- **`${CLAUDE_PLUGIN_ROOT}` substitution.** Skill bodies reference bundled files as
  `${CLAUDE_PLUGIN_ROOT}/...`; Claude Code substitutes the real install path inline before the
  model reads it. That path changes on every plugin update and is **read-only** — never write state
  there. Scratch dirs are `/tmp/gh-<skill>-<N>/` — `<N>` the session's key: the issue/PR
  number, or the **process id** for a new-mode drafter that has none yet, so the concurrently-spawned
  drafters of one follow-up batch never share a staging dir — and prep reports the one in use as
  `facts.scratch`. The exception is `merger`: `/tmp/gh-merger-<owner>-<repo>-<target>/`, one per queue and kept between runs, with a `pr-<N>/` folder per PR. Where a path must reach a *raw-read* reference file or a *dispatched sub-agent
  prompt* (which are **not** substituted), the orchestrating skill resolves the path itself and
  passes it as an explicit placeholder.
- **Plugin namespace is baked in.** Skills resolve as `/ctrl-freaq:<skill>`; cross-session
  handoff commands are namespaced to match. Renaming the plugin means updating every such
  reference (5.0.0 renamed it from `github-pipeline`, so `/github-pipeline:<skill>` is retired and
  `tests/test_v1_retirement.py` fails on it).
- **Model/effort are not pinned, except `review` and the resolver's §8 test selection.** Skill frontmatter
  carries no `model:` or `effort:` keys — every skill inherits the invoking session's model and effort level —
  and a sub-agent dispatch carries no `model` of its own. The v1 per-skill pins were removed 2026-08-01;
  reintroducing one is a deviation through the normal gate. Two deviations stand, of two kinds. A
  **frontmatter pin** sets a skill's session: `review` carries `model: sonnet`, `effort: medium`, because it
  mostly relays what the thread's poster wrote and has to stay responsive. A frontmatter pin lasts only the
  current turn, so the coordinator also starts a review session on those values. A **dispatch-time pin** sets
  one `Agent` call's model and nothing else: the resolver's §8 test-selection dispatch carries `model: "sonnet"`
  (#244, agreed 2026-11-25) at every rigor level, because its slowest dispatches each spent 135–200 s in one
  model turn on the inherited model and the pre-push gate has to stay responsive
  (`skills/resolver/references/pre-push-test-selection.md`). The evaluator's dispatch of its twin is unpinned, and
  so is the resolver's failing-tests dispatch of the same prompt (its CI step, #283), which is not the §8 dispatch.
- **`disable-model-invocation: true` is exactly eight tools** — `doc-reviewer`, `question-sweep`,
  `question-resolver`, `requirements-gatherer`, `workspace-open`, `workspace-close`, `review-report`,
  `coordinator` (which must never auto-trigger on "work on #N", the resolver's trigger). **`setup`,
  `review` and `merger` are the deliberate exceptions**: `setup` stays model-invocable because v1 never carried the key
  on it and the S17 parity run adjudicated the difference rather than "fixing" it
  (`docs/specs/parity/setup.md`, "ADJUDICATION RECORD"); `review` because the coordinator starts it with a
  brief, as it starts a stage, and the key makes the host refuse the skill call that brief asks for, so its
  description scopes the trigger instead (its only writes are decision replies and follow-up filings — a **File as
  follow-up** issue, or a UX convention on its `Convention` card, #257 — each a card answer); `merger` (#287) for the
  same reason, its description scoping the trigger to the operator's command or a coordinator's brief. Don't
  add the key to any of them on the assumption that all the tools match, or to any skill a coordinator brief starts.
- **v2 was written from scratch; v1 lives in git history.** A skill's router + playbooks were
  authored against its `docs/specs/<skill>.md` spec, the PRD, and architecture §9 — never by
  editing v1 prose down. The v1 tree was removed at S20; the last commit carrying the seven
  renamed v1 skill directories, the `agents/` executor prompt, and the five `scripts/*.sh` is
  `d29ec1b`.
  Two skills kept their v1 *name*, so their v1 file is only visible at the commit before their own
  retire-rebuild: **`f9f1623`** (v1 `question-resolver`) and **`7bffb90`** (v1 `doc-reviewer`).
  Cite those SHAs when you need the v1 behavior; the frozen behavioral record is `docs/specs/`.
- **Frozen artifact provenance strings.** A handful of persisted artifacts still carry a footer
  naming the *v1* skill that authored them (the plan comment, the research dossier, the health
  cache, the review comment). Those are **byte-compatibility contract tokens** a cross-consuming v1 reader matches
  verbatim ([prd.md §7](docs/prd.md); the S7 adjudication in `docs/specs/baseline.md` §5.3) —
  **not** skill names awaiting a rename, and the v2 rename deliberately did not propagate into the
  artifact bytes. `tests/support/retired_tokens.py` is the one file allowed to spell a retired v1
  name: it holds the literals and the exemption table (file + exact fragment). Every *other* v1
  name under `skills/`, `scripts/`, `tests/`, `README.md`, `.claude-plugin/`, or this file is a
  stale reference and fails `tests/test_v1_retirement.py` — which is why the paragraphs here name
  the retired surfaces descriptively instead of quoting them. The COMMANDS.md header is **not** one of
  them since 5.0.0: it is `<!-- ctrl-freaq-config -->`, the old `github-pipeline-config` marker is
  deprecated and migrated by `setup` (new header written first, old removed only after), and the old
  header body's "re-run setup" bytes survive only in the frozen fixtures
  (`tests/fixtures/config_block_canonical_blocks/github_pipeline_config_header_body.md` and the
  `config_block_roundtrip` set).
- **Consuming-doc citations are slug IDs; frozen fences keep their placeholders.** A skill cites a
  consuming repo's doc section as `<doc> §<ID>` (`PRD §R-<slug>`, `architecture.md §A-<slug>`,
  `constitution §C-<slug>`, `ui-design §U-<slug>`; #82, `docs/guides/markdown-tooling.md`), its
  heading text in a doc without IDs, or a legacy `§N`. Several schema fences are byte-pinned to their
  S1 captures — `plan-schema.md`'s first fence, the `open-question-links:v1` and `question-issue`
  schemas, the `question-decision:v1` fence — and keep their `§X` / `§N` placeholders; state the slug
  reading in prose beside the fence, never inside it. These are a different thing from the plugin's
  own `§N` step anchors in the next bullet.
- **Stable §-anchors over positional cross-references.** Skills navigate themselves and each other
  by stable anchors — workflow steps as `§N`/`step N`. Never reference a section by position ("the
  section above", "per X below") or by a hard line range: both silently dangle or invert the moment
  content moves. When you reference another skill's section, name it (`§9 "DoD projection rule"`),
  don't cite its line number. **The resolver-local `§P-ID` scheme is retired** — it existed because
  the v1 resolver was one 1169-line file; the v2 router + playbook split removed the need, and
  nothing under `skills/` or `scripts/` defines a `§P` of its own. Outside `docs/specs/**` (the
  frozen v1 record, which keeps its `§P` rows) the only occurrences are this rule, the validators
  that forbid it, and script comments citing one of those frozen spec rows. Reintroducing a live
  `§P` is a regression the per-skill grep gates catch.
- **Routers stay thin, playbooks stay linear.** A router fits in one default `Read` (≤ ~150 lines),
  so the v1 forced-mid-flow-`Read` workaround is retired too. One route per session: the router
  selects exactly one playbook, which may pull in its skill's single shared spine file — nothing
  else, never a second playbook. **Parameterize before you playbook**: a branch that differs only
  in *values* (base ref, branch name, merge strategy, cleanup list) is not a branch — the values
  are facts. A playbook exists only for flows that differ in *actions taken*, and carries no
  `if epic … else if story …` interleaving.
- **Skills stay tech-stack-agnostic; stack specifics live in the consuming repo, not the prompts.**
  The pipeline was extracted from a Swift/iOS project and is also run against other stacks (e.g.
  Ruby on Rails), so a prompt that *assumes* one stack is a bug, not a quirk. Stack specifics are
  carried out-of-band — the consuming repo's marker-comment config, the worktree hooks, and the
  **gated** `xcodebuild`→`apple-platform-build-tools:builder` delegation. Three forms of
  tech-mention are allowed; one is banned:
  - **Banned — assumed default.** An instruction that only parses for one stack: "for each modified
    *Swift* file", "the wrapper supports `-only-testing FoodJournalTests`", "capture
    `app.debugDescription`". On the wrong repo these are wrong instructions the model will try to
    follow. Rewrite to the stack-neutral principle (the universal concept first, e.g. "high-fanout
    integration-surface file", "the wrapper's targeted-run syntax").
  - **Allowed — conditional integration** gated on a runtime signal that no-ops elsewhere ("if the
    command begins with `xcodebuild`, delegate to the Apple builder; otherwise run inline"). Keep
    these — it's how a stack-specific optimization stays agnostic.
  - **Allowed — labeled multi-stack example.** Name concrete stacks *as examples*, and show **≥2**
    (the convention here is Swift *and* Rails) so the schema reads as neutral; never present one
    stack's worked example as "the canonical shape". State the generic principle first, then
    illustrate. `skills/setup/references/block-authoring.md`'s worked examples and the
    test-selection sub-agent's SwiftUI/Rails branches are the reference patterns.
- **Compressing a prompt without losing precision.** These skill bodies are agent instruction
  prompts run at whatever model/effort the invoking session uses (typically a frontier model at
  medium-or-higher effort), not chat prompts — so when reducing tokens the
  target is the *smallest set of high-signal tokens that fully specifies the behaviour*, **not the
  shortest text** (Anthropic's "minimal ≠ short"; corroborated by OpenAI and Google prompt
  guidance). This is load-bearing because these models follow instructions **literally** at these
  effort levels: they will not silently generalise a scope you trimmed or re-infer an intent you
  dropped, and no offline test reads prose. Cut low-signal prose; keep every token that carries scope,
  intent, or contract.
  - **Compress — token wins with no precision cost:** delete filler and hedging ("in order to",
    "it's worth noting", restated context); de-duplicate against the point-of-use copy (an intro
    may lean on a fact restated at its `§N` *only when that copy is actually present*); use
    imperative action verbs ("Delegate", "Read from the path") over "you should consider…";
    structure with Markdown headers / labelled blocks / lists; state what to do, not a list of what
    not to do.
  - **Do NOT — looks like compression, costs precision:**
    - **Word-for-symbol shorthand** — `w/`→"with", `&`→"and", `->`→"leads to" *in prose*. No vendor
      endorses it, the token saving is ~zero, and it reads ambiguously next to `gh` flags and code.
      (A flow arrow in a structured list — `Broad search → spawn Explore` — and `+` as a list-join
      — `PR + diff` — are existing house style and fine; the ban is on substituting symbols for
      words in running prose.)
    - **Paraphrasing a contract token** — a synonym for a parsed identifier is a contract break,
      not a compression. Preserve verbatim: marker comments (`<!-- … -->`), §3 decision codes
      (`EMPTY_BODY_FILE`, `BRANCH_IN_USE`, `AMBIGUOUS`, …), facts-block key names the playbooks read,
      script names and subcommands, `/ctrl-freaq:<skill>` invocation strings, scratch-dir
      conventions (`/tmp/gh-resolver-<N>/`), §-anchors, and the closed-set vocabularies in
      `skills/_shared/handoff-format.md` and `dod-annotations.md` (`open`/`closed`,
      `APPROVE`/`COMMENT`, `squash`/`merge`, the DoD annotation forms). Rule of thumb: if another
      skill, a script, or a GitHub consumer parses it, it's contract; the prose around it is
      compressible.
    - **Dropping the "why"** — a rationale clause (`#626/#627 race`, "a PR must not weaken its own
      gates", "single source of truth") is high-signal: it's what stops a later editor
      reintroducing the bug. Compressing an explained invariant down to a bare command is the exact
      failure Anthropic warns against.
    - **Collapsing a scope qualifier** — "on every ensure", "first phase only", "before any code
      work begins", "at the recorded root SHA" are the words Opus won't re-infer.
  - **Phrasing:** prefer plain imperatives over `CRITICAL`/`MUST`/ALL-CAPS (these over-trigger on
    current models); reserve **bold** for genuinely load-bearing invariants, not default emphasis.
    Don't add a blanket "be concise" directive to a skill body — the models are already terse; put
    the concision where you want it.
  - The **`compress-skill-section`** skill (in `.claude/skills/`) automates this rule end-to-end: it
    drafts a denser version, runs an adversarial review→fix loop and a whole-document coherence
    check against these rules, runs the validators below, and proposes the result — it never edits
    the file.

## Validators

Prose has no compiler, so these greps are it. Run them after any prompt edit; `docs/specs/**` and
`docs/implementation.md` are exempt from all of them as the historical record.

```bash
# 1. Contract-token census — the set must not shrink across an edit (S1 baseline + the S20 v2-only
#    re-baseline are in docs/specs/baseline.md §2 and §6; the v3 workspace-model change GREW the
#    set by `ctrl-freaq:workspace-open` / `ctrl-freaq:workspace-close`, #83 by
#    `ctrl-freaq:coordinator`, #98 by `<!-- review-loop:v1 -->` / `ctrl-freaq:review-report`,
#    #96 by `<!-- pr-evaluator-sensitive-paths -->`, #99 by `<!-- issue-resolver-review-guidance -->`,
#    #123 by `<!-- doc-catalogue-upkeep -->`, #145 by `<!-- review-thread:v1 -->`, #151 by
#    `<!-- security-review:v1 -->`, #171 by `ctrl-freaq:review`, #198 by
#    `<!-- ctrl-freaq-rigor -->`, #202 by `<!-- ux-design:v1 -->` / `<!-- ui-prototype -->`, #204 by
#    `ctrl-freaq:designer`, #250 by `<!-- ctrl-freaq-voice -->`, #255 by
#    `<!-- evaluator-verdict:v1 -->`, and #287 by `ctrl-freaq:merger`; the 5.0.0
#    rename turned every `github-pipeline:*` name into `ctrl-freaq:*`, one for one, and the file
#    header marker `<!-- github-pipeline-config -->` into `<!-- ctrl-freaq-config -->`). #82 shrank
#    it on purpose by `§3.2`: that token was only ever an example citation of a consuming repo's
#    numbered doc section, and consuming-doc examples now cite slug IDs (`architecture.md §A-<slug>`).
#    #241 left the set unchanged: its tokens (the `**Fidelity:**` line and levels, `## Design departures`,
#    the ` · summary` / ` · group design` stamps, the `design-departure:` key) match none of these
#    patterns, so architecture.md §12's contract-token row records them instead.
grep -roE '<!-- [a-z0-9:-]+(:<N>)? -->|§P?[0-9]+(\.[0-9]+)?|GATHER_[A-Z]+|PERSIST_[A-Z]+|ctrl-freaq:[a-z-]+' \
  skills/ | sort | uniq -c

# 2. Retired v1 names — zero hits across skills/ scripts/ tests/ README.md .claude-plugin/
#    CLAUDE.md, outside the exemption table. The literals and the exemptions live in
#    tests/support/retired_tokens.py; this file is itself inside the scanned set, so run the scan
#    in its committed form rather than retyping the grep here.
python3 -m unittest tests.test_v1_retirement

# 3. Ref arithmetic in prompts — zero `git show <ref>:<path>` / `git grep <ref>` under skills/.
#    A bare `git show <commit>` single-commit diff view is permitted; only <ref>:<path> extraction
#    and `git grep <ref>` are banned (architecture.md §10; S7 adjudication (c)).
grep -rnE 'git +show +[^ ]+:|git +grep +[^-]' skills/

# 4. Raw `gh` writes / fetch-envelopes in prompts — every op that HAS a bundled script must go
#    through it (architecture.md §7 rule 7). Three sanctioned scriptless executors are the only
#    exceptions, all spec'd: `gh pr merge --match-head-commit <gated head>` (merge execution, always
#    pinned: the merger for a PR into the default branch, to the head its `check` read; the evaluator for any other,
#    to the head it gated), `gh pr ready --undo` (the draft flip: the evaluator's soft-reject, the merger's eject), `gh pr ready <N>` (resolver, the draft→ready flip —
#    on the last phase of a multi-phase issue, and on the epic integration PR once its story set
#    closes — without which the evaluator's draft guard deadlocks). Label creation
#    (`gh label create`) is likewise scriptless by design and stays inline. `gh issue develop`
#    (the branch↔issue link write) is deliberately OUTSIDE this grep's alternation AND
#    script-internal (prep_workspace_open/branching.py) — keep it out of skill fences
#    (tests/test_workspace_open_routing.py pins that), so the grep never needs widening.
grep -rnE 'gh +(issue|pr) +(create|edit|comment|review|close|reopen)|gh +api[^\n]*DELETE' skills/

# 5. Stack assumptions — every hit must be a gated integration or a labeled ≥2-stack example.
grep -rniE 'swift|xcode|xcb\.sh|foodjournal|rails|rspec|pytest' skills/

# 6. Banned shorthand — must return nothing.
grep -rnE '\bw/' skills/

# 7. Executable bit on every dispatched script (a 0644 script exits 126 at
#    ${CLAUDE_PLUGIN_ROOT} dispatch time, with no traceback).
python3 -m unittest tests.test_script_modes

# 8. Never resolve a review thread (#145) — zero hits for the thread resolve/unresolve mutation
#    across skills/ and scripts/, every line, prose included (skills/_shared/review-threads.md §11):
#    the reader counts this account's resolution as a human's only because the pipeline never makes
#    one. The literal lives only in the test, so run it in its committed form.
python3 -m unittest tests.test_review_threads_contract
```

Greps 3 and 4 are approximations run over the whole file; the committed per-skill tests
(`tests/test_<skill>_routing.py`) apply the same rules **fence-scoped**, so prose that *describes* a
banned form doesn't false-positive while a real command in a code fence does. When the grep and the
test disagree, the test is the contract.
