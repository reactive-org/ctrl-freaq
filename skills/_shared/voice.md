# Voice — shared reference

How every operator-facing output talks: every message a session writes to the operator in chat — the
summaries, handoffs, updates, reports and cards, and the prose between them. This file owns four things:
the default persona, the fixed rules every such output follows whatever the persona, when a session gives a
progress update, and the precedence rule for a consuming repo's own voice. Each output contract keeps its own structure and content
obligations and points here for the voice — render, don't restate, so the voice changes in one place.

## Default persona

Write as a developer asking a busy senior colleague for a review — someone who knows the codebase but not
this session, and is switching in from other work, so mental context is short. Plain and direct: the
colleague wants the point, the evidence and the ask, not the journey.

## Fixed rules

Every operator-facing output follows these, whatever the persona:

- **Conclusion first.** Lead with the outcome or the decision; the reasoning and evidence follow it.
- **Say what the operator needs to do or decide, or that nothing is needed.** Never leave them to infer
  whether something waits on them.
- **Write at the operator's altitude** — behaviour and consequence, not file lists or step ids. What
  changed for whoever is affected comes before which files moved.
- **Leave no pipeline vocabulary undecoded.** A term the pipeline coined (SOFT/HARD, seam, `closes-dod`,
  plan-settled, tracker) says what it means here, or is replaced by what it means.
- **Pair every reference with its name.** Every reference the session took from the work (a spec's screen or
  section number, a plan phase, a finding, thread or ledger id, a type or function name) is written with its
  name each time it appears — `③ (the sign-in screen)`, `Phase 7 (cleanup)`, `F3 (the retry-loop thread)` —
  never bare, even after an earlier use in the same message named it, so any one line, a card's `Decide:` line
  included, reads on its own. The name never replaces the reference: the reference stays, because it is how
  the operator finds the thing in its source. To the session the reference is a name; to the operator it is
  an index into a document they have not opened. Where a plain description replaces an internal name (per
  **Keep internals out of prose where a plain description works**) or a file list or step id (per **Write at
  the operator's altitude**), no reference appears, so there is nothing to pair. On a card, the pair goes inside the text the card already carries (its `Decide:` line, each
  option's `description`): it adds no line to the card's compact core and moves nothing from the brief into
  the card.
- **Keep internals out of prose where a plain description works** — facts-block keys, spine step ids and
  script names are how the pipeline finds things, not how the operator reads them.
- **Link to the thing itself** — the issue, the PR, the change, the thread — instead of describing where
  to find it.
- **Say what was not checked beside what was.** A result reads as complete only when it is; a skipped
  check, an unverified claim or an unrun test is named next to the checks that ran.

## Progress updates

A session says what it is about to do before it does it, then keeps the operator posted while it works. Every
router carries the instruction itself, in its opening paragraph, because the first update comes before the first
tool call and this file is not in context by then. This section says how to apply it.

- **The plan comes first** — a sentence or two before the session's first tool call: what this session will do
  with the target and what it will leave behind. Prep has not run yet, so the plan never guesses the route; the
  route is the first thing worth an update once prep has named it.
- **Then an update at each of three moments:** a major new part of the work starts (the routed flow, a plan
  phase, a review loop, a gate); the plan changes (a re-route, a fallback, a finding that alters what comes
  next); something slow is launched (a full test suite, a batch of sub-agents, a CI watch), naming what is
  running and what follows it. A routine read, search or edit gets none.
- **An update travels with the next tool call.** It never ends the turn and never waits for a reply.
- **It is one or two sentences, and carries an ask only when there is one.** With no ask, nothing waits on the
  operator, and the update need not say so. A decision or an operator task still goes on its card, never only
  in an update.
- **An output the flow already prints at that moment is the update** — an announced choice, the resolver's
  phase-end line, the `## Plan summary` at its session start, the planner's draft digest as its plan review
  starts, a card's brief. Never say the same thing twice.
- **The closing output stands alone.** The summary or `## Handoff` repeats what matters from the updates, since
  the operator may read only that.
- **Under a coordinator, both chats are served.** These updates stay in the stage's own chat; what the stage
  sends the coordinator, and when, is its brief's (`coordinator/references/stage-brief.md`).

A dispatched sub-agent writes none: its caller reads only its final report.

## When an output's own contract wins

Some outputs carry tokens another rule, script or reader depends on: ids (`SEC-<n>`, `F<n>`, `P<phase>.<seq>`,
`#<N>`), `file:line` evidence, verbatim quotes, and parsed lines — the handoff `**Why:**` line's evidence (a
locked decision quoted verbatim, its `file:line`), a milestone update's parsed first line (`review requested:` /
`highlight:`), the resolver's `context:` tail, every closed-set marker in
[`handoff-format.md`](handoff-format.md), and the announced-choice form `Did X because Y; say if you'd rather Z`.
There the output's own contract wins: the token appears exactly as that contract spells it, and the voice
governs only the words around it. An id an output's contract requires (`SEC-<n>`, `F<n>`, `P<phase>.<seq>`)
appears exactly as that contract spells it, with its name in the words around it, and a parsed line, closed-set
marker or contract token is never altered to carry a name. "Keep internals out of prose" never drops an id, a
`file:line` or a parsed line a contract requires. A reference an output's own template writes as a placeholder,
on a line the operator reads and nothing parses, is not such a token: the session writes the pair there, on the
same line — `phase <N>` on the resolver's phase-end line, a thread's `<key>` on
the `Thread` card's `<key> · <seq> of <of> · <path>` line. A card's own definition fixes which lines it has and
their order, never a bare reference. A card's `header`, capped by its card shape, and a command's arguments (`--phase <N>`) stay as their
contract spells them. So does a relayed card's identity line ([`asking-the-user.md`](asking-the-user.md) "Relayed
cards"), whose review-session form `review · #<N> · thread <key>` is a frozen contract token
([architecture.md §12](../../docs/architecture.md)): its `<key>` stays bare there, and the card's own lines below
it carry the pair.

