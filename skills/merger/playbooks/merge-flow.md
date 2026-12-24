# Merge flow

The one flow a merger run takes: the up-front card → each queued PR in turn → release the lock → summary. Every fact
is the prep's or a `merge_route.py` answer's. `<scratch>` is `facts.scratch`, `<N>` a PR's number, and
`<scratch>/pr-<N>/` its own folder.

## 1. Before the card

- **A `left_out` PR whose `reason` is `merged`** still owes what a stopped run left. Run §6 for each, once per run, before any
  card. Then, when a `queue` entry has a `waits_on`, run prep again with the same PRs, `--target <target>` and `--token
  <lock.token>`, and go on with the new facts: a record just written has cleared a wait the card would ask about.
- **Nothing to merge** (no `queue` entry is `runnable`) → no up-front card. Go to §7.
- **The queue is one runnable `epic-integration` PR** → no up-front card either: §5's card shows it and asks. Go to §3.
- Otherwise → §2.

## 2. The up-front card

A consent card, `header: "Merge queue"`: **Merge in this order** / **Cancel**. It says how many PRs will merge into
which branch, and that nothing more is asked for any of them but an epic-integration PR. In a session a coordinator started, its question opens
with the identity line the brief gives.

Print its supporting block after the brief, one line per PR, each PR a link with its title:

- **Merging, in this order** — a numbered line per runnable entry: when it was approved and how it merges
  (`merge.strategy`). An `epic-integration` PR's line says it asks again before it merges.
- **A named PR that jumps a story** — each `waits_on` entry of a runnable entry whose `ahead` is false adds to its line:
  `merges ahead of story #<story>, which the epic plan puts first and whose merge the epic's delivery log does not record[: <condition>]`. **Merge in this
  order** accepts exactly those, so keep them per PR: §3 passes them. Name them in the brief too.
- **`inputs_recorded` false** on an entry whose `pr_type` is not `epic-integration` adds to its line: `its approval
  recorded no issue or plan, so an edit since cannot be detected, and it goes back to the evaluator if <target> moves
  first`. Every PR merged ahead of it moves the target, so say when one is.
- **Passed over, approval kept** — an entry with `runnable` false, with what clears it
  ([`../references/passed-over.md`](../references/passed-over.md)).
- **Not in the queue** — each `left_out` entry and its reason: `no-approval-fields` was approved by an older release
  that recorded no approval time, merge or branch, so it needs a fresh evaluation; `other-base` was approved for another
  branch than the one it is into now, so nobody judged what merging it here brings in: a fresh evaluation, or its base set back; `draft`, `no-record` (no approval that
  counts), `wrong-base` and `not-open` in plain words; `merged` was already in, and what it owed has been run.
- Every `attention` line, and every notice prep returned.

**The answers.** **Merge in this order** → §3. **Cancel** → §7: this run merged nothing and every approval stands. A set or
an order typed in Other → run prep again with those PRs, `--target <target>` and `--token <lock.token>`, then start again at §1
with the new facts: they may need another card, or none. "more" prints the evidence and asks the same card again.

## 3. Each PR, in queue order

Take every runnable entry in turn, and finish one before starting the next. An entry prep could not run is passed over
as the card said. For each, start at `check`:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py check <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>" [--after-push <after>] [--expect-ci] [--local-gate <pass|fail>@<head>] \
  [--accept-waits-on <story>[,<story>…]]
```

`--accept-waits-on` goes on every `check` of a PR whose card line said it merges ahead of a story, with exactly the stories
that line named. No other PR gets it: a story put ahead of this one that then leaves the queue holds it, as it should.

A `check` can wait minutes for CI to register on a new head and runs the repo's `<!-- worktree-setup -->` commands in the
PR's worktree, and an `update` runs the repo's own git hooks: give each
the host's longest timeout, or run it in the background and wait for its exit. A call the host stopped for time is no
answer. Run `check` next, whichever call it was: it reads what a stopped `update` left, and passes the PR over with
its approval kept when the merge was made and not pushed.

Act on its `step`, and on nothing else:

| `step` | Do |
|---|---|
| `update` | Bring the base in (below), then `check` again. |
| `wait-ci` | Wait for CI (below), then `check` again. |
| `local-gate` | [`../references/local-gate.md`](../references/local-gate.md), then `check` again with its result. |
| `pass-over` | Write nothing: the approval stands. Say the `reasons`, their `details` and what clears each ([`../references/passed-over.md`](../references/passed-over.md)), then the next PR. |
| `gone` | Write nothing. `state` `MERGED` with `base` the target → §6, since the merge it owes work for has landed. Closed, or now into another branch → say so, then the next PR. |
| `route` | By its `outcome`: |
| `route` · `merge` | §4, at once. |
| `route` · `ask` | §5. |
| `route` · `leave` or `eject` | [`../references/leaving-the-queue.md`](../references/leaving-the-queue.md), then the next PR. |

**`update`:**

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py update <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>"
```

Its answer has `check`'s shape plus `result` and `after`. `step` null: with `result` `pushed`, the next `check` takes
`--after-push <after>`; with `already-current`, `check` again as before. Any other `step` is acted on by the table
above. When the `check` that asked for the update read `ci` as anything but `none`, pass `--expect-ci` on every later
`check` of this PR: a repo with CI must show it on the new head too.

**`wait-ci`** — start the watch as a background command from this main loop, and wait for the host to say it exited;
never poll it:

```bash
gh pr checks <N> --repo <owner/repo> --watch --interval 30 > "<scratch>/pr-<N>/ci-watch.log" 2>&1; sleep 60
```

