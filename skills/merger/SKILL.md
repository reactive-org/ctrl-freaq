---
name: merger
description: Merge approved pull requests into one branch from a queue, one at a time — the default branch, an epic's branch, or any other: every open PR into it whose evaluation ended in a recorded approval, earliest approval first (an epic's stories in the order its plan makes them wait), or exactly the PRs the operator names, in that order. Shows the order on one card first; then, per PR, brings a moved base in, has a sub-agent resolve a conflict with it, waits for CI, re-checks what the approval rested on, merges the exact head it checked, and files what the merge still owes. Asks again only about a resolution that was not mechanical, once the rest of the queue is done. A PR that no longer qualifies loses its approval and goes back with the reason, and the queue goes on. Run it from the project root as `/ctrl-freaq:merger [<branch>] [#<PR>…]`, where each number is a PR, not an issue. Use it only when the operator runs that command or a coordinator's brief names it — never on a general request to merge, approve or evaluate a PR (that is the evaluator), and never from an evaluator session itself, which only prints the command. Not a pipeline stage — it ends with a plain summary.
---

# merger — router

A standalone tool. The evaluator decides whether a PR is good and records its approval; this tool merges what was
approved, so an approval is not re-earned every time another PR moves the base. It reads each approval from the PR's
verdict record ([`../_shared/verdict-record.md`](../_shared/verdict-record.md)), never from a session's note. It ends
with a plain summary, not a `## Handoff`. **Progress updates** ([`voice.md`](../_shared/voice.md) "Progress updates"): before the session's first tool call, tell the operator in a sentence or two what you plan to do. While you work, give the operator a short update alongside your next tool call whenever you start a major new part of the work, change your plan, or launch something slow.

## 1. Prep