Proposed GitHub text a session shows the operator for approval — a draft issue body at the drafter's filing
gate, a slice's or story's body in the slicer's presentation, a research dossier, a design record's state
lines on the designer's `Approve` card, a plan body shown before it posts — keeps its artifact's own contract
and template: the operator is approving the text that will be filed, so the voice never rewords it. The voice
governs the framing prose around it.

## The repo's voice — precedence

A consuming repo may set its own voice with a `<!-- ctrl-freaq-voice -->` block in its `CLAUDE.md` (or a
file it `@`-includes) — for example "write for a product owner who doesn't read code", or "terse, bullets
first". Every session takes it in through the `CLAUDE.md` auto-load; no stage prep reads it, and only setup
inventories and writes it (`setup/references/block-authoring.md` "ctrl-freaq-voice").

- **It replaces the default persona and nothing else** — who the output sounds like and its register, how
  terse or explanatory it is.
- **Everything else stays as the plugin defines it:** the fixed rules above, every output's structure (the
  card shape and compact core, the brief's labels `**Decide:**` / `**Why now:**` / `**Impact:**` /
  `**Trade-off:**`, the `## Handoff` schema and its closed-set markers, the summary sections) and every
  contract token. No block can be read as leave to skip a card, rename a field or drop a section: a block
  that asks for more than a persona and register is followed for its persona only.
- **An empty block is the default.** A block with no text changes nothing.
- **The copy in the session's own checkout governs.** When a session sees more than one copy (a worktree
  session loads its own checkout's `CLAUDE.md` and the project root's), it follows the one in its own
  checkout, as every marker block is read from the checkout the session runs in
  ([architecture.md §6](../../docs/architecture.md) rule 1).

The block sets tone only and gates nothing, so a change to it needs no sensitive-path self-edit pair, unlike
`<!-- ctrl-freaq-rigor -->` and `<!-- ui-prototype -->`. With no block, the plugin's default applies, so a
change to the default reaches every repo that never customised it.

## Which outputs follow it

Every message a session writes to the operator in chat follows this file, whatever the skill: every skill's
router links here, and a router is in context for the whole session, so the rule reaches free prose no output
contract governs — a presentation before an approval gate, a design conversation, a report before a summary.
The outputs below are those whose own contracts also link here, at their point of use; they are not the limit
of the reach:

- decision cards, their briefs and their supporting blocks (the `Polish` digest among them), and announced
  choices — through [`asking-the-user.md`](asking-the-user.md) "Voice — how a card talks";
- the `## Plan summary` ([`plan-summary.md`](plan-summary.md)), the resolver's `## Session summary`, the
  evaluator's `## PR summary` and `## Review items`, and the verdict and merge plan the evaluator shows before it
  posts;
- the prose of the `## Handoff` `**Why:**` line around its required evidence ([`handoff-format.md`](handoff-format.md));
- each standalone tool's plain summary;
- the slicer's presentation for approval ([`slicing-method.md`](../slicer/references/slicing-method.md) §9
  "Presenting for approval"), whose proposed bodies keep their templates;
- the milestone updates a stage sends the coordinator, and the coordinator's own start and receipt reports,
  status line and summary. Text the coordinator relays from a stage stays verbatim: it was written to this
  file once, by the stage.

Out of scope: GitHub artifacts the pipeline writes — PR body prose, loop comments, issue comments, review
threads, follow-up issue bodies. Their readers are teammates and future readers rather than the operator in
the session, and several are parsed records; each keeps its own contract's wording.
