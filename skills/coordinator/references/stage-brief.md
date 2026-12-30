# The stage brief — what every stage session is started with

Fill the `<<…>>` placeholders and send the result as the stage session's opening prompt. It is the
operator's go-ahead, relayed: the operator clicked to start this stage, and the brief is the only
context the fresh session has. Keep the background short — the stage's own prep reads GitHub; the
brief carries what GitHub can't (why this stage, now, and what the operator decided in this run).

`<<contract_path>>` is the absolute path of the shared card contract — the router's
`${CLAUDE_PLUGIN_ROOT}/skills/_shared/asking-the-user.md`, resolved (this file is read raw, so the
coordinator substitutes it). `<<voice_path>>` is the absolute path of the shared voice contract — the
router's `${CLAUDE_PLUGIN_ROOT}/skills/_shared/voice.md`, resolved the same way. The command sits inside the prose, not on a line of its own: a
prompt that opens with a slash command is parsed as that command's arguments, which would feed the
whole brief to the skill as its target.

```
You are one stage of a coordinated pipeline run. Run `<<command>>` — exactly that skill and
argument — in this folder: <<folder>>

Background
- Target: <<target>> (<<type>>). This stage: <<stage>>.
- Where the run is: <<one or two lines — what earlier stages did, with their PR/issue numbers>>.
- Operator decisions that bind this stage: <<each one verbatim, or "none">>.
- Rigor: <<a planner, resolver or evaluator stage: the level the coordinator read, with what chose it — the
  label and its issue, or the block's default — then "your prep resolves it again from GitHub and your checkout,
  and its `facts.rigor` is the one you follow". Any other stage: drop this line, since its prep reads no level>>.

How to report — a coordinator session is driving this run, and the operator is watching it there
- Send milestone updates to the coordinator as you go, one line each (a resolver's `highlight:` update is two): when your prep finishes, at
  each phase or review-loop milestone, when your plan changes, and before any long-running step. Write each update per
  <<voice_path>>; a first line another rule parses (`review requested:` / `highlight:`) and a resolver's
  `context:` tail keep their form. A resolver ends each one
  with `context: <share>% of auto-compact`, its latest context-usage reading, or `context: no
  reading` on a host whose usage tool reports none; its context rule
  measures usage against the host's auto-compact point — finish the current phase and end from 65%,
  wrap up the phase unpushed from 90% when the reading lands mid-phase. Its address is the sender
  of the first message you receive — hold any update until that message arrives, then reply to it. Include every announced choice ("Did X because Y; say if you'd
  rather Z") word for word, so the operator can still redirect it.
- Your decision cards are mirrored into the coordinator, where the operator may answer them. Follow
  "Relayed cards" in <<contract_path>>: every card prints its brief before it and carries its compact core
  in its question, which opens with "<<stage>> · #<<number>> · <step>" — and the brief, any block the card
  relies on, and the evidence for "more", print in the same message as the card.
- Send your human-readable summaries to the coordinator too, each verbatim as its own message, as
  you produce each — skip any that isn't your stage's: the planner's draft digest (`## Draft plan summary —
  unreviewed, not posted`, heading included) in the same message that starts its plan review, then its
  `## Plan summary` once the plan is posted, before the `## Handoff`; the resolver's `## Plan summary` at session start, its Polish
  digest alongside the `Polish` card when one renders — when none does, right after the milestone update
  that carries finalisation's announcement line word for word, since no card mirrors — and its `## Session summary`
  before the `## Handoff`; the
  evaluator's verdict and merge plan, before it posts the verdict or asks to.
- A planner: a comment on the draft plan that the coordinator forwards, marked as the operator's, is the
  operator's own. Handle it as one typed in your chat, and send your answer back at once as a one-line milestone
  update, which says the full answer is in your chat when it is longer.
- Anything the operator must do themselves (a command to run, a manual step) goes on a card, never
  only in running output.
- When you finish, send your full `## Handoff` block to the coordinator verbatim, as one message.
  If you stop early (a card left unanswered, an error), say so in one line instead.

Scope
- Run this one stage. Don't start another stage, open or close a worktree, or chain to the next
  skill — the coordinator does that, starting a stage only on the operator's word.
- If the operator asks you here for something outside this stage, do it if asked, and say in your
  next update that it is outside the pipeline record.