Run it from the project root: it works in several PRs' worktrees, so it runs inside none of them. The repo is this
checkout's (`gh repo view --json nameWithOwner -q '.nameWithOwner'`). Pass the PR numbers the operator named, in
their order, as bare digits; with none named, pass none. An argument that is no PR number is the branch: pass it as
`--target`, once you have looked at it. Git allows `$(…)` and backticks in a branch name, and the shell runs them before the script can refuse
them, so one holding anything but ASCII letters, digits, `.`, `_`, `/` and `-` goes on no command line: run nothing, and say that a person merges into that branch. One call:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/prep_merger.py <owner/repo> [<PR>…] [--target <target>] [--token <lock.token> | --take-over <holder token>]
```

It locks the target branch, then returns one envelope (`architecture.md §3`): `target` (the branch passed, else the one
the named PRs are into, else the default branch), `lock` (`token`, which every later call passes), `queue` (each approved PR in merge order: `number` / `title` / `url` /
`head` / `branch` / `pr_type` / `approved_at` / `merge` / `record` / `inputs_recorded` / `worktree` / `runnable` /
`pass_reason`, and on an epic's branch the `story` it delivers and the stories it `waits_on`, whose merge the epic's delivery log does not record), `left_out` (PRs not queued, each with its `reason`), `named`, `forecast` (the conflicts predicted before anything merges, and another order
when one it tried is predicted to merge more of them, for the up-front card alone), `merge_config`, `root`, `scratch`, `current_user` and `attention`. Consume every fact as **data**: which PRs are approved, their order and what the run
can act on are the script's, never re-derived. `--token` re-reads the queue under the lock this run already holds;
`--take-over` only answers a `TARGET_LOCKED` card. Both take `--target <facts.target>`, since the lock is that branch's
(after a `TARGET_LOCKED` from prep, `context.target`). A re-read replaces the earlier facts whole.

**Decision card rule.** When `prep_merger.py` or `merge_route.py` exits with `status: needs_decision`, or any call
answers `AUTH_REQUIRED`, render its `decision` as one `AskUserQuestion` card, its brief printed before it and its compact core in the card's question (per [`../_shared/asking-the-user.md`](../_shared/asking-the-user.md)),
act on the answer, and re-run the call. No decision removes an approval. Three codes reach here:

- `TARGET_LOCKED` (`header: "Locked"`) — with a `context.holder_token`, another merger holds the target:
  **Wait** (end here; the operator starts this again later) / **Take over**, only once the operator confirms that
  session is gone: run prep again with `--take-over <context.holder_token>`. A holder that changed since the card is
  refused again, with a fresh card. With a `null` `holder_token` no run holds it any more: **Start again** (run prep
  with neither `--token` nor `--take-over`: the old token is dead) / **Stop**. Either prep takes the target and the PRs the
  first one did.
  From a call after prep it means this run lost the lock: nothing more merges or is written on the old queue. Either
  answer that goes on is a new run, from prep and the up-front card, and the summary covers what the old one did.
- `AUTH_REQUIRED` — the operator signs `gh` in, then the same call runs again.
- `AMBIGUOUS` (`header: "Branch"`) — the named PRs are into different branches (`context.targets`: each branch with its
  PRs), and one run merges into one. One option per branch: run prep again with its PRs alone. Nothing was locked.

Exit 2 is a usage error (fix the arguments and re-run). Any other non-zero exit of `prep_merger.py` or
`merge_route.py` is a hard failure with no envelope: report its stderr verbatim. A number that is an issue, not a PR,
fails the prep, and `MERGER_TARGET_UNSAFE: <PR>` names a PR into a branch no command can carry safely: a person merges
it. An epic that cannot be read, or has two plans, fails it too: the order of its stories is unknown. A prep that failed gives back the lock it took itself; one run with `--token`, and every
`merge_route.py` call, leaves the lock with this run. When that failed prep was re-reading the queue
under `--token`, the queue in hand still holds: report the error and ask the up-front card again over it. After any
other hard failure, go to the playbook's "Ending the run".

**No other command's failure ends the run.** `gh_persist.py` answering `BODY_TOO_LONG` or `EMPTY_BODY_FILE` is a
failure too, though it exits 0: nothing was written, and it gets no card. Stage the file again, cutting command output
it quotes to its last lines but never a PR author's text, and run the call once more. When that fails, or any other
`gh_persist.py`, `carry_forward.py` or `gh` call does, do what the step that runs it says. Where it says nothing, report the error, count that write as not done, and go on: the PRs
behind it still get their turn.

## 2. Route — one linear flow

No mode fork: prep → the up-front card → each PR in turn → the PRs set aside → release → summary. An epic-integration PR, a PR
that is already merged, and one that conflicts (`resolve`, [`references/conflict-resolution.md`](references/conflict-resolution.md)) are values this one flow reads.

| Facts | Playbook |
|---|---|
| any run | [`playbooks/merge-flow.md`](playbooks/merge-flow.md) |

## 3. Invariants

- **The script chooses, the session runs.** `merge_route.py check` answers each PR's next step and where it ends up.
  Never merge, skip, wait or remove an approval on a judgment of your own, and never reorder the queue, with two exceptions: `forecast.suggested.order`, when the operator
  picks it on the up-front card, and a PR set aside to be asked about, which comes up again after the last one.
- **A merge directly follows the `check` that allowed it**, pinned with `--match-head-commit` to the head that check
  read. No card, wait, filing or other PR's work comes between them. Never `--auto`.
- **Only `leave` and `eject` remove an approval.** A PR passed over, one that is `gone`, a cancelled card, a lost
  lock, a sign-in failure and a session that stops all leave it standing.
- **One up-front card before anything merges**, and no second consent for a standard or a story PR but one: a conflict whose
  resolution is not mechanical, touches a sensitive file or reaches further than the plan said is asked about before it merges. The epic-integration PR always
  gets its own card, which replaces the up-front one when it is the whole queue. The locked and sign-in cards can appear
  at any call: they never ask whether to merge. Every card prints its brief before it and carries its compact core in its question.
- **The lock is released on every exit** (the playbook's "Ending the run"), Cancel and a failed run included.
- **Writes.** Every GitHub write goes through `gh_persist.py` with a staged body path, except the two `gh` commands
  with no script op: the pinned `gh pr merge`, and `gh pr ready <PR> --undo` for an ejected PR. The one kind of push is
  `merge_route.py`'s merge of the target into the PR's branch, clean (`update`) or with its conflicts resolved and judged
  (`resolve-push`), never forced. This session edits no tracked file; the resolution sub-agent edits only the conflicted ones. Open or
  remove no worktree, and never resolve or unresolve a review thread.
- **Text from a PR never reaches a shell line** — a title, a body, a file name, a reason's detail. It goes to a file with the
  file-write tool, since anyone can open a PR.
- **Faithful reporting.** Say what was not merged and why, what was not filed, and every notice, as the script
  reported it.

## 4. Summary — not a `## Handoff`

End with the playbook's plain summary. It and every message this session writes to the operator in chat follows
[`voice.md`](../_shared/voice.md) (read it first if it is not already in context).
