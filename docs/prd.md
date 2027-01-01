# ctrl-freaq — Product Requirements (v2)

Product truth for the **ctrl-freaq** Claude Code plugin, authored as the baseline for the v2
rewrite: it states the behavior the rewrite must preserve (derived from v1) and the requirements it
adds. Authoritative-but-mutable; changes route through the normal conflict gate. *What* and *why*
live here; *how* lives in [architecture.md](architecture.md); the migration itself in
[implementation.md](implementation.md).

## §1 Product overview & goals

ctrl-freaq turns GitHub issue delivery into a conveyor of operator-driven Claude Code
sessions — **draft → research → slice → design → plan → resolve → evaluate** — plus standalone maintenance tools.
Research, slicing and design are conditional detours off planning: the planner re-routes to one when an
issue needs it, rather than every issue passing through each.
Its outcomes:

- Every unit of work is captured as a well-formed, reviewed GitHub issue before code is written.
- Implementation happens against a verified, citable plan pinned to the code it was planned on.
- Every change lands on a write-protected `main` through a PR that has been health-checked and
  judged against the issue's Definition of done.
- The human operator decides at every consequential gate — and only there.

v2 goals, with the operator workflow preserved exactly: (1) every deterministic step is script
work, not model work; (2) the prompt surface is reduced to judgment and contracts; (3) a
session's loaded instructions contain no other type's flow — a router plus one playbook (§9.4);
(4) the deterministic layer is testable offline.

## §2 Personas & terminology

