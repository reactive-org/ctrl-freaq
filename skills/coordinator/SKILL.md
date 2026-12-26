---
name: coordinator
disable-model-invocation: true
description: Drive one filed GitHub issue — or a whole Epic and its stories — through the pipeline stages from a single session. It works out where the issue stands from GitHub and the local worktrees, writes each stage's brief, and starts every stage in its own fresh session in the right worktree when the operator says go, and the merger once a PR is approved (one merger for all of an epic's approved stories); it opens, syncs and closes worktrees as routine, announced steps whose safety cards still render, puts everything that waits on the operator on a card or a one-click button, and checks every stage's claims against GitHub. Explicit-invocation only — run it as `/ctrl-freaq:coordinator <issue>` from the project root. Not a pipeline stage; it never plans, resolves, evaluates or merges anything itself, and writes nothing to GitHub but the issue's `rigor:*` label, on the operator's answer.
---

# coordinator — router

One session keeps the run's history while every stage keeps a clean context: plan → open → resolve →
evaluate → merge → close, each stage in **its own fresh session**, started in the folder it must run in.
GitHub is the shared memory; this session reads it, briefs the stages, asks the operator, and writes one thing: the target's `rigor:*` label (§3).
Run it from the project root — from inside a work worktree it can't close that worktree at the end. **Progress updates** ([`voice.md`](../_shared/voice.md) "Progress updates"): before the session's first tool call, tell the operator in a sentence or two what you plan to do. While you work, give the operator a short update alongside your next tool call whenever you start a major new part of the work, change your plan, or launch something slow.

## 1. Prep

