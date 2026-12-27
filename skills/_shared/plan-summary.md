# Plan summary — shared reference

The **`## Plan summary`** block is the human-readable digest of an implementation plan, written for the
operator rather than for a parser. Two skills render it from this one contract:

- the **planner**, on every clean exit where **this session posted or refreshed a plan** — immediately
  before its `## Handoff`, closing with the invitation below. It also renders a labelled variant, the
  **draft digest**, as a plan's first review pass starts ("The draft digest (planner only)");
- the **resolver**, at session start, before any work begins — focused on the part of the plan this run
  serves, and with no invitation.

It is a *rendering of the plan comment*, never a second plan, and it is **never part of `## Handoff`**
(see [`handoff-format.md`](handoff-format.md) — that schema, its fields, its ordering, and its
closed-set vocabulary are untouched by this block). The skill's main loop authors it: no script writes
it, and no judgment sub-agent emits it. Written per [`voice.md`](voice.md) (read it first if it is not
already in context).

## Block schema

Bold-labelled sections, in this fixed order. Each maps onto a heading of the implementation-plan schema
([`../planner/references/plan-schema.md`](../planner/references/plan-schema.md)), so the summary
compresses what the plan already says and adds nothing:

```
## Plan summary

**Approach:** <2–4 sentences: what gets built and why this shape>

**Since the draft:**                      (planner only, when this session showed a draft)
- <what moved> — <why: the review, or your comment>

**What changed:**                         (planner revise mode only)
- <what moved> — <why it moved>

**Architecture decisions:**
- <decision> — <why> [<attribution, when the plan carries one>]

**Seams & integration points:**
- <boundary this plan defines or consumes> — <what is pinned, and what is deliberately not>

**Phases:**                               (omit when single-phase)
1. <title> — <one line>
2. <title> — <one line>

**Watch for:**
- <the invariant, trap, or unresolved question the reader most needs>
```

Sources, and what each section owes:

