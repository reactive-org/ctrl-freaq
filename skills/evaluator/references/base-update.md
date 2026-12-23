# Base update and carry-forward — evaluator

How the evaluator brings a moved base into a standard or story PR itself, and how it re-gates a head that only
merged the base without evaluating the PR again (#255). The spine points here from S3, S3.2, S4–S5.5, S7-gate and
S7-merge. **Facts by script, meaning by model**: `workspace.py sync-base` makes the merge and reports what
happened, and `facts.carry_forward` says whether the new head is a base-only update of a head this account
approved. Never decide that in prose: the evaluator would be judging a merge commit it made itself, so only
`facts.carry_forward.holds` says a verdict carries, and `holds: false` for any reason means the full evaluation,
never a partial carry.

**Who merges decides how often this runs** (#287). A PR `facts.merged_by` gives to the `merger` (a base that is the
default branch) is brought up to date here only at the opening, so the evaluation reads a current head; a base that moves
later is the merger's to bring in, which spares this session the repeat CI waits. A PR this session merges itself keeps
all four check points.

The merge guard is unchanged: the evaluator merges only the head it gated, only when that head contains the base
tip, always with `--match-head-commit` (`docs/architecture.md` §12). What this file changes is how a base-only head
gets gated: at the new head, with the earlier verdict carried forward.

## §1 When

The update runs on a **standard or story PR** (`facts.pr_type`) when a prep reports `merge_guard.skip_reason`
`base-moved`, at four check points — all four when `facts.merged_by` is `evaluator`, only the first when it is `merger`:

1. **The opening prep** — before S3.1, so a health-cache hit never skips the check. After an update, the full prep at the
   new head (§3) is the opening prep again.
2. **The S3.2 refresh** at the CI join after the watch returns ([`ci-overlap.md`](ci-overlap.md) §4).
3. **The S7-gate step 1 refresh.**
4. **The S7-merge pre-merge refresh.**

On a standard PR the merger merges, a `base-moved` read at the second or third point changes nothing: the join goes on to
its next step and the gate to its card, and the approval covers the head this session gated. One exception among moved bases: a PR whose
record would hold `Inputs: none` (§5) stops at S7 as `base-moved`, before its approval. The merger never brings a base in
under such a record, so it could only remove the approval; a fresh evaluation brings the base in at its opening. A conflict (`mergeStateStatus` `DIRTY`) stops at S7 too, as `DIRTY`: the merger could only send it back.

`head-moved` outranks it, as in S7-skip: a head that moved under the session takes today's `head-moved` route, and
nothing here runs. The **epic-integration PR never runs `sync-base`**: its `base-moved` and `DIRTY` still go to the
resolver's epic drift rectification (`epic-integration.md`), and `facts.carry_forward` reads `epic-integration` for it.

**The bound.** `BASE_UPDATE_BOUND` = 3 `sync-base` runs per session, counted across the four points together. Every
run counts, whatever its outcome — a no-op, a conflict, a rejected push and a hard exit included. A `base-moved` found
after the third run takes today's S7-skip `base-moved` and the re-gate handoff — except on a PR the merger merges, which goes
on at the head it has. The session holds the count, as it
holds the pre-update `facts.ci.class` (§3) and the run of consecutive `CI_NOT_REGISTERED` reads (§3): no prep reports
them.

## §2 The update

Run in this session's own worktree, the PR's head branch, merging the PR's base (`facts.pr.baseRefName` — the epic
branch `epic/<N>-<slug>` on a story PR, the same ref `merge_guard.base` compares):

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/workspace.py sync-base --root "<facts.workspace.path>" \
  --work "<facts.pr.headRefName>" --base "<facts.pr.baseRefName>"