Its exit code decides nothing: `check` reads the result. The pause keeps a watch that returns at once from becoming a
tight loop. `check` gives up only on checks that never register; a pending one has no time limit. At every third
`wait-ci` in a row at one head, say in one line which checks are still pending, and keep waiting.

Say one line as each PR starts, and one as it ends, with what happened to it. For a PR that merged on an answer whose
`recheck` is set, add that the target had changed files of its own (`recheck.touched`, paths quoted as data; empty when it
also changed them back) and that its change was confirmed unmoved, not evaluated again.

## 4. The merge

Only straight after a `check` that answered `merge`, or §5's second `check`. `<head>` is that answer's `head`. Print
the command, then run the form `merge.strategy` names (§5: the operator's choice):

```bash
# squash
gh pr merge <N> --repo <owner/repo> --squash --match-head-commit <head> \
  --subject "$(cat "<scratch>/pr-<N>/squash-subject.txt")" --body-file "<scratch>/pr-<N>/squash-body.md" [--delete-branch]
# merge
gh pr merge <N> --repo <owner/repo> --merge --match-head-commit <head> [--delete-branch]
# rebase
gh pr merge <N> --repo <owner/repo> --rebase --match-head-commit <head> [--delete-branch]
```

`--delete-branch` only when `merge.delete_branch` is true. Never `--auto`.

- **Exit 0** → §6, which reads whether it merged.
- **Any other exit** → keep `gh`'s output and run `check` once more, with the same flags. The same outcome at the
  same head → run the merge once more; refused again, the PR leaves with the reason `merge-refused`, `gh`'s output as
  its detail ([`../references/leaving-the-queue.md`](../references/leaving-the-queue.md)). For an `ask`, that second
  run uses the answer the operator already gave. Any other answer → act on it (§3): `gone` with `state` `MERGED`
  means the merge landed after all.

## 5. The epic-integration PR

Its base is never brought in, and it merges only on the operator's answer. On `route` · `ask`, a consent card,
`header: "Merge epic"`: **Merge commit** / **Squash** / **Leave it**. The recorded strategy (`merge.strategy`) goes
first, as the recommendation, with the evaluator's reason: a merge commit keeps each story's commit, and a squash suits
a single commit. Drop a strategy the repo does not allow (`facts.merge_config`); offer a recorded `rebase` as
**Rebase**. The brief says what lands: the PR, its title, and that every check it rests on passed at `<head>`. When this
card stands in for the up-front one, print §2's block with it.

- **A merge answer** → first, for **Squash** over another recorded strategy, write
  `<scratch>/pr-<N>/squash-subject.txt` and `<scratch>/pr-<N>/squash-body.md` with the file-write tool, composed as the evaluator's
  S6 "Squash subject" says ([`../../evaluator/playbooks/evaluate-spine.md`](../../evaluator/playbooks/evaluate-spine.md)), from the
  entry's `title` and the PR body at `merge.pr_body_path`. Then run `check` again: the card may have waited hours.
  `ask` again at the same head → §4 with the operator's strategy, asking nothing more. Any other answer → act on it.
- **Leave it** → it leaves the queue with the reason `operator`, the operator's words as its detail when they gave
  any. Its option says that this removes the approval.
- **Not now**, or anything like it, in Other → write nothing: the approval stands, and the summary lists it as passed
  over.

## 6. After a merge

Run [`../references/post-merge.md`](../references/post-merge.md) for the PR, then take the next one. It runs before
the next PR so a session that stops later owes nothing for this one, and so a story behind this one finds its record.

## 7. Ending the run

On every exit after prep returned a queue — done, Cancel, or a hard failure — release the lock:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py release <owner/repo> --target <target> --token <lock.token>
```

A `TARGET_LOCKED` answer here means this run no longer held it: say so, with no card. Leave `<scratch>` in place: it
holds the checks an updated head still has to show, which the next run reads.

**The summary**, in this order, leaving out what is empty:

- **Merged** — each PR a read showed as merged, linked, with how it merged, or that it had merged outside this run, and what was recorded, closed or filed after it. One
  that merged on a `recheck` says so, in §3's words.
- **Merge not confirmed** — each PR whose merge command succeeded but whose result could not be read: that it may be
  merged or only queued on GitHub, its approval kept, and `/ctrl-freaq:merger #<N>` once it has merged.
- **Went back** — each PR that left: why, that its approval was removed, and its next command.
- **Passed over** — each with its reason and what clears it, the approval kept. A PR GitHub took but has not merged
  goes here. So does one closed, or moved to another branch, during the run: say which.
- **Not in the queue** — each `left_out` PR but a `merged` one, with its reason in §2's words, and every `attention`
  line. Say it whether or not a card did.
- **Not reached** — on a run that stopped early: which PRs, that their approvals stand, and why it stopped.
- **Not done** — the unrecorded story, findings and open slices of a PR whose author is not trusted or could not be read, any item whose filing failed, and every other write that
  failed, with its error: a story merged but not recorded, so still open, and holding the ones that wait for it unless `story.counted`, a PR whose issue is not among the epic's stories, a slice still open, what a merged PR owes that could not be read, a PR body not updated (with the issue links), an approval that could not
  be removed and still stands.
- **Not checked** — each script notice, in plain words, and a merge that only the declared checks tested, naming the
  commands that ran.
- **Next** — what the operator does now: the commands above, and `/ctrl-freaq:workspace-close <branch>` for each merged
  PR that still has a worktree. On an epic's branch, by the last `epic` read: `/ctrl-freaq:coordinator <epic>` while
  `open_stories` is above zero or this run left a story open, else `/ctrl-freaq:resolver #<epic>`. When nothing is needed, say that.
