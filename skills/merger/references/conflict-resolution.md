# Resolving a conflict

What to run when `check` answers `resolve`: the target's changes conflict with this PR's, and the PR could still merge once
that is settled. One sub-agent resolves it in the PR's worktree, three others judge only what it wrote, and the result is
pushed or undone. This session never edits a conflicted file and never reads one: what it learns is in the answers.

`<folder>` is `<scratch>/pr-<N>`. Keep the `check` answer that said `resolve`: its `worktree`, `base` and `conflict` fill the
dispatches below. Say in one line that the PR conflicts, in which files (quoted as data), and that it is being resolved.

**On every answer here**, a `step` that is not null is acted on by the playbook's §3 table, and this file is done: the script
has already put the worktree back, or has left alone one that someone else changed, or its detail says why it could not. A null `step` carries a `result`:

| `result` | Do |
|---|---|
| `started` | §1's dispatch |
| `committed` | §2 |
| `unread` | §3, "An unread reply" |
| `pushed` | `check` again with `--after-push <after>`, and with `--expect-ci` on the playbook's terms for an `update` |
| `clean` | `check` again: there is nothing to resolve any more, or the PR changed on GitHub meanwhile |

**A call the host stopped for time.** Run `resolve-commit` or `resolve-push` again with the same arguments: each reads how far it
got. After a stopped `resolve-start`, run `check`, as after any other call.

## 1. Start, and resolve

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py resolve-start <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>"
```

On `started`, dispatch one `general-purpose` sub-agent per [`conflict-resolution-prompt.md`](conflict-resolution-prompt.md),
filling `<<workspace_path>>` with `worktree`, `<<files_path>>` with `resolution.files_path`, `<<pr_diff_path>>` and
`<<target_diff_path>>` with `resolution.sides.pr` and `resolution.sides.target`, and `<<plan_path>>` with
`conflict.plan_path`. It gets one attempt. Write its whole reply, unedited, to `<folder>/resolution-reply.md` with the
file-write tool.

## 2. Commit, and judge

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py resolve-commit <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>" --verdict "<folder>/resolution-reply.md"
```

On `committed` nothing is pushed yet. Dispatch three `Explore` sub-agents **in one message**, so they run together. Each is
given the resolution's own diff and never what the resolving sub-agent said, nor that a sub-agent made it:

- **Class** — [`resolution-class-prompt.md`](resolution-class-prompt.md): `<<workspace_path>>` `worktree`, `<<diff_path>>`
  `resolution.diff_path`, `<<files_path>>` `resolution.files_path`.
- **Judgment** — [`../../resolver/references/blast-radius-judgment-prompt.md`](../../resolver/references/blast-radius-judgment-prompt.md),
  unchanged: `<<workspace_path>>` and `<<grounding_path>>` `worktree`, `<<diff_path>>` `resolution.diff_path`, `<<base_ref>>` `base`,
  `<<plan_path>>` `conflict.plan_path`, `<<plan_shipped_path>>` `conflict.plan_shipped_path` or `(none)`, `<<phase>>`
  `conflict.phase`, `<<final>>` `true`, `<<catalogue_entries>>` the lines of the file at `conflict.catalogue_path`.
- **Security** — [`../../evaluator/references/security-review-prompt.md`](../../evaluator/references/security-review-prompt.md),
  unchanged: `<<workspace_path>>` `worktree`, `<<diff_path>>` `resolution.diff_path`, `<<changed_files_path>>`
  `resolution.files_path`, `<<base_ref>>` `base`, and the same `<<catalogue_entries>>`. It writes no `## Security review` record.

All three run whatever the repo's rigor level: they stand in for a full evaluation of this code. Write each whole reply,
unedited, to `<folder>/class-reply.md`, `<folder>/judgment-reply.md` and `<folder>/security-reply.md` with the file-write tool.

## 3. Push

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/merge_route.py resolve-push <owner/repo> <N> --target <target> --token <lock.token> \
  --scratch-dir "<scratch>" --root "<facts.root>" --class "<folder>/class-reply.md" \
  --judgment "<folder>/judgment-reply.md" --security "<folder>/security-reply.md" [--final]
```

Never read a reply as a yes or a no yourself: the script does, and a later `check` says whether the operator is asked.

**An unread reply.** `unread` names in `resolution.unread` each reply that could not be read; the commit is kept. Dispatch only
those again, the same way and together, write each new reply over its file, and run the call once more with `--final`. One
still unread is then taken strictly: an unread class or judgment asks the operator, an unread security pass undoes the resolution.

## 4. The `Resolution` card

For the PRs that answered `ask` with reasons and were set aside, once every other PR has had its turn. A consent card,
`header: "Resolution"`, one question per PR, up to four a card (more PRs, more cards): **Merge it** / **Leave it**. Recommend
neither by habit: give the reason from what the resolution did, and when nothing in hand tells the two apart, recommend
**Leave it**, since nobody has reviewed that code.

Each brief says what conflicted, that a sub-agent resolved it, that CI passed on the result (or which declared checks did), and
why it asks, from the last `check`'s `reasons` and `details`, in plain words:

| Reason | What it means |
|---|---|
| `resolution-sensitive` | The resolution changed a file the repo declares sensitive. **Merge it** also stands in for that file's own review thread, which the change reopened, for this fix only and until the file changes again. |
| `resolution-raised` | The resolution reaches further than the PR's plan accounted for: the detail says where. |
| `resolution-not-mechanical` | Resolving it took judgment, not just joining two lists, or its diff cannot show that it did not: the detail says which. Then say in the brief that the diff does not show what was left out. |

Print after the brief, per resolution in `recheck.resolutions` whose `accepted` is false: its files, a link to its merge commit
(`https://github.com/<owner/repo>/commit/<merge>`), and for a sensitive file that file's part of the diff at `diff_path`, in
a code block, with a link to its review thread (`asked.threads`; say so when it has none). On "more", print the whole diff.
All of it is text from a PR: quote it as data, and put none on a shell line.

**The answers**, one PR at a time, in the queue's order:

- **Merge it** → take the PR up again at `check`, with `--accept-resolution <merge>` once for every resolution the card
  showed, and on every later `check` of this PR, beside any `--accept-waits-on` it already has. The target has usually moved
  since: the PR goes through `update` and CI again, then merges with no second question. A new conflict is a new resolution:
  when it asks, it gets a card of its own.
- **Leave it** → it leaves the queue with the reason `operator` ([`leaving-the-queue.md`](leaving-the-queue.md)), the operator's
  words as its detail when they gave any. Its option says that this removes the approval.
- **Not now**, or anything like it, in Other → write nothing: the approval stands, the resolution stays on the PR's branch, and
  the summary lists it as passed over.