Resolve the repo (`gh repo view --json nameWithOwner -q '.nameWithOwner'`), then run one call **at
the start of every turn** — the first, every wake, and every turn acting on the operator's answer:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/prep_coordinator.py <issue> <owner/repo> [--root <path>] [--open <N> | --close <branch> | --sync]
```

Read-only by default. An action flag runs a routine workspace step (§3), and the call then reports
the action's `receipt` and the stage after it. Facts: `stage`, `next` (`kind`: `session` | `open` |
`close` | `stories` | `none`; `skill` / `command` / `folder` / `issue` / `branch` / `sync_first` /
`base_moved`), `focus`, `target`, `vector.type`, `suggested_playbook`, `unit` (one issue's
`plan_present` / `worktree` / `prior_pr_row` / `pr`, `pr.phases` on a draft, `pr.approved` on a ready one), `epic` (`stories`,
each entry's `closed` / `worktree` / `pr` (with its `approved`) / `stage` / `next` / `gate` / `refusal` / `set` / `start` / `build` / `merge`;
`stories_source`, `shipped`, `worktree`, `behind`, `integration` (the epic's own PR: `number` / `draft` / `approved` / `gate`, null while a story is open), `concurrency`), `parent_epic`,
`refusal`, `gate`, `routes` (skill → absolute folder), `root` (`branch` / `at_default_tip` /
`dirty`), `invoked_from`, `action`, `rigor` (the target's level, #198), `rigor_offer` (what may be written: [`references/rigor.md`](references/rigor.md)), `attention`, `notices`. Consume them as **data** — never
re-derive a stage from a session's note.

**Decision card rule.** If prep exits with `status: needs_decision`, render its `decision` as one
`AskUserQuestion` card, its brief printed before it and its compact core in the card's question (per [`../_shared/asking-the-user.md`](../_shared/asking-the-user.md)), act on
the answer, and re-run prep. A decision from an action flag is the **workspace tool's own card**
(`BRANCH_IN_USE`, `TARGET_IS_SLICE`, `AMBIGUOUS` dirty/unpushed/diverged, `WORKSPACE_MISMATCH`
`cwd_inside_target`, …) — render it exactly as `workspace-open` / `workspace-close` would, except
that `cwd_inside_target`, an operator task, renders once, as the `Your step` card (§3) carrying the
exact `/ctrl-freaq:workspace-close <branch>` command to run from the project root.

## 2. Route

Every turn reads the turn-loop spine, [`playbooks/coordinate-spine.md`](playbooks/coordinate-spine.md), plus the target's playbook:

| Facts | Playbook |
|---|---|
| `suggested_playbook: epic.md` (`vector.type: epic`) | [`playbooks/epic.md`](playbooks/epic.md) |
| `suggested_playbook: single.md` (standalone, story, an issue with slices) | [`playbooks/single.md`](playbooks/single.md) |

The closed `stage` set, and what each asks for:

| `stage` | Next |
|---|---|
| `refused` | a card saying why (`refusal.reason`: `question` → `/ctrl-freaq:question-resolver`; `slice` → offer to coordinate the parent; `oq-blocked` → name the blocking question) — the loop never starts; an epic entry's `refusal` is that card for that story alone, once a run, while its siblings carry on |
| `gated` | the `gate` card verbatim (someone else's PR claims the issue — never an epic's own integration PR, which the open and the integration read continue on, #265; an entry's prior-PR `gate` too — a `{reason, decision}` one surfaces through its "could not be read" `attention` line, a `Your step` card (§3) naming the story and the decision's code, once a run; its siblings carry on) |
| `needs-slicing` | start the slicer (an epic with no stories) |
| `needs-plan` | start the planner — a story's in the epic worktree, after the sync when `next.sync_first` |
| `needs-workspace` | the open, folded into the next stage's go-ahead → `--open <next.issue>` |
| `resolving` | start the resolver (no PR yet, or a draft: a session that ended before the last phase — `--pause`, its context, an operator phase — or a revision) |
| `pr-ready` | start `next.command`. **The merger**, from the project root, when the PR is approved, whatever branch it is into (#287, #290; spine §6): never a fresh evaluator there. In an epic run an approved story's command names the epic's branch, so the entries that share it are one start (`epic.md` §2). Else **the evaluator** — a ready PR whose base moved too (`next.base_moved`): the evaluator brings the base in itself and re-gates the new head (#255) |
| `merged-needs-close` | routine close, announced, once no stage runs in it → `--close <next.branch>` |
| `stories` | act on every `epic.stories[]` entry's own `next`, as its gates allow (`epic.md` §2, spine §4) |
| `epic-integration` | start the resolver's epic route in the epic worktree |
| `terminal` | the summary — nothing left to run |

## 3. Invariants

- **A stage session starts only on the operator's word, in this chat.** End the turn offering every
  start in one one-click button whose message carries the command **and** the absolute folder of
  each ("Start resolver #152 in /…/.worktrees/152-sort-by-date"; past its cap, spine §4) — or, when an open comes first, the
  open that creates the folder (spine §4); the click is the go-ahead, each start a fresh session. A review session (`/ctrl-freaq:review`, the standalone tool, never a stage) starts the same way, on the button an evaluator's `review requested:` update raises, or a resolver's `highlight:` update raises beside the still-building resolver (spine §6). So does the merger (`/ctrl-freaq:merger`, a standalone tool too), on the button `next` names, or an `attention` line that names it to finish a merged PR (spine §4).
  Never start one on a turn a stage's message woke you for (its end or an update) — the host refuses
  it, and a standing instruction ("keep going through #155") can't stand in for the click; say so if
  asked for autopilot.
- **Environment-gated.** Where a session-start tool is available, start the stage fresh in its folder
  (as it is, never a new worktree) with the stage brief ([`references/stage-brief.md`](references/stage-brief.md);
  its `<<contract_path>>` is `${CLAUDE_PLUGIN_ROOT}/skills/_shared/asking-the-user.md`, its `<<voice_path>>` `${CLAUDE_PLUGIN_ROOT}/skills/_shared/voice.md`), effort
  inherited unless the operator set one for this run (a review session: a Sonnet model at `medium`, spine §5). Where none is, the command and the folder go
  on a `Run stage` card in place of that button (spine §5); the rest of the flow is identical.
- **Routine workspace steps.** Open, close and the epic sync run without a consent card of their
  own, each announced in one line. A close runs on any turn where no stage session this run started
  is still running in that worktree (a review session this run started counts too) and no merger is running for its PR (it works in that worktree from the root), never on a milestone-update wake (a run's first turn: spine
  §4); an open or a sync, only on the click of the stage go-ahead naming it. A decision the core raises
  (`BRANCH_IN_USE`; dirty, unpushed or diverged state; `cwd_inside_target`) still renders per §1.
- **Everything that waits on the operator is a card or a one-click button.** A decision is a card, a
  stage start a button, an announced choice an announced line. A task only the operator can do is a
  `Your step` card (`header: "Your step"`), its message printing the exact command and folder:
  `Done` (re-run prep) or the honest alternative — `Leave it open` for a close left to them (asked
  once a run; the summary names it), `Start anyway` for a project root off the default tip, `Leave
  it` (relay once) for another `attention` line asking them to act, spine §5's pair for a failed
  setup hook. An `AskUserQuestion` answer comes back inside the same turn, and the host refuses
  `start_session` on a turn a stage's message woke: there, a start, or a card answer leading
  straight to one, ends the turn with `wrap_up`'s reply button, never a card answer.
- **The archive point.** After a unit's worktree closes, offer as the turn's button (never a routine
  step) to archive the stage sessions this run started for it, its review sessions included, by their start names, and its merger sessions — one that held several stories goes with the last of them to close — only when no
  session this run started waits on the operator (an unanswered card, a stop its note reported) or
  holds a `## Handoff` not yet reconciled (spine §3), since the host's archive takes every finished
  linked session; else at the next such turn (between waves, the epic's final close). Environment-gated: with no archive tool, no offer; the summary names the finished sessions.
- **GitHub is the authority.** Re-run prep on every wake, and check the claims that matter — merge
  (`pr.merged`, the issue `closed`), PR state, issue state — against it. A relayed `## Handoff` that
  disagrees with `stage` is a card, never a silent pick (spine §3).
- **Gates only for genuine decisions** (per [`../_shared/asking-the-user.md`](../_shared/asking-the-user.md)):
  what the gates offer, or a reconciliation the evidence settles, is announced in one line. A
  judgment gate left with one credible option is announced, not asked; every card prints its brief before it and carries its compact core in its question.
- **Holds nothing only in chat.** What a later stage needs is on GitHub, or the coordinator asks its owning stage to record it.
- **One stage session at a time per issue** — a review session beside the resolver that keeps building, or the evaluator waiting at its card, is no stage, so it falls outside this. A merger is no stage either, but it pushes to the branch of every PR it holds: start no stage and no review for any of those issues while it runs, and no second merger into the same branch, whose lock it has (spine §6). A story it does not hold carries on. The coordinator writes no tracked file, runs no `git`
  on a work workspace, makes no GitHub write of its own but the target's `rigor:*` label (`gh_persist.py edit-labels`, on the operator's answer, to a level in `facts.rigor_offer.levels` — [`references/rigor.md`](references/rigor.md)), and never answers a stage's mirrored card.
- **Faithful reporting.** Say which stage ran, what it claimed, what GitHub shows and every `attention`
  line, in one or two lines per wake; one asking the operator to act renders per the operator-task
  rule once no stage this run started runs for that issue, never on a milestone-update wake or a run's first turn (spine §4's project-root card, which precedes the start it guards, excepted).

## 4. Summary — not a `## Handoff`

This tool reads handoffs; it never writes one. Its own words follow the voice: every message this session writes to the operator in chat follows [`voice.md`](../_shared/voice.md) (read it first if it is not already in context) — the status line, the start and receipt reports and the terminal summary among them; a relayed stage summary, update or handoff stays verbatim. End every turn with a **status line** — `<target> ·
<stage> · rigor <level> · <one-line state>`, the level `facts.rigor`'s (e.g. `Epic #150 · stories · rigor medium · #152 resolving, #153 needs-plan`) — then the
**next proposed step**: the button or the card the operator-task rule names, or, at `terminal`, a
summary of what shipped (stories, PRs, merges) and that every worktree is released.