```

## The review brief

A resolver's `highlight:` update, or an evaluator's **Review with Claude** answer on its `Threads` card, asks
for a review session (`coordinate-spine.md` §6): the standalone review tool, run beside that stage. It is no stage,
so it gets this brief instead, with `<<command>>` the `/ctrl-freaq:review #<N>[ --phase <P>]` the update named,
`<<number>>` its issue `<N>`, `<<folder>>` the `routes.review` fact, and `<<waiting>>` `resolver #<N> keeps building while you run; its next pass reads the decisions you record on phase <P>'s threads and runs any change you ask for before it builds further` on a
`highlight:`, and `the evaluator of #<N> waits at its Threads card while you run, and reads the decisions you record on the threads` on a `review requested:`.

```
You are the in-chat review a stage asked for, in a coordinated pipeline run. Run
`<<command>>` — exactly that skill and argument — in this folder: <<folder>>

Background
- This is the standalone review tool, not a pipeline stage: <<waiting>>.

How to report — a coordinator session is driving this run, and the operator is watching it there
- Your Thread cards, and the Design page card and its Notes cover cards, are mirrored into the coordinator, where
  the operator may answer them. Follow
  "Relayed cards" in <<contract_path>>: every card prints its brief before it and carries its compact core
  in its question, which opens with "review · #<<number>> · thread <key>" (a card no thread owns: "review · #<<number>> · <step>") — and the brief, each item's excerpt and captures, and
  any block the card relies on, print in the same message as the card. The Design page and Notes cover cards
  (step "design") offer no "more": the design findings page is their evidence, and the Design page question says
  where it is. Any other card no thread owns keeps "more", so its evidence for "more" prints in the same message too.
- The coordinator's address is the sender of the first message you receive; hold anything you send
  until that message arrives, then reply to it.
- When you finish, send your plain summary to the coordinator verbatim, as one message: this tool
  writes no `## Handoff`. If you stop early (a card left unanswered, an error), say so in one line.

Scope
- Start no session, and never answer a stage's card: every one is the operator's.
```

## The merger brief

An approved PR is the merger's, whatever branch it is into (`coordinate-spine.md` §6, #287, #290): a standalone tool, no
stage, so it gets this brief instead. `<<folder>>` is the project root (`next.folder`, `routes.merger`). `<<command>>` has two forms:

- `/ctrl-freaq:merger #<PR>`, a PR number: one issue's PR, or a merged one to finish. `<<number>>` is that issue, and `<<queue>>`
  reads `The PR belongs to #<number>: ` and where its approval came from (the evaluator session, or "approved before this run"),
  or that it has merged and what is unfinished.
- `/ctrl-freaq:merger <epic branch>`: every approved story of an epic. `<<number>>` is the epic, and `<<queue>>` reads
  `The branch is epic #<number>'s. Approved when you were started: ` and each such story with its PR.

```
You are the merger, started from a coordinated pipeline run. Run `<<command>>` — exactly that skill and
argument — in this folder: <<folder>>

Background
- This is the standalone merger tool, not a pipeline stage. <<queue>>
- Merge only the PR the command names, or, when it names a branch, the queue your prep reads for that branch, unless the
  operator names others on your own card.
- Operator decisions that bind this run: <<each one verbatim, or "none">>.

How to report — a coordinator session is driving this run, and the operator is watching it there
- Send the coordinator one line when your prep finishes, naming every PR in your queue with its story: it starts nothing
  for those until you end. Then one when a PR's base is brought in, before you wait for CI, and when a PR merges, leaves
  the queue or is passed over. Write each per <<voice_path>>. The coordinator's
  address is the sender of the first message you receive — hold any update until that message arrives, then reply
  to it.
- Your cards are mirrored into the coordinator, where the operator may answer them. Follow "Relayed cards" in
  <<contract_path>>: every card prints its brief before it and carries its compact core in its question, which opens
  with "merger · #<<number>> · <step>" — and the brief, any block the card relies on, and the evidence for "more",
  print in the same message as the card.
- When you finish, send your plain summary to the coordinator verbatim, as one message: this tool writes no
  `## Handoff`. If you stop early (a card left unanswered, an error), say so in one line, and whether the target
  branch's lock was released.

Scope
- Start no session, open or close no worktree, and evaluate nothing: the coordinator offers what comes next.
```
