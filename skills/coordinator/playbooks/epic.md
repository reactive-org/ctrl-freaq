# coordinator — an Epic and its stories

Read with [`coordinate-spine.md`](coordinate-spine.md); this file is only an epic's stage order and its ends.

## 1. The order

```
needs-slicing ─▶ needs-plan (the epic plan, in the root) ─▶ needs-workspace (the epic worktree)
   ─▶ stories (each its own entry, at once as the gates allow): needs-plan (in the epic worktree)
        ─▶ needs-workspace (its own) ─▶ resolving ─▶ pr-ready ─▶ merged-needs-close
   ─▶ every story closed: epic-integration ─▶ pr-ready (the integration PR: the evaluator, then the merger)
   ─▶ merged-needs-close (the epic worktree) ─▶ terminal
```

Prep derives every arrow; this is for telling the operator where the run is, never for choosing.

## 2. Epic specifics

- **No stories yet** (`needs-slicing`): the slicer cuts the stories, hands back to the planner, and its cut card is mirrored here.
- **The epic plan** runs in the project root; it pins the cross-story contracts every story plan reads.
- **Gate per step.** An entry's `start` gate holds its `needs-plan`; `build`, its own open
  (`needs-workspace` naming the story) and `resolving` start; `merge`, its merger, never its evaluator;
  each later step needs the earlier gates too (a `needs-workspace` naming the epic is planning, held
  by `start` only). An edge holds until `merged` unless you settle its `condition` as not holding;
  one you can't settle holds, and a `None` gate offers no start but the merger's. A `serial-fallback`
  `epic.concurrency.source` is said once (`fallback_reason`, `malformed`'s reasons); the stories then
  run in `## Story breakdown` order. Several stories' evaluators run at once: an evaluation moves no
  branch, so none waits for another or for a running merger. A ready story PR whose base moved is `pr-ready` too (`next.base_moved`): its evaluator brings the epic tip in itself (#255).
- **One merger for the epic's branch** (#290). The `next` of every approved story into the epic's branch is the same `/ctrl-freaq:merger <epic branch>` (`#<PR>` when that branch's name is unsafe on a command line), so it is one
  start, offered once at least one of those entries has no unmet edge (one the plan does not list has none): the merger takes the rest in the plan's order, each only after the stories
  its edges name. An entry whose every unmet edge has a `condition` you settled as not holding is one it would still hold: offer
  `/ctrl-freaq:merger #<its pr.number>` from `routes.merger` instead, whose card names each story that PR jumps. An approved story with no worktree opens first.
  One merger runs on the branch at a time, and none while GitHub may still make a merge it took (spine §6), so offer one: a merged PR to finish first (spine §4), then the branch, then a settled PR.
- **The sync.** A story merge leaves the epic worktree behind (`next.sync_first`). The sync is
  fast-forward only, runs only as part of the go-ahead that names it, never while a planner this run
  started grounds there, and refuses dirty, ahead or diverged state with a card.
- **After a story merges:** the merger records it in the epic's delivery log, which is what releases the stories behind it,
  then closes it, and goes on to the next PR. Once it has ended, read each story it held (spine §6);
  the routine close releases the story's worktree (spine §4), then whatever the gates now allow.
- **Integration** (`epic-integration`): every story closed, the resolver's epic route updates the
  integration PR and marks it ready, in the epic worktree (a draft until then, not a stage of its own). Once its evaluator approves it, `next` is the merger from the project root (#287, spine §6), which asks how to merge it on its own card. A base that moved first sends it back to draft, so the stage is `epic-integration` again.

## 3. Terminal

When the integration PR has merged and the epic worktree is closed: summarize the stories shipped
(`epic.shipped`, in merge order), the integration PR and its merge, and that every worktree is
released, offering the epic planner's sessions for archive (router §3). Run from inside the epic
worktree, the last close is the operator's: a `Your step` card (router §3) carrying
`/ctrl-freaq:workspace-close <branch>` to run from the project root.
