# A merged story

What a story PR owes its epic once it has merged, run from [`post-merge.md`](post-merge.md) step 1 with that step's
`post-merge` answer in hand: `story`, `epic`, `slices` and `delivery`. Four steps, in this order. `<folder>` is
`<scratch>/pr-<N>`.

**The record comes first, and the story closes only once it is written.** The next story's `check` reads the record
before it merges, and a run that stops in between must leave an open story, which the coordinator reports, never a
closed one nothing recorded.

## 1. Record what the story delivered

- **`story.recorded` true** → its record already names this PR. Go to step 2.
- **`delivery` null with a `DELIVERY_NEWER` notice** → another PR of this story merged later, and its record stands. Go to
  step 2.
- **`delivery` null otherwise** → it cannot be recorded in this run, and a notice says why. Go to "Not recorded".
- Otherwise dispatch one `Explore` sub-agent per [`delivery-entry-prompt.md`](delivery-entry-prompt.md), filling
  `<<diff_path>>`, `<<plan_path>>` and `<<previous_path>>` from `delivery` and `<<workspace_path>>` from `worktree`, with
  `(none)` for each null one. Never read the diff yourself: it would fill this session's context, once per story.

Write the paragraph under its `## Delivered` heading, unedited and without the heading, to `<folder>/shape.txt` with the
file-write tool, then:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py delivery-entry <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>" --shape-file "<folder>/shape.txt"
```

An answer of `code: AMBIGUOUS`, or with no paragraph under `## Delivered` → dispatch it once more. A second such answer
records nothing: go to "Not recorded".

The script renders the entry and answers how to `write` it. Run that one command, `<path>` and `<comment_id>` from the
answer, changing nothing in the file:

| `write` | Do |
|---|---|
| `comment` | the first command: the story has no record yet |
| `edit-comment` | the second: its own comment is rewritten in place |
| `replace-legacy` | the third: its line is in the epic's one legacy comment, which is reposted whole |
| `none` | nothing: the record names this PR already, or one that merged later |
| null | nothing, since what is recorded could not be told. Go to "Not recorded" |

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py comment <owner/repo> issue <epic> "<path>"
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py edit-comment <owner/repo> <comment_id> "<path>"
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py comment <owner/repo> issue <epic> "<path>" --delete-marker-id <comment_id>
```

A write that fails → "Not recorded". So does the third command when it exits 0 with a notice that the prior comment could
not be deleted: the epic then carries two legacy logs, and a reader counts neither, so every story recorded only there
reads as not merged. Give the operator comment `<comment_id>` to delete, and do not post the log again.

## 2. Close the story

GitHub closes no issue on a merge into an epic's branch. Closing a closed one is a no-op:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py close <owner/repo> <story.number> --reason completed
```

If it fails, keep the error for the summary and go on: `/ctrl-freaq:merger #<N>` closes it later.

## 3. Close its open slices

Each entry of `slices`, by [`post-merge.md`](post-merge.md) step 2, which this step stands in for.

## 4. Tick a legacy epic

`epic.tick_path` null → nothing to tick: GitHub counts closed sub-issues itself. Otherwise the epic lists its stories in
a `## Stories` checklist, and the file holds its body with this story ticked. Run `post-merge` once more for a fresh
one, since the epic's body may have changed since step 1 and this write replaces it whole, then:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py edit-body <owner/repo> <epic> "<epic.tick_path>"
```

If either call fails, or its `tick_path` is null now, skip the tick and say so. Then go back to
[`post-merge.md`](post-merge.md) step 3.

## Not recorded

Leave the story open, its slices open and the epic unticked. Skip steps 2 to 4, go on to
[`post-merge.md`](post-merge.md) step 3, and list the story in the summary with what stopped the record and
`/ctrl-freaq:merger #<N>`, which finishes it. With `story.counted` false, or two legacy logs
left by the third command, the stories that wait for this one are passed over meanwhile, their approvals kept. With it true
another PR's record already released them, and lacks only this PR's part. What stopped it is one of:

- `DELIVERY_DIFF_UNREAD`: the merged diff could not be read, twice.
- `DELIVERY_LOG_AMBIGUOUS`: the epic already holds two records of this story, or two legacy logs with its line in one. The
  notice links both comments, and the operator deletes the stale one before the command is run again.
- `EPIC_UNREAD` or `POST_MERGE_UNREAD` from `delivery-entry`: the epic, or the PR, could not be read when the entry was
  rendered.
- The sub-agent gave no paragraph twice, or the write failed: quote its answer or the error.
