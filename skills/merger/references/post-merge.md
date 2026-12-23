# After a merge

What one merged PR still owes: a story to record and close, deliverable slices to close, and findings to file. It runs
after each merge, and alone for a named PR that had already merged.

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py post-merge <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>"
```

**What shows that a PR merged** is a read: `merged` true here, a `check` that answered `gone` with `state` `MERGED` and
`base` the target, or a `left_out` reason of `merged`. This run's own `gh pr merge` exiting 0 is not one: it also exits 0
when it only added the PR to GitHub's own merge queue.

- **`merged` null** → the PR could not be read. Run it once more, whoever merged it. Still null → go by what an earlier
  read showed, then go on:
  - one showed it merged → say that it has merged, that what it owes is unfinished, and that `/ctrl-freaq:merger #<N>`
    finishes it;
  - none did → say that the merge command succeeded but its result could not be read, so the PR may be merged or only
    queued on GitHub. Never list it as merged, leave its approval as it stands, and say to look at the PR on GitHub:
    `/ctrl-freaq:merger #<N>` finishes what it owes once it has merged.
- **`merged` false right after this run's own merge** → GitHub may lag: run it once more. Still false with `state`
  `OPEN` → the PR is **not merged**. Say that GitHub took it but has not merged it, never list it as merged, leave its approval as it stands, and name `/ctrl-freaq:merger #<N>` for what it
  owes once it has merged. Then go on.
- **`merged` false otherwise** → do nothing for it, and report the `state` and `base` it reads.
- **`merged` true** → the trust test, then the three steps below.

A lost lock or a hard failure here leaves the PR as a second null does: report it by the same two cases. The summary also says what each notice
left undone: `POST_MERGE_UNREAD`, `PR_AUTHOR_ASSOCIATION_UNAVAILABLE`, `SLICES_UNREAD`, `SLICES_ELSEWHERE`,
`WORKTREE_UNREAD`, `EPIC_UNREAD`, `DELIVERY_DIFF_UNREAD`, `DELIVERY_PLAN_UNREAD`, `DELIVERY_LOG_AMBIGUOUS`, `DELIVERY_NEWER`, `MARKER_UNTRUSTED`.

**Who closes the PR's issue** depends on the branch. On the default branch GitHub does, by its own auto-close. On an epic's
branch step 1 closes the story. On any other branch the issue stays open: GitHub closes it when that branch reaches the
default one.

**`trusted` false → record and close no story, close no slice and file none.** The PR's author chose which issues it closes and wrote its body, and
the repo does not trust that author's text. List the `story` (unless `story.recorded`), each open slice, `To file:` item and polish group in the summary, for
the operator to check and handle by hand, then go on to the next PR; with none of them, say nothing. For the story, by what
the epic's log already holds:

- `story.counted` true → another PR's record stands and holds nothing. The operator edits that record if this PR changed
  what it says, and never adds a second.
- `story.counted` false with a `DELIVERY_LOG_AMBIGUOUS` notice naming it → the operator deletes the stale record, adding none.
- `story.counted` false otherwise → the stories that wait for it are held: say that they stay held until the operator records it on the epic
  ([`../../_shared/epic-delivery-log.md`](../../_shared/epic-delivery-log.md)) or names them to merge ahead of it.

With the notice
`PR_AUTHOR_ASSOCIATION_UNAVAILABLE` the author could not be read, twice: say that, not that they are untrusted, and name
`/ctrl-freaq:merger #<N>` to try again.

## 1. Finish the story — `pr_type` `story` only

- **`story` set** → [`story-actions.md`](story-actions.md): record it, close it, close its slices, tick a legacy epic. It
  covers step 2, so go on to step 3.
- **`story` null with `EPIC_UNREAD`** → the epic could not be read, twice, so nothing is recorded or closed. List the PR in
  the summary with `/ctrl-freaq:merger #<N>`, which finishes it, and go on to step 3.
- **`story` null otherwise** → the PR's issue (`issues`) is not among the epic's stories, so nothing is recorded or closed.
  Say so and name the issue. If it is one, it stays open, and any story the epic plan makes wait for it stays held: the
  operator makes it a sub-issue of epic `<epic.number>` on GitHub, then runs `/ctrl-freaq:merger #<N>`, which finishes it. If
  it is no story, nothing is owed. Go on to step 3.

## 2. Close the slices left open

GitHub may close the issue but never its sub-issues. The resolver closes each slice as its last phase ships, so this is the
backstop. For each entry of `slices` (never an epic's stories, which the script leaves out):

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py close <owner/repo> <slice> --reason completed
```

A slice that will not close stops nothing: keep the error for the summary, then go on to the next slice and to step 3.
`/ctrl-freaq:merger #<N>` tries it again.

Tick none of its criteria: the resolver owns those.

## 3. File what was left for after the merge

`to_file` is the PR body's `To file:` lines, the findings its approval left, and `polish_groups` the `## Polish`
entries marked `file` that no issue covers yet. Both empty → nothing to file, and nothing to say.

**For a PR this run did not just merge**, an earlier run may have filed some and stopped before it recorded them.
Look first, and treat an item an issue **this account opened** already covers as filed by it. Anyone can open an issue that
names the PR, so another account's proves nothing:

```bash
gh issue list --repo <owner/repo> --state all --author "@me" --search '"pull/<N>" in:body' --json number,title,url,body --limit 50
```

If that search fails, file none for this PR, since an item could be filed twice. List the items as not filed, with
`/ctrl-freaq:merger #<N>` to try again, and go on.

Then group what is left and file it through the shared protocol, [`../../_shared/follow-up-filing.md`](../../_shared/follow-up-filing.md): one
sub-agent per group, all in one message, the parent reference this PR, its `issues` and, on a story, `epic.number`.

- `to_file` — group related items of one `type`. An item with no `type` had one the reader does not know: choose it.
- `polish_groups` — one issue per group, as `incomplete-feature`, briefed from the items and notes of its `entries`. A note's
  `narrowed:` claim replaces the item's: only that much was still true.

**Record each issue in the PR body.** Write `<scratch>/pr-<N>/pr-body-filed.md` from the body at `body_path`, changing
only its `## Follow-ups` section ([`../../_shared/follow-ups-section.md`](../../_shared/follow-ups-section.md)), added if
absent:

- the `To file:` lines an issue covers are replaced by its one `Filed:` line, with any indented text under them;
- a polish group's `Filed:` line is added, ending ` · covers <every ledger id it files>`;
- an item whose filing failed keeps its `To file:` line, so `/ctrl-freaq:merger #<N>` files it later.

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py edit-pr-body <owner/repo> <N> "<scratch>/pr-<N>/pr-body-filed.md"
```

If that write fails, a `BODY_TOO_LONG` answer included, give the operator the issue links, since a later run cannot see from the body that they were filed,
and go on.
