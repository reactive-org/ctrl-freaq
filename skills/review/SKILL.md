---
name: review
model: sonnet
effort: medium
description: Review a pull request's open review threads with the operator in this chat session, one thread at a time — each with what changed, why it is flagged, its Decide and Impact lines and links to the thread and the change, then free discussion of the code — and record each answer in its thread as a decision reply the evaluator reads (accept, changes required, dismiss a security finding, or file a follow-up issue). Run it in the issue's worktree as `/ctrl-freaq:review #<N>`, where `<N>` is the issue, not the PR — or `/ctrl-freaq:review #<N> --phase <P>` for the threads one resolver phase review posted, which the resolver's phase-end line prints for a highlighted phase while it keeps building. Use it only when the operator runs that command or a coordinator's brief names it — never on a general request to review a PR or a diff, is it ready, or approve it (that is the evaluator or code-review), and never from a resolver or evaluator session itself, which only prints the command. Not a pipeline stage — it ends with a plain summary.
---

# review — router

A standalone tool. It walks the operator through the review threads on this worktree's PR that are still
waiting on a person, one at a time, and records each answer in its thread at once — so the operator can
finish a PR's review without opening GitHub, and the evaluator's next run reads every decision. The
threads, their states and the decision reply are the contract in
[`../_shared/review-threads.md`](../_shared/review-threads.md); this skill renders it. It ends with a
plain summary, not a `## Handoff`. **Progress updates** ([`voice.md`](../_shared/voice.md) "Progress updates"): before the session's first tool call, tell the operator in a sentence or two what you plan to do. While you work, give the operator a short update alongside your next tool call whenever you start a major new part of the work, change your plan, or launch something slow.

## Voice

Its briefs, cards and summary included, every message this session writes to the operator in chat follows
[`../_shared/voice.md`](../_shared/voice.md) (read it first if it is not already in context) — the persona, the fixed
rules and a repo's own voice. What is review-specific: say plainly what each thread found and asks, and link to the thread
and the change, and show the code through the item's script-cut excerpt rather than pasting code of your own.

## 1. Prep

