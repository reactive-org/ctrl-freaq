# Epic-integration PR

Route for `vector.type == epic-integration` (head matches `epic/<N>-<slug>`, base `main`). One PR that
lands the accumulated diff of every child story onto `main` in a single merge — a qualitatively larger
risk surface than a single-issue PR. This session never merges it (#287): it
ends at the posted verdict, and the merger asks the operator how to merge it before it does.

**Run the spine first.** Read [`evaluate-spine.md`](evaluate-spine.md) and execute it end to end.
Three facts shape how the spine behaves on this route — all already in the facts block, so they need
no branch in any body:

- **Full-suite health gate.** The test-selection sub-agent escalates to the full canonical suite for
  `pr_type == epic-integration` (its escalation rule) — the accumulated diff *is* the union of every
  child story, exactly the integration risk this gate exists to verify, so targeting there would miss
  cross-story interactions. This is the sub-agent's own rule fed `facts.pr_type`; don't override it.
- **Epic-DoD historical walk.** The closing issue is the **epic** (via `Fixes #<epic>` in the PR
  body), so `facts.dod[<epic>]` carries the epic body's `## Definition of done`. An epic body's DoD
  has no per-phase projection annotations (per-phase projection lives on the child **story** issues,
  already ticked there), so the spine's DoD dimension takes its **historical-walk** fallback naturally:
  walk every epic-level bullet and judge it against the **accumulated diff**. The evaluator's job here
  is to verify the accumulated diff satisfies those epic-level bullets — not to re-verify per-phase
  projections. Read the epic's story set (its sub-issues, or a legacy epic's `## Stories` checklist —
  [`../../_shared/epic-story-hierarchy.md`](../../_shared/epic-story-hierarchy.md)), `## Definition of done`, and `## Goal` for grounding;
  verify `Fixes #<epic>` is present and every story PR is listed in the body.
- **Always-asked approval.** `facts.config.merge_policy` reports `epic-integration → ask` unconditionally
  (prep forces it; a stray `epic-integration:` line in the config block is ignored). So the spine's
  S7-gate **always** runs for this route even on a clean APPROVE — an epic-integration approval is never
  hands-free. The gate offers one plain **Approve**. S6 still decides the strategy (merge commit when
  `commit_count > 1`, preserving per-story squash commits in `main`'s history; squash on the rare single-commit epic),
  and the verdict record carries it: the merger offers it first on its own card. S7-gate step 1 stops a moved base or a
  conflict before that card, since the merger never brings this PR's base in and could only send it back.

**Load-bearing re-adjudication of the stories' deferrals.** Integration is the final accumulation
point, and what the stories deferred never reaches this PR's body: each story's `## Polish` ledger and
`## Follow-ups` stayed on its own PR. Prep reads them into `facts.epic.residue` — the PRs merged into
the epic branch, each with its `story`, `polish` (every entry but `applied`), `follow_ups` and `to_file` (findings nothing has filed), under
`story_prs` (or the JSON at `story_prs_path` when spilled), and each follow-up's `kind`, `state` and the
ledger entries it `covers` ([`../../_shared/follow-ups-section.md`](../../_shared/follow-ups-section.md))
— so never fetch a story PR to find them. The spine's dimension-4 re-adjudication covers, against the
epic's `## Definition of done` and the in-scope `binding` grounding docs:

- every `open_follow_ups` issue (a `null` state is unreadable — judge it as open), plus this PR's own
  `## Follow-ups` deferrals. A ledger entry the issue `covers` is judged through it, once;
- every `file_polish` entry — a `file` entry no `Filed:` line ties to an issue (a story PR merged before
  4.37.0), judged on its item and anchor;
- every `To file:` line of the PRs `to_file` names (#290): a finding an approval left that nothing filed, since the PR's
  author was not trusted, the filing failed or the merger never finished that PR — judged on its text;
- every `undecided_polish` entry (`attention` names them), none settled before its story merged: an `open` one
  nobody decided and an `apply` one decided (by the operator, or finalisation's `auto:` choice) but nobody fixed — both merged around its story's evaluation,
  since a merged story PR should carry neither — and an `unasked` one recorded on purpose by a story whose
  `steps.polish_card` asked no card (#198); judge each as a deferral.

Re-check a `file_polish` or `undecided_polish` entry's claim, or a `To file:` line's, at this PR's head first: nothing ties it
to an issue whose state would say it shipped, so one whose claim no longer holds at head is resolved —
note it, never block (a story adopted for it has landed on the epic branch). A deferral that maps to
an epic DoD bullet or an in-scope binding-doc section blocks the integration → soft-reject, naming the
bullet or doc section, the deferred-to issue (or story PR + ledger id, or the `To file:` line's text) and the story it came from. The
work lands on the epic branch only through a story, so this soft-reject routes to the **slicer** to
adopt the issue as one (`## Handoff`). Closed follow-ups, a `kind: pull_request` reference and `drop`
entries were decided at their story's merge: context, never a block. The story ledgers are **not** put back on a
`Polish` card — S5.5 adjudicates this PR's own ledger only. Genuinely out-of-scope or future work →
note, don't block. When `residue` is null (`EPIC_RESIDUE_UNAVAILABLE`), say in the review that the
stories' deferrals were not evaluated.

This route has no post-merge action. The merger files what the approval left
([`../../merger/references/post-merge.md`](../../merger/references/post-merge.md)): the residual findings S5.5 wrote as
`To file:` lines, and the `## Polish` ledger's `file` entries. Epic integration files no story bookkeeping (no story to
close, no epic checkbox to tick, no delivery-log line — those are the child-story route's actions); the epic closes via
`Fixes #<epic>` on the merge into `main`. The worktree is **deliberately retained**: the merger reads the PR in it.

## Handoff

Read [`../references/handoff-renderings.md`](../references/handoff-renderings.md) and, on S7-queued, emit
**Approved — queued for the merger** on its Epic line: PR line `open`, `merge: queued`, no Cleanup line, the fence
carrying `/ctrl-freaq:merger #<PR>`, and a `Why:` saying the merger asks how to merge it — or **Approved with no verdict
record** (`merge: skipped (no-record)`). `review:` is `APPROVE (operator)` (epic is always asked). When it stopped before approving, emit the rubric row for that stop: a skip's, the last-check row, or the merged-or-closed row.

On any other exit, emit the matching rubric shape — **soft-reject → re-route** to
`/ctrl-freaq:resolver #<epic>` (or `/ctrl-freaq:planner revise #<epic>` when it carries
an S4-untick, a plan-changing polish `apply`, or a thread reply that would reverse a locked plan decision
(S4.6); or `/ctrl-freaq:slicer #<epic>` when it carries a
story deferral that maps to the epic's DoD — the slicer adopts the deferred-to issue as a story, the one
writer of that edge) — or the **re-gate** route to `/ctrl-freaq:evaluator #<PR>` for `head-moved`, or
the resolver re-route `/ctrl-freaq:resolver #<epic>` for `base-moved` and `DIRTY` (this route runs no `sync-base` base update — [`../references/base-update.md`](../references/base-update.md) §1; the resolver's epic route
owns drift rectification; the PR stays ready, with no review posted and no verdict record written). An APPROVE's record
(its §5) is what the merger reads.
