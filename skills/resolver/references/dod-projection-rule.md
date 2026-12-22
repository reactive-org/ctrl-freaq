# DoD projection rule

The rule the resolver applies when projecting a shipped phase's `closes-dod` onto the issue body's
`## Definition of done` — read at the spine's S6 (the push that ships a phase) and on continue-mode
re-entry reconciliation. Both paths apply this rule with the same inputs.

**Annotation shapes and parser:** see [`../../_shared/dod-annotations.md`](../../_shared/dod-annotations.md)
for the closed set of annotation forms (code-phase / operator / single-phase / evaluator-rejected /
predecessor), the 1-based top-level-bullet indexing rule, the recognition regex, and the invariants every
reader must respect. This skill writes the three `closed by ...` ticked forms — the rest are written by
the evaluator (sticky-veto un-ticks) and the planner (revise-mode predecessor un-ticks); they are read
here to respect existing annotations during projection.

**Tracker row grammar.** Two row kinds, and the separator distinguishes them — the tracker is
number-keyed, so a reader that conflates them cannot say what shipped:

- **Main row** — `- [x] Phase <N> — <title> (commit <short-sha>)`, one per plan phase, `<N>` an integer
  matching the plan's `## Phases` label (`../../planner/references/plan-schema.md`, "Phase numbering").
  The title is introduced by an em dash or a spaced hyphen. **Exactly one main row per phase number**:
  two is a tick state nothing can reconcile, and prep reports it as `tracker.diff.duplicated`.
- **Sub-row** — `- [x] Phase <N>-<label> (operator phase <N>, applied <ISO-date>)`, the bare hyphen bound
  tight to the label. It is **bound to** phase `<N>`, not a second row *of* it: `Phase 2-measurement`
  means the measurement sub-phase attached to phase 2, never "phase 2, titled measurement". The plan has
  no counterpart for the label, so reconciliation carries a sub-row through untouched
  (`tracker.diff.sub_rows`) — a rebuild that dropped one would erase the only record that the operator
  phase landed.

**Reconciliation source.** The projection's expected DoD-bullet set is computed from two inputs only:

- The PR's `## Phase tracker` (ticked entries only) — the authoritative record of which phases have
  shipped on this branch.
- The captured phase list (`facts.phases`) — each ticked phase's `closes-dod` indexes.

The union of `closes-dod` across all ticked code-shipping and operator phases is the expected ticked set
on the issue body's `## Definition of done`. The resolver never reads the issue body's DoD ticks to
decide routing — only to compute the diff between expected and current state.

**Single-phase fallback.** When the plan has no `## Phases` section (single-phase issue), or `## Phases`
contains a single entry with no `closes-dod`, fall back to "tick every top-level `## Definition of done`
bullet" (`facts.dod` — never another heading's checklist) on the run's **one push** (spine S5.2) only.
Re-entry reconciliation re-applies if that push's `edit-body` failed.

**Operator-phase hybrid detection.** Operator and decision-only phases (`kind: operator` |
`decision-only`) ship no commits — the resolver doesn't run them. On a re-entry where the next phase is
unticked but its `depends-on` is satisfied:

1. **Marker scrape (deterministic).** Look in the issue's comment thread for a comment posted after the
   prior handoff's timestamp containing `<!-- operator-phase-complete: <N> -->` (where `<N>` is the phase
   number) on its own line. If exactly one unambiguous match is found, treat the phase as complete — tick
   the PR's `## Phase tracker` entry as `- [x] (operator phase <N>, applied <ISO-date from the marker
   comment>)` and project its `closes-dod` onto the issue body using the operator-phase annotation form
   below.
2. **`AskUserQuestion` fallback.** If no marker is found, or the match is ambiguous (multiple markers for
   the same phase, marker for a phase that isn't the next expected), present the prior handoff's operator
   action verbatim and ask: header **"Op phase <N> done?"**, options: **Yes — apply** (tick + project),
   **No — re-show handoff** (re-emit the operator handoff verbatim and stop the run), **Other** (user
   explains). Do not silently scrape prose; the marker-or-ask gate is the only deterministic path.

**Annotation format.** Each projection edit replaces the bullet's `- [ ] <text>` with one of:

- Code-shipping phase: `- [x] <text> (closed by phase <N>, commit <short-sha>)`
- Operator / decision-only phase: `- [x] <text> (closed by phase <N>, operator action <ISO-date>)`
- Single-phase fallback (no `## Phases`): `- [x] <text> (closed by commit <short-sha>)`

Use 7-char short SHAs (matching `## Phase tracker` and `../../_shared/handoff-format.md`). The bullet text
itself is preserved verbatim; the annotation is appended after the existing text. When a bullet already
carries a prior annotation (rare — typically only on plan-revision mid-flight, see "Edge cases"), replace
the prior annotation in full rather than appending a second.

