# Story PR

Route for `vector.type == story` (base matches `epic/<N>-<slug>`). A child-story PR for its epic's integration branch,
not `main`. This session never merges it (#290): it ends at the posted verdict, and the merger merges it in the order the
epic plan sets.

**Run the spine first.** Read [`evaluate-spine.md`](evaluate-spine.md) and execute it end to end. The
spine already grounds the scope check against the parent epic (`## Goal` / `## Background`) and
verifies the integration-branch caveat in the PR body.

This route has no post-merge action. Once the PR has merged, the merger records what the story delivered in the epic's
delivery log, closes the story and its slices, ticks a legacy epic and files what the approval left
([`../../merger/references/post-merge.md`](../../merger/references/post-merge.md)), since a merge into an epic branch
fires none of GitHub's own closing. Never do any of it here, not even for a PR someone merged on GitHub during the run:
that one's handoff names the merger, which finishes it.

## Handoff

Read [`../references/handoff-renderings.md`](../references/handoff-renderings.md). The heading is a `Story:` line and an
`Epic:` line, its progress `open (K of M stories closed)` counted from `facts.epic.stories`, which holds every story whichever source
lists it (GitHub's own rollup misses a legacy checklist's), or `open (progress unknown)` when `stories_source` is `unavailable`. On **S7-queued**, emit **Approved — queued for the merger**: PR line `open`,
`merge: queued`, no Cleanup line, the fence carrying `/ctrl-freaq:merger #<PR>`. When `facts.epic.waits_on` names stories, the
`Why:` names them: started on this PR, the merger's card asks whether to merge it ahead of them, and started on the epic
branch, it holds this PR until they have merged. Or **Approved with no verdict record** (`merge: skipped (no-record)`).
`review:` is `APPROVE` (auto policy) or `APPROVE (operator)` (gate path). When it stopped before approving, emit the rubric row for that stop: a skip's,
the last-check row, or the merged-or-closed row.

On any other exit, emit the matching rubric shape: **soft-reject → re-route** to `/ctrl-freaq:resolver #<story>`
(COMMENT verdict or operator Needs-Revision / Reject; the PR is back in draft, `merge: skipped (verdict)`, no Cleanup line), or
to `/ctrl-freaq:planner revise #<story>` when it carries an S4-untick, a plan-changing polish `apply`, or a thread
reply that would reverse a locked plan decision (S4.6), since only a re-plan clears any of them; or the **re-gate**
route to `/ctrl-freaq:evaluator #<PR>` for `DIRTY`, `head-moved` and `base-moved` (`base-moved` only in
[`../references/base-update.md`](../references/base-update.md) §2's three cases, or at S7 when the record would hold `Inputs: none`, its §1; `merge: not run` when no check registered after a base update, its §3).
