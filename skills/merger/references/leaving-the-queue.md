# Leaving the queue

What a `leave` or an `eject` writes, for one PR. Both remove its approval and say why on the PR. An `eject` also puts
it back in draft, which sends it to the resolver. The queue then goes on. Nothing else in a run removes an approval.

`<head>` is the answer's `head`, or the queue entry's when that is null. `<folder>` is `<scratch>/pr-<N>`. Three steps,
in this order:

## 1. Remove the approval

The record to rewrite is the answer's `record`. When `record_read` is false the call did not read it, so take the
queue entry's `record` instead. `record_read` true with a null `record` means no approval counts any more: skip to
step 2.

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/carry_forward.py render --head <head> --verdict COMMENT --rigor <record.rigor> \
  [--full-rules] --inputs none --out "<folder>/verdict-record.md"
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py edit-comment <owner/repo> <record.comment_id> "<folder>/verdict-record.md"
```

`--full-rules` when `record.full_rules`. A null `record.comment_id` cannot be edited: post the same file as a new
comment instead, which outranks the old one ([`../../_shared/verdict-record.md`](../../_shared/verdict-record.md)
"Voiding"):

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py comment <owner/repo> pr <N> "<folder>/verdict-record.md"
```

**If it fails**, stop with this PR: post no review and flip nothing. Report that the approval still stands, with the
error, and go on to the next PR.

## 2. Say why, on the PR

Write `<folder>/left-queue.md` with the file-write tool, then post it as one review. These lines are fixed; the reader
is whoever picks the PR up next:

```markdown
**Left the merge queue** at `<7-hex head>`: the approval no longer holds.

- `<reason>` — <what it means here, from the table below>[: <its detail>]

**Approval:** removed. A new evaluation has to approve this PR again.
**Next:** <what clears it>, then `<next command>`.
```

One bullet per entry of `reasons`, each with its `details` text when it has one. Quote at
most the last 20 lines of any command's output. A run on the operator's **Leave it**
opens `**Left the merge queue** at <7-hex head>, by the operator's decision.` instead. When step 1 found no approval
that counts, the **Approval** line says so.

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py comment <owner/repo> pr-review <N> "<folder>/left-queue.md" --review-action comment
```

A failure here is reported, and step 3 still runs: the approval is already gone.

## 3. Back to draft — `eject` only

```bash
gh pr ready <N> --repo <owner/repo> --undo
```

Best effort: an already-draft PR fails it, which is fine. A `leave` keeps the PR ready, so an evaluator can take it.

## What each reason means, and what comes next

**After an `eject`** the next command is `/ctrl-freaq:resolver #<issue>`, `<issue>` from the answer's `issues` (for an
epic-integration PR, the epic). With no issue there, name the branch and say the fix is made on it by hand, then
evaluated.

| Reason | Meaning | What clears it |
|---|---|---|
| `ci-red` | a CI check failed on the head that would merge, after the target was brought in | a green check. An operator who trusted a local gate over this check approved the PR, but the queue merges only on green CI: if the check itself is wrong, fix or remove it, or merge the PR by hand |
| `local-gate-red` | the declared checks failed on that head | the failing command, named with its log's last lines |
| `conflict` | the target's changes conflict with this PR's, and the queue did not try to resolve it | resolving them on the branch. The detail lists the files and says why no resolution made here could have merged; with no detail, say GitHub reports a conflict and names no files |
| `resolution-failed` | the target's changes conflict with this PR's, and resolving that here failed: nothing was pushed, and the branch is as it was | resolving them on the branch. The detail names the files and the cause: what the sub-agent could not settle, a file it should not have touched, a hook that refused the commit, or a security finding, which the new resolution must not repeat |
| `base-moved` | the target moved past an epic-integration PR | the resolver's epic run, which brings the epic branch up to date |

**After a `leave`** the next command is `/ctrl-freaq:evaluator #<N>`, once what the table names is cleared. For
`draft` it is the resolver's, as for an `eject`: a draft PR is still being worked on.

| Reason | Meaning | What clears it |
|---|---|---|
| `draft` | the PR went back to draft after its approval | the work that sent it back |
| `no-record` | no approval counts any more | nothing first |
| `other-base` | the approval was given for another branch than the one this PR is into now, or names none, so nobody judged what merging it here brings in | nothing first |
| `head-moved` | an epic-integration PR has commits its approval never saw | nothing first |
| `operator` | the operator chose **Leave it** | what they said, if anything |
| `threads` / `threads-unread` | review threads still wait on a person, or could not all be read | an answer in each thread the detail names; nothing first when unread |
| `security-open` | a security finding is open, or its dismissal does not count | a fix, or the operator's dismissal |
| `blocked-by` | an open issue blocks this one | that issue |
| `changes-requested` | a person asked for changes on GitHub | their review; the changes themselves are the resolver's |
| `code-review-open` | a code review posted issues after the approval | those issues |
| `design-hold` / `design-check-owed` | the design check cannot run, or is owed on the new head | nothing first: the evaluator says what it needs |
| `highlight-owed` / `new-flags` | code on this head needs a review thread nobody has posted | nothing first: the evaluator posts it |
| `forced-ask` | a sensitive path needs the operator's yes, and the approval does not show it was given | nothing first: the evaluator asks |
| `gate-unread` | something the approval rests on could not be read, twice | what the detail says to clear (an epic with two plans: delete the stale one); otherwise nothing first. The detail names what was not read, and its log |
| `blocked` | branch protection blocks the merge for something other than an owed review | the required check, signature or rule itself. Another evaluation cannot clear it, and until it is cleared the PR comes straight back here |
| `update-bound` | the target moved three times while this PR was being merged | nothing first |
| `update-refused` | the target could not be brought in or pushed | what the detail quotes |
| `ci-not-registered` | a CI check this PR used to have never appeared on the new head | that check's trigger, or nothing if it was removed |
| `merge-refused` | GitHub refused the merge twice at one head | what `gh`'s output, quoted, asks for |
| `same-head` beside others | not a cause: the approval was given at this very head | — |
| `inputs-changed` | the issue or plan changed after the approval — or, when the detail says so, the approval recorded none and the target has moved | nothing first |
| `no-inputs` | the PR closes no issue that could be read, so nothing shows that what it was approved against still stands | nothing first |
| `history-unreadable` | git could not read the commits between the approved head and this one, twice, so nothing shows what changed | nothing first |
| `not-on-chain` / `not-a-merge` / `parent-not-on-base` | the commits since the approval are not all merges of the target | nothing first |
| `resolved-conflict` | a merge of the target since the approval had its conflict resolved by someone other than this queue, or this queue's record of judging it is lost. Beside other reasons it can be a resolution this queue judged: those reasons are what sent the PR back | nothing first |
| `recheck-failed` | the target changed files this PR changes, and comparing the two did not clear it: this PR's own change is no longer the one approved, the target changed its tests, or its plan is missing could not be read in full, or names a test by a pattern, a bare file name or a test id instead of its path, so nothing says which files are its tests. The detail says which, and names the files | nothing first |
| `base-touches-grounding-doc` | the target's changes touch a document this PR was judged against | nothing first |
| `base-touches-pr-file` beside others | the target's changes also touch a file this PR changes. Alone it is compared, not listed (`recheck-failed`) | nothing first |
| `rigor-raised` | the PR now needs a stricter review than its approval had | nothing first |

"Nothing first" makes the **Next** line the command alone. `issues` can also be what a `changes-requested` line needs:
name the resolver there too.