**Respect the evaluator's sticky veto.** A bullet annotated `- [ ] <text> (resolver claimed phase <N>,
commit <sha>; evaluator rejected: <reason>)` is the evaluator's rejection of a prior projection — the
diff in the attributed commit(s) didn't satisfy the bullet. Treat such bullets as **not projected**, even
when `Phase tracker × closes-dod` would tick them. The disagreement is resolved by re-planning (the
planner reassigns the bullet to a different phase), by a new code phase whose diff actually satisfies the
bullet, or by user intervention — never by silent re-ticking on the next push. A re-planned veto carries
the planner's mark `…; re-plan reassigned to phase Y, awaiting its ship` (prep reports it as
`facts.dod_vetoes[].reassigned_to`): it stays out of projection until phase `Y` ships, then is projected
by that push, replacing the annotation in full. On a single-phase issue `Y` is `1` and "phase 1 ships" is
the revision run's push (spine S4), in the fallback form `(closed by commit <short-sha>)` — which the
evaluator's DoD verification checks against that commit.

**Idempotent diff-only application.** Projection is computed as
`expected_set − (currently_ticked_set ∪ rejected_set)`. Only the diff is applied to the body. Never
blindly re-tick bullets that are already `- [x]` (clobbering attribution annotations is a regression).

**Worked examples.**

*Example A — multi-phase code phase with `closes-dod: [1, 3]`:*
Plan's Phase 2 carries `closes-dod: 1, 3`. Phase 2's commits land at SHA `abc1234`. After the push,
`## Phase tracker` is updated to `- [x] Phase 2 — harness (commit abc1234)`. Then the issue body's
`- [ ] First bullet text` becomes `- [x] First bullet text (closed by phase 2, commit abc1234)` and the
third bullet flips the same way. Bullet 2 (claimed by Phase 1 if Phase 1 already ticked it, or still
`- [ ]` if Phase 4 will close it later) is untouched.

*Example B — single-phase fallback:*
Plan has no `## Phases`. The fresh-PR open pushes the single phase's commits at SHA `def5678`.
Single-phase fallback fires: every top-level `- [ ]` under `## Definition of done` flips to
`- [x] <text> (closed by commit def5678)`. Subsequent re-pushes during review-loop iterations do not
re-tick.

*Example C — operator phase with `closes-dod: (none)`:*
Phase 2-measurement is `kind: operator` with `closes-dod: (none)`. On the next re-entry, the marker
scrape finds `<!-- operator-phase-complete: 2 -->` posted at `2026-06-04`. The Phase tracker entry
becomes `- [x] Phase 2-measurement (operator phase 2, applied 2026-06-04)`. No issue-body edit —
`(none)` means zero bullets to project. The next code phase ships and projects its own `closes-dod`.

**Edge cases.**

- *Plan revision mid-flight* (resolver shipped Phase 1, ticked bullet 3; plan revised so bullet 3 is now
  claimed by Phase 4): reconciliation never auto-un-ticks. The bullet stays
  `- [x] <text> (closed by phase 1, commit abc1234)` until Phase 4 ships, at which point projection
  replaces the annotation with `(closed by phase 4, commit <newer-sha>)`. State summary records `DoD
  plan-revision drift: bullet 3 was ticked by phase 1 under the prior plan; current plan reassigns to
  phase 4.`
- *Bullet count drift* (issue body has more or fewer top-level DoD bullets than the plan's max-referenced
  index — including **no** `## Definition of done` section while the plan claims indexes): prep reports it
  as `facts.dod_coverage.drift`, with an `attention` line naming what it found. Block projection this run,
  surface it in the session output, and route back to the planner via the `Re-route → planner` handoff (the
  bullet shift breaks the planner's dimension-7 invariant; its `Why:` carries the `attention` line, and the
  planner's DoD-heading card offers the rename when the criteria sit under another heading).
- *`closes-dod: (none)` phase*: PR Phase tracker still ticks normally; zero issue-body edits. Log `DoD
  projection: phase <N> closes (none) — no DoD edits.`
- *Issue with no `## Definition of done` section, and no index claimed* (`facts.dod_coverage` null — the
  single-phase fallback — or every phase `closes-dod: (none)`): skip projection and say so in the session
  output: `DoD projection: issue has no \`## Definition of done\` section — projection skipped.` A phase that
  *does* claim an index against such an issue is *Bullet count drift*, never this case — a plan reviewer can pass
  one, so its arrival here is a fact to act on, not an impossibility.
- *A checklist under another heading* (e.g. `## Acceptance criteria`; named by
  `facts.dod_coverage.other_checklists` when the plan claims indexes): never project onto it, the
  single-phase fallback included. On the issue this run resolves, only `## Definition of done` is the DoD
  (`facts.dod`) — a tick written elsewhere is read by no parser, so the evaluator never verifies it and the
  next session's reconciliation never sees it. (A deliverable slice's own `## Acceptance criteria` is a different
  surface, closed by the S6 slice-closing rung — "Slice-closing edge cases".)

Slice-closing edge cases (the S6 rung that closes a deliverable slice as its last serving phase ships):

- *`sub_issue: (none)`* (substrate) *or the key absent* (unmapped): close nothing. `(none)` is an
  explicit claim that no single slice can demonstrate this phase; an absent key means the mapping was
  never made, which is a plan gap, not a licence to guess which slice the phase serves.
- *Not the last serving phase*: the map is N:1, so several phases may name one `#<M>`. Close only when
  every phase naming it is ticked in the just-updated `## Phase tracker` — closing on the first would
  report an increment complete while part of it is still unbuilt.
- *Already-closed slice*: a no-op (`gh_persist.py close` is idempotent), so re-entry reconciliation and
  the merge-time backstop (the merger's, or the evaluator's) can both run without contending.
- *Slice body with no `## Acceptance criteria` section*: close it, skip the body edit. There is nothing
  to tick, and a slice's criteria are descriptive — the DoD contract above applies to the **parent**,
  never to a slice.
