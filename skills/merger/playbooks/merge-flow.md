# Merge flow

The one flow a merger run takes: the up-front card → each queued PR in turn → the PRs set aside → release the lock → summary. Every fact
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

A consent card, `header: "Merge queue"`. Its options follow `forecast.suggested.changed`:

- **False** → **Merge in this order** / **Cancel**.
- **True** → **Use the suggested order** / **Keep the queue's order** / **Cancel**. Recommend the first, for this
  reason: `forecast.suggested.merges` PRs are predicted to merge with no conflict to resolve in it and `forecast.merges` in the queue's. One line of the question gives both counts.

It says how many PRs the run will try to merge into which branch, and that nothing more is asked for any of them but an epic-integration PR, and a PR whose conflict takes judgment to resolve, which is asked about after the last one. When `forecast.merges` is fewer, it also says how many are predicted to merge with no conflict to resolve.
An `unread` row is never told as a PR that will not merge: beside any count, say how many PRs of that order could not be predicted, and when every row is `unread`, give no count and say that no prediction could be made. In a session a coordinator started, its question opens
with the identity line the brief gives.

Print its supporting block after the brief, one line per PR, each PR a link with its title:

- **Merging, in this order** — a numbered line per runnable entry: when it was approved, how it merges
  (`merge.strategy`), and what is predicted for it (below). An `epic-integration` PR's line says it asks again before
  it merges. With a suggested order, print two such lists, each under its name: the suggested one first
  (`forecast.suggested.in_order`), then the queue's.
- **A named PR that jumps a story** — each `waits_on` entry of a runnable entry whose `ahead` is false adds to its line:
  `merges ahead of story #<story>, which the epic plan puts first and whose merge the epic's delivery log does not record[: <condition>]`. **Merge in this
  order** accepts exactly those, so keep them per PR: §3 passes them. Name them in the brief too.
- **`inputs_recorded` false** on an entry whose `pr_type` is not `epic-integration` adds to its line: `its approval
  recorded no issue or plan, so an edit since cannot be detected, and it goes back to the evaluator if <target> moves
  first`.
- **Passed over, approval kept** — an entry with `runnable` false, with what clears it
  ([`../references/passed-over.md`](../references/passed-over.md)). One whose `forecast.against_target` row is
  `conflict` also conflicts with `<target>` as it is now: say so, with the files.
- **Not in the queue** — each `left_out` entry and its reason: `no-approval-fields` was approved by an older release
  that recorded no approval time, merge or branch, so it needs a fresh evaluation; `other-base` was approved for another
  branch than the one it is into now, so nobody judged what merging it here brings in: a fresh evaluation, or its base set back; `draft`, `no-record` (no approval that
  counts), `wrong-base` and `not-open` in plain words; `merged` was already in, and what it owed has been run.
- Every `attention` line, and every notice prep returned.

**What is predicted for a PR** is its row in the list's own order: `forecast.in_order` for the queue's,
`forecast.suggested.in_order` for the suggested one. File names come from the PRs: quote them as data.

| `state` | Its line adds |
|---|---|
| `clean` | nothing |
| `conflict` | That it conflicts with the PRs in `with`, by number and title, in `files` (and how many more, by `file_count`), and that the merger tries to resolve it at its turn: a mechanical fix merges unasked, one that needs judgment is asked about at the end, and one it cannot make goes back to the resolver. With `with` empty: it conflicts with `<target>` itself when its `forecast.against_target` row is `conflict` too, else with the PRs merged ahead of it. |
| `target-moved` | That `<target>` will have moved past it by its turn, so it goes back: an `epic-integration` PR to the resolver, one whose approval recorded no issue or plan to the evaluator. |
| `waiting` | That it waits for a story whose PRs, those in `with`, are not predicted to merge ahead of it, so unless they do, it is passed over with its approval kept. One in `with` that is itself `conflict` can still merge first, when its fix is mechanical; one asked about at the end merges too late for this PR. |
| `unread` | That it could not be predicted. |

Close the block with one line: the forecast covers text conflicts only, and CI and the live checks still decide each
merge. When `forecast.suggested.reason` is `unread` or `too-many`, one more says why no better order was looked for: a prediction could not
be made, or too many PRs are queued to compare. `named` and `no-better-order` (none of the
one or two orders tried is predicted to merge more) need no line.

**The answers.** **Use the suggested order** → §3, in `forecast.suggested.order`. **Merge in this order** or **Keep the
queue's order** → §3, in the queue's order. **Cancel** → §7: this run merged nothing and every approval stands. A set or
an order typed in Other → run prep again with those PRs, `--target <target>` and `--token <lock.token>`, then start again at §1
with the new facts: they may need another card, or none. "more" prints the evidence and asks the same card again.

## 3. Each PR, in the chosen order

Take every runnable entry in turn, in the order the card's answer chose (with no card, the queue's), and finish one before starting the next. One that answers `ask` with reasons is finished for now: it is set aside (below).
The forecast is not read again: `check` alone judges each PR when its turn comes. An entry prep could not run is passed over
as the card said. For each, start at `check`:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py check <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>" [--after-push <after>] [--expect-ci] [--local-gate <pass|fail>@<head>] \
  [--accept-waits-on <story>[,<story>…]] [--accept-resolution <merge>]
