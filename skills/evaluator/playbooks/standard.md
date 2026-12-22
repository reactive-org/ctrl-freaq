# Standard PR

Route for `vector.type == standard` (base neither an epic branch, nor the default branch under an epic head). A
single-issue PR, nearly always into the default branch, where `facts.merged_by` is `merger` and this session ends at the
posted verdict (#287).

**Run the spine first.** Read [`evaluate-spine.md`](evaluate-spine.md) and execute it end to end
(identify → health gate → five-dimension evaluation → verdict → merge strategy → merge-approval gate →
merge or the handoff to the merger; a CI run pending at the opening overlaps the evaluation up to the threads' post, the threads gate and the verdict
waiting for its CI join). The two "After the merge" sections and the cleanup run **only after S7-merge actually merged**,
which only a `facts.merged_by` `evaluator` PR reaches (one into a branch that is not the default); on any no-merge exit,
S7-queued included, skip to the handoff. After a merge into the default branch the merger runs both
([`../../merger/references/post-merge.md`](../../merger/references/post-merge.md)).

## After the merge — close any remaining deliverable slices

GitHub closes the issue itself only once its PR's commits reach the default branch, and **its sub-issues do not** close
even then. By
construction a non-epic issue's sub-issues are its deliverable slices
([`../../_shared/epic-story-hierarchy.md`](../../_shared/epic-story-hierarchy.md)), and the resolver
normally closes each as its last serving phase ships. This is the **backstop only**, for a run
interrupted before that: a slice left open behind a merged parent leaves the rollup permanently short,
the one thing the slices exist to get right. For each still-open sub-issue of the closing issue (already
closed is a safe no-op):

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py close <owner/repo> <slice> --reason completed
```

Don't tick the slices' `## Acceptance criteria` here — the resolver owns that projection, and inventing
it at merge time would create a second writer for one fact.

## After the merge — residual follow-ups

File the **residual non-blocking** work this run surfaced but hasn't filed: a finding from your own
review, a `## Follow-ups` `Note:` line that warrants an issue, a `To file:` line an approval left while this PR still targeted the default branch, or a `## Polish` ledger entry
S5.5 left as `file` (polish groups file as `incomplete-feature`, one issue per recorded `group:`, each
briefed from its item and note — `polish-ledger.md` "Rules"). Re-check each `To file:` line first: remove one that no longer holds at the merged head or that a `Filed:` line covers. When `facts.polish.dispositions_trusted` is false, file none of those lines and list them in the summary. **De-duplicate** against
issues already linked in the PR body's `## Follow-ups` `Filed:` lines — never re-file those. (In-scope
grounding violations never reach here — they soft-reject pre-merge and take the no-merge exit.)

Group related items and file each group via the shared protocol in
[`../../_shared/follow-up-filing.md`](../../_shared/follow-up-filing.md) ("Grouping") — one
`general-purpose` sub-agent per group, spawned together in one message, type from
`bug | incomplete-feature | deferred-test |
revise-existing`, parent reference = this PR + the issue. After filing, weave each issue into the PR
body's `## Follow-ups` section as one `Filed:` line, the section added if absent, per
[`../../_shared/follow-ups-section.md`](../../_shared/follow-ups-section.md) — a polish group's line
` · covers` every ledger id it files. On this route the `Filed:` line replaces the `To file:` lines it covers. That is where the resolver's weave puts its follow-ups, so every
filed deferral is in one place a later reader scans (an epic-integration evaluation reads its story
PRs' sections, never their comments). Restage from the
body as this run last wrote it (the run's last pre-merge record write — `../../_shared/security-review.md` evaluator
"Write" — else the `facts.sections` body) to
`<facts.scratch>/pr-body-followups.md`:
```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py edit-pr-body <owner/repo> <PR> "<facts.scratch>/pr-body-followups.md"
```
If nothing is residual, say nothing.

## Cleanup (merge ran)

Purge the scratch dir only: `rm -rf "<facts.scratch>"`. The worktree is **deliberately retained** —
this session is running inside it and must never remove its own checkout; the handoff hands the
operator `/ctrl-freaq:workspace-close <facts.workspace.branch>`, which runs the repo's
`<!-- worktree-teardown -->` hooks and the gated removal from outside.

## Handoff

Read [`../references/handoff-renderings.md`](../references/handoff-renderings.md). When S7-merge merged, emit the
**Standard PR clean merged — terminal** shape: Issue line, PR line (`merge: squash → <base>@<sha>`),
Cleanup line (`scratch dir purged; worktree retained — release with workspace-close`), a
`Next:` of `pipeline terminal — release the workspace:` whose fence carries
`/ctrl-freaq:workspace-close <facts.workspace.branch>`, and a `Why:`. `review:` is `APPROVE` (auto
policy) or `APPROVE (operator)` (gate path). The PR merged into a branch that is not the default, so the issue is still
`open` and the `Why:` says it closes when that branch reaches the default one.

On **S7-queued** (every approved PR into the default branch), emit **Approved — queued for the merger**: `merge: queued`,
no Cleanup line, the fence carrying `/ctrl-freaq:merger #<PR>`; or **Approved with no verdict record**
(`merge: skipped (no-record)`). When it stopped before approving, emit the rubric row for that stop: a skip's, the last-check row, or the merged-or-closed row.

On any other **no-merge** exit, emit the matching rubric shape instead — **soft-reject → re-route** to
`/ctrl-freaq:resolver #<issue>` (COMMENT verdict or operator Needs-Revision / Reject; PR is
back in draft, `merge: skipped (verdict)`, no Cleanup line) — or to `/ctrl-freaq:planner revise
#<issue>` when the soft-reject carries an S4-untick, a plan-changing polish `apply`, or a thread reply
that would reverse a locked plan decision (S4.6), since only a re-plan clears any of them — or the **re-gate** route (`merge: skipped (DIRTY|head-moved|base-moved)` — `base-moved` only in [`../references/base-update.md`](../references/base-update.md) §2's four cases, since this PR's evaluator brings a moved base in itself, or at S7 on a merger's PR whose record would hold `Inputs: none` (its §1); `merge: not run` when no check registered after a base update, its §3: a
`Workspace:` line, the fence updates the branch or worktree and re-runs `/ctrl-freaq:evaluator
#<PR>`, no `gh pr merge`) — or, on a PR this session would have merged, **APPROVE-but-skipped** (BLOCKED or operator-deferred;
`merge: skipped (BLOCKED|deferred)`, the `Next:` quotes the manual `gh pr merge` command, pinned with
`--match-head-commit`).