```

It fetches, refuses anything but a clean worktree sitting exactly at the branch's remote tip, merges the base tip it
resolved with `--no-ff` (always a merge commit, never a rebase that would force-push under the open PR), and pushes,
never forced. It runs no tests and no setup hooks: the full prep that follows re-runs them on entry. This is the
evaluator's one commit, made in its own asserted workspace. Route its outcome by kind:

| Outcome | Route |
|---|---|
| `sync_base.already_current` (the base tip was already in the head — GitHub's compare lagging the fetch) | Re-run `prep_evaluator.py --refresh --gated-head <gated head>` and read its `merge_guard` again: no skip reason → go on at the same head, from where the check fired (at the CI join, as [`ci-overlap.md`](ci-overlap.md) §4 step 3 says: the overlap inputs it cleared are made again first); still `base-moved` → run the update again, each run counting toward the bound, so a lag that never clears ends past the bound. |
| `merged` and `pushed` | §3: the full prep at the new head. |
| `conflict` set (the merge was aborted; nothing pushed; the worktree as it was) | Today's `DIRTY` route: S7-skip as `DIRTY`, the re-gate handoff, `conflict.files` named in `Why:`. At the opening point this ends the session before any evaluation runs; at the S3.2 join, after the evaluation that overlapped the CI wait, whose writes `Why:` names ([`ci-overlap.md`](ci-overlap.md) §6). |
| A `needs_decision` envelope, `AMBIGUOUS` (a base that is not a branch name, no worktree, a dirty worktree, or a head ahead of, behind or diverged from its remote tip) | A `relation` of `behind` means the PR head moved remotely: today's `head-moved` route, no card, nothing here runs (§1). Any other refusal: its card under the router's universal rule, except what follows the answer: an answer that clears it (the worktree cleaned, or an unpushed or diverged local commit dealt with so the branch sits at the PR head the session gated) re-runs `sync-base` itself, not the router's `--refresh`, and that run counts toward the bound. An answer that does not re-run the update — **leave the base as it is**, or any answer that leaves the worktree off the PR head — ends the session on the re-gate handoff, `merge: skipped (base-moved)`. |
| `push_error` set (the push was rejected; the script put the worktree back at the PR head, so `merged` and `pushed` read `false`) | `prep_evaluator.py --refresh --gated-head <the unchanged gated head>`: `merge_guard.head_moved` → today's `head-moved` route (someone else pushed the PR branch). The head did not move (a rejecting `pre-push` hook, or a push that did not land) → the hard-exit route (this table's last row), `push_error` quoted in `Why:`. |
| A **hard exit** — exit 1, stderr, no envelope: a failed fetch, a git failure in the behind test, a merge failing with no conflicting files (a rejecting `pre-merge-commit` hook included), or a failed `merge --abort` / `reset --keep` | Show the stderr, stop without retrying, and end on the re-gate handoff, `merge: skipped (base-moved)`, the stderr quoted in `Why:`. A verdict record already written stays as it is. The next session's full prep checks the worktree through `attach`, which refuses one that is not at the PR head. |

So `base-moved` ends a standard or story PR's session in exactly **four cases**: past the bound (never on a PR the merger
merges), an `AMBIGUOUS` card
answered without the update, a hard exit, and a rejected push that left the head where it was. Anything else that
finds the base moved updates it, or leaves it to the merger, or is S7's stop for a PR whose record would hold `Inputs: none` (§1).

## §3 The full prep at the new head

Before it, delete the conditional S4.6 inputs this session may have written at the old head — the files
[`ci-overlap.md`](ci-overlap.md) §4 step 3 lists, the S4-untick's `issue-body-corrected.md` included, which S4-untick
stages and leaves in the scratch dir after applying it, with or without the overlap. S4.6 passes each of the others
to `flags` only when this run wrote it, and S4-untick applies only a body this run staged, so the run at the new head
must never read the old head's copy: at the S7-gate step 1 and S7-merge points S4.6 has already run. A file the join
already deleted is no error. §4's carried triage is copied in place later, at S4.6.

After a merged and pushed update, run the **full** prep — never `--refresh`, which reads no checkout, reports
`rigor: null` and never recomputes `config.sensitive_paths`, `design` or `carry_forward`, all of which the new head
needs — and with no `--gated-head`:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/prep_evaluator.py <PR> <owner/repo> --after-push <sync_base.after> [--expect-ci]
```

