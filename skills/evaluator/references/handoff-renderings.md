# Handoff renderings — evaluator

Every clean run of the evaluator ends with a single `## Handoff` block. The schema, omission rules, and
closed-set state-marker vocabulary are owned by [`../../_shared/handoff-format.md`](../../_shared/handoff-format.md);
this file holds the evaluator's outcome→rendering rubric and the worked shapes. Match the run's outcome
against the rubric, then emit the matching shape, filling the snapshot from the prep facts plus this
run's results (the review verdict, the cache comment's SHA).
Next-command skills are namespaced `/ctrl-freaq:<name>` (`planner`, `designer`, `setup`, `resolver`,
`slicer`, `evaluator`, `merger`). **`Workspace:` lines** (v3's "start the next session
here" carrier) substitute `<workspace-path>` from `facts.workspace.path` and the project root from `facts.root.path`, both the latest full prep's (SKILL.md §1): the last prep before a handoff is usually a `--refresh`, which carries no `workspace` and whose `root.path` is this PR's worktree. This session merges nothing, so no row ends on a
merge: the merger's summary names what comes after one (#290).

#### Rendering rubric

On a run whose opening prep read CI `pending`, an exit before S5 carries `health: not run` until the CI join re-classifies CI, then `✅ at <short-sha>` / `❌ at <short-sha>` per that result and any local gate that ran — once `HEALTH_OK` is `true` / `false`; while it is unset or `null` (S3.3's **Skip for now**), still `not run` ([`ci-overlap.md`](ci-overlap.md) §6); every other run keeps the rows below.

| Outcome | Rendering |
|---|---|
| Approved, whatever its type or branch — `auto` policy, or operator **Approve** at the gate (S7-queued) | **Forward → `/ctrl-freaq:merger #<PR>`** — a standalone tool, run from the project root. Issue (or Story / Epic) lines `open`; PR line `open`, `merge: queued`; `review:` is `APPROVE` (auto path) or `APPROVE (operator)` (gate path, and always on the epic). A `Workspace:` line naming the project root (`facts.root.path`), no Cleanup line: the merger works in this PR's worktree, so it stays open. The `Why:` says that nothing has merged yet, that the approval is recorded and joins the queue in approval order, and what the merger will do first when this run already knows it: bring in a base that has moved since, or, on the epic-integration PR, ask how to merge. On a story whose `facts.epic.waits_on` names stories, it names them and says that this command asks before merging it ahead of them, while `/ctrl-freaq:merger <epic branch>` holds it until they have merged; on `null`, that the epic could not be read, so the order is unknown. On a PR into a branch that is neither the default nor an epic's, it says that the issue stays open after the merge. It also names whatever this run already knows will stop the merger: a `BLOCKED` merge state, a standing request for changes (naming who made it, cleared when they approve or it is dismissed), CI still red under a trusted local gate — each sends the PR back, so clear it first — or a review someone else owes, or no CI and no declared checks, where the PR is passed over with its approval kept. If the review post failed after the record was written, the PR is queued all the same: `review: not run`, the error quoted in `Why:`. |
| Would approve, but the last check before the approval stopped it: the refresh failed, the PR went back to draft, the PR was pointed at another branch (`merge_guard.base_changed`), a security dismissal's review thread no longer confirms it, or a code review posted issues this session has not judged (each at S7-gate step 1 or S7-queued; the changed branch after any refresh, before a verdict too) | **Re-run → `/ctrl-freaq:evaluator #<PR>`** — not a soft-reject: no review posts, no new verdict record is written and the PR's state is left as it is. Issue (or Story / Epic) / PR lines; PR line `open` (`draft` when it went back to draft), `review: not run`, `merge: not run`. A `Workspace:` line naming this PR's worktree, no Cleanup line; the fence carries the evaluator command alone. The `Why:` quotes the refresh's error, or names the entry by its `SEC-<n>` id with its thread's URL and says the next run re-checks it, or links the code review the next run will judge, or says the PR is a draft and must be marked ready before the command is run, or says which branch the PR was judged for, that the next run judges it for its new one, and each early write this run had already made ([`ci-overlap.md`](ci-overlap.md) §6); it also names an **Approve** the operator had already given, which was not acted on. |
| The PR was merged or closed on GitHub during the run (S7-gate step 1 or S7-queued) | PR line `merged` or `closed`, `review: not run`, `merge: not run`; no Cleanup line. **Merged** → forward to `/ctrl-freaq:merger #<PR>` from the project root, which merges nothing and finishes what the merge owes. **Closed** → terminal, no fence. The `Why:` says what happened on GitHub. |
| Approved, but no verdict record could be written (`base-update.md` §5: a second `BODY_TOO_LONG`, or a post that failed twice) | **Re-run → `/ctrl-freaq:evaluator #<PR>`** — not a soft-reject: the review is posted and the PR stays ready, but the merger reads only the record, so nothing would ever merge it. Issue (or Story / Epic) / PR lines; PR line `open`, `review:` as posted, `merge: skipped (no-record)`. A `Workspace:` line naming this PR's worktree, no Cleanup line. The `Why:` names the cause and its fix: the PR body's `## Summary`, which becomes the squash commit's body, is too long for one comment and has to be shortened first; or the post's error. When voiding an older record failed too, it gives that record's URL and says it still counts, so any merger run on this branch, one naming no PR included, could merge this PR until the evaluator has run again. |
| Any PR, COMMENT verdict (soft-reject) — a real COMMENT verdict drove the `comment` action | **Re-route → `/ctrl-freaq:resolver #<issue>`** — the issue the PR closes (the story on a story PR, the epic on an integration PR), never the PR's number. Issue / PR lines; PR line carries `state: draft` (S7-post flipped it back), `review: COMMENT (soft-reject)`, `merge: skipped (verdict)`. No Cleanup line. **When the verdict included an S4-untick**, re-route to **`/ctrl-freaq:planner revise #<issue>`** instead — `plan: stale`, a `Workspace:` line (the revise grounds on this PR's head), and a `Why:` quoting each `… evaluator rejected: …` annotation: a vetoed bullet clears only through a re-plan (the planner reassigns it to a new phase — or, single-phase, to its one phase — and marks the veto `re-plan reassigned to phase <Y>`), so routing to the resolver would cost a session that only re-routes. **When the verdict soft-rejected on review threads (S4.6)**, the `Why:` lists each by `F<n>` (an operator thread by `O<n>` with its URL); when a reply would reverse a locked plan decision, re-route to **`/ctrl-freaq:planner revise #<issue>`** instead, quoting the decision and the reply. **When the verdict soft-rejected on `unanchored_design` (S4.6, #206)**, the `Why:` lists each state and its difference. **When the verdict carried an open security finding (S4.5)**, the `Why:` names each open entry by its `SEC-<n>` id with its claim (an unparsed line under the id S4.5's write gave it) and, when S4.5's pass did not complete, says so with the sub-agent's evidence. |
| Any PR, operator **Needs Revision** / **Reject** at the gate | **Re-route → `/ctrl-freaq:resolver #<issue>`.** Same shape as the COMMENT-verdict row, but `review:` is `COMMENT (operator: needs-revision)` or `COMMENT (operator: reject)` and `merge: skipped (verdict)`. `state: draft` (the gate flipped it back). The `Why:` carries the operator's recorded rationale. |
| `Threads` card → **End session** (S4.6: the verdict would approve, but a review thread still gates, the thread read or gated diff did not complete, or a `REVIEW_PENDING_CONFLICT` draft is in the way) | **Re-run → `/ctrl-freaq:evaluator #<PR>`** — not a soft-reject: no review posts, the PR stays ready. Issue / PR lines; PR line `open`, `review: not run`, `merge: not run`. A `Workspace:` line naming this PR's worktree, no Cleanup line. The `Why:` lists each gating thread by `F<n>` / `O<n>` with its state, and says the next run re-reads them: resolve each in GitHub once its code is fine, or reply to ask for a change; when one waits on a person and `facts.review_issue` is set, `/ctrl-freaq:review #<facts.review_issue>` in this worktree answers them in chat. |
| Design check holds (S4.6, #206: `facts.design.check` is `hold`, or the repo declares no `<!-- ui-prototype -->` block, or a block with no readable fidelity level (#241), while the plan cites a target) | **Re-route** by the reason — a soft-reject (spine S5's COMMENT; `review-threads.md` §5, the design gate): **`/ctrl-freaq:planner #<issue>`** when `facts.design.citation` is `revised` (the designer revised the record after the plan cited it, and a planner revise adopts it), or `current` with `facts.design.check_phase` `null` (the plan's phases cannot place the check; a revise fixes them), **`/ctrl-freaq:designer #<issue>`** when it is `unapproved` or `missing` (no approved record stands), **`/ctrl-freaq:setup`** for no block or no fidelity level (`facts.design.fidelity.level` null; the `Why:` names a missing `**Fidelity:**` line or the malformed line's findings, and that re-running setup records it — ctrl-freaq assumes no default level). `<issue>` is `facts.design.issue`. Issue / PR lines; PR line `state: draft`, `review: COMMENT (soft-reject)`, `merge: skipped (verdict)`. A `Workspace:` line for the planner route (the revise grounds on this PR's head), none for the designer or setup. No Cleanup line. The `Why:` names the citation state, the record the plan cites (`facts.design.plan_target`) and the one that stands (`facts.design.record`). A failed step of the check (a capture unavailable, an unread verdict, `DESIGN_TARGET_MISMATCH`, `uncovered_design`) is not this row: it holds at the `Threads` card, whose **End session** row applies, its `Why:` naming the failure. |
| Operator-confirmed polish `apply` (S5.5) — **Apply in this PR** or **Re-plan** on the `Polish` card | **Re-route → `/ctrl-freaq:resolver #<issue>`** when the items stay inside the plan — the Needs-Revision row's shape, `review: COMMENT (operator: needs-revision)` (`COMMENT (soft-reject)` when the evaluator's own verdict was already COMMENT — then its route stands, except a Re-plan answer), with a `Why:` naming the ledger ids. On a **Re-plan** answer, or when applying them changes the plan (`polish-adjudication.md` step 4): **Re-route → `/ctrl-freaq:planner revise #<issue>`** — Issue / PR lines, `plan: stale`, `state: draft`, `review: COMMENT (operator: needs-revision)`, `merge: skipped (verdict)`, a `Workspace:` line (the revise grounds on this PR's head), and a `Why:` quoting the ledger item **and** the plan decision it reverses — or, on a Re-plan answer about an intent the plan leaves open, the two intents the note names — plus every open `SEC-<n>` entry, as the COMMENT-verdict row names them. No Cleanup line. |
| Epic-integration PR, soft-reject on a **story deferral** that maps to the epic's `## Definition of done` (`epic-integration.md`) | **Re-route → `/ctrl-freaq:slicer #<epic> adopt #<issue>`** — the deferred-to issue becomes a story, since only a story lands work on the epic branch. Epic / PR lines; PR line carries `state: draft`, `review: COMMENT (soft-reject)`, `merge: skipped (verdict)`. No Cleanup line, no `Workspace:` line (the slicer grounds at the project root). The `Why:` names the epic DoD bullet, the deferred-to issue and the story PR it came from. A deferral with no filed issue (a `file` polish entry whose issue the body never linked, or a `To file:` line nothing filed) drops `adopt #<issue>`, and the `Why:` names the story PR + ledger id, or that line's text, for the slicer to cut from. Other findings in the same verdict ride in the `Why:`; the next resolver run on the epic picks them up after the story lands. |
| Would approve, but skipped as `DIRTY`, `head-moved` or `base-moved` (standard or story PR), or `head-moved` (epic-integration PR) | **Re-gate → `/ctrl-freaq:evaluator #<PR>`** — an approval covers one commit, so a new head is gated by a fresh session; never a merge command. Issue (or Story / Epic) / PR lines; PR line `open`, `review: not run` (every skip comes before the review posts), `merge: skipped (<reason>)`; one found at the opening prep or S3.2 also carries `health: not run`; one at S7-queued names in its `Why:` an **Approve** the operator had already given; a join skip comes after the overlap's early writes, which its `Why:` names ([`ci-overlap.md`](ci-overlap.md) §6). A `Workspace:` line (`<workspace-path>` — the re-run must start in this worktree), no Cleanup line. The fence carries the commands that put the new head in the worktree, then the evaluator command: **`head-moved`** — `git -C <workspace-path> fetch origin <branch>` and `git -C <workspace-path> reset --keep origin/<branch>` (the head may have moved by a force push — a rebase, or the epic drift rectification's — which no fast-forward follows; `reset --keep` refuses, leaving the tree untouched, when an uncommitted change sits in a file it would rewrite); **`base-moved`** — `git -C <workspace-path> fetch origin <base>`, `git -C <workspace-path> merge --no-edit origin/<base>` (a merge, never a rebase, which would force-push under the open PR) and `git -C <workspace-path> push`; **`DIRTY`** — the same as `base-moved`, resolving the conflict before the push. `Why:` names the reason and the gated vs current SHA (`merge_guard`). `DIRTY` reaches this row from the opening prep's base update, `Why:` naming `conflict.files`, or from S7-gate step 1 or S7-queued, since an approval may not queue a PR that already conflicts; there the `Why:` says GitHub reports the conflict and names no files. `base-moved` reaches it from the opening prep's base update: later, the merger brings the base in. The one other `base-moved` is S7's, on a PR whose record would hold `Inputs: none` ([`base-update.md`](base-update.md) §1): the fence carries the evaluator command alone, since the next session brings the base in at its opening, and the `Why:` says the approval would not have survived the merger's base update. At the opening `base-moved` reaches this row only in that file's §2 three cases — an `AMBIGUOUS` card answered without the update, a hard exit (its stderr quoted in `Why:`), or a rejected push that left the head where it was (`push_error` quoted in `Why:`). |
| Base update made, but no CI check registered on the new head after three consecutive `CI_NOT_REGISTERED` reads ([`base-update.md`](base-update.md) §3) | **Re-gate → `/ctrl-freaq:evaluator #<PR>`** — not a soft-reject: the PR stays ready. Issue (or Story / Epic) / PR lines; PR line `open`, `review: not run`, `health: not run`, `merge: not run`. A `Workspace:` line, no Cleanup line; the fence carries only the evaluator command (the worktree is already at the new head). `Why:` names the new head and that no check registered on it, so the next session waits for CI there rather than the local gate deciding, and names the overlap's early writes ([`ci-overlap.md`](ci-overlap.md) §6). |
| Epic-integration PR, would approve but skipped as `base-moved` or `DIRTY` at S7-gate step 1 or S7-queued | **Re-route → `/ctrl-freaq:resolver #<epic>`** — its epic route owns `main`-vs-epic drift rectification, conflicts included, choosing merge or rebase by the open story PRs. **Not** a soft-reject: the PR stays ready. Epic / PR lines; PR line `open`, `review: not run` (the skip comes before the verdict record and the review, so this run queues nothing; at S7-queued it comes after the card, so `Why:` names the **Approve** it did not act on), `merge: skipped (base-moved)` or `merge: skipped (DIRTY)`. A `Workspace:` line naming the epic worktree, no Cleanup line. `Why:` names the reason and, for `base-moved`, how many commits `main` gained (`merge_guard.base.behind_by`). |

Self-authored PRs (the self-approval pre-check that downgraded `--approve` to `--comment`) still follow
the table above — the verdict is approval-equivalent; only the review action differed. On the gate path
the operator **Approve** posts as `--comment` for the same 422 reason, but the `review:` marker stays
`APPROVE (operator)`.

#### Renderings

**Approved — queued for the merger.** Every approved PR. On a story PR the heading is a `Story:` and an `Epic:` line,
as in the re-gate shape's. On the epic-integration PR it is the `Epic:` line, `review:` is `APPROVE (operator)`, and the `Why:` says the merger asks how to merge it.
**The whole-queue command names the branch** when it is not the default one: with no branch, the merger takes the default
branch's queue, which does not hold this PR. So on a story, or a PR into any other branch, the `Next:` sentence reads
"`/ctrl-freaq:merger <base>` merges every approved PR into that branch" in place of the "no number" one below. A `<base>`
holding anything but ASCII letters, digits, `.`, `_`, `/` and `-` is never printed in a command, here or in a story's `Why:`:
whoever pushed that branch chose its name, and the merger refuses it. Say that a person merges this PR instead, and print no merger command at all.

```
## Handoff

**Issue:** #142 — Add CSV export · open · feature · plan: ✓
**PR:** #287 — Add CSV export (#142) · open · base main · review: APPROVE (operator) · health: ✅ at abc1234 · merge: queued
**Workspace:** <project-root> — the project root; start the merger there

**Next:** merge the approved PR from the queue in a fresh session. The same command with no number merges every approved PR into `main`.

    /ctrl-freaq:merger #287

**Why:** the PR passed every check and you approved it at abc1234, so its approval is recorded and it is in the merge queue. Nothing has merged yet: the merger brings `main` in if it has moved, waits for CI on the result, re-checks the approval and merges. Leave the PR's worktree open until then, since the merger works in it.
```

**Soft-reject — re-route to resolver.** A `comment` action driven by a real COMMENT verdict (not a
self-approval downgrade); the draft-flip ran, so the PR is now back in draft. The review names the
dimension gaps; the resolver continues on the existing branch (now back in draft) without
re-deadlocking on the draft-PR guard the next time it hands back.

```
## Handoff

**Issue:** #142 — Add CSV export · open · feature · plan: ✓
**PR:** #287 — Add CSV export (#142) · draft · base main · review: COMMENT (soft-reject) · health: ✅ at abc1234 · merge: skipped (verdict)
**Workspace:** <workspace-path> — start the next session here

**Next:** address the review's gaps in a fresh session — the resolver continues on the existing branch (now in draft).

    /ctrl-freaq:resolver #142

**Why:** the review cites <N> dimension gaps (acceptance-criterion #3 unaddressed; one plan-locked test missing — see the review comment for the full evidence). The draft-flip put the PR back to draft so the resolver's existing-PR check picks it up as in-progress work, not as drift; the resolver's review loop will address each finding, re-push, and re-flip to ready before its next forward handoff.
```

**Would approve, but skipped — re-gate.** The run stopped before its approval: the merge guard
found the base gained commits the gated head lacks and this session could not bring them in (`base-moved`, only in
[`base-update.md`](base-update.md) §2's three cases, or by S7's `Inputs: none` stop, whose fence is the evaluator command alone) or the head moved during the run
(`head-moved`), or `mergeStateStatus` reports the branch conflicts (`DIRTY`). An approval covers one commit, so no merge command is printed — the fence
updates the branch (or the worktree) and starts a fresh evaluator session to gate the new head.

```
## Handoff

**Story:** #151 — Add export service · open · story · plan: ✓
**Epic:** #150 — Chat & session UX polish · open (0 of 5 stories closed)
**PR:** #287 — Add export service (#151) · open · base epic/150-chat-ux · review: not run · health: not run · merge: skipped (base-moved)
**Workspace:** <workspace-path> — start the next session here

**Next:** bring the base into the PR branch, push, then re-gate the new head in a fresh session:

    git -C <workspace-path> fetch origin epic/150-chat-ux
    git -C <workspace-path> merge --no-edit origin/epic/150-chat-ux
    git -C <workspace-path> push
    /ctrl-freaq:evaluator #287

**Why:** `epic/150-chat-ux` has 2 commits the PR's head abc1234 does not contain (`merge_guard.base.behind_by`), and this session could not bring them in: the repo's `pre-push` hook rejected the push ("commit message lint failed"). So nothing was evaluated. Merging the base into the branch (never a rebase, which would force-push under the open PR) makes a new head; the fresh session's prep asserts the worktree at it and evaluates it there.
```

**Operator soft-reject (Needs Revision / Reject) — re-route to resolver.** The gate returned **Needs
Revision** or **Reject**; the gate posted the review as `--comment` with an `operator action <ISO-date>`
header carrying the operator's rationale, then flipped the PR back to draft. The shape matches the
COMMENT-verdict soft-reject, but the `review:` marker names the operator decision and the `Why:` carries
their reason. (For a story PR it re-routes to the resolver on the same story.)

```
## Handoff

**Issue:** #142 — Add CSV export · open · feature · plan: ✓
**PR:** #287 — Add CSV export (#142) · draft · base main · review: COMMENT (operator: needs-revision) · health: ✅ at abc1234 · merge: skipped (verdict)
**Workspace:** <workspace-path> — start the next session here

**Next:** address the operator's requested changes in a fresh session — the resolver continues on the existing branch (now in draft).

    /ctrl-freaq:resolver #142

**Why:** the automated evaluation passed, but the operator requested revision at the merge gate (recorded on the PR, <ISO-date>): "export should stream rather than buffer the whole file in memory for large datasets." The gate flipped the PR back to draft so the resolver's existing-PR check picks it up as in-progress work; the resolver's review loop addresses the note, re-pushes, and re-flips to ready before the next forward handoff.
```

**Polish soft-reject that changes the plan — re-route to planner.** The operator confirmed a polish
`apply` (spine S5.5), and applying it would reverse a locked plan decision, so the resolver cannot
absorb it as a fix. The planner's revise reads the ledger from the open PR and adds a phase for the
`apply` items; the resolver then builds that phase in continue mode.

```
## Handoff

**Issue:** #142 — Add CSV export · open · feature · plan: stale
**PR:** #287 — Add CSV export (#142) · draft · base main · review: COMMENT (operator: needs-revision) · health: ✅ at abc1234 · merge: skipped (verdict)
**Workspace:** <workspace-path> — the plan revise grounds on this PR's head; start the planner session here

**Next:** revise the plan in a fresh session — a confirmed polish item reverses a locked decision.

    /ctrl-freaq:planner revise #142

**Why:** the operator confirmed ledger item P2.3 ("the export header row still uses the internal column keys") for this PR, but the plan's `## UI decisions` bullet "exported headers use the internal keys so re-import is lossless" locks the opposite; applying it is a re-plan, not a fix. The PR stays in draft; the planner adds a phase for the `apply` items and the resolver continues from there.
```