- **Operator** — the single human who starts each session (directly, or through the
  coordinator's one-click go-ahead, §6.8), answers gates, and approves persists and merges. Exactly one; see §3 non-goals.
- **Consuming repo** — the GitHub repository the pipeline works on. Any tech stack. Provides
  configuration via marker blocks in its `CLAUDE.md`/`COMMANDS.md`. Its `main` is write-protected:
  every change lands via PR.
- **Skills** — fixed names. Pipeline stages: `drafter`, `researcher`, `slicer`, `designer`, `planner`,
  `resolver`, `evaluator`. Standalone tools: `setup`, `question-sweep`, `question-resolver`, `doc-reviewer`,
  `requirements-gatherer`, `workspace-open`, `workspace-close`, `coordinator`, `review-report`, `review`, `merger`. Invoked as
  `/ctrl-freaq:<name>`.
- **Session** — one Claude Code run of one skill. **Handoff** — the summary + copy-pasteable
  next-command block a pipeline session emits on clean exit; the only bridge between sessions.
  Under the `coordinator` (§6.8) a stage session also messages the coordinator: milestone updates,
  each of its human-readable summaries verbatim (the planner's draft digest, labelled unreviewed, and its `## Plan summary`; the resolver's
  `## Plan summary`, Polish digest with finalisation's announcement of what it took, and `## Session summary`; the evaluator's verdict and merge
  plan), and a verbatim copy of its handoff. That channel copies what the stage already printed and
  carries notifications, and carries one thing the other way: the operator's own comment on a draft plan,
  forwarded word for word to the planner session (#304). It never carries state of its own.
- **Gate** — an explicit decision question put to the operator.
- **Router / playbook** — a skill's always-loaded routing prompt (the router) and the single
  on-demand flow document (the playbook) a session executes.
- **Currency** — whether recorded knowledge still matches the present state of the world (docs
  vs code, plan vs code, external facts vs today).
- **Workspace** — a git worktree under the consuming repo's `.worktrees/`. Two kinds: a **work
  workspace** (branch checkout, where changes are made — opened by the operator with
  `workspace-open`, the session started inside it, released with `workspace-close`; or opened and
  released by the `coordinator` as routine steps it announces in one line, the workspace scripts'
  own safety cards kept) and a
  **read workspace** (a pinned, read-only checkout, script-internal grounding plumbing).
- **Question registry** — the set of `question`-labelled issues; the registry of record for open
  questions (docs are sources, never the registry).

## §3 Scope

**In scope for v2:** all nine skills (v3 adds the two workspace tools, making eleven, the slicer, making twelve, the requirements-gatherer, making thirteen, the coordinator, making fourteen, and the review-report, making fifteen, and the review, making sixteen, and the designer pipeline stage, making seventeen, and the merger, making eighteen), the bundled scripts, the optional read-only board mod
(`hooks/`, §6.8), the shared cross-skill contracts, the plugin manifests, and offline tests for the
deterministic layer.

**Out of scope / non-goals:**

- No new pipeline stages beyond the `designer` (#201), a detour off planning; no reordering or merging of stages.
- No schema changes to persisted GitHub artifacts (§7); v1-written artifacts must remain readable
  by v2 and vice versa on the same issues and PRs.
- No autonomous chaining: a pipeline stage never starts another stage's session or crosses the
  session boundary itself (no `Skill` call to another stage, ever); re-routes are carried by the
  handoff for the operator to run. The one sanctioned starter is the operator-invoked
  `coordinator` (§6.8), which starts stage sessions only on the operator's word, each in its own
  fresh session — and, on the operator's click, a review session (#172), the standalone review
  tool run beside a resolver that keeps building past a highlighted phase (#257) or an evaluator
  waiting at its `Threads` card, or a merger session (#287), the standalone merger (§6.11) for an
  approved PR, or for all of an epic's approved stories at once (#290); no stage ever starts either — context isolation, the reason for this
  rule, is unchanged.
- No multi-operator concurrency features beyond what git and GitHub natively enforce.
- No stack-specific behavior in skills; stack knowledge lives only in consuming-repo
  configuration and gated integrations.
- Not a general-purpose GitHub client: a skill performs only the operations its stage requires.

## §4 Pipeline workflow requirements

- **§4.1 Session-per-stage.** Each pipeline stage runs in its own session with fresh context.
  Cross-session state travels only through GitHub artifacts (§7) and the handoff. The
  coordinator's message channel (§6.8) is not a third path: it carries verbatim copies of the
  stage's human-readable summaries and its handoff, and progress notifications, and, to the planner session, the operator's own comment
  on a draft plan, forwarded word for word (#304), nothing else. That comment is the operator speaking, not
  pipeline state: what it changes reaches later sessions only through the posted plan or the handoff. The
  board mod's `$.store` (its stage log, orientation cache, phase-paragraph cache and the stage-session sightings it records
  at each stage's start) and the coordinator prep's `<scratch>/envelope.json` feed file and
  `<scratch>/history-cache.json` (closed stories' `history`, which only the prep's own next run reads)
  and the per-issue phase files in `<scratch>/phases/` (each issue's per-phase detail and plan text,
  which the prep writes for the mod to read, #215), and, in a resolver session (#272), the resolver prep's own
  `<scratch>/envelope.json` feed and `<scratch>/phases/` files, the resolver's context ledger and each phase
  review's `pause-<N>/waiting.json` as the mod reads them, are state outside GitHub, and they are presentational only: no skill reads them, no script but the
  prep reads its own cache, and they never source a stage or a gate.
- **§4.2 Handoff.** On clean exit a pipeline skill emits a `## Handoff` per the shared handoff
  schema: cold-readable state using the closed-set state markers, plus the exact next command.
  A re-route to a prior stage carries a `Why:` line stating the evidence for the regression.
- **§4.3 Gates only for genuine decisions.** The operator is asked when a choice changes the
  outcome (scope, deviation, merge, destructive action) — never to confirm a fact a tool can
  derive. A mechanical blocker (auth failure, ambiguous state, dirty root) is presented as a
  single decision card with concrete options.
- **§4.4 Faithful reporting.** Sessions lead with the outcome; failures are reported verbatim
  with their evidence; skipped work is declared, not implied done.
- **§4.5 Design detour.** Before drafting a fresh plan for an issue with a user-facing surface and
  no approved design record, the planner asks the operator whether to design the interface first
  (#205). Accepting ends the planning session with nothing posted and a handoff to the designer
  (§5.7), which agrees the record with the operator and hands back to the planner; the detour is
  carried by that handoff, as a re-route to the researcher is. Declining plans as before. The planner
  never offers the detour once a plan exists, never for an epic, and never for an issue with no
  user-facing surface. A revise whose cited design record is now unapproved or gone asks instead whether
  to finish (or redo) the design or to plan without it; until the operator chooses, the posted plan keeps
  citing the last approved record.

## §5 Pipeline stage requirements

Operator-visible behavior each stage must provide. The detailed v1 behavior inventories that
ground these are produced by implementation step S1. Lettered items are individually citable
(e.g. §5.4(b)).

- **§5.1 drafter.**
  - (a) Captures informal feedback as a filed, template-conformant issue.
  - (b) Classifies bug / incomplete / feature / epic / question, asking only when signals
    genuinely conflict.
  - (c) Grounds framing in the consuming repo's PRD, surfacing contradicts / extends / gap
    tensions as a `## PRD impact` note and conflict gate.
  - (d) Runs an adversarial draft review before filing.
  - (e) *(Retired at #16 — see §5.6.)* The drafter drafts and revises **one** issue's body, an Epic's
    included, and decomposes nothing: splitting an epic into story issues is the slicer's, at epic
    altitude. The letter is kept rather than renumbered because §5.x letters are cited individually.
    (Its original wording — "with the epic body linking them" — was already superseded by the native
    parent/sub-issue relation at 3.1.0, which retired the `## Stories` checklist on a fresh epic.)
  - (f) Never silently absorbs an unresolved open question from a source doc: each is matched
    against the question registry (search before file), filed if untracked, and recorded on the
    build issue per disposition — `scoped-out`, `in-scope (blocked)` (with a native `blocked by`
    dependency), or `provisional-default`.
  - (g) Revise mode updates an existing issue while preserving its plan pointer.
  - (h) Nothing is filed or edited without operator confirmation.
- **§5.2 researcher.**
  - (a) Currency-driven external research: declines when no currency risk exists; otherwise
    derives research questions (broad mode) or answers the given ones (targeted mode).
  - (b) Produces a dossier comment with tiered, dated sources, validated by an isolated review
    before persisting.
  - (c) The dossier is input-not-authority: implications and tensions, never settled decisions.
  - (d) Revise mode refreshes an existing dossier — re-fetching moved sources, re-dating claims,
    answering newly posed questions — and replaces the prior comment.
- **§5.3 planner.**
  - (a) Produces a reviewed implementation plan as a durable issue comment, grounded on an
    explicitly recorded commit SHA (§8.4), citing docs by stable anchor and code by precedent.
  - (b) Locks its decisions and gates genuine tradeoffs to the operator.
  - (c) Declines to plan a change that requires no design decision (a single obvious edit with
    no alternatives worth recording).
  - (d) Epic plans pin cross-story contracts, declare their concurrency (a dependency graph, a
    file-overlap read, and concurrent sets, under `## Integration strategy`; the import-only
    `scripts/concurrency.py` reads the graph and the sets, every gate coming from the graph), and
    stay immutable. A story is planned once the stories
    its `start` edges name have merged, against the epic's then-current state, including what
    those stories actually delivered; the dependency graph and the file-overlap read bound which
    stories plan and build concurrently, rather than every story waiting on every predecessor.
  - (e) Revise mode reconciles the existing plan against thread, PR, and DoD state.
  - (f) Never resolves an open question itself.
  - (g) Before recording any open question as unfiled it searches the question registry; a
    tracked question is always cited by its issue number.
  - (h) Handoffs render the open-questions line in every session shape, including combined
    epic + story sessions.
  - (i) Declares a review level per phase (`## Review level`: `medium`, `high` or `xhigh`) from the
    phase's blast radius, which the resolver reviews at and may only raise (§5.4(e)). The plan's grammar
    keeps those three at every rigor level (#198); what a pass reviews at below `full` is §5.4(e)'s.
  - (j) The plan reviewer checks an epic plan's concurrency declaration; an absent or malformed
    declaration falls back to the serial `## Story breakdown` order, each story waiting on the one
    before it.
  - (k) Offers the design detour (§4.5) as a consent card on the fresh routes, at every rigor level, and
    asks its revise variant on a revise whose cited design record is unapproved or missing.
  - (l) When a trusted, approved design record exists, the plan's `## UI decisions` cite it — a
    `Design target:` line naming the record and its content fingerprint, and the record's state ids on
    each UI decision — and the plan reviewer checks both against the record. The record is the intent the
    operator agreed before planning (#241): each state line is the agreement on what users see and do
    (flows, states, copy, layout), and its capture illustrates it to the fidelity the repo's
    `<!-- ui-prototype -->` block declares on its `**Fidelity:**` line (`state-text`, `arrangement` or
    `capture`, set by the repo's owner through setup; there is no default level). It never binds the
    prototype's code structure. A UI decision that departs from what a recorded state binds at that level is
    a deviation the operator agrees to (`DEVIATION (agreed <date>)`, citing the state ids), never silent;
    with no level the planner plans against everything the record shows and names `/ctrl-freaq:setup`. A
    revise adopts a revised record by re-citing it.
  - (m) Shows the operator the draft as its plan review starts (#304), once per plan drafted, on every
    route and at every rigor level: a digest in the plan summary's shape, labelled unreviewed and not
    posted, linking the full draft. The review never waits for a reply. Every comment made before the plan
    posts is settled first — a question answered, a change applied or refused with the reason — with no new
    card, and a change of substance gets a review pass outside the pass cap. The final summary says what
    changed since that draft, or that nothing of substance did.
- **§5.4 resolver.**
  - (a) Implements exactly one issue per session against its verified plan.
  - (b) Before building: audits fitness (including plan-vs-code currency) and hard-refuses an
    issue whose open questions leave it `in-scope (blocked)` with the blocking question still
    open.
  - (c) Builds only in the work workspace the session was started in, verified at session
    start (§8.3); refuses on a mismatched, stale, or root-seated checkout.
  - (d) Projects Definition-of-done ticks with annotations as phases ship.
  - (e) Loops with code review until approved (at `full` rigor — the default, and today's behaviour; the closed set `full` | `medium` | `light`,
    resolved per issue by `scripts/rigor.py` from the `<!-- ctrl-freaq-rigor -->` block and `rigor:*`
    labels, #198, `docs/architecture.md` §8 — and each statement below holds at `full`), recording each classified finding on a fixed-shape
    line in its loop comment that a script can read (§6.9; the record's contract,
    [`skills/_shared/review-loop-record.md`](../skills/_shared/review-loop-record.md), lists the few items
    that take none). The reviewer receives the consuming repo's own review guidance
    (`<!-- issue-resolver-review-guidance -->`, owner-written, §6.1) as context. Polish the loop leaves is
    recorded in the PR body's `## Polish` ledger
    ([`skills/_shared/polish-ledger.md`](../skills/_shared/polish-ledger.md)); on the final pass, before the push, the resolver's
    finalisation takes its own recommendations for it (apply, file or drop) and announces them, asking the operator only
    about a re-plan, and the evaluator is the backstop (#275). A finding whose claim would be defect-tier and which
    the resolver dismisses as refuted, plan-settled or of no shown cost is checked by a context-blind
    pass, and an overturned dismissal returns to the loop. On the final pass, before the push, it
    runs the security pass, which must list every changed file it read; a file left unread after one
    re-dispatch means the pass did not complete. Each finding is fixed in one more reviewed round or
    left open with any proposed dismissal noted, for the operator to dismiss on its review thread at
    evaluation (§5.5(e)), and is recorded in the PR body's
    `## Security review` record
    ([`skills/_shared/security-review.md`](../skills/_shared/security-review.md)), which leaves a
    consuming repo's own section under a similar heading untouched; one left unfixed (an
    accepted stall) is recorded open, and the evaluator blocks on it. Each pass reviews at the level
    the plan's `## Review level` declares for the phase from its blast radius (`high` when it declares
    none; the final cumulative pass at the highest any phase declared), raised one step, at most to
    `xhigh`, when the diff touches a declared sensitive path (or that path's read fails), or a
    context-blind judgment of the diff finds a blast radius the plan's level did not account for; a
    file outside the plan's `## Changes (file-level)` and `## Test plan` is recorded, never a raise
    (#218), and a line or file count sets nothing. Below `full`:
    `medium` loops at most 4 rounds per pass (a last permitted round that found a defect fixes it and
    ends the loop in a `budget` exit, else the loop settles), lists polish
    instead of fixing it, and reviews every pass at its declared level (an undeclared one at `medium`),
    with no raise: it drops the judgment; it
    keeps the dismissal check and the resolver's polish triage. `light` reviews at a script-issued
    `low` that only a sensitive path changes, loops at most 2 rounds, and drops the dismissal check and
    the `Polish` card (its entries are recorded `unasked`); its security fix round is reviewed at `low`.
    A pass whose diff touches a declared sensitive path, or that changes the rigor block or the
    `<!-- ui-prototype -->` block (#241), runs on `full` rules. The level and why
    are recorded in the loop comment, and the PR body states the change's `## Risk` and
    `## How to revert`, which later phases keep current
    ([`skills/resolver/references/review-level.md`](../skills/resolver/references/review-level.md) §4),
    and gives each file outside the plan its own reason in `## Out-of-plan changes`, and each plan
    deviation the operator decided on a card its line in `## Decided deviations` (#181), which the
    evaluator reads so it re-asks no decided question, and each recorded design state the build departs
    from on purpose, at the declared fidelity, its line in `## Design departures` (#241) — the departure, the
    aspect it changes and the reason found after the design — which the build check reads, on a trusted PR
    body only, to tell an explained difference from an unexplained one. Its review loop's first
    round reads the PR's review threads and conversation, the trusted authors' text only, and after
    the push it replies in each thread that round addressed; it opens threads only at a highlighted
    phase's review (§5.4(f), #257), posted like the evaluator's (§5.5(e)), and never resolves or unresolves one
    ([`skills/_shared/review-threads.md`](../skills/_shared/review-threads.md)).
    The loop's first `code-review` runs while the pre-push tests do (#301): the static checks and the test
    selection still finish first, the phase's work is committed, and the selected tests then run in the
    background while the session only reads. It takes their result before its first edit, any other test run,
    the end of the loop or the push, so nothing is edited under a running suite, and nothing is pushed until
    the gate is green, its only failures are known pre-existing ones, or the operator has accepted the result; a
    re-plan, restructure or abort exit pushes what is committed and says so. Test failures join the first fix
    round as defects. A host that cannot run a command in the background, or a test command delegated to a build
    sub-agent, keeps the tests ahead of the review. The PR body's script-written `Test gate:` line records the
    outcome (passed, none selected, accepted by the operator, failed or unfinished) at the pushed commit, and a
    later session that builds nothing runs the gate itself unless a settled line names exactly the commit it
    starts from ([`skills/resolver/references/test-overlap.md`](../skills/resolver/references/test-overlap.md)).
    None of these PR-side records but `## Decided deviations` and `## Design departures` is a §7 frozen
    artifact: each is defined by its contract file.
  - (f) Multi-phase issues ship their phases onto one PR, one push per phase (plus the CI step's fix pushes on the
    final pass, (j)), tracked in a
    `## Phase tracker` section of the PR body (§7). One session ships phases in turn — each with
    its own push, tick, and review — until an operator phase, the last phase, `--pause` or its context
    rule ends it. A phase is **highlighted** (#257) when the plan marks it `checkpoint: highlight` (naming its
    category, #219; a `pause` written before #257 reads as `highlight` with its category, so no posted plan needs
    a revise) or sets no key, a warning
    sign fired during its pass, or its shipped diff raised its review level (a declared sensitive path,
    or the judgment of what the diff reaches); these signals only add
    highlights. A seam only later phases of the same plan build on is not a highlight category by itself: the plan
    pins its shape, and the review loop, the final cumulative pass and the evaluator review it. Below `full`, `medium` and `light` keep the `checkpoint:` key and warning signs, a raise
    reaching either only on the `full` rules a sensitive path or a failed sensitive read puts the pass on. At both, a `budget` exit is a warning sign, named in the PR body as an override is, and
    reaches the operator through the S7 confirmation as one follow-up to re-check the fixes no later S5.1
    round checked; so is any defect the level leaves open unfixed (one the last permitted round could
    not fix, or one a one-time review found), which reaches it there as its own follow-up. A highlight never
    stops the session — the operator accepts rework over a stop, since nothing deploys before merge (#257). The
    resolver announces a highlighted phase as it starts it, naming its category and what to watch; after the push
    it posts the phase's phase-stamped review with at least one merge-gating `highlight` review thread anchored on
    that phase's diff (a script fallback anchors it on the phase's first shipped file when no named site is in the
    diff), prints the phase-end line — the phase link, the thread count and the `/ctrl-freaq:review #<issue>
    --phase <N>` command with its folder — and goes on. The operator answers when they choose: a thread on an
    earlier shipped phase left `changes-requested` makes the next pass a **changes round** on that phase, based at
    the pushed head, before any later phase builds, and a chat message mid-phase is acted on once the current fix
    round commits, as changes-required notes on the phase it names. Neither raises a card. Session length is a
    separate rule the resolver applies to its own context usage,
    measured against the host-reported auto-compact point: under 65% it may go on to the next phase;
    from 65% it finishes the current phase and
    ends; a reading from 90% taken mid-phase (after a review-loop round) stops it there, commits locally without pushing, records the phase as
    interrupted, and hands off to a resolver re-entry that resumes it. A host without a usage tool
    runs to the last phase or an operator phase, as it does past a `continue` phase. `--pause` ends the session
    after every phase, without a card. A session that re-routes after a phase shipped (an answer it was given lets
    the phase ship, then sends the plan or the issue back) still posts that phase's review when a signal highlighted
    it, before its re-route handoff, as a session ending on context or `--pause` does: the evaluator's backstop posts
    only the highlights the plan asked for, so a warning sign's would otherwise never post.
    **The build check** (#206). When the plan cites an approved design record (its `## UI decisions`
    `Design target:` line, §5.3 (l)), it names the phase where the target's states first appear in the
    real build on a `- Build check: phase <N>` line, and when that phase is not the last it is highlighted as
    `checkpoint: highlight · experience` (the `experience` category; a build-check phase that also falls
    in an earlier category names that one, and the check still runs, since it keys on the `Build check:`
    line). At that phase's review the resolver captures the build's states the way the repo's
    `<!-- ui-prototype -->` block says, and a context-blind sub-agent compares them with the trusted
    `<!-- ux-design:v1 -->` record's captures state by state at the block's declared fidelity, given the
    block's own prose on how this repo's prototypes are read (what is annotation, whether sample data is
    illustrative, whether shared components are drawn) and nothing about the build — only what the record
    binds at that level (flows, states, copy, layout), never usability opinions, each difference reported
    with its aspect (#241). A second context-blind sub-agent, never the build's author, classifies each
    difference **explained** — covered by a departure the PR body's `## Design departures` declares on that
    state and aspect, by a deviation the plan's `## UI decisions` records as agreed for that state, or by a
    `## Decided deviations` entry — or **unexplained**, per difference and never per state, and a script
    enforces the coverage, so a difference no explanation clearly covers, or any unread input, is
    unexplained. The explained differences post as one design **summary** thread the operator approves
    once; each unexplained one is a `design` review thread on the phase's review (states whose differences
    sit on one site sharing one **design group** thread), while the phase-end announcement lists each state's
    explained and unexplained differences with both captures, and the session keeps building. Each design
    thread shows the record's capture and the build's side by side as images GitHub renders, with the difference
    as the caption (#237): before the review posts, the build's capture — and a record capture held as a repo
    path — is uploaded through one script-written PR comment, idempotent per head, target, state and side, and a
    capture whose upload does not land keeps a labelled fallback (the build's local path, the record file linked
    at the judged head) without blocking or retiring the thread, the run naming each one. When the
    build-check phase is the last or only one, the comparison runs at the resolver's final pass instead,
    after the push: its threads post as a phase-stamped **design-only review**, which posts no highlight
    thread and holds nothing, so the last phase still ends with the ready flip. When the comparison cannot run (the plan's target is not the record that stands, the repo
    declares no `<!-- ui-prototype -->` block or a block with no readable `**Fidelity:**` level, or a step
    fails), no design thread posts and the phase's
    review and its end announcement, or the final pass's body-only design review and session summary, name the reason and its
    route (the planner for a revised record or a build-check phase the plan cannot place, the designer for an unapproved or missing one, setup for no block or no level — a missing or a malformed line); none adds a stop.
    There is no default level, so a repo whose block predates the line holds every design check until setup
    is re-run and its owner records one (#241).
    Design threads post at every rigor level. A reusable UX convention the operator states while reviewing a
    design item, or any item of the build-check phase's `--phase` review walk, files at once, on the review
    tool's `Convention` consent card, as the same ui-design doc follow-up the designer offers (§5.7(g);
    [`skills/review/playbooks/review-flow.md`](../skills/review/playbooks/review-flow.md) §2a), since a later
    review may never come.
  - (g) Comment-only outcomes are supported without code changes.
  - (h) When the plan does not survive contact with the code, re-routes to the planner or
    drafter with the evidence.
  - (i) On an epic target it ships no code — it carries the integration branch's lifecycle, and
    opens the integration PR **early, as a draft**, as soon as that branch is ahead of the default
    branch: the operator gets a reviewable view of overall epic progress from the first landed
    story rather than only after the last one closes. The PR's body is refreshed on each epic run;
    the review loop and the draft→ready flip happen once, when the story set closes and the epic's
    Definition of done is verifiable. Draft state is what keeps a mid-flight epic out of the
    evaluator (§5.5, which refuses a draft PR).
  - (j) **The CI step** (#283). On the final pass of a standard or story issue, after its push, the resolver watches
    the PR's checks at the pushed head from its main loop, as the evaluator's CI overlap does, and posts its other
    writes while CI runs; the step joins before the handoff and the ready flip. It is a step, not a phase: no
    `## Phases` entry, tracker row, `closes-dod` projection or checkpoint. A script reads the facts — whether checks
    registered (a bounded re-read plus the base tip's check rollup tell "no CI" from "not registered yet"), how they
    ended, each failing check's result on the base tip, and the failed jobs' logs, which reach every prompt by path,
    as data. A context-blind sub-agent judges each failure's cause (`pr`, `base` — only where the base tip shows the
    check failing too — `flaky` or `environment`, and for `pr` an intent), and the script, not the model, turns each
    cause into a route. A `base` failure is recorded as a known failure and filed or matched to an open issue. A `pr`
    failure is run locally first, and only one the resolver reproduces goes to fix design: one it reports as a plan
    conflict or an unsettled intent re-routes to the planner with the failure named, and one in reach is fixed in a
    cycle treated as code — the edit, the targeted gate including the failing tests, one `code-review` over the
    cumulative diff, the security pass, a PR-body refresh keeping `## Out-of-plan changes`, `## Risk`, `## How to
    revert` and the `Rigor:` and `Test gate:` lines true at the new head — then a push CI checks again, at most three CI runs per session.
    Every other failure, one it cannot reproduce or design, and a third red run go to the operator on one **Tests red**
    card (Push with reds / Defer the tests / Restructure). The PR body's `## CI failures` records each failing check's
    outcome, the cycle's review findings under it, and every failure the targeted gate let through that the resolver
    reproduced. It runs at every rigor level; at the context rule's wrap band it never starts, and a skipped step
    (no CI, checks not registered, an unreadable read, a moved head) is announced and named in the session summary and
    the handoff, leaving CI to the evaluator, whose health gate (§5.5(b)) stays the backstop. The epic and
    comment-only routes run no CI step
    ([`skills/resolver/references/ci-watch.md`](../skills/resolver/references/ci-watch.md)).
- **§5.5 evaluator.**
  - (a) The verdict authority for every PR, and the merge authority for none: the merger merges every approved PR,
    into any branch (§6.11, #287, #290).
  - (b) Runs the health gate (CI plus the consuming repo's configured checks), caching the
    result per head SHA in the `<!-- pr-evaluator-health-cache:v1 -->` comment (§7).
    When CI is still running at the opening, the evaluation, security review and review threads
    run alongside it and post their threads, and the threads gate and the verdict wait for CI's
    result and an unmoved head.
  - (c) Verifies DoD ticks against their annotations, un-ticking with a sticky veto on mismatch.
  - (d) Judges scope match, doc grounding, and plan adherence.
  - (e) Issues APPROVE or COMMENT review actions and never approves its own PR.
    It never approves while a security finding is open: each finding clears only by a fix or by
    a person's dismissal with a recorded reason, and it reruns the security pass unless the PR
    body records one at the gated head, or at an earlier head whose own changes a base-only update
    carried unchanged to the gated head, on a PR the evaluator's own account opened. It posts the code
    most worth a look — sensitive-path matches, files outside the plan, sites the blast-radius
    judgment cites, open security findings — as review threads at the gated head, chosen by script and
    capped. It also posts, uncapped and at every rigor level, a `highlight` thread for each phase the plan
    highlights that shipped with none (a resolver session that crashed or ran out of context before its phase
    review posted one, or one whose highlighted file has since left the diff), never duplicating one the resolver
    posted, and none for a phase a pre-#257 pause review already covered (#257). Which kinds post follows the rigor level (§5.4(e)): `medium` drops the blast-radius judgment's
    sites, and `light` keeps only open security findings, design differences and highlights and drops the triage below; at either level a
    sensitive-path match, or another author's PR whose author is not trusted, runs on `full` rules, and the gate itself is unchanged. Files outside the plan that the plan named by a unique basename, or that the repo marks
    generated at both base and head, get no thread; the rest that a triage sub-agent calls routine (a test,
    fixture or mechanical fallout of planned code) share one batched thread a person still resolves, and a
    reply can split a file out into its own (#163). A batch whose every member is a test or fixture is
    **advisory**: listed, but while unreviewed or superseded it does not hold approval, so a wrong test-or-fixture verdict
    can let a file merge unacknowledged, the cost accepted to spare the operator acknowledging test churn; a
    fallout member keeps a batch gating, and an advisory batch with a change request still soft-rejects.
    A batch is re-checked on every evaluator run with a readable triage, so one that stops being all tests and
    fixtures gates again; a resolver phase review opens no out-of-plan or batch thread and re-cuts no batch (#218). A test the triage ties to another out-of-plan file rides that file's new thread, and files whose
    only signal is a sensitive-path match share one thread per declared pattern; a per-file thread posted
    before that is never folded into one (#181). It never approves until every gating thread is
    accepted with its code unchanged since — resolved by a trusted account, or answered by the operator's
    `accept` or `dismiss` decision reply, which a chat session records from the operator's consent-card
    answer (#169); a `changes` decision reply requests changes instead — (a thread
    a trusted pipeline successor replaces no longer gates, unless a trusted human comments on it after the
    replacement, and nor does one a trusted review stamp retired — a design thread only by the stamp of the pipeline's
    own account, the one reading it — unless a trusted human comments on it after that review, #206), nor while a thread a trusted human opened is unresolved and carries no standing `accept`
    or `dismiss` decision reply of the operator's, nor on a failed thread read. The decision reply widens the
    #145 rule by the operator's choice, to remove the trip to GitHub: it is as trustworthy as the evaluator's
    `Security` consent card and weaker than a resolution (`skills/_shared/review-threads.md` §5). A pipeline
    thread whose code moved while it was unreviewed (no one had accepted it and no person's reply waited on
    the resolver) is replaced by a fresh one; one carrying a person's change request stays until the resolver answers it. A trusted reply on a security finding's own
    thread that says to dismiss it, resolved, or the operator's `dismiss` decision reply on it, is that
    finding's dismissal, re-read from the thread on every run; a consent card collects it only for a finding
    no thread can anchor or a thread accepted with no dismissal reply (resolved, or by an `accept` decision
    reply). **The build check** (#206): when the PR's closing issue's plan (on a PR into a non-default base — every
    story PR — which records none, the branch's own issue's) cites the approved design record
    that stands, the evaluator makes the resolver's comparison (§5.4(f)) again at the gated head — the build's
    states captured as the repo's `<!-- ui-prototype -->` block says, compared state by state with the
    record's captures by a context-blind sub-agent at the block's declared fidelity, and each difference
    classified explained or unexplained as there (#241) — at every rigor level and on every PR but an
    epic-integration one (each story checked its own build). The explained differences post as one design
    **summary** thread listing each departure, its reason and the differences it covers; one approval — an
    `accept` decision or a resolution — clears them all, and adding, removing or re-wording a departure (or
    covering a new state or aspect) re-cuts the summary into a successor that asks afresh — only on a settled
    run, one whose comparison covered every recorded state and whose classification was read for every difference
    with nothing untrusted dropped, so a failed
    step never drops an approval. Each unexplained
    difference is a `design` review thread (states on one site sharing one design group thread) showing
    both captures side by side, the build's uploaded as at the resolver's phase review (§5.4(f), #237). An unexplained
    difference clears with an `accept` decision — or a resolution — when the operator says the build is right as it
    is: an accepted design thread or design group stops holding the evaluator like any other accepted thread, while
    its anchored code is unchanged, and the design record stays as approved (#270, the operator's decision on
    2026-12-03). It also clears with a fix (a later comparison at the same target reports the state matching, which
    retires it), or with a departure the resolver declares itself (the next check classifies it explained, retiring
    its thread and moving it to the summary). A designer revise plus a planner revise stays the route for changing
    the design itself; it is needed to clear neither an accepted difference nor an explained departure. The
    decision-reply set is unchanged. Departures count only on a trusted PR body (the PR body's other records'
    terms): on another author's untrusted PR no departure and no decided deviation explains a difference, so
    only the plan's agreed UI deviations still do and every other difference gates on its own thread. It never approves while the plan cites a record that is not the one that
    stands (routing to the planner for a revised record or a build-check phase the plan cannot place, to the designer for an unapproved or missing one), while
    the repo declares no `<!-- ui-prototype -->` block, or a block with no readable `**Fidelity:**` level
    (routing to setup; there is no default level, #241), for a plan that cites a target, while a step of the
    comparison failed or its verdict is unread, or while a recorded state is uncovered or a difference has no
    site in the diff (the last a soft-reject to the resolver naming those states; the others hold at the
    approval). The pipeline never resolves
    or unresolves a thread ([`skills/_shared/review-threads.md`](../skills/_shared/review-threads.md)).
  - (f) **It approves a PR and never merges it** (#287, #290), whatever branch it is into. The per-PR-type policy
    (default `ask`) decides whether the approval waits on the operator's Approve card, which is that PR's operator gate.
    After the answer it reads the PR once more and stops before approving one the merger
    would refuse, then writes the verdict record (§7), which is what queues the PR, posts the review and hands off
    to the merger as `merge: queued`. An approval no comment can record is not queued: `merge: skipped
    (no-record)`, and it goes to a fresh evaluation. It covers only the head it gated: a head that moved during the run stops it
    (`head-moved`), and a fresh evaluator session re-gates the new one. Findings to file after the merge
    are left in the PR body as `To file:` lines (`skills/_shared/follow-ups-section.md`).
    On a standard or story PR whose base has moved, the evaluator brings it in itself at the evaluation's opening
    (#255): it merges the base into the PR
    branch in its own worktree (`workspace.py sync-base`, never a rebase), gates the new head — health,
    live review threads, the merge guard and policy — and reviews a **base-only update** by
    carry-forward: when a script fact proves every commit since the head this account approved is a
    clean merge of base commits touching none of the PR's files, with its issues, plans and rigor
    unchanged, the earlier evaluation is carried instead of repeated, recorded in an
    `<!-- evaluator-verdict:v1 -->` PR comment (§7). It updates at most three times a session. A base that moves later is
    the merger's to bring in, except where the approval would record no issue, since the merger can never carry that one
    to a new head: it stops as `base-moved`, as an opening update that cannot run does. A conflicting
    branch (`DIRTY`) stops it too, until the conflict is resolved and pushed. The epic-integration PR gets no base
    update and no carry: its `base-moved` and `DIRTY` go to the resolver's epic drift rectification before any approval.
    A PR whose changed paths match the repo's declared sensitive paths
    (`<!-- pr-evaluator-sensitive-paths -->`), or that changes that declaration itself, is approved only
    through the operator gate, whatever its type's policy (#96); so is any PR when the declaration
    cannot be read, or carries a line no pattern parses from, any PR that changes the rigor block
    (`<!-- ctrl-freaq-rigor -->`, §5.4(e), #198), and any PR that changes its own `<!-- ui-prototype -->`
    block (#241), whose fidelity level and reading prose the design check judges that PR's build by.
  - (g) Moved to the merger (§6.11, #290): recording a merged story in the epic delivery log and closing it. The letter stays, since
    §5.x letters are cited individually elsewhere.
  - (h) Leaves the work workspace in place and hands over no command to release it: the merger still works in that
    worktree, and gives the `workspace-close` command (the one reclamation path — merged, abandoned, or mis-opened) in
    its summary once the PR has merged (#287, #290).
- **§5.6 slicer.** Appended after §5.5 rather than inserted at its conceptual position: §5.x numbers
  are cited individually elsewhere (e.g. §5.4(b), §5.5(f)), so renumbering would dangle those
  references. The conceptual order is drafter → researcher → **slicer** → planner.
  - (a) Cuts ONE filed issue into ordered, operator-approved children and files them as native
    sub-issues via the single write path, in approved order (creation order is display order —
    sub-issues append). **One operation at two altitudes** (#16), differing in exactly one parameter —
    the independence bar, set by whether the child gets its own branch and PR: a story or standalone
    issue cuts into **deliverable slices** (*demonstrable*), an epic cuts into **stories**
    (*shippable*). The bar is stated once, in the method reference; the flow reads it as
    `vector.altitude` rather than forking.
  - (b) Reachable two ways: operator invocation, and a planner re-route from the seam gate's shape
    triage — with two or more *demonstrable*-independent milestones, when the operator chooses
    "Slice first" over the recommended multi-phase plan, it cuts slices; with *shippable*-independent
    seams it promotes the issue to an Epic and cuts stories (both of the gate's off-ramps land here
    since #16). It hands back to the planner, whose phases then map onto the slices (`sub-issue:`).
  - (b1) **A slice is a milestone, not an increment.** Every increment becomes a phase of the parent's
    plan whether or not it is sliced, so a slice must earn its issue by what only an issue buys: a
    milestone a stakeholder tracks on the board, with its own acceptance criteria. A story-altitude
    cut that leaves one milestone files **nothing** (the *no cut* exit, behind its own operator card)
    and hands back for a multi-phase plan.
  - (b2) **Promotion.** On the epic-shaped off-ramp it rewrites the target's body as an Epic, rewrites
    its title to carry the `Epic:` prefix (classification is lexical, so a promotion that skipped the
    title would leave the target reading as a non-epic), and swaps
    its type label, behind its **own** explicit diff-and-confirm gate ahead of the cut's write gate —
    a body rewrite is destructive where a `create` is not. Declining leaves the target untouched.
  - (b3) **Epic over existing issues.** Adopts already-filed issues as an epic's children through the
    single write path (`gh_persist.py add-parent`, the one after-the-fact parenting write), reporting
    each candidate's live state — and never silently moving an issue out of another parent.
  - (b4) **Adversarially reviewed before the operator sees it.** A context-blind cut reviewer (§8)
    holds the ordering and sizing judgment for both altitudes, including the bookend-slot check at
    epic altitude and the one-milestone merge (or no-cut) signal at story altitude; findings resolve under a pass cap and a circular guard. This is the judgment that
    previously lived as dimensions 5 and 7 of the drafter's issue reviewer.
  - (c) **Grounding gate.** Refuses to decompose without adequate grounding, and every slice cites
    what it derives from. Grounding sources are the consuming repo's own declaration (the
    `<!-- doc-catalogue -->` block, §7) or sources the operator names at invocation — never
    plugin-side paths. A slice that can cite nothing is surfaced, never filed.
  - (d) **Write gate.** Zero GitHub mutations before one explicit confirmation of the full cut (§8.2).
    A partial failure after the gate reports exactly what landed and never claims completion.
  - (e) **Resume, don't duplicate.** Re-running against a partially-sliced issue detects the existing
    slices and cuts only the remainder.
  - (f) The **cut** never edits the parent issue's body. Child detail lives only in child bodies; no
    `## Slices` section is written. Exactly three parent-body writes are sanctioned, each behind its own
    explicit gate and never as a side effect of filing: the promotion rewrite (b2), reconciling a
    legacy `## Stories` checklist on an epic that has no native relation for those entries, and the
    `## Background` note recording an omitted bookend story and its reason.
  - (g) Refuses, with a reason, on a target that is itself a slice (**never slice a slice**), is a
    `question`, is closed, or is blocked by an open native blocker or an `in-scope (blocked)` open
    question read from live state. An **epic is not refused** since #16 — it is the epic-altitude
    happy path.
  - (h) Slices are **phase markers**, not sub-stories: the resolver ships each as a phase on the
    parent's branch and closes it as its last serving phase lands, so the parent's rollup is a live
    progress record ([`skills/_shared/epic-story-hierarchy.md`](../skills/_shared/epic-story-hierarchy.md)).
    The merger, which merges the PR, is a merge-time backstop only (§6.11).
- **§5.7 designer.** Appended after §5.6, like it, so the §5.x letters cited elsewhere keep their
  numbers. The conceptual position is a detour off planning, beside the researcher: an issue whose user
  interface should be agreed before it is planned or built is designed here, and the stage hands back to
  the planner.
  - (a) Runs an iterative session with the operator on a working prototype, built and run as the
    consuming repo's `<!-- ui-prototype -->` block declares. The prototype is revised on the operator's
    pushback until they approve it. No skill prompt prescribes where a prototype lives, what it is built
    with or how a state is captured. With no block, the designer asks the operator how to prototype for
    this session, and its handoff points at `setup` to record the answer as the block. It has no
    built-in fallback. When the block declares where the repo's existing prototypes live (its optional
    `Existing prototypes:` patterns, #227), a prep lists the tracked files that fit and the session matches
    the issue to one from the issue's own text: a match is adopted as the design target, run in place rather
    than rebuilt, and no match or several are put to the operator. With no declaration nothing is listed.
  - (b) Grounds on the repo's `role: ui-design` catalogue documents at the authority the repo declares.
    A conflict with a `binding` one is raised to the operator, who either conforms the design to it or
    ends the session to change the document; it is never designed past. A divergence from an
    `informative` one is announced. With no such document, the session works from the operator's
    answers alone.
  - (c) Records the approved target in a `<!-- ux-design:v1 -->` design record on the issue
    ([`skills/_shared/design-record.md`](../skills/_shared/design-record.md)). The record holds the agreed
    states (empty, loading and error proposed for every surface, dropped only when the operator says one
    cannot occur), a capture of each, where the prototype lives and the operator's approval. It counts as
    approved only when every agreed state has a capture attached or stored where the block says, and an
    approved record is never written with a capture that did not upload.
  - (d) A re-run on an issue with a record revises the target in place of a second record, changing
    only what the operator pushes back on; a record left `pending` by an interrupted session goes
    straight back to the approval.
  - (e) Prototype writes follow §8, decided on what the session writes rather than where a prototype lives
    (#227): a session at the project root writes nothing tracked — an existing tracked prototype it adopts is
    only read in place — and a prototype or capture the session writes to tracked files lives on the issue's
    own branch, in the worktree `workspace-open` opens, committed and pushed before the record posts.
  - (f) A record and a `## Handoff` back to the planner (`/ctrl-freaq:planner #N`) come only from the
    operator's approval. A session that ends before it — to change a `binding` document, to open the
    issue's worktree, or because the operator stopped — posts nothing and emits no handoff.
  - (g) A reusable UX convention the operator states while designing (#207) — about what users see or do,
    worded as holding beyond this issue — is noted without stopping and, after the approving write, offered
    on a consent card as a follow-up issue that updates the repo's `role: ui-design` doc, filed through the
    drafter proxy ([`skills/_shared/follow-up-filing.md`](../skills/_shared/follow-up-filing.md) "UX
    conventions — the ui-design doc follow-up"); the doc change lands through that issue's own PR. A
    session that ends without approval files none.
  - (h) At the approval (#279) the operator sees the designs themselves, not a list of file references:
    before the approval card, the designer stages the record as it will post, and a script
    (`design_record.py page`) builds one local page from it, from a template kept in this repo, showing every
    agreed state's id, description and capture as an image. Each capture is the one its state line will post,
    wherever it lives — a file in the session's scratch dir, a path in the block's capture store, or an
    attachment already on a posted record. The page keeps the review walk's design page's safety properties
    (escaped values, local image copies shown as images only, a policy that loads nothing from the network, no
    input collected). It opens in the host's browser pane where the session has one, and otherwise its path is
    printed; the text state list stays beside the card. A capture the page cannot show says why and keeps its
    state on the page, **Keep iterating** rebuilds the page before the card is asked again, and a page that
    cannot be built never blocks the approval.

## §6 Standalone tool requirements

All eleven run only on explicit invocation and end with a plain summary — not a pipeline handoff. The
coordinator's start of a review or merger session on the operator's click is that invocation, relayed.
The five report-then-apply tools change nothing without the operator seeing the proposal;
tracked-file edits follow §8.2: staged in a workspace, with the landing offered as a final gate
(the requirements-gatherer, §6.7, edits no tracked files — its one write surface is a gated
issue-body edit). The two workspace tools (§6.5/§6.6) edit no tracked files either — their
action is the workspace lifecycle itself, and the explicit invocation is the authorization. The
coordinator (§6.8) drives the same open, close and sync logic, with no consent card of its own:
an open and the epic sync run on the operator's click of the stage go-ahead that names them, a
close runs as a routine step announced in one line, and the workspace cores' safety decisions
(`BRANCH_IN_USE`; dirty, unpushed or diverged state; `cwd_inside_target`) still render as cards. The
review-report (§6.9) writes nothing at all: it only reads. The review (§6.10) writes only decision
replies in review threads and follow-up issues through the drafter. The merger (§6.11) asks one card before it
merges anything.

- **§6.1 setup.** Proposes and reconciles the consuming repo's configuration blocks: inventories
  existing blocks, drafts grounded candidates from repo evidence, interviews the operator for
  what can't be inferred, and validates what it wrote. Among them it proposes and reconciles the
  sensitive-path declaration — the CI definitions found in the tree plus whatever the operator names.
  It seeds and re-ingests the user-owned review-guidance block (#99) and proposes entries in it for the
  finding classes that recur in the repo's review loop, reading that history through review-report's
  core (§6.9) — on two labelled bases, never pooled, and only through the report-then-apply landing.
  For a repo with a user-facing UI it proposes the user-owned `<!-- ui-prototype -->` block (#203), saying
  how the repo prototypes, drafted from repo evidence and the operator's answers, seeded when absent and
  re-ingested when present, through the same report-then-apply landing. The block's `**Fidelity:**` level
  (#241) is the owner's: setup asks for it on a `Fidelity` consent card that recommends none of the three
  levels, never infers it, keeps a readable line on re-ingest and asks again for a missing or malformed one,
  and drafts the block's prose on how its prototypes are read (built from the app's own components or
  standalone, realistic or placeholder sample data, whether prototypes carry notes) from evidence, asking
  when the evidence is silent. It asks on a `Voice` consent card (#250), recommending neither answer, whether
  to keep the default voice of the pipeline's messages to the operator (`skills/_shared/voice.md`) or customise
  it, writes the user-owned `<!-- ctrl-freaq-voice -->` block in `CLAUDE.md` only on Customise, with the
  operator's text verbatim, and re-ingests an existing block unchanged.
  It also proposes `linguist-generated` lines for the generated paths it finds, written to one fenced
  block in the repo-root `.gitattributes` through `scripts/gitattributes.py` (#181), so GitHub collapses
  those files' diffs in the PR view and the evaluator's `generated` exemption can apply; lines outside
  the block are never touched (bar a line ending added to an unterminated last line), and the write lands through the same report-then-apply landing.
  It asks for the user-owned rigor block (`<!-- ctrl-freaq-rigor -->`: a `default` and a `floor`
  level, #198), never inferring it; an absent block means `full`. On an approved landing that keeps
  the block it also creates the `rigor:full`, `rigor:medium` and `rigor:light` labels, after the
  landing's PR opens or alone — its one GitHub write beside the landing, which a declined landing
  never makes.
- **§6.2 question-sweep.** Reconciles the open questions found across the consuming repo's docs
  against the question registry: files untracked questions, repairs doc↔issue links in both
  directions, flags stale doc state, and reports orphans.
- **§6.3 question-resolver.** Assisted closing of one question issue: grounds the constraints and
  decision space in the pinned docs, records the operator's decision as a durable marker comment,
  optionally closes the issue, and proposes — never applies — the doc fold-back. The operator
  decides; the skill records.
- **§6.4 doc-reviewer.** Reviews a single project doc against its bundled authoring guide and
  offers to apply accepted findings.
- **§6.5 workspace-open.** Opens the work workspace for an issue: adopts or creates the issue's
  GitHub-linked branch (the native "create a branch for this issue"; degrades to a local branch
  with a notice where linking is unsupported), owns epic integration-branch creation, creates or
  reuses the worktree under `.worktrees/`, runs the repo's worktree-setup hooks, and tells the
  operator where to start the next session. `--design` (#205) records an accepted design detour, so the
  next session it names is the designer's, with or without a plan. A foreign open/draft PR gates before any side
  effect, except an epic's own integration PR (its head on the `epic/<N>-<slug>` integration branch
  in this repository, never a fork's branch of that name) by another author, active or stale (#265): that branch is shared infrastructure every story merge
  advances, so the worktree opens on it and `attention` names the PR and its author. Never plans or resolves anything itself.
- **§6.6 workspace-close.** Releases a work workspace (branch name or issue number): runs the
  worktree-teardown hooks, then removes the worktree — gated on dirty/unpushed state (never a
  silent discard; merged-PR-aware so the routine post-merge close isn't false-flagged), and
  refused from inside the target worktree. Removes worktrees, never remote branches.
- **§6.7 requirements-gatherer.** Interactive requirement elicitation for one filed issue:
  suggests grounding documents from the repo's doc catalogue (the operator confirms, adds, or
  drops), elicits an enumerated requirement set in discussion with the operator (iterating on a
  human-readable draft until approved), and appends the approved requirements to the issue's
  `## Definition of done` as plain unticked criterion bullets — each citing its source document
  by durable anchor, or provenanced as operator-elicited when no document records it. Detail is
  never duplicated from a doc into the issue; downstream stages read the cited sections. It
  authors no documents, files no issues, and refuses epics, slices, question issues, and closed
  issues. (Appended after §6.6 rather than inserted at its conceptual position — §6.x numbers are
  cited individually elsewhere, so renumbering would dangle those references.)
- **§6.8 coordinator.** Drives one filed issue — or an epic and its stories — through the pipeline
  stages from one session. It derives where the issue stands from GitHub state and the local
  worktree list (never from a session's note), writes each stage's brief, and starts every stage
  in its own fresh session, in the folder that stage must run in, only on the operator's word in
  its own chat; where the host has no session-start tool it prints the command and the folder
  instead. When a resolver highlights a phase and keeps building, its `highlight:` update (#257) becomes a
  non-blocking one-click start for that phase's review session in the issue's worktree: each update gets its own
  button, none is held, and one the operator skips loses nothing, since the phase's threads still gate the
  evaluator. When the resolver ends and its next step is the resolver again, one button restarts it and starts each
  of the issue's highlight reviews not yet started beside it; the coordinator never advises holding the resolver for
  a review. When an evaluator's `Threads` card answer **Review with Claude** sends a `review requested:` update, it
  offers the same one-click start (#172), and starts no stage for that issue while that review runs. Either is the
  standalone review tool, not a stage, so its stage set is unchanged; it runs beside the resolver or the waiting
  evaluator, and the coordinator never answers a stage's card. When a ready PR is approved — the
  same counted verdict record the merger's queue reads (#287) — it offers the merger (§6.11) from the
  project root, instead of another evaluation: for that PR alone on a standalone issue, a story run directly or an epic's
  integration PR, and in an epic run once for the epic's branch, whatever the number of approved stories, so the merger
  keeps the epic plan's order (#290). The merger is no stage either: it starts on the operator's click with its own
  brief, no stage starts for an issue whose PR it holds and no such worktree closes while it runs, and its summary is relayed.
  What it leaves on GitHub names the next start: a merged PR's worktree closes, a PR put back in draft goes to the
  resolver, one that only lost its approval to the evaluator, and one passed over stays the merger's. It opens, syncs and closes work workspaces through the workspace tools' own logic as
  routine steps, per the §6 preamble; checks each stage's claims (merge, PR state, issue state)
  against GitHub; and shows a card when a stage's relayed handoff disagrees with GitHub. A planner
  handoff that detours to the designer (§5.7) is followed like the researcher re-route: the designer
  starts, on the operator's word, in the issue's own worktree when one is open, else the project root
  (`routes.designer`, #205); when the repo's `<!-- ui-prototype -->` block puts the prototype on the
  issue's branch, the handoff names `workspace-open --design` first, and that go-ahead opens the worktree
  before the designer starts in it. The stage set is unchanged.
  Everything that waits on the operator — a decision, a stage start, a step only they can take —
  is a card or a one-click button, never only running output. Each stage relays its human-readable
  summaries into the coordinator's chat verbatim (§2 "Session"). A comment the operator makes there on a
  planner's draft digest is forwarded word for word to that planner session, which answers it (#304). For an epic, every story carries
  its own stage; the coordinator follows the epic plan's declared concurrency gate by gate,
  drives several in-flight stories at once, their evaluators included, since only the merger's merges move the epic
  branch and one merger runs on it at a time, and starts the evaluator
  on a ready standalone or story PR whose base moved, which brings the base in itself (#255). After a unit's worktree closes it offers, as a one-click button where
  the host has an archive tool, to archive that unit's stage sessions, at a point where the host's
  cascading archive loses no history an in-flight unit needs. A run's first open points the operator at the workspace-trust guidance. An optional,
  read-only board mod draws prep's facts (§4.1) as a `ctrl-freaq-overview` pane, the text board on
  every surface, which lists a single issue's plan phases, or an epic story's at `resolving` (one
  counts line for its other open stories, nothing for a closed one), with the first unshipped phase
  expanded and, while it is being built, a generated paragraph of it (#215), and a `ctrl-freaq-board` band above the chat input: on Desktop, with its
  `boardStyle` setting at the default `metro`, an animated Metro Wave drawing of each story's
  `history` (timed points prep reads in one batched GitHub query per run, closed stories served from
  its scratch-dir cache, #156, #157), each stage's segment starting where its recorded session started (a recorded start is kept 90
  days, after which that stretch draws as a wait), its lanes divided by a hairline, a hover tooltip on
  every run and a hover legend in its top-right corner, none costing a row (#180),
  with keyed line labels whose hover cards light the story's overview row, and a one-line summary on the
  terminal, under `boardStyle: text`, or when that read failed. The same pane also draws in a resolver
  session, from the resolver prep's own feed (#272): one issue's PR, phase list, the phase and review round
  in hand, and each shipped phase whose phase review left threads waiting, with the review command; there
  the band draws only its one-line summary. It shows the target's rigor level
  on its status line, and at an issue's first run, when the repo's floor is below `full` and no
  `rigor:*` label is on the issue or its ancestors, asks once on a `Rigor` card (#198). It writes
  nothing to GitHub itself but that narrow exception — the target's `rigor:*` label, through
  `gh_persist.py edit-labels`, on the operator's answer or chat request, never below the floor — and
  refuses question issues, slices, and issues gated by an in-scope blocked open question.
  (Appended after §6.7, for the same reason.)
- **§6.9 review-report.** Reports how the resolver's review loop has behaved across a consuming
  repo's PRs, read from the loop comments and `## Polish` ledgers the pipeline already posts: every
  reviewer finding by outcome (fixed, wrong, intentional, didn't matter, the rest excluded by name),
  the review runs each phase needed to pass, and the share of phases needing five or more. It is the
  owning tool of the script that produces that report (`scripts/prep_review_report.py`, over the
  import-only core `scripts/review_report.py`, which `setup` can compose). The record it reads is the resolver's to write
  (`skills/_shared/review-loop-record.md`). Loop comments written before the record format are
  read leniently into a separate, labelled tally, never pooled with the record's, and the security
  pass's record is counted beside the outcomes, never in them. Only text a repo owner, member or
  collaborator wrote is read; the rest is counted as skipped, since a forged record would otherwise reach
  setup's standing reviewer guidance. Read-only: it writes nothing to GitHub
  or the repo. (Appended after §6.8, for the same reason.)
- **§6.10 review.** Walks the operator, in the issue's worktree, through the PR's review threads still
  waiting on a person, one at a time, so a PR's review can finish without opening GitHub. Its prep
  (`scripts/prep_review.py`) reads the threads through the same reader the evaluator gates on and
  orders them: security findings, then review-level raises (a sensitive path or the blast-radius
  judgment, one rank) and, at that same rank, design differences (a build that differs from the approved
  design record, #206), plan deviations, out-of-plan files, a thread no pipeline flag names (an operator's own answered thread, or its re-post), and the routine
  batch last — an advisory batch (#181) after every gating item, its summary saying it does not hold approval.
  The walk opens with a short orientation (#245) — the issue, the PR and its Files view, linked, how many items
  wait and which deserve the most attention — and a one-line-per-item agenda. Each item gets a heading with its
  id, title, path and position, then the thread's own labelled parts — **The change**, **Why it's flagged**, **Decide**,
  **Impact**, **Checked** and **Not checked** — and two links prep
  builds: the thread on GitHub and its change in the Files view, line-anchored where the thread's lines are in
  the diff. A script-cut code excerpt — at most 40 code lines, never a whole file — prints with every item, after
  its links and before its card, as labelled, syntax-highlighted blocks in the file's language (#277): added code on
  its own, Before and After blocks for changed code, removed code on its own (unchanged lines between two changes
  stay in such a block, unmarked), and a small edit as a diff, each block
  labelled with its file and lines and linked to that change's diff in the Files view; the card no longer offers "more", and text typed in it is discussion. The item ends with a consent card whose question is the compact core. The
  parts are taken verbatim from the template every pipeline thread carries (#181), so GitHub and the walk show one
  finding in one layout, and are derived only for a thread without them (a root posted before this layout carries
  **What to decide**, and one before #245 **For users**, both still read); a
  thread covering several files (a batch, a sensitive group, a file with the tests that ride on it) links
  each of them. A design item (#237) shows the approved design's capture and the build's: prep reads the two
  from the thread root's script-written captures line (a root the reader counted, never text anyone else wrote),
  stages each — an uploaded image fetched only from the attachment hosts the design check already allows, a
  repo-path capture copied from the checkout, a path local to another machine never read; one it cannot stage is
  a notice, never a stop. Prep then writes one local page for every design finding (#270) — each design
  difference, design group and design summary, its captures side by side with **Flip** and **Overlay** controls —
  rendered from template files in the repo by a stdlib script; the session never writes the page. At the first
  design finding the page shows, the walk opens it once in the host's browser pane where the session has one, else
  prints its path, and asks one consent card for all of them, answered **Build approved** or **Changes required**:
  Build approved posts an accept on each of their threads, which clears each (#270); Changes required takes the
  operator's notes and the findings they cover, posting them as a change request on those threads and the approval
  on the rest — still one decision reply per thread. A design finding the page could not show keeps its own card,
  with its captures' links, whose Accept approves the build as it is and clears the design thread. A non-security
  item's answers are Accept, Changes required, File as follow-up and Skip for now; a security item's are Changes required, Dismiss, File as follow-up and Skip for now, with no
  Accept. Each answer posts at once as a decision reply in the thread, pinned to the PR head the
  operator was shown; File as follow-up files one issue through the drafter and records the thread
  accepted (dismissed, for a security item) naming it. It never resolves a thread, and ends with a plain
  summary that names the resolver as the next command when any thread now requests changes.
  `--phase <P>` (#172) reviews only the threads stamped with phase `<P>` — that phase's review and its
  highlight thread, wherever posted (#257) — shows that phase review's body as context that asks for no
  decision, and ends its summary by pointing a change request at the resolver's next pass, which runs a
  changes round on that phase before it builds further. It runs beside a resolver that is still building and
  pushing: its checkout may be ahead of the PR head, and it still judges at the PR head, so a later push
  supersedes an accepted thread whose code it changes rather than invalidating a recorded decision (#257).
  (Appended after §6.9, for the same reason.)
- **§6.11 merger.** Merges approved PRs into one branch from a queue, run from the project root (#287): the default
  branch, or since #290 an epic's branch or any other, named by the operator or read from the PRs they name.
  Its prep (`scripts/prep_merger.py`) locks the target branch, so a second merger on it on this machine is refused,
  then lists every open PR whose counted verdict record (`<!-- evaluator-verdict:v1 -->`, §7) approves it for that branch: earliest
  approval first, or exactly the PRs the operator names, in that order. Into an epic branch a story also waits for every
  story the epic plan puts before it, which outranks the approval time; a story whose predecessor will not merge in the
  run is passed over. A PR the operator names may merge ahead of such a story once the card has named it. Before anything merges the prep also predicts
  text conflicts, each PR's with the target and then with the PRs merged ahead of it, without touching a checkout (#291).
  It then tries one or two other orders, not every one, and suggests one that is predicted to merge more PRs with no conflict to resolve, never putting a story ahead of one it waits
  for and never when the operator named the PRs. The card shows both orders with their predictions, and the suggested one
  applies only on the operator's answer; the queue's own order, earliest approval first, stays the default. The prediction
  is advice: every merge is still decided by the checks below. One consent card shows the order, the PRs it
  will pass over and any approval that recorded no issue or plan, before anything merges; for a
  standard or a story PR one card can follow, only about a conflict whose resolution needs the operator's judgment (below). Then, one PR at a time, `scripts/merge_route.py` answers the next step and the session runs it:
  bring a moved base into the PR's branch in its own worktree, wait for CI on the combined head (or run the repo's
  declared checks where there is none), and merge pinned to the head that was checked. It merges unasked only a PR
  whose approval still covers it, with every live gate re-read at that head. When the target changed files of the PR's own
  and nothing else ended the approval, it still covers the PR on a narrow re-check (#288): a script finds the PR's own
  change line for line the one approved in every file, and none of the test files its plan names changed by the target. CI
  on the combined head, or the declared checks where there is none, is all that tests the two together. **A conflict with the target that appears after the approval is resolved there** (#289): one
  sub-agent, never a session, settles the conflicted files in the PR's worktree, and nothing else may change. What it
  wrote, the merge commit's remerge diff, is then judged on its own before it is pushed: whether it was mechanical (a lockfile, an
  import list, a changelog), how far it reaches, and its security. The PR merges unasked once CI is green on the result, unless
  the resolution touches a declared sensitive file, raises the review level or is not mechanical. Such a PR is set aside, and
  the operator is asked about it after the last PR in the queue: merge it, or leave it. A security finding, or a resolution
  that fails, undoes it and sends the PR back. None is tried where the result could not merge anyway: no readable plan, a
  change by the target to a file its test plan names or to a document it was judged against, a design check owed, or a
  whole-file review thread the change would reopen, a sensitive file's own excepted. An epic-integration PR's base is never
  brought in, and it merges only on the operator's answer to its own card.
  A PR the run cannot act on for a reason another evaluation would not fix (no usable worktree, a fork's branch,
  another person's review still owed, nothing to check it with, a story that has to merge first) is **passed over** and keeps its approval. A PR
  whose approval no longer covers it (a failed re-check included), that fails a live gate or its checks, whose conflict is not or cannot be resolved, whose base cannot be brought
  in, that GitHub refuses to merge, or that the operator takes out **leaves the queue**: its record is voided, a review
  comment says why and names the next command, and one the resolver must fix (red checks, a conflict, an epic branch the
  base moved past) goes back to draft. A PR closed or moved to another branch during the run, an epic-integration PR the
  operator answers "not now" on, and one GitHub only added to its own merge queue keep their record. The queue goes on either way. After each merge it closes the deliverable slices GitHub's auto-close misses
  and files the findings the approval left (`skills/_shared/follow-ups-section.md`). After a story merges it first records
  what the story delivered in the epic delivery log (one comment per shipped story), from the merged diff, and only then
  closes the story: the record is what lets the stories waiting for it merge, and one that cannot be written leaves the
  story open for a re-run to finish (#290). Closing the story is
  what advances the epic's progress — GitHub recomputes the sub-issue rollup from issue state
  ([`skills/_shared/epic-story-hierarchy.md`](../skills/_shared/epic-story-hierarchy.md)); only a legacy epic still carrying a
  `## Stories` checklist also needs its checkbox ticked. None of this runs on a PR a trusted
  author did not write: it is listed for the operator. It ends with a plain summary.
  (Appended after §6.10, for the same reason.)

## §7 Persisted artifacts (the compatibility contract)

The rewrite must not change the schema or semantics of any artifact below. **Falsifiable form:**
an artifact written by a v1 skill is consumed correctly by its v2 counterpart, and vice versa.

| Artifact | Where it lives |
|---|---|
| `<!-- implementation-plan:v1 -->` plan comment — since 4.35.0 the main one of three; its `<!-- implementation-plan-part:v1:build -->` / `:references -->` parts carry the build and citation sections, and only the pipeline's own preps reassemble them (a reader of the main comment alone sees stub links); since #97 it may carry an additive `## Review level` section, and a plan without one is reviewed at `high` (at `full` rigor; `medium` reviews it at `medium` and `light` at `low`, #198); since #205 its `## UI decisions` may open with an additive `- Design target: <record url> · fingerprint <12 hex> · approved <YYYY-MM-DD>` line citing an approved design record, which `design_record.cited_target` reads; since #219 a phase's `checkpoint: pause` may name a pause category (`pause · <category>`); a `pause` naming none still parses; a reader older than 5.14.0 refuses a plan carrying a category (`PHASES_MALFORMED`); since #257 `highlight` (`highlight · <category>`, or bare) is a `checkpoint:` value too, which the planner writes, and a persisted `pause` reads as `highlight` with its category — a highlight, never a stop — so no posted plan needs a revise; a reader older than 5.27.0 refuses a plan carrying `highlight` (`PHASES_MALFORMED`); since #206 the `Design target:` line may be followed by an additive `- Build check: phase <N>` line naming the phase whose build is compared with the record, which `design_record.cited_check` reads, and the category set includes `experience`, which a reader older than the release carrying #206 refuses (`PHASES_MALFORMED`) | issue comment |
| `<!-- implementation-plan-shipped:v1:phase:<N> -->` shipped-phase record, one comment per shipped phase, keyed (PR, phase) — legacy since 4.35.0: no longer written, read until the plan's next revise folds it back | issue comment |
| `<!-- issue-research:v1 -->` dossier comment | issue comment |
| `<!-- ux-design:v1 -->` design record — the operator-approved user-interface design: `Prototype:`, the `## States` lines with one capture each, `Approval:` (designer-written, #204; read through `scripts/design_record.py`; `skills/_shared/design-record.md`); since #227 `Prototype:` may name an adopted existing file as `` `<path>` — existing, read at `<branch>@<sha>` ``, free text the grammar already accepts; since #241 each state line is read as the intent agreed before planning and its capture as an illustration of it to the `ui-prototype` block's declared fidelity, the record's grammar unchanged | issue comment |
| `<!-- epic-delivery-log:v2:story:<N> -->` delivery-log entry, one comment per shipped story | epic issue comment |
| `<!-- epic-delivery-log:v1 -->` delivery log (legacy tier — read forever, never written again; no backfill) | epic issue comment |
| Native parent/sub-issue relation (epic↔story hierarchy) | GitHub issue relation |
| `<!-- question-decision:v1 -->` recorded decision | question issue comment |
| `<!-- open-question-links:v1 -->` section + closed disposition set | build-issue body |
| Definition-of-done checkbox annotations (closed set) | issue body |
| `<!-- pr-evaluator-health-cache:v1 -->` health-cache comment | PR comment |
| `<!-- evaluator-verdict:v1 -->` verdict record — the head an APPROVE was reached at, the branch the PR was into (`Base`, #290: an APPROVE counts only while the PR is still into it), the verdict, its rigor, an inputs digest, up to three carried judgment files, and (#286) the approval time (`Approved at`, ISO-8601 UTC; the first APPROVE's since a void, kept by every later APPROVE that replaces a counted APPROVE) and the merge the evaluator's S6 decided (`Merge`: `squash` / `merge`, or `rebase` on S6's clamp, with the squash subject and body); one per PR, replaced on each APPROVE and rewritten to `COMMENT` when a later verdict voids it; counted only when this account wrote it with a trusted association (evaluator-written, and read by the evaluator, the merger and the coordinator through `scripts/carry_forward.py`, #255, #287; the merger is its second voider, rewriting it to `COMMENT` when an approved PR leaves its queue, its grammar unchanged; the contract is `skills/_shared/verdict-record.md`, #286). A record written before #286 parses with the approval time and the merge `null`; one written before #290 names no branch and approves nothing; a reader from a release before #286 (or, for `Base`, before #290) reads a record carrying them as no record, so it never carries one and its COMMENT voids none | PR comment |
| `## Phase tracker` section (multi-phase issues) | PR body |
| `## Decided deviations` section — one `` - `<path>` — <deviation> — operator: <answer> `` line per plan deviation the operator decided on a resolver card (resolver-written, evaluator-read, #181; `skills/_shared/review-threads.md` §12) | PR body |
| `## Design departures` section — one `` - D<n> · `<state-id>` · <aspect> — <what the build does instead> — reason: <what was found after the design> `` line per recorded design state the build departs from on purpose (`<aspect>` one of `flow` / `state` / `copy` / `layout`, `parse.DESIGN_ASPECTS`; the reason after the last ` — reason: `; ids never reused), resolver-written, read through `parse.scan_design_departures` by the resolver's and evaluator's preps on the PR body's trust terms (#241; `skills/_shared/design-check.md` "The departures section"). The design threads it feeds carry two additive root-stamp fields, ` · summary <12 hex>` on the one design summary (keys `design-departure:<id>`) and ` · group design` on a design group; a thread posted without them reads as before | PR body |
| `question`-issue body schema + `audience:*` labels | question issues |
| `## Handoff` schema + closed-set state markers (the `merge: skipped (<reason>)` set grew additively by `head-moved` and `base-moved` in #93 and by `no-record` in #287, which also added the `merge: queued` value — no value renamed or dropped) | session output |
| Config marker blocks (`issue-resolver-*` (incl. `issue-resolver-review-guidance`, user-owned, #99), `pr-evaluator-*` (incl. `pr-evaluator-sensitive-paths`, #96), `drafter-open-question-markers`, `worktree-setup`/`-teardown`, `claude-code-stack-profile`, `ctrl-freaq-rigor` (user-owned, #198), `ctrl-freaq-voice` (user-owned, #250: the repo's persona for the pipeline's messages to the operator, auto-loaded and read by no stage prep), `ui-prototype` (user-owned, #203), which since #227 may carry an optional `**Existing prototypes:**` line of backticked git glob patterns that `design_record.read_declaration` reads, a block without it reading as before; and since #241 carries one required `**Fidelity:**` line naming one backticked level of `state-text` / `arrangement` / `capture` (`design_record.FIDELITY_LEVELS`), which `design_record.read_fidelity` reads. That line is the one **intended semantic change** to an existing artifact here, made by the operator's choice of no default level: a block written before #241, which has no line, still parses, but the design check no longer runs on it — it holds, and the evaluator does not approve a PR whose plan cites a design target, until the owner re-runs `/ctrl-freaq:setup` and records a level) | consuming repo `CLAUDE.md`/`COMMANDS.md` |
| `.gitattributes` generated block — `# ctrl-freaq:linguist-generated:begin` / `:end` fence lines around `<pattern> linguist-generated` lines (setup-written through `scripts/gitattributes.py`, #181) | consuming repo `.gitattributes` |
| `<!-- doc-catalogue -->` grounding-doc declaration (seeded by setup, kept current by any session that changes the docs — binding/authority changes operator-confirmed; read by every stage that grounds on docs) | consuming repo `docs/README.md` |
| Deliverable-slice sub-issue body + `<parent#>/S<K>` title convention (slicer-written) | slice issues |
| `epic/<N>-<slug>` integration-branch naming | consuming repo branches |

## §8 Grounding & workspace requirements

- **§8.1 `main` is write-protected.** No skill commits to a checkout other than its own
  session's workspace, with one named exception (#287): the merger, which runs from the project root, commits and
  pushes one kind of commit in a queued PR's existing worktree — a merge of the target
  branch, clean or with its conflicts resolved by a sub-agent and judged before the push (#289), never forced, and refused when that worktree is dirty, unpushed or not at the PR's head. A queue cannot
  run inside every PR's worktree at once. The landing tools treat the checkout they were started in as read-only;
  every change reaches `main` through a PR.
- **§8.2 Everything lands via PR; landing is operator-gated.** All tracked-file changes a skill
  produces — code, docs, and configuration blocks — are made in a workspace on a branch, never
  in the root, and reach `main` only through a PR, gated per change or by a standing
  per-PR-type merge policy the operator configured (§5.5(f), default `ask`). The resolver opens
  its PR as part of its flow. The standalone tools that edit tracked files (`setup`,
  `question-sweep`, `doc-reviewer`) stage approved edits in the workspace and **offer** the
  landing (commit + push + PR) as one explicit final gate: on decline they perform no git
  actions, and the summary reports the workspace path and the ready-to-run landing commands.
  The `<!-- doc-catalogue -->` block is a tracked file that any session keeps current when its
  change alters the docs it lists — the resolver, these three tools, and an ordinary session alike
  — in the same workspace and the same PR. The pipeline writers run the write-side check before
  the commit, an ordinary session follows the `<!-- doc-catalogue-upkeep -->` guidance in the
  consuming repo's `CLAUDE.md`, the evaluator re-checks every PR, and any `binding` or `authority`
  change is confirmed by the operator
  ([`skills/_shared/doc-catalogue.md`](../skills/_shared/doc-catalogue.md)).
- **§8.3 Workspaces.** A building or evaluating session runs **inside** the work worktree the
  operator opened (`workspace-open`, or the coordinator, as a routine step of the go-ahead that
  starts the session) and starts
  the session in; its prep asserts that checkout
  before judgment runs and reports it as the session's workspace. Gate config and worktree hooks
  are read from that checkout's working tree, committed or not, and each read reports its source;
  pinned-ref grounding views are script-internal. The designer (§5.7) has two seats: the project root,
  where it writes nothing tracked, or the issue's own branch, where a prototype or capture it writes to tracked
  files is committed and pushed before the design record posts (a read-only adoption writes none, #227); it
  runs no setup hooks.
- **§8.4 Pinned grounding.** Plans, audits, and evaluations ground on an explicitly recorded
  commit SHA, and their artifacts state it.
- **§8.5 Checkout state is respected.** A mismatched, stale, or root-seated session checkout is
  surfaced as a decision gate (`WORKSPACE_MISMATCH`), never auto-corrected. The operator's own
  checkout is otherwise left alone: no path gates on its branch or dirty state, and none writes to
  it. One named carve-out: the coordinator may fast-forward the epic worktree to its own branch's
  remote tip before a story's plan, only as a named part of a go-ahead the operator answers, and
  reports it. Dirty, ahead, or diverged state is still a decision gate, and every other stale or
  mismatched checkout is still never auto-corrected.

## §9 Engineering-quality requirements

- **§9.1 Deterministic/judgment split.** Any step whose inputs and correct output are fully
  defined (fetching, parsing, state derivation, ref selection, naming, command execution) is
  performed by scripts. Model reasoning is reserved for classification, drafting, planning,
  review, and verdicts. No intermediary agent relays between a skill and its scripts; skills
  invoke scripts directly.
- **§9.2 One-shot state assembly.** A session that needs starting state obtains all of it from
  a single script invocation; no session assembles state across multiple model-mediated calls.
- **§9.3 Offline testability.** The deterministic layer runs and is tested without network
  access or a live GitHub repo.
- **§9.4 Prompt economy.** A session loads only its router plus the one playbook it is
  executing; alternative playbooks stay on disk.
- **§9.5 Behavior parity.** A rewritten skill replaces its predecessor only after passing the
  parity protocol defined in [implementation.md](implementation.md).
- **§9.6 Portability.** The deterministic layer behaves identically on macOS (BSD userland) and
  Linux (GNU userland); no skill step depends on platform-specific tooling.

## §10 Success metrics

- Prompt text a pipeline session loads (router + the one playbook) is at most half of the v1
  `SKILL.md` line count for that skill (v1 baseline recorded by implementation step S1). A stage with
  **no v1 baseline** (the `slicer`, and the `designer`, whose router + one route playbook + shared spine
  is recorded as `DESIGNER_BAR` in `tests/test_designer_routing.py`) records a **measured** bar instead, derived from the closest real
  precedent with its derivation written beside the constant — halving does not apply, since there is no
  monolith to halve. Per the S19 doc-reviewer ruling, an honest implementation that exceeds a recorded
  bar is adjudicated and re-recorded; precision is never trimmed out of a prompt to hit a number.
- Session startup performs at most one state-assembly invocation — exactly one for the pipeline
  stages (§9.2).
- The contract-token census (S1 baseline) shows zero unintended losses after each skill cutover.
- The offline suite exercises every script decision code and passes on both macOS and Linux.
- All nine skills pass the parity protocol before v1 removal.

## §11 Constraints & assumptions

- One operator per consuming repo at a time; concurrent sessions share only git/GitHub-enforced
  state, plus the board mod's and the coordinator and resolver preps' presentational state (§4.1): its
  sightings, the feeds and the coordinator's history cache, which no skill reads and which never source a
  stage or a gate.
- `gh` is installed and authenticated with repo scope; `git` and Python 3 are present (versions
  pinned in [architecture.md §1](architecture.md)). The skills require no other runtimes,
  interpreters, or packages. The optional board mod is a TypeScript hooks module that Claude Code
  itself runs (≥ 2.1.308, for its Desktop band), checked by `claude plugin validate` and `claude plugin test`; no skill or
  script depends on it, and the scripts stay stdlib-only Python.
- Consuming repos may lack optional capabilities (native issue dependencies, grounding docs,
  config blocks); skills degrade gracefully and say so.
- The plugin install directory is read-only at runtime; nothing is ever written there.
