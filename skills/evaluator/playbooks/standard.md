# Standard PR

Route for `vector.type == standard` (base neither an epic branch, nor the default branch under an epic head). A
single-issue PR, nearly always into the default branch. Whatever branch it is into, this session never merges it (#287,
#290): it ends at the posted verdict, and the merger merges it.

**Run the spine first.** Read [`evaluate-spine.md`](evaluate-spine.md) and execute it end to end
(identify → health gate → five-dimension evaluation → verdict → merge strategy → merge-approval gate →
the handoff to the merger; a CI run pending at the opening overlaps the evaluation up to the threads' post, the threads gate and the verdict
waiting for its CI join).

This route has no post-merge action. The merger closes the slices GitHub's auto-close misses and files what the approval
left ([`../../merger/references/post-merge.md`](../../merger/references/post-merge.md)): the residual findings S5.5 wrote
as `To file:` lines, and the `## Polish` ledger's `file` entries. The worktree is **deliberately retained**: the merger
works in it, and its summary hands the operator the `workspace-close` command.

## Handoff

Read [`../references/handoff-renderings.md`](../references/handoff-renderings.md). On **S7-queued**, emit **Approved —
queued for the merger**: `merge: queued`, no Cleanup line, the fence carrying `/ctrl-freaq:merger #<PR>`; or **Approved
with no verdict record** (`merge: skipped (no-record)`). `review:` is `APPROVE` (auto policy) or `APPROVE (operator)`
(gate path). On a PR into a branch that is not the default, the `Why:` also says that the issue stays open after the
merge, until that branch reaches the default one. When it stopped before approving, emit the rubric row for that stop: a skip's, the last-check
row, or the merged-or-closed row.

On any other exit, emit the matching rubric shape instead — **soft-reject → re-route** to
`/ctrl-freaq:resolver #<issue>` (COMMENT verdict or operator Needs-Revision / Reject; PR is
back in draft, `merge: skipped (verdict)`, no Cleanup line) — or to `/ctrl-freaq:planner revise
#<issue>` when the soft-reject carries an S4-untick, a plan-changing polish `apply`, or a thread reply
that would reverse a locked plan decision (S4.6), since only a re-plan clears any of them — or the **re-gate** route (`merge: skipped (DIRTY|head-moved|base-moved)` — `base-moved` only in [`../references/base-update.md`](../references/base-update.md) §2's three cases, or at S7 when the record would hold `Inputs: none` (its §1); `merge: not run` when no check registered after a base update, its §3: a
`Workspace:` line, the fence updates the branch or worktree and re-runs `/ctrl-freaq:evaluator #<PR>`).