| Section | Source | Obligation |
|---|---|---|
| `**Approach:**` | `## Approach` | 2–4 sentences: what gets built and why this shape |
| `**Since the draft:**` | `plan-draft-<N>.md` against `plan-posted-<N>.md` ([`../planner/references/draft-digest.md`](../planner/references/draft-digest.md) §4) | planner's final summary only, whenever this session showed a draft of a plan it posted: never in the resolver's summary, the draft digest or the revise confirm. What moved since the draft the operator read, and whether the review or their comment moved it, at most 5 bullets — or the one line `Nothing of substance changed since the draft you saw.` In a composite epic-and-story session one section covers both drafts, each bullet naming its plan |
| `**What changed:**` | the revise reconciliation the planner already computed; with no confirm, the prior plan against the posted one | what moved and **why**; carried from the revise confirm, never re-derived, where one rendered. Covers every story or phase added or retired, every decision added, reversed or dropped, and every new deviation; an untouched section gets no bullet. At most 6 bullets — changes of one kind share a bullet. The planner renders this same block first at its revise confirm, before the plan posts (`../planner/references/revise-reconciliation.md`, "What the confirm shows") — the operator approves the change list, not a classification. The draft digest shows a **preview** of it, the draft against the posted plan; the confirm computes its own against the final verified plan, and the final summary carries the confirm's, never the preview. A revise with no confirm (`story-jit.md` when it reconciles no shipped phases) computes the block once for the final summary, the prior plan (`facts.plan.body_path`) against the posted plan, never reusing the preview |
| `**Architecture decisions:**` | `## Architecture decisions` | at most 5 bullets. Carry a `[user decision <date>]` or `DEVIATION (agreed <date>)` attribution whenever the plan's entry has one — a decision the operator made, or one that departs from a project doc, is exactly what they are re-reading for |
| `**Seams & integration points:**` | the boundary bullets in `## Architecture decisions`, the layer/module assignments in `## Changes (file-level)`, `## Epic contract` (a story), `## Story contracts` + `## Integration strategy` (an epic) | at most 5 bullets. A seam whose body was deliberately cut keeps the cut visible — "signature pinned; body deferred to #M" |
| `**Phases:**` | `## Phases` | one line per phase, in plan order; a phase whose `checkpoint` is `highlight` (or the legacy `pause`, or absent on a non-last `code-shipping` phase) ends its line `· highlighted (<category>)` — or `· highlighted` when it names no category or has no key (#219, #257) — which parts of the change set the resolver will point out for review, with a thread that gates the merge, while it keeps building, and why, which the operator reads at the end of the planner session, before the handoff, not after |
| `**Watch for:**` | `## Risks & watchpoints` + `## Open questions` | at most 3 bullets. A `recorded-blocked` open question always renders — it is in-scope work the plan could not specify |

Which altitude a plan is at changes only the **source** the seams section reads, never the block's
shape: one rendering, no per-type branch.

## Rules

- **Concise.** The whole block reads in well under a screen. It earns its place by being shorter than
  the plan; a digest as long as its source is not a digest.
- **Omit, never pad.** A section with nothing to say is dropped — the same rule the plan schema states
  for its own headings. One exception: `**Since the draft:**` always renders after a shown draft, its fixed
  "nothing" line included, because silence would leave the reader unsure whether to re-read.
- **Compress, never extend.** The summary introduces no decision, seam, or phase the plan does not
  carry, and it never resolves something the plan left open. Where the plan hedged, the summary says
  the plan hedged.
- **Contract tokens survive compression.** Issue and PR numbers, `#<N>` references, symbol and file
  names, and the open-question treatment vocabulary (`planned-around` / `recorded-blocked` /
  `provisional-default`) are quoted as the plan spells them.

## The `focus` parameter

The one value that varies between callers — which is why there is one rendering and no branch:

- **planner** — no focus: the whole plan, at the altitude it was authored.
- **resolver, code-shipping routes** — the phase this session will ship. Every phase still renders in
  `**Phases:**`; the current one is marked and expands to its `closes-dod`, `deliverable`, and
  `depends-on` values. The other sections narrow to what bears on that phase, with anything a later
  phase owns named in one line rather than dropped.
- **resolver, epic-as-target** — the integration state: the story set with what each delivers, and
  `## Integration strategy`. An epic plan carries no `## Phases`, so that section is omitted.

## The draft digest (planner only)

What the planner shows as the first review pass on a plan starts: the summary's sections, sourced from the
draft, under a heading and a label that say it is neither reviewed nor posted. `<N>` and `<title>` are the
planned issue's.

```
## Draft plan summary — unreviewed, not posted

**Draft plan for #<N> — <title>.** The plan review is running on this draft now and can still change it. This version is not on the issue.

<the Plan summary sections, in their fixed order>

**Full draft:** [<absolute path>](<absolute path>) — or ask here for any part of it.

<closing line>
```

- **The heading is never `## Plan summary`.** The label sits in the heading and the first line both, so it
  survives a truncated preview and the coordinator's relay.
- **The sections** follow the source table, its caps and "Omit, never pad", read from the draft. On a revise
  that includes `**What changed:**`, as a preview. The full plan is never printed; `**Full draft:**` links the
  snapshot.
- **The closing line** is `Ask a question or ask for a change while the review runs. With no reply, the plan posts once the review passes.`
  Where the operator confirms before the post (`revise.md`, `story-jit.md` when it reconciles shipped phases, or
  any route once they said "don't post yet"), its second sentence is
  `With no reply, the review finishes and you confirm before anything posts.` It is a statement, never a question
  the session then waits on. The invitation does not render here: its third point, that a change means a re-run,
  is not true yet.
- **Once per plan drafted**, never again on a later pass. When it is shown, what a comment on it does and the
  review pass a change owes are [`../planner/references/draft-digest.md`](../planner/references/draft-digest.md)'s.

## The invitation (planner only)

The block closes with a short prose offer to walk through the plan. Prose, not `AskUserQuestion` — this
is not a gate, and [`asking-the-user.md`](asking-the-user.md) reserves the card for a decision with
named options. It says three things:

1. any part of the plan can be explored or questioned now;
2. answers come from the plan and the grounding already in hand;
3. a **change** to the plan means re-running `/ctrl-freaq:planner #<N>`, which re-enters in revise
   mode because the plan is present.

**Discussion after the handoff is read-only.** From the plan's post on, a change means a re-run; before it, a
comment on the draft digest is handled per `draft-digest.md` §2. After the handoff, answer from what is in hand; perform no GitHub write, no
re-draft, and no reviewer re-run — not even to correct something the discussion surfaced. This is the
load-bearing half of the offer, because nothing else prevents it: the in-place plan-comment update op is
already named in the planner's own playbooks, and its "only write surface is the plan comment" invariant
*permits* the write. A posted plan is reviewer-verified at a recorded ref; an in-session edit would
replace it with an unverified one and leave the footer's ref and the review-pass count both lying. When
the operator wants a change, name the re-run command and stop there.