- **`--after-push`** re-reads the PR, bounded, until GitHub reports the pushed head. When GitHub lags past the bound
  the envelope is `attach`'s `WORKSPACE_MISMATCH`: re-run the same full prep once, then render that card under the
  router's universal rule.
- **`--expect-ci`** only when the head before the update had CI — the pre-update `facts.ci.class` was not `none` —
  and then on every later `--refresh` at the new head in this session. It re-reads an empty check rollup, bounded,
  and reports one still empty as `pending` with the `CI_NOT_REGISTERED` notice, so checks not yet registered on a
  just-pushed head never send the session to the local gate. A repo with no CI passes it never, and still reaches
  the local gate.

**This run is the session's new opening run.** Its `pr.headRefOid` is the **gated head**: every later
`--refresh --gated-head` passes it, and `gh pr merge --match-head-commit` takes it. Every fact the spine reads from
"the opening prep" — `facts.rigor`, `facts.config` (its `sensitive_paths.forced_ask` included), `facts.design`,
`facts.carry_forward`, `facts.review_threads` — is this run's from here on. Passing the earlier head to a later
refresh would read every refresh as `head-moved`; passing a refresh's own head would disable the pin.

Then go on from **S3** at the new head: the health cache keys on the head, so S3.1 misses and S3.2 reads CI. When
the CI watch returns at once with no checks — read at the CI join ([`ci-overlap.md`](ci-overlap.md) §4 step 4) — the join re-reads by starting again at its step 1
(`--refresh --gated-head <new head> --expect-ci`, one bounded read, about 150 s), and routes what it reads there: checks
registered and running go back to the watch, finished ones on to the re-classification. After **three consecutive** `CI_NOT_REGISTERED` reads — the full prep's own `--expect-ci` read counting as the first — end the session on the re-gate handoff
with `merge: not run` (the CI-not-registered row of `handoff-renderings.md`) rather than fall through to the local
gate. Prep never waits for CI to finish: the wait for a result stays S3.2's.

From S4 on, §4 decides what runs. Under `ask`, the S7-gate card is asked again at the new head: an operator's
earlier **Approve** covered the earlier commit.

## §4 Carry-forward

