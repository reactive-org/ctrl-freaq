# design spine — shared by fresh, revise and adopt

The conversation every mode runs after its opening. The mode differences here are **facts**
(`facts.record.present`, `facts.record.comment_id`, `facts.existing.adopted`) and whether this session writes
tracked files, never branches. The record's grammar, its fail-closed
`approved` rule and "one record per issue" are owned by
[`../../_shared/design-record.md`](../../_shared/design-record.md); this spine renders them at point of use.
All facts below come from prep (router §1); the scratch dir is `facts.scratch`.

## D1 — Grounding: the block and the ui-design docs

**The `ui-prototype` block.** With `facts.block.present`, read `facts.block.text`: it is the repo's own
prose on where a prototype lives, what it is built with, how to run it and how to capture each state, and
it is the only authority on those four. With no block, ask the operator in plain conversation (an open
question, not a card) how to prototype and how to capture for **this session**, and use their answer for
this session only; the handoff's `Why:` points at `/ctrl-freaq:setup` to record it as the block. Never
supply an answer of your own, and never fall back to one. **The fidelity level** (#241): `facts.fidelity.level` (`state-text` | `arrangement` | `capture`, [`../../_shared/design-record.md`](../../_shared/design-record.md) "The fidelity line") is how closely a build is later held to each capture, so capture each state to show what binds at it; with none (`null`: no block, or no readable `**Fidelity:**` line) never assume one — the handoff's `Why:` points at `/ctrl-freaq:setup` to record it, since every later design check holds until then.

**The `ui-design` docs.** Read each `facts.ui_design` entry whose `present` is true (a `kind: dir` entry's
`members`, by absolute path under `facts.workspace.path`) before proposing anything, at the authority the
repo declares:

- **`binding`** — a design that would conflict with it is never built past. Render a judgment card
  (`header: "Design doc"`) — it always renders, never collapsed into an announcement: both options are
  genuine, since only the operator can say whether the doc or the design should change. The doc's passage and
  the design point it conflicts with print in the same message, before the card, as its supporting block, which the question names: **Conform**
  (reshape the design to the doc and carry on; for an adopted prototype, `facts.existing.adopted`, iterate on
  it under D2 until it agrees — never record states that contradict the capture) / **End to update the doc** (post nothing, emit no handoff;
  the operator changes the doc through its own PR and re-runs the designer).
- **`informative`** — a divergence is announced in one line (`Did X because Y; say if you'd rather Z`).
- **None** (`facts.ui_design` is `[]`, or `DOC_CATALOGUE_ABSENT` in `facts.notices`) — say once that this
  session works from the operator's answers alone.

With `facts.existing.adopted` set, the spec that governs it (adopt.md) is read here, before anything is
adopted, so a `binding` conflict reaches the card above before approval.

## D2 — Where the prototype may live

`facts.workspace.seat` decides whether this session may write tracked files; the block's prose decides
where the prototype and its captures go. D2 decides on what this session **writes**, not on where a
prototype lives: read the block (or the operator's D1 answer) for whether the prototype this session builds
or edits, or the store its captures go to, is in tracked files:

- **`own-branch`** — a tracked prototype is written in `facts.workspace.path`, on this issue's own branch,
  and committed and pushed at D7. It is ordinary code the plan may keep or restructure.
- **`root`** and this session will write tracked files — a prototype it builds or edits in them, or captures
  it stores in a tracked store — the operator's checkout is never written. Render an
  operator-task card (`header: "Workspace"`) with this command printed in the same message:

  ```
  /ctrl-freaq:workspace-open <N> --design
  ```

  **Done** — end the session: post nothing and emit no handoff; the operator opens the issue's worktree and
  restarts the designer inside it, where `--design` routes the open, with or without a plan.
  **Elsewhere this time** — ask the operator for a location outside the repository for this session (for the
  prototype, the capture store, or both), and use it.
- **`root`** and it writes nothing tracked — a prototype and captures outside the repository, built where the
  block says, or a read-only adoption (`facts.existing.adopted`) whose captures are attached — proceed with no
  card. An iteration edit to an adopted prototype, or a capture into a tracked store, re-enters D2 before its
  first write.

Record the location you used, verbatim, for the record's `Prototype:` line (a branch and path, a URL, an
outside path — whatever the block names). An adoption names the existing file: read-only at `root`,
`` `<path>` — existing, read at `<branch>@<12-hex sha>` `` from `facts.existing.adopted` (`path`, `branch`,
`sha`, its first 12 hex digits); at `own-branch`, or once an iteration is committed and pushed,
`` `<path>` on `<branch>` ``, as a tracked prototype this session built. A read-only form is recorded only from a
`facts.existing.adopted` whose `modified` is false and `published` true; otherwise the recorded commit would not
hold what the operator approved, so say which and offer the two ways on: the operator commits and pushes the file
through their own flow and re-runs, or adopts it as an iteration (D2 applies before the first write).

## D3 — Build and run the prototype

From here through D6 — the prototype conversation, the states, the captures, every **Keep iterating**
note and the notes on D6's **Approve** answer — keep a list of each reusable UX convention the operator states, as
[`../../_shared/follow-up-filing.md`](../../_shared/follow-up-filing.md) "UX conventions" defines one, without
stopping to ask; D9 offers it.

Build the prototype and run it exactly as the block says, at the D2 location, then show the operator what it does. Make visuals look better: a
prototype built here gets a polished look, not a bare one, within what the block and the D1 docs say, since Opus 5.6 keeps visual work simple unless
asked for more. An adopted prototype (`facts.existing.adopted`) is run as the block says and edited only when the operator asks to iterate on it. This
is a conversation the operator drives: revise the prototype on every piece of pushback, as often as they push back, and re-run it each time. Ground
each proposal on the issue's `## Definition of done` and the D1 docs. Name the differences each revision makes, so the operator sees what moved.

## D4 — Agree the states

Propose the states a user can meet on every surface the prototype shows — **empty, loading and error are
proposed for every surface**, alongside the states the issue names. A proposed state drops only when the
operator says it cannot occur, and the drop is announced in one line. Each agreed state gets an id matching
`[a-z0-9][a-z0-9-]*` (unique in the record) and a one-line description of what the user sees and does in
it. Each proposed state an adopted prototype does not show is settled with the operator: added to the
prototype as an iteration (D2 applies) or dropped as one that cannot occur (announced). No state is recorded
without a capture. The record is the intent agreed before planning — each state line the agreement, its capture illustrating it to the declared fidelity (D1) — binding what users see and do (flows, states, copy, layout), never the prototype's code.

## D5 — Capture each state

Capture every agreed state as the block says:

- the block names a **store** for captures — store each one there and reference it by path, under D2's
  tracked-write rule (a store in tracked files only at `own-branch`);
- the block names **no store** — capture each to a file under `facts.scratch` and attach it to the record
  at D8;
- the block says **nothing** about capturing, or there is no block — ask the operator how to capture.

## D6 — Approval

Once **every** agreed state has a capture, show the operator the record as it will post, then ask (#279):

1. **Stage the record.** Write `<facts.scratch>/record.md` in D8's contract shape with `Approval: pending`. A
   revise stages from `facts.record.body_path`, the posted body with GitHub's attachment URLs, and changes only what
   the operator changed; a D6 after **Keep iterating** starts from the file as D6 last staged it, so unchanged states
   keep their posted captures. Run `${CLAUDE_PLUGIN_ROOT}/scripts/design_record.py check "<facts.scratch>/record.md"`
   and fix any finding in the staged body. The page below is built from this file and D8's first write posts it, so
   nothing edits it between the page and the card's answer: a change the operator asks for then goes back through
   **Keep iterating**. A prep re-run between this staging and D8's first write (a resumed session) overwrites or
   removes the file, so it sends the session back through D6, which restages and rebuilds the page before the card
   is answered.
2. **Build the page** from the staged record:

   ```bash
   ${CLAUDE_PLUGIN_ROOT}/scripts/design_record.py page "<facts.scratch>/record.md" --out-dir "<facts.scratch>/approval" \
     --root "<facts.workspace.path>" --issue <N> [--repo <owner/repo> --comment-id <facts.record.comment_id>]
   ```

   Pass the `--repo <owner/repo> --comment-id <facts.record.comment_id>` pair whenever `facts.record.present` is
   true (a revise, and revise's `pending` path), so a capture already posted as an attachment is read from the signed
   image a private repo serves only through the posted comment; omit it on a fresh or adopt run. The script writes
   one page with a section per state, and the images beside it, from a template kept in this repo: never write or
   edit the page yourself. A state whose capture the page cannot show (`shown: false`) keeps its section, with a line
   saying why (its `reason`).
3. **Open the page** once: `file://<path>` with the host's browser pane tool when the session has one, then print
   the path with one line saying to open it in their own browser if the captures do not show; with no such tool,
   or when the call fails or is refused, print the path and go on. A non-zero exit or `path: null` is one line
   saying the page could not be built, with its reason (stderr's on a non-zero exit, which emits no envelope; the
   `DESIGN_APPROVAL_PAGE_UNWRITTEN` notice's on `path: null`): a page that cannot be built never blocks the approval.
4. **Ask.** Print the state list — each id, its description and its capture — in the same message as the consent card (`header: "Approve"`), before it, as its supporting block, which the question names. The question also names
   the page in one line, `The approval page is open in the browser pane.` or, when it was not opened,
   `The approval page is at <path>.` (no such line when no page was built): **Approve** / **Keep iterating** (back
   to D3 with the operator's notes; the next D6 restages the record and rebuilds the page over the same
   `--out-dir` before the card is asked again).

Nothing posts before **Approve**. An operator who stops before answering it gets no
record and no handoff: print one line naming where the prototype is, and that re-running
`/ctrl-freaq:designer #<N>` picks it up.

## D7 — Commit and push a tracked prototype

When this session wrote tracked files — a prototype it built or iterated, or captures written to a tracked
store, which D2 allows only at `own-branch` — commit only those files — the pathspec keeps anything else already staged out of the commit — and push
the branch, before any record posts. The commit never carries the ui-design doc or the doc catalogue: a
convention the operator stated reaches them only through D9's follow-up and its own PR.

```bash
git -C "<facts.workspace.path>" add -- <prototype and capture files>
git -C "<facts.workspace.path>" commit -m "Prototype the interface for #<N>" -- <prototype and capture files>
git -C "<facts.workspace.path>" push -u origin "<facts.workspace.branch>"
```

A read-only adoption wrote nothing tracked, so it skips this step. `Prototype:` then names the branch and
the path. A local-only commit is never enough: the prototype would
live in one worktree, and `workspace-close` would refuse to remove it.

## D8 — Stage, check and persist the record

D8's first write takes the record D6 staged at `<facts.scratch>/record.md` — the body the operator approved on the
page, not one staged again here (the attach branch's restages after that first post stay as written below). Its
shape, marker first, is the contract's:

```
<!-- ux-design:v1 -->
**Design record** — #<N> <title> — recorded <ISO-8601 UTC>

Prototype: <the D2 location, verbatim>

## States
- `<state-id>` — <what the user sees and does> — capture: <reference>

Approval: <pending | approved YYYY-MM-DD>
```

A capture stored where the block says is referenced by its path. A capture to attach is staged as
`capture: ![<state-id>](<abs path>)` — the absolute path of the scratch file, which `gh_persist.py` rewrites
to the attachment URL. Run the check before **every** write, and fix any finding in the staged body before
writing (a record posts as approved only when `approved` is `true`):

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/design_record.py check "<facts.scratch>/record.md"
```

**The write order.** `Approval: approved` is only ever written by a write that carries no `--attach`, so an
approved record never holds a capture path that did not upload (`--attach` can land partly). Every stop below
ends before D9, so its stop line also lists the conventions noted in D3–D6 as not offered: the operator states
them again in the re-run, which offers them at its own D9.

- **Captures to attach.** Take the record as D6 staged it, with `Approval: pending`, check, and post it with one `--attach`
  per capture, adding `--delete-marker-id <facts.record.comment_id>` when a record exists (post before
  delete, so the issue is never without one):

  ```bash
  ${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py comment <owner/repo> issue <N> "<facts.scratch>/record.md" \
    --attach "<abs capture path>#<state-id>" [--delete-marker-id <facts.record.comment_id>]
  ```

  `ATTACH_UNSUPPORTED:` on stderr (exit 1: this gh cannot attach, and nothing was written) → stop: never
  restage the record without its captures. Tell the operator attaching needs gh ≥ 2.99, or a capture store
  in the block, and end with no handoff; the record stays as it was, and a re-run picks the session up.

  On an `ATTACH_PARTIAL` notice, re-run prep, restage from `facts.record.body_path` (the just-posted record),
  point the failed captures back at their absolute paths, check, and post again with those `--attach` flags
  and `--delete-marker-id <facts.record.comment_id>` — the just-posted record's id, so two records never
  stand. Once a post lands with no `ATTACH_PARTIAL`, re-run prep, restage from `facts.record.body_path` (the
  body carrying GitHub's attachment URLs — never the local file). Every attached capture must now read as
  an attachment URL: one that still names a local absolute path did not upload, so it goes back through the
  `ATTACH_PARTIAL` re-post above, never into an approved record (`check` reads only that a reference is
  present). A capture that has failed to upload twice stops the write: no approving write, one line naming
  each such state, and no handoff — the record stays `pending`, and a re-run goes back to D6. Then set
  `Approval: approved <YYYY-MM-DD>`, check, and write it in place:

  ```bash
  ${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py edit-comment <owner/repo> <facts.record.comment_id> \
    "<facts.scratch>/record.md"
  ```

- **No capture to attach** (every capture stored where the block says, or a revise that keeps the posted
  ones). Set `Approval: approved <YYYY-MM-DD>` on the record D6 staged, check, and write it once —
  `comment … issue <N>` with no record, `edit-comment <facts.record.comment_id>` on a revise. A revise stages from
  `facts.record.body_path` at D6, the posted body with GitHub's attachment URLs, and changes only what the operator
  changed: a record rebuilt from local copies would write local capture paths over those URLs. A capture that
  names a local absolute path is a capture to attach, so the record takes the branch above.

Each prep re-run derives the next write's input and verifies nothing. A session that ends between the
pending post and the approving write leaves a `pending` record; the next run reads it as `revise` and goes
straight to D6. On a revise of an **approved** record through the attach branch, the pending post replaces
it, so until the approving write lands the issue's record is `pending`, not approved: the write order keeps
a record on the issue, never an approved one in that window. A `--delete-marker-id` whose delete fails still
succeeds with a `WARN:` notice that a stale duplicate may remain; say so to the operator, and the next prep
reports the two records as `MARKER_AMBIGUOUS`.

## D9 — Conventions

Runs once, after D8's approving write, and only when the D3–D6 list is non-empty — a session that ends
without **Approve** files nothing. Print the list, each convention as worded for its item with the target
doc (the first `facts.ui_design` entry, or none declared), in the same message as the consent card
(`header: "Convention"`), before it, as its supporting block, and render the card per [`../../_shared/follow-up-filing.md`](../../_shared/follow-up-filing.md)
"UX conventions": **File as follow-up** / **Don't file**. On **File as follow-up**, file the approved
conventions per that file — one group, split at five, spawned as one batch — with the issue (and
`facts.epic` when set) as the parent reference, and print one line per filed URL. On **Don't file**, one line
saying none was filed. A filing error is reported in one line and ends nothing: the record stands and the
handoff follows.

## D10 — Handoff

Router §4: read [`../references/handoff-renderings.md`](../references/handoff-renderings.md) and copy the
matching shape — `Story:` + `Epic:` when `facts.epic` is set, `Issue:` otherwise, with the no-block
variant's `/ctrl-freaq:setup` pointer when D1 ran without a block. The `Why:` names the record's URL.
