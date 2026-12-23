# coordinator — the turn loop (shared spine)

Every coordinator turn runs these steps, in order. The target's playbook (`epic.md` / `single.md`)
supplies only what differs by shape: which stage follows which, and what is said at the ends.

## 1. Prep

Run the router §1 call, passing an action flag only when running that routine step (§4, §5). The rigor level (#198) follows [`../references/rigor.md`](../references/rigor.md): while `facts.rigor_offer.first_run` holds, its `Rigor` card comes before this turn offers any stage start, and an operator's chat request to change the level is handled there.

## 2. Verify (on a wake)

A stage's end arrives as the host's end-of-turn note (about 400 characters) and, if it followed the
brief, its full `## Handoff` by message. Before reporting anything, read the new facts (prep) and:

1. Check the claims that matter: a merge against `unit.pr.merged` and the issue's `closed`, a PR or
   its draft/ready state against `unit.pr`, a close against the target's `state` (at `stories`, the
   story's entry: `closed`, `stage`). A claim the facts contradict is said plainly, with both sides.
2. If the stage stopped unfinished (its note says it waits on the operator, or no handoff and no
   GitHub change arrived), say where and that its session is still open; offer to re-start it only
   if the operator says the session is gone.

## 3. Reconcile the relayed handoff

Compare the handoff's next command with `next.command` — at `stories`, with the `next` of the entry
for the story the session was started for (the issue in its brief and start name), never the number
in the command, since a resolver's `evaluator #<PR>` names a PR:

- **They agree** (same skill, same target — an evaluator's `merger #<PR>` with `merge: queued` among them, a story's too when its entry's merger command names the epic's branch, but never one that stopped on a conflict or could write no record, the next two bullets'): continue to §4, which offers `next.command`.
- **The evaluator stopped on a conflict** (`merge: skipped (DIRTY)`, naming `evaluator #<PR>`; a story PR or a standard one): `next` is the evaluator too, but it never resolves a conflict, so a restart would only stop on it again. Offer, on one card, a resolver re-entry in the PR's worktree (`routes.resolver`; a story: its entry's `worktree.path`), its brief's "Where the run is" line naming the files its `Why:` names, or saying that GitHub reports a conflict and names none, and asking it to merge the base tip in (never a rebase), resolve them, re-run its gates and push; or the operator's own merge from the handoff's fence. The evaluator restart follows once the branch carries the base.
- **The evaluator approved but could write no record** (`merge: skipped (no-record)`): nothing queues that PR. When its `Why:` names the PR body's `## Summary`, shortening it is the operator's: a `Your step` card quoting that, `Done` (re-run prep, offer the evaluator) / `Leave it`. After a failed post alone, offer the evaluator restart, its brief quoting the error. When it says an older record still counts, the card also asks for that comment, by its URL, to be deleted, and no merger starts into that branch, an epic's shared start included, until prep reads the PR unapproved.
- **The handoff names the step after one the coordinator runs itself** — a stage never opens,
  closes or syncs a worktree, so its next command lands one step later: the planner hands off
  `resolver #N` while `next.kind` is `open`; a
  handoff naming `workspace-open` / `workspace-close` names exactly the coordinator's
  step. That is agreement, never a card: run the coordinator's own step (§4) first.
- **The evaluator stopped as `base-moved`** (a story PR or a standard one): it brings a moved base in itself, so it reached that skip only on a refusal card answered without the update, a hard exit, a rejected push, or an approval that would have recorded no issue (`Inputs: none`), which the merger could not carry over a moved base. Its `evaluator #<PR>` re-gate handoff and the evaluator `next` agree, never a card — offer the evaluator restart, never the handoff's fetch / merge / push fence by hand.
- **The evaluator found its PR already merged on GitHub** (its PR line reads `merged`): the handoff names `/ctrl-freaq:merger #<PR>` while `next` is the close. No card: the merger merges nothing there and finishes what the merge owes (a story to record and close among it), so offer it first, in `routes.merger`, then the close (§6).
- **The handoff names a route GitHub cannot show** — resolver → planner (re-plan), planner →
  researcher, planner → slicer, planner → designer (the design detour, #205), designer → planner (revise: the unit already has a plan, so the facts read past planning — as with any detour's hand-back to a planner revise, the researcher's, slicer's or drafter's), anything → drafter (revise), evaluator → slicer (adopt), evaluator → resolver on an epic-integration PR (`base-moved` or `DIRTY`: the PR stays ready, so `next` still reads the evaluator): the facts
  still read the old stage, because a re-route leaves no trace until its stage runs. Render a
  judgment card: the brief quotes the handoff's `Why:` line verbatim; option 1 is the route the
  evidence supports (usually the handoff's), the other `next.command`; each names the folder from
  `routes[<skill>]` (a story's resolver or evaluator: its entry's `worktree.path`; a story's designer: its entry's `worktree.path` when one is open, else `routes.designer` — never the epic worktree; a planner start for a standalone issue or story with an open PR, whichever handoff names it — a re-plan, or any detour's hand-back to a planner revise (the designer's, researcher's, slicer's or drafter's) — the unit's worktree, `routes.resolver` or a story's entry's `worktree.path`, since the planner prep grounds any issue with an open PR on that PR's head (row `open-pr-head`), which `routes.planner` does not hold), then §4. A designer → planner handoff for a plan-less unit agrees with the facts (`needs-plan` → planner): no card. When a planner → designer handoff's `Workspace:` line names `/ctrl-freaq:workspace-open <N> --design`, the designer option is one go-ahead naming both steps — "Open the worktree for #N, then start designer #N in it" — whose click runs `--open` (announced in one line), then starts `/ctrl-freaq:designer #N` in the new worktree — the re-derived `routes.designer`, or at `stories` the story entry's `worktree.path` (§5 step 1).
- **They contradict on state** (the handoff says merged, the facts say open; or it names the merger for an open PR, and the facts find no approval that counts): a card, with the
  facts' reading first — GitHub is the authority. Never pick silently either way.
- **No handoff arrived:** proceed on the facts, and say in one line that no handoff came back.

Milestone updates the stage sent while it ran, and any announced choice in them, are relayed in one line each as they arrive; a summary it sends (a `## Plan summary`, a Polish digest, a `## Session
summary`, a verdict and merge plan) is posted verbatim in this chat as it arrives. Show a resolver's latest `context: <share>% of auto-compact` beside the stage's status; the coordinator never ends, steers or messages a session on a resolver's `context:` figure — the resolver applies its own context rule.

## 4. Offer the next step, by `next.kind`

- **`session`** — report in one or two lines, then end the turn offering the start button (router
  §3) carrying `next.command` and `next.folder` (after a merger run that left its PR approved, §6 comes first); with `next.sync_first` it names the sync too
  ("Sync the epic worktree, then start planner #152 in <folder>"). An `attention` line saying the
  project root is off the default tip (its session would refuse it) is a `Your step` card first
  (router §3), whose `Start anyway` keeps the warning in the button's message. **A resolver start brings its reviews:** wherever this turn's button carries `/ctrl-freaq:resolver #<N>` (a `session` start, or a story entry's `next` at `stories`), it carries, right after that start, a start for each review a `highlight:` update for #<N> raised this run that has not started (§6): `/ctrl-freaq:review #<N> --phase <P>` in `<routes.review>` (a story: its entry's `worktree.path`). Recommend no order between them and never advise holding the resolver for a review: the review runs beside it as it would beside a still-building resolver, and the resolver's next pass reads the decisions recorded by then and reworks any change asked for before it builds further (one recorded mid-pass lands once that pass's phase has shipped). A review raised before this run is not known here, so a run's first turn carries none.
- **`close`** — the routine close (router §3), never on a milestone-update wake. A run's first turn
  can't see sessions an earlier run started, so it does not close unprompted: it offers the turn's
  button ("Close the worktree for #152, then carry on"), and for a merged PR says that `/ctrl-freaq:merger #<PR>` in `routes.merger` finishes a merge that was interrupted (a story to record and close, slices to close, findings to file) and does nothing when none is owed. **A merged story with no record, open or closed** (its `attention` line names that command, with a worktree or without) comes before its close: until it is recorded, every story that waits for it is held. Offer that start on this turn's button, unless a merger is running on that branch or a run's summary said that another run cannot finish it. The PR's author is not trusted: recording and closing the story is the operator's, a `Your step` card, the epic and story named, `Done` / `Leave it`. The story has two records, or the issue is not among the epic's stories: a `Your step` card for the comment to delete, or the issue to make a sub-issue, then that command after `Done`. After `Leave it` the close runs, and the branch's start waits for that story no more. Run `--close <next.branch>`, announce the
  receipt in one line (the branch, and any PR, stay), and continue with the new `next` in the same
  turn; an epic entry's `close` runs the same way. After a close, the archive point (router §3).
- **`open`** — end the turn with a button naming the open and the stage after it ("Open the worktree
  for #152, then start resolver #152 in it"; for a ready PR, the evaluator — or, once it is approved (`unit.pr.approved`; on an epic, the entry's `pr.approved` or `epic.integration.approved`), the merger from the project root); the folder is unknown until the open mints the branch
  (linked to the issue on GitHub). A run's first open of a work worktree says beside the button that
  Desktop may ask once to trust that folder: `${CLAUDE_PLUGIN_ROOT}/skills/workspace-open/references/workspace-trust.md`
  `## What you can set yourself`, its first item (accept once per worktree folder).
- **`stories`** — read each entry's `next` against its gates (`epic.md` §2): closes first (when router §3 allows), then one
  button carrying, in order, the first-turn close, the archive offer and every start the gates allow, entries that name the same command as one start.
  The second button: the same without the archive when it rides beside other steps; `Not now` when it
  is alone (the summary names the sessions left unarchived); else, with two or more starts, the first
  start alone. A behind epic worktree's sync is named once, before the first planner start. Past the
  host's 300-character button cap, name each start by command alone; the click reads its folder from
  its entry's `next.folder`. A story's resolver start brings its reviews (`session`).
- **`none`** — `refused` and `gated` render their card (router §2); `terminal`, the summary (router §4), after the start a merged story with no record needs (`close`).

## 5. Start the stage (on the operator's click — their own message naming the step), in order

1. Run the steps the go-ahead named, in its order: one prep call per folded `--open` or `--sync`,
   then its start; a card from one holds only the starts that need it. Announce each receipt in one line
   (`receipt.sync.before` → `after`, or "already at the tip"); a `setup_failed` receipt stops the
   start: a `Your step` card, `Done` (fixed — re-run prep, offer the start button) / `Start anyway`
   (a resolver or evaluator re-runs setup on entry; a planner, slicer or designer, whose prep runs no setup hooks, starts with the failure in
   its brief's "Where the run is" line). After an open, start only when the post-open `next` (on an
   epic, the named story's entry) is a `session` with the command the button named, in its
   `next.folder`; otherwise report what prep says now and offer that step. The one carve-out is an open folded into a planner → designer go-ahead (§3), for any unit: after the open a plan-less unit still derives `needs-plan` → planner, and a planned unit (a revise whose cited design is unapproved or missing) the resolver — neither is the route the operator just chose — so start `/ctrl-freaq:designer #N` in the new worktree instead: the re-derived `routes.designer`, or at `stories` the story entry's `worktree.path`.
2. Where a session-start tool is available, start a **fresh** session in that exact folder (as it
   is, no new worktree) with the brief from [`../references/stage-brief.md`](../references/stage-brief.md)
   (a merger: its "The merger brief") filled in, the run's effort (else inherited; a review session: a Sonnet model at `medium`, since the review
   skill's own pin lasts only its turn), and a request to wake you when it finishes; send it
   one short message at once (your address for its updates). Report the start in one line, linked; for a review session it ends by telling the operator to open that session to do the review, since the walk happens there (#245). No card is added, and the review's end still wakes you with its plain summary.

Where no session-start tool is available, print the command in its own fenced block and the folder,
in the same message as a `Run stage` card (`header: "Run stage"`): `Done` (it ran and finished —
re-run prep, §1) / `Stop the run` (end with the status line); for a review session (§6), `Done` (say the review ran, re-run prep; an evaluator's card still waits, a resolver keeps building) / `Skip the review` (say none started), never `Stop the run`, which would end the run under a running or waiting stage.

## 6. While a stage runs

Its decision cards are mirrored here with the text beside them, answerable in either session. Never
answer or restate one; asked about one, name its stage and issue (its identity line). Relay updates
and summaries per §3. Start nothing else for that issue until it ends, and close nothing it runs in — except a review session, which a stage's milestone update asks for and the operator starts on its button: **`highlight:`** — a resolver's update whose first line is `highlight: /ctrl-freaq:review #<N> --phase <P> in <folder>` names a phase it highlighted and kept building past. Relay it in one line and end that wake's turn with the button `Start review #<N> --phase <P> in <routes.review>` (a story: its entry's `worktree.path`; at `stories` it joins that turn's one button, §4), the same button also starting each re-review of an earlier phase the update's text names with its own `--phase` command (a highlight this phase's review re-cut). It is non-blocking: the resolver never waits for it, each update gets its own button, and none is held for a later turn. One the operator skips loses nothing — the phase's threads still gate the evaluator, whose `Threads` card offers a review. Nor does it hold a later stage: when the resolver ends, §4 offers the next step whether or not the review has run. When that next step is the resolver again, its button also starts every such review not yet started (§4). **`review requested:`** — an evaluator's update whose first line is `review requested: /ctrl-freaq:review #<N> in <folder>`, sent from its `Threads` card. Relay it in one line and end the turn with the button `Start review #<N> in <routes.review>`, placed as above. Act once per request — the card mirror carries the same line, never a second button. While that review runs, start no stage for that issue; its end re-runs prep and takes §4. Either way it is never a start on that wake (router §3), and a folder the line names that differs from the fact is said so, and the fact wins. On the click, §5 step 2 starts it with the review brief (`stage-brief.md` "The review brief"); its plain summary is relayed verbatim (§3), and its end wakes no §2–§3 check: it writes no handoff. It is no stage: `stage` and `next` do not change, and a waiting stage's card stays the operator's.

**While a merger runs** (#287) — it is no stage, and it writes no handoff: its plain summary is relayed verbatim, and its end wakes §1, then this instead of §2–§3. It works in the worktree of each PR it holds: the PR its command names, or, started on an epic's branch, every PR its first update names (until that update arrives, every entry whose `next` was that command). So start nothing for those issues and close nothing there until it ends, and start no other merger into that branch; every other story carries on as its gates allow. Its cards are mirrored like a stage's. Its summary says what happened and why; the facts say where each PR stands, and win where the two differ. Take each issue it held in turn, a story from its own entry, whichever PR the summary puts first; an epic's next command in that summary (`/ctrl-freaq:coordinator <epic>`, `/ctrl-freaq:resolver #<epic>`) is this run's own, never a start of its own. **Merged** → the close (§4), which is the `workspace-close` its summary hands over — but first, when the summary says what the merge owes is unfinished (a story to record or close, slices to close, findings to file), or no summary came, offer `/ctrl-freaq:merger #<PR>` in `routes.merger` once more, unless only the operator can finish it (§4 `close`): on a merged PR it does only that. **Back in draft** → the resolver `next` names, its brief's "Where the run is" line quoting the summary's reason. For a `conflict` on a standard or story PR the line also asks it to merge the target's tip in (never a rebase), resolve the files, re-run its gates and push, as §3 does; an epic's own run brings its branch up to date itself. **Ready, no longer approved** → the evaluator, its brief carrying that reason too; when the summary names something to clear first (a review thread, a requested change, a blocking issue, branch protection), a `Your step` card for it comes before the start, with `Start anyway`, or the PR comes straight back. **Still approved, not merged** → nothing was lost, and `next` is the merger again: passed over as `waits-on`, no card, since the gates hold it until the story it waits for is recorded (`epic.md` §2); passed over for anything else, a `Your step` card with what the summary says clears it, `Done` (re-run prep, offer the merger) / `Leave it`; stopped for another reason (a cancelled order, **Wait** on a target another merger holds, a session that died), say which and offer the start again, never as if this were the first. **GitHub took the merge but has not made it, or nobody could confirm it** → a `Your step` card, the PR linked: `Done` once GitHub shows the PR merged, or shows it open and out of its merge queue, which means GitHub gave the merge up (re-run prep: merged, it reads **Merged**; still open and approved, say GitHub dropped the merge and offer the merger again; else the step `next` names) / `Leave it` (it still waits: ask again on the next turn that would offer that merger). Never the merger before `Done` while prep still reads the PR open and approved, since another run would push to, or send back, a PR GitHub is about to merge. On an epic's branch that holds the branch's one start too, whatever other story is ready, and ends with it: its queue would take this PR in. Never take over a held target yourself: that answer is on the merger's own card. An approval its summary says could not be removed still counts, so the facts offer the merger: say so, and that it will try to remove it again.