When `facts.carry_forward.holds` — after this session's update, or on an opening prep whose head an earlier update
already made (a session that ended after its push, or the operator's merge from a re-gate fence), since the fact reads
the chain from the record, not the session; a session at the recorded head itself reads `same-head` and evaluates in
full, as before:

**Carried from the recorded head** (`facts.carry_forward.recorded_head`):
- the S2 `Issue link` answer — its issue set is `facts.carry_forward.inputs_issues`, which the record's inputs digest
  proves unchanged, so the card is not asked again;
- S4 — all five dimensions, S4-untick and the catalogue confirm: none is re-judged;
- the blast-radius judgment, the out-of-plan triage and the S4 item 5 plan-threads list —
  `facts.carry_forward.carried` stages each as a path, or `null` when the record carries none. Copy each staged file to
  the path S4.6 would have written it — `<facts.scratch>/blast-radius-judgment.md`,
  `<facts.scratch>/out-of-plan-triage.md`, `<facts.scratch>/plan-threads.txt` — instead of dispatching or writing it
  (`review-threads.md` §1–§2), so every later command reads it where it always does. A `null` one means the recorded run made
  none: delete any file at that path — the scratch dir outlives a session, and an earlier run's copy must not be read
  as carried — and pass nothing in its place, as the recorded run passed nothing;
- the S5.5 polish decisions — the ledger's decided entries are not put to the `Polish` card again;
- the S4.5 security pass, **only** when `facts.carry_forward.security_skip` (`covers_head`'s three conditions held at
  the recorded head: the record's `Reviewed:` SHA is that head, this account opened the PR, and the record is marked).
  No pass runs; the record's `open` entries are still re-checked and proposed (`security-review.md` "The skip"), and
  S4.5 writes the section even when no entry changed, with `Reviewed:` set to the new gated head, so the next base
  update in the chain finds `Reviewed:` at its recorded head again. Without `security_skip` the pass runs as today.

**Still run at the new head:**
- S3 — the health cache, the CI wait, or the local gate when `facts.ci.class` is `none`; the CI wait overlapping
  S4–S4.6 per [`ci-overlap.md`](ci-overlap.md);
- the live review-thread read and its gate — a failed or partial read still blocks APPROVE;
- `blast_radius.py assess`, `review_threads.py narrow` and `review_threads.py flags`, fed the carried files (a `null`
  one passed as nothing, as the recorded run passed it) — except a step that now has input the recorded run lacked:
  when the narrow call leaves files and no triage was carried (a base edit to `.gitattributes` can end an exemption),
  the triage runs as `review-threads.md` §1 step 6 says;
- the confirmation of every thread-cited security dismissal;
- the design check with its `flags` pass, when `facts.design.check` is `run`;
- the rigor read (`facts.rigor`, this run's), the sensitive-path forced ask, native `blocked by`, an unresolved
  `/code-review` issue, a `REVIEW_REQUIRED` or human `CHANGES_REQUESTED` at head;
- the merge policy and the merge guard.

**The merger carries a verdict too** (#287). It reads `facts.carry_forward` at the head it is about to merge and re-checks
this list's gates there by script (`scripts/merge_route.py`), so a change to the list is a change to what it checks. It
runs no security pass, whatever `facts.carry_forward.security_skip` says: the APPROVE record shows the pass ran, or was
covered, at the recorded head, and the carry shows the PR's own changes did not move since. An evaluator gating a head
itself still follows `security_skip`. It also merges a head whose only failing reason is `base-touches-pr-file` (#288), once
its narrow re-check passes: the PR's own change to every file is line for line the one approved, and the target changed
none of the PR's tests. This list's gates are re-read there too, and that comparison is what stands behind running no
security pass. An evaluator gating such a head still evaluates it in full.

A carried verdict is the record's APPROVE only while every live gate passes; any of them can still make it COMMENT.
When `holds` is `false` after an update, `facts.carry_forward.reason` says why (`not-a-merge`, `base-touches-pr-file`,
`inputs-changed`, …) and the evaluation runs in full. `reason` is the first entry of `facts.carry_forward.reasons`, which
lists every check that failed, in `carry_forward.CARRY_REASONS` order (#286).

## §5 The verdict record

The record's contract — what it holds, when it is written, the approval time and the recorded merge, how it is
replaced, which record counts, how it is voided and the `BODY_TOO_LONG` fallback — is
[`../../_shared/verdict-record.md`](../../_shared/verdict-record.md). This section keeps the evaluator's two
commands, where each flag's value comes from, and when in the spine they run.

**Every APPROVE writes it** (the shared file's "When it is written"), save one whose record cannot be posted
(the last bullet below) — on every PR type, a carried APPROVE and an
epic-integration PR's included — after S5.5 and S6, and **before S7's post timing** — or, on a PR the merger merges, at S7-queued: after
its refresh and any **Approve** the operator had to give, and just before the review posts (the shared file's "When it is
written"):

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/carry_forward.py render --head <gated head> --verdict APPROVE \
  --rigor <facts.rigor.level> [--full-rules] --inputs <facts.carry_forward.inputs | none> \
  [--carried-from <facts.carry_forward.recorded_head>] [--judgment "<path>"] [--triage "<path>"] \
  [--plan-threads "<path>"] [--approved-at <facts.carry_forward.approved_at>] --merge <S6's strategy> \
  [--squash-subject-file "<facts.scratch>/squash-subject.txt" --squash-body-file "<facts.scratch>/squash-body.md"] \
  --out "<facts.scratch>/verdict-record.md"
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py comment <owner/repo> pr <PR> "<facts.scratch>/verdict-record.md" \
  [--delete-marker-id <facts.carry_forward.record.comment_id>]
```

**Every `facts.rigor` and `facts.carry_forward` value in this section and §6 is the latest full prep's** (SKILL.md §1):
after a base update, the full prep at the new head (§3), never an earlier one. The `--refresh` just before the record or
the void reports both `null`. That `null` is never `--inputs none`, never "no counted record", and never S7's
`Inputs: none` stop.

- `--full-rules` when `facts.rigor.full_rules`.
- **`--inputs none`** when the issues the verdict was judged against are not exactly
  `facts.carry_forward.inputs_issues` — the S2 `Issue link` card answered **Intentionally standalone** or named
  another issue — or that set is empty: the record is written, and it can never be carried.
- `--carried-from` only on a carried APPROVE.
- The three block files are `<facts.scratch>/blast-radius-judgment.md`, `<facts.scratch>/out-of-plan-triage.md` and
  `<facts.scratch>/plan-threads.txt` — written by S4.6, or copied there from the carried ones (§4). Pass each one this
  session wrote or copied (never a file an earlier session left in the scratch dir), a carried APPROVE's included, so the next base update finds them again: without them `flags` takes no
  `--triage` and would re-cut or retire an accepted batch.
- `--approved-at` when `facts.carry_forward.approved_at` is non-null; absent, `render` stamps
  the current UTC time (the shared file's "The approval time").
- `--merge` is S6's strategy (`squash` or `merge`, or `rebase` on its clamp); with `squash`, the two files S6 wrote:
  the subject it composed and the body it staged (the shared file's "The recorded merge").
- `--delete-marker-id` only when `facts.carry_forward.record` is set (its `comment_id` non-null): only this account's
  record is ever replaced. The receipt's `comment_id` is the new record's.
- A `BODY_TOO_LONG` decision from `comment` takes the shared file's fallback, not a card: the same render with
  `--inputs none` and without the three block files, keeping `--approved-at`, `--merge` and the squash files, then
  the same `comment`. A second `BODY_TOO_LONG` (the squash body alone passes the cap) writes no record: void the
  counted record, if any, with the COMMENT render below, and say in the review body that this APPROVE has no verdict
  record (the shared file's "When the fallback is refused too"). On a standard PR the merger merges whose last refresh read
  `base-moved`, post no fallback: it would hold `Inputs: none`, so this is §1's stop, S7-skip as `base-moved`. On a PR the merger merges, an APPROVE
  whose record `comment` failed to post twice takes the same route: void the counted record, if any, and say so in the
  review body. Either way the handoff is `merge: skipped (no-record)`. If that void fails too, the older APPROVE still
  counts and a merger run could merge on it: the `Why:` quotes the error and gives that record's URL.

**A COMMENT voids the record** whenever one is counted (the shared file's "Voiding"): the evaluator's own COMMENT
verdict, or the operator's **Needs Revision** / **Reject** at S7-gate. Render the same command with
`--head <gated head> --verdict COMMENT` and no block files, `--approved-at`, `--merge` or squash files, then rewrite
it in place:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py edit-comment <owner/repo> <comment_id> "<facts.scratch>/verdict-record.md"
```

`<comment_id>` is the post receipt's `comment_id` when this session posted a record since its latest full prep, else
`facts.carry_forward.record.comment_id`. When that id is `null`, post the COMMENT record with `gh_persist.py comment <owner/repo> pr <PR>
"<facts.scratch>/verdict-record.md"` and no `--delete-marker-id` instead. With no counted record a COMMENT writes
nothing.

## §6 What the summary and review say

When `facts.carry_forward.holds`, or a base update ran this session, the `## PR summary`'s `**What changed:**`
(`pr-summary.md`) and the review body (`review-comment.md`) carry one line saying what happened — a carry needs no
update in this session (§4):

- **Carried:** `Carried forward from <short recorded head> (a base-only update: <N> merge(s) of <base>): <what was
  carried — S4, the blast-radius judgment, the out-of-plan triage, plan threads, polish decisions[, the security
  pass]> — record: <facts.carry_forward.record.url>`.
- **Not carried:** `Base updated to <short gated head>; evaluated in full — <facts.carry_forward.reason>`.

The handoff's `Why:` names the same, and the session's summary says what it carried forward and from which head.