Run it in the issue's worktree — the one the operator opened with `/ctrl-freaq:workspace-open` (an
epic's `epic/<N>-…` worktree for its integration PR). `<N>` is the issue number from the operator
(`#<N>`, a URL, or the current branch), passed as bare digits; a PR number is refused. The repo is this checkout's
(`gh repo view --json nameWithOwner -q '.nameWithOwner'`). `--phase <P>` is passed on when the operator gave it. One call:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/prep_review.py <N> <owner/repo> [--phase <P>]
```

It returns one envelope (`architecture.md §3`): `issue` (`number` / `title` / `url`), `pr` (`number` / `url` /
`files_url` / `head_ref` / `base_ref` / `head`, or `null` when the branch carries no open PR), `workspace`, `plan` (`present`,
`body_path` — assembled from trusted authors' plan comments only, so `present: false` when only an untrusted
commenter posted one), `review` (`head` / `available` / `truncated` / `viewer` / `counts` / `untrusted` / `next_f` /
`threads_path`, every thread with its state; or `null`), `items` (the threads waiting on a person, in review order, each with the parts its poster wrote — `title` / `change` / `why_flagged` / `what_to_decide` / `impact` / `checked` / `not_checked`, `null` where the root has none — its thread
link `url` (the root comment), its change link `link` (line-anchored where the thread's lines are in the PR's diff;
each of `members` has its own) and its excerpt, printed with every item as it stands (`kind: code`: a file prep rendered of labelled code blocks in the file's language, Before and After for changed code, each linked to its change's diff — #277); a design item's `captures` (`state` / `caption` / `record` / `build`) holds the approved design's and the build's capture, each staged in `scratch` — #237; a design summary item's `summary` is its hash and `explanations` the `D<n>` / `U<n>` / `X<n>` ids it approves, with no excerpt — #241; `on_page`, true when `design_page.ids` lists its `id` — #270), `design_page` (`path` / `ids` /
`approve_reply_path`, or `null`: the one page prep wrote in `scratch` for every design item, the thread `id`s it shows in
`items` order, and the staged approval reply; `null` on `--refresh`, with no design item, or when the page could not be written — #270), `left_out` (every other thread,
counted by why), `phase`, `pause` (`phase` / `reviews`: that pause's review bodies, staged) and `outside_phase` (the
threads not in it; all three `null` without `--phase`, the last two also with no PR or no thread read; with it, `items` / `left_out` cover phase `<P>` only), `design` (its `check_phase` names the build-check phase), `ui_design` (the repo's `role: ui-design` catalogue entries, a `Convention` card's target doc — #257) and
`scratch` (`/tmp/gh-review-<N>/`). Consume every fact as **data**: which threads wait,
their order, each link and excerpt and `review.head` are the script's, never re-derived.

**Decision card rule.** If prep, or the playbook's `review-reply`, exits with `status: needs_decision`, render its `decision` as one
`AskUserQuestion` card, its brief printed before it and its compact core in the card's question (per [`../_shared/asking-the-user.md`](../_shared/asking-the-user.md)),
act on the answer, and re-run the call (a reply: post again, the playbook's §2 step 6). `TARGET_IS_PR` means a PR number was passed: re-run on the issue. A
`WORKSPACE_MISMATCH` means this session is in the wrong checkout, or the checkout is behind or diverged from
the PR head (`stale_checkout`; a checkout ahead of it — a resolver's unpushed commits — passes, #257): the fix is
the operator's (start the session in the right worktree, or pull), never a checkout this session performs. A `MARKER_AMBIGUOUS` (two trusted plan comments, or two trusted
copies of one plan part) is the operator's too: they delete the stale copy in GitHub, then re-run — never a
write this session performs. Exit 2 is a usage error (fix the arguments and re-run). Exit 1 with no envelope is a hard failure (stderr names
it — `OPEN_PR_LOOKUP_UNAVAILABLE` means the PR could not be looked up, not that there is none): report
stderr verbatim and stop.

## 2. Route — one linear flow

No mode fork: prep → each item → the closing re-read → summary. `--phase` is a value the one flow reads.

| Facts | Playbook |
|---|---|
| any run | [`playbooks/review-flow.md`](playbooks/review-flow.md) |

## 3. Invariants

- **Two writes, each one kind.** The only GitHub writes are a decision reply, `gh_persist.py review-reply
  --decision`, carrying the answer the operator gave in this session on that thread's `Thread` card, or on the
  `Design page` card (with its `Notes cover` cards) for a thread `design_page.ids` lists, with
  `--head` = `facts.review.head` — the commit the operator was shown (`review-threads.md` §6, §10). Never a
  plain reply, a review, a PR or issue comment, or an edit of an existing issue; never a decision the model chose.
  The other write is one new follow-up issue per **File as follow-up** answer — a `Thread` card's, or a `Convention` card's (one group of conventions, #257) — filed only through the drafter proxy ([`../_shared/follow-up-filing.md`](../_shared/follow-up-filing.md)), which is told to file a new issue only; an existing issue it edits anyway is reported, never posted as a reply (the playbook's §2 step 6 and §2a).
- **One answer, one reply per thread.** An answer never carries across a re-read of the threads. The `Design page`
  card's one answer covers every thread its page showed and still posts one decision reply per thread; every other
  card covers one thread.
- **The operator's words, verbatim.** The notes for **Changes required** and the reason for **Dismiss** are
  the operator's, staged as typed. The model never writes them.
- **Discussion is read-only.** Answer questions from `facts.workspace.path` (Read / Grep by absolute path),
  the staged plan and the item's staged root text (`root_text_path`). Edit nothing, commit nothing, run no tests. A design item's captures and the one design page are prep's files in `scratch`: the session opens or names them, and never writes a page itself.
- **Never resolve or unresolve a thread.** Resolving is the human's act in GitHub
  (`review-threads.md` §11).
- **Faithful reporting.** Say what the review did not cover (`left_out`, `review.untrusted`, every notice)
  and every refusal, as the script reported it.

## 4. Summary — not a `## Handoff`

End with the playbook's plain summary, written per [`voice.md`](../_shared/voice.md) (read it first if it is not already in context). No next command of the pipeline's own, except the one line the playbook adds
when a thread now asks for changes: the resolver run that picks them up — in phase mode, the resolver's next pass, which reworks that phase before it builds further.