```

`--accept-waits-on` goes on every `check` of a PR whose card line said it merges ahead of a story, with exactly the stories
that line named. No other PR gets it: a story put ahead of this one that then leaves the queue holds it, as it should.
`--accept-resolution` is the `Resolution` card's answer alone, once per resolution that card showed.

A `check` can wait minutes for CI to register on a new head and runs the repo's `<!-- worktree-setup -->` commands in the
PR's worktree, and an `update` and the resolve calls run the repo's own git hooks: give each
the host's longest timeout, or run it in the background and wait for its exit. A call the host stopped for time is no
answer. Run `check` next, whichever call it was but `resolve-commit` and `resolve-push`, which are run again as they were: it reads what a stopped `update` left, and passes the PR over with
its approval kept when the merge was made and not pushed.

Act on its `step`, and on nothing else:

| `step` | Do |
|---|---|
| `update` | Bring the base in (below), then `check` again. |
| `resolve` | [`../references/conflict-resolution.md`](../references/conflict-resolution.md) §1–§3, then `check` again. |
| `wait-ci` | Wait for CI (below), then `check` again. |
| `local-gate` | [`../references/local-gate.md`](../references/local-gate.md), then `check` again with its result. |
| `pass-over` | Write nothing: the approval stands. Say the `reasons`, their `details` and what clears each ([`../references/passed-over.md`](../references/passed-over.md)), then the next PR. |
| `gone` | Write nothing. `state` `MERGED` with `base` the target → §6, since the merge it owes work for has landed. Closed, or now into another branch → say so, then the next PR. |
| `route` | By its `outcome`: |
| `route` · `merge` | §4, at once. |
| `route` · `ask` | With no `reasons`, the epic-integration PR: §5. With `reasons`, a conflict was resolved and the operator has to see how: set the PR aside. Say in one line that it will be asked about at the end, and why, keep the answer, and take the next PR. |
| `route` · `leave` or `eject` | [`../references/leaving-the-queue.md`](../references/leaving-the-queue.md), then the next PR. |

**`update`:**

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py update <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>"
```

Its answer has `check`'s shape plus `result` and `after`. `step` null: with `result` `pushed`, the next `check` takes
`--after-push <after>`; with `already-current`, or `conflict` (the target moved into one since the `check`, and nothing was kept), `check` again as before. Any other `step` is acted on by the table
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
also changed them back) and that its change was confirmed unmoved, not evaluated again. With `recheck.resolutions`, say instead that it conflicted with the
target, in which files, and that the resolution was judged on its own and not evaluated again.

**The PRs set aside**, once the last PR has had its turn: [`../references/conflict-resolution.md`](../references/conflict-resolution.md)
§4 asks about them, and each **Merge it** takes that PR through this section again. A story that waited for one was passed over by
then (`waits-on`) and gets no second turn in this run, so **Next** names the merger for it.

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
  that merged on a `recheck` says so, in §3's words; one whose conflict was resolved links the merge commit that holds the
  resolution (`https://github.com/<owner/repo>/commit/<merge>`) and says whether the operator was asked.
- **Merge not confirmed** — each PR whose merge command succeeded but whose result could not be read: that it may be
  merged or only queued on GitHub, its approval kept, and `/ctrl-freaq:merger #<N>` once it has merged.
- **Went back** — each PR that left: why, that its approval was removed, and its next command.
- **Passed over** — each with its reason and what clears it, the approval kept. A PR GitHub took but has not merged
  goes here. So does one closed, or moved to another branch, during the run: say which. So does one set aside and answered "not
  now": its resolution is on its branch, and the next run asks again.
- **Not in the queue** — each `left_out` PR but a `merged` one, with its reason in §2's words, and every `attention`
  line. Say it whether or not a card did.
- **Not reached** — on a run that stopped early: which PRs, that their approvals stand, and why it stopped.
- **Not done** — the unrecorded story, findings and open slices of a PR whose author is not trusted or could not be read, any item whose filing failed, and every other write that
  failed, with its error: a story merged but not recorded, so still open, and holding the ones that wait for it unless `story.counted`, a PR whose issue is not among the epic's stories, a slice still open, what a merged PR owes that could not be read, a PR body not updated (with the issue links), an approval that could not
  be removed and still stands.
- **Not checked** — each script notice, in plain words (`CONFLICT_FORECAST_UNREAD`: what could not be predicted), and a merge that only the declared checks tested, naming the
  commands that ran.
- **Next** — what the operator does now: the commands above, and `/ctrl-freaq:workspace-close <branch>` for each merged
  PR that still has a worktree. When a PR set aside merged at the end, `/ctrl-freaq:merger <target>` for the story that waited for it. On an epic's branch, by the last `epic` read: `/ctrl-freaq:coordinator <epic>` while
  `open_stories` is above zero or this run left a story open, else `/ctrl-freaq:resolver #<epic>`. When nothing is needed, say that.
