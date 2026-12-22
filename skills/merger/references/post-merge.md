# After a merge

What one merged PR still owes: deliverable slices to close, and findings to file. It runs after each merge, and alone
for a named PR that had already merged. Later merger stories add to this step.

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py post-merge <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>"
```

- **`merged` null or false right after this run's own merge** → GitHub has not answered, or lags: run it once more.
  Still not `true`:
  - `state` `OPEN` → the PR is **not merged**. `gh pr merge` also exits 0 when it only added the PR to GitHub's own
    merge queue. Say so, never list it as merged, leave its approval as it stands, and name
    `/ctrl-freaq:merger #<N>` for what it owes once it has merged.
  - `state` null → it could not be read. Say that the merge command succeeded and what is unfinished, and name the same
    command.

  Then go on. A lost lock here leaves the same work unfinished: the summary names that command.
- **`merged` true** → the two steps below. A notice (`SLICES_UNREAD`, `SLICES_ELSEWHERE`, `WORKTREE_UNREAD`) names
  what this run could not do; the summary says it.

The issue itself closes by GitHub's own auto-close.

## 1. Close the slices left open

GitHub closes the issue but not its sub-issues. The resolver closes each slice as its last phase ships, so this is the
backstop. For each entry of `slices` (never an epic's stories, which the script leaves out):

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py close <owner/repo> <slice> --reason completed
```

A slice that will not close stops nothing: keep the error for the summary, then go on to the next slice and to step 2.
`/ctrl-freaq:merger #<N>` tries it again.

Tick none of its criteria: the resolver owns those.

## 2. File what was left for after the merge

`to_file` is the PR body's `To file:` lines, the findings its approval left, and `polish_groups` the `## Polish`
entries marked `file` that no issue covers yet. Both empty → nothing to file, and nothing to say.

**`trusted` false → file none.** Someone whose text the repo does not trust wrote that body. List each item in the
summary for the operator, and stop here.

**For a PR this run did not just merge**, an earlier run may have filed some and stopped before it recorded them.
Look first, and treat an item an issue already covers as filed by it:

```bash
gh issue list --repo <owner/repo> --state all --search '"pull/<N>" in:body' --json number,title,url,body --limit 50
```

If that search fails, file none for this PR, since an item could be filed twice. List the items as not filed, with
`/ctrl-freaq:merger #<N>` to try again, and go on.

Then group what is left and file it through the shared protocol, [`../../_shared/follow-up-filing.md`](../../_shared/follow-up-filing.md): one
sub-agent per group, all in one message, the parent reference this PR and its `issues`.

- `to_file` — group related items of one `type`. An item with no `type` had one the reader does not know: choose it.
- `polish_groups` — one issue per group, as `incomplete-feature`, briefed from the items and notes of its `entries`.

**Record each issue in the PR body.** Write `<scratch>/pr-<N>/pr-body-filed.md` from the body at `body_path`, changing
only its `## Follow-ups` section ([`../../_shared/follow-ups-section.md`](../../_shared/follow-ups-section.md)), added if
absent:

- the `To file:` lines an issue covers are replaced by its one `Filed:` line, with any indented text under them;
- a polish group's `Filed:` line is added, ending ` · covers <every ledger id it files>`;
- an item whose filing failed keeps its `To file:` line, so `/ctrl-freaq:merger #<N>` files it later.

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py edit-pr-body <owner/repo> <N> "<scratch>/pr-<N>/pr-body-filed.md"
```

If that write fails, give the operator the issue links, since a later run cannot see from the body that they were filed,
and go on.
