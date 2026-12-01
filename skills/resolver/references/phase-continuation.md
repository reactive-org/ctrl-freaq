# Phase continuation — the checkpoint after a non-final phase ships

Read at the spine's "Return to the routed playbook" when a phase has shipped and an unshipped phase
remains (S5.2 pushed it, S6 projected it, S7 filed its follow-ups). §2 is read earlier, at S5.2, which
decides the checkpoint and records it before the loop comment posts. It decides whether this session
ships the next phase too or ends with a session summary and the non-final handoff. This **phase checkpoint** is not
[`follow-up-tracking.md`](follow-up-tracking.md)'s end-of-loop checkpoint: that `file-at-checkpoint`
batch ran at S7, minutes earlier, and is never a reason to pause.

**The rule this file serves:** a continuation is a new **pass** through the spine — a fresh
continue-mode run in everything but the conversation. Each phase gets its own prep, push, tracker tick,
DoD projection, cold read, and loop comment, seeded from GitHub exactly as a new session's would be — so
the evaluator, the tracker, and a later session cannot tell which phases shared a session. Wherever the
spine or its references scope a rule to "this run" or "one run", it means this pass. The `## Handoff`
ends the **session** (SKILL.md §4), never a pass: a pass that continues emits none, except that a review
(§4) prints one before its card, and that one stands unless the session continues.

Two questions meet here and stay apart. **Review** is whether a human must look at the shipped phase before
the next one builds on it (§2's triggers, §4's card). **Session length** is whether this session has room
for another phase, a rule the resolver applies to its own context usage (§4.2) and never asks about.

## 1. Hard stops — no card, the existing handoff

The next phase is the first unticked row of the `## Phase tracker` S6 just wrote whose `depends-on` is
satisfied — never selected by title.

- The next phase is `operator` / `decision-only` — mid-plan, or trailing the last code phase → the
  operator-phase handoff. The resolver cannot run it, and the PR stays draft: the ready flip waits for
  every phase to be ticked (the spine's "Return to the routed playbook").
- The run is exiting on a re-route, or is a revision run → that run's own handoff; there is nothing to
  chain. A re-route after this pass's phase shipped still owes the review §2 finds: §2 records it as a
  **re-route** end, and §2.2 posts it and §4 reports it before that handoff, because the session that shipped the
  phase is the only one that raises its review (§4.5).

Only a shipped **last planned** phase skips this file — nothing remains, and the spine's ready flip and
forward handoff own it.

## 2. Review, continue or end

Decide **continue**, **review** or **end** at S5.2, after the push and its `end` usage reading (§4.2) and before
the loop comment posts, and record it there as the pass's `Checkpoint:` line (§2.1):

- `end` when the session ends here whatever the answer: it holds `--pause` (SKILL.md §1), the operator
  asked to stop after every phase; the pass is leaving on a terminating answer (**Re-plan**,
  **Restructure**, **Abort**, **Abort loop**), so its routed playbook's handoff follows; a **re-route** end —
  S5.1 exited by settle, `budget` or **Accept current**, so the phase shipped, and an answer this session already
  gave sends the plan or the issue back before the next phase (an `Audit` override whose reason lets this phase
  ship and re-routes to the planner before the next, as on PR #256), so the routed playbook's re-route handoff
  follows; the next
  unshipped phase in `facts.phases` (by `depends-on`) is `operator` / `decision-only`, §1's hard stop; or
  **`context`** — the `end` reading's band is `finish` or `wrap`, or its `projection_crosses_wrap` is true:
  the session has no room for another phase (§4.2).
- Otherwise **review** when **any** of these holds — a **trigger**, each meaning a human should review this
  phase before the next phase builds on it:
  - the shipped phase's `checkpoint` (`facts.phases`) is not `continue`: `pause`, or `null` (absent: a
    plan authored before the key, or a phase the planner left unmarked). A `pause` names its pause
    category in `facts.phases[].checkpoint_category` (#219; `null` on a bare `pause`, a plan authored before
    the category), which the record names (§2.1);
  - a **warning sign** fired during this phase's pass:
    - a gate card rendered — `Audit`, `Doc conflict`, `Tracker`, `Tests red`, `Review loop`,
      `Settled item`, `Decision`, `Loop stall` (the emergency ceiling included) — whatever the continuing
      answer was;
    - this pass wrote an override or failure record to the PR body — `## Audit override`,
      `## Plan override`, `## Known failures`, an `Accept current` override, a `## Tracker reconciliation`
      note;
    - this pass exited `budget`, or left a defect open unfixed (`resolve-spine.md` S5.1 "Limit"), which the PR body
      names as it names an `Accept current` override;
  - the shipped diff raised its review level: S5.2's `blast_radius.py assess` call
    ([`review-level.md`](review-level.md) §5) reports `raised` (a declared sensitive path, a failed
    sensitive read, or the blast-radius judgment's `raise`, in what this phase shipped; a file outside the plan is
    recorded, never a raise, #218). This is a trigger per the pass's `steps.pause_signals`: at `all` (the `full`
    value) it is; at `checkpoint-and-warning` it is not, and only the `checkpoint` and warning-sign triggers pause the
    phase. Below `full` a raise means the pass is on `full` rules (a sensitive path, or a failed sensitive read), so a
    pass §5 switched to `full` rules reads `full`'s value.
- Otherwise `continue`.

An `end` of these four kinds — `--pause`, `context`, the no-usage path, or a **re-route** end — still owes the
review when one of the **review** value's triggers also held. A terminating answer's `end` never owes it: the phase it leaves never
settled, so the pass that finishes the phase reviews it when it ships.

**The build-check phase** (#206). When the shipped phase is `facts.design.check_phase` and it is not the final
pass, and the pass owes the review (a **review** value, or an `end` that still owes it), run the design check
([`../../_shared/design-check.md`](../../_shared/design-check.md)) at the pushed head before the pause review (§2.2),
whose `pause` call carries its four inputs; its comparison receives the declared level (`facts.design.fidelity.level`)
and the block's text verbatim (design-check step 3, #241). Then run design-check steps 3.1 and 3.2 (#241): `explain`
with `--pr-body` the body this S5.2 posted (the file the `pause` call passes, whose `## Design departures` S5.2 just
wrote), `--plan "<facts.distiller_bundle.plan_marker_path>"` (omitted when it is `null`) and `--trusted
<facts.design_departures.trusted>` — `true` on a fresh first phase pass, since this session's own `create-pr` opened
the PR — then, unless its envelope's `files.classification` is set (nothing to classify), the departure classification over the two
files it staged; the `pause` call then carries the two classification inputs too. The check keys on `facts.design.check_phase` — the plan's
`- Build check: phase <N>` line — never on `checkpoint_category`: a build-check phase can name an earlier category
than `experience`. Its comparison adds no trigger of its own: the plan pauses that phase (`pause · experience`, or
an earlier category), and a plan whose build-check phase says `continue` was the reviewer's BLOCKER. The Review
card's brief (§4 step 2) lists each recorded state's result — `match`, or `differs` with each difference marked
**explained** (naming the explanations that cover it, on the summary) or **unexplained** (on the state's design thread
or group) — with its two capture paths (`<facts.scratch>/design-record/<state-id>.<ext>` and
`<facts.scratch>/design-build/<state-id>.<ext>`). Read each class from the `pause` payload, never from
`design-classification.md`, since the script's coverage rule can overrule the classifier: a summary's
`design.covers` (explained, with `by`), a design thread's or group's `design.differences` (unexplained); a difference
no `new` entry lists is either in `unanchored_design` (name it so) or on a thread `matched` names (the summary's
`design-departure:` keys, or the state's `design:` key), so name that thread.
**When it cannot compare**, no design input is passed and nothing else in the pass changes: `facts.design.check`
`none` runs nothing and says nothing; `hold`, no `<!-- ui-prototype -->` block (`facts.design.block.present: false`
from this pass's full prep), a block with no readable fidelity level (`facts.design.fidelity.level` null — its
`**Fidelity:**` line missing, or malformed with `findings`; there is no default level, #241) or a failed step (a `DESIGN_CAPTURE_UNAVAILABLE` notice, a capture that failed —
`design-check.md` step 2: the tooling, not a state the build does not reach — an unread verdict) is named, with its route, in the pause review's body and the Review card's
brief — `/ctrl-freaq:planner #<issue>` for `revised` (and for a `current` hold whose `check_phase` is `null`, below),
`/ctrl-freaq:designer #<issue>` for `unapproved` / `missing` (whatever its `check_phase`), `/ctrl-freaq:setup` for no block or no level (naming a missing line or the malformed line's findings). None adds a stop:
continuing stays the operator's **Reviewed, continue**. The final pass of a last (or only) build-check phase is §2.2's
design-only exception. A `hold` whose `facts.design.check_phase` is `null` (with a `current` citation, the plan's
`Build check:` line names no phase that ships code; a `## Phases` this prep cannot parse stops earlier,
`PHASES_MALFORMED`) matches no phase: the final pass names it, by §2.2's design-only review, with its route — `/ctrl-freaq:planner
#<issue>` for `current` or `revised`, the designer for `unapproved` / `missing`.

On the **no-usage path** (§4.2: the host has no usage tool, or its reading carries no auto-compact point,
band `unknown`) there is no `context` end and no card: a trigger is `end` with the review printed (§4's
shape, the review-required line, the summary and the handoff), and `continue` continues.

Signals only add reviews: each turns `continue` into a review, and nothing in this list turns a review into
`continue`. Only the operator's **Reviewed, continue** answer on the Review card does, and only while the
context rule leaves room (§4). The context rule only ends a session earlier — it never turns a review into
`continue`. The planner's key and the operator's flag are the floor, and "this phase was routine" is a
judgment about your own work. Not warning signs: the S7 follow-up confirmation, settled findings (Plan-settled,
Deferred-by-plan, Refuted), and cold-read findings the loop fixed. S6 and S7 run after this decision and
raise no card that is a warning sign, so deciding at S5.2 loses nothing.

### 2.1 The record

Stage, immediately before the pass's `Review runs:` line, on a **non-final** pass (and on any pass leaving
on a terminating answer, which records `end`):

```
Checkpoint: phase <N> · <continue|review|end> — <why>
```

`<why>` names each trigger: the plan's checkpoint trigger, in one of three forms — `checkpoint pause · <category>`
(`checkpoint_category` set), `checkpoint pause (no category)` (a bare `pause`, a plan authored before #219) or
`no checkpoint key` (the key absent) — each warning sign (the card's header, the record's
heading, `budget` for that exit, or `left open: <R ids>` for a defect the pass left open), and the S5.2 call's `why` when it raised. `end` names which ending: `--pause` (with `; review required: <trigger>` when a trigger also held,
so the record shows the pause review §2.2 posted), the terminating answer, a re-route end as `re-route to
<the planner|the drafter> (<the answer that sent it>)` (with `; review required: <trigger>` when a trigger also held), §1's operator-phase hard stop, `context` (with the reading's share, and `; review required:
<trigger>` when a trigger also held), or the no-usage path's `no usage reading; review required: <trigger>`.
The **review** value records that a Review card was raised; a changes-required pass records `review — changes required`,
or `end — context; review required: changes required` (§4.1 step 6). The operator's answer is not known when the comment posts, so it lands in the session summary and in
whether a next pass exists. The shape is
[`../../_shared/review-loop-record.md`](../../_shared/review-loop-record.md)'s, whose reader skips the line.

### 2.2 The pause review

A review the operator owes is left on the PR, as review threads a person resolves or replies to in GitHub
([`../../_shared/review-threads.md`](../../_shared/review-threads.md), #170). **It posts exactly when the pass owes the
operator a review**: one of §2's triggers held — the `Checkpoint:` value is **review** (`review — changes required`
included), or an `end` that still owes the review (a `context` end carrying `review required:`, the no-usage path's
trigger end, a `--pause` end while a trigger also held, or a re-route end carrying `review required:`, §4). A re-route
end posts it before the re-route handoff: no later session raises an earlier session's review (§4.5), so a review
skipped here would reach a person only at the evaluator. It never posts on a final pass (the evaluator posts
there) — bar one exception, the **design-only review** below — on `continue`, on a `--pause`, operator-phase or re-route `end` with no trigger, or on a terminating answer. It runs **last in S5.2**, after the thread replies: a reply re-bases the thread it answers
(the contract's §6), so the pause reads a thread the round just fixed as `unreviewed` at its new reference, never
as `superseded`, which would post a needless successor.

Write the model inputs to `facts.scratch`, one line each, only from records this pass already wrote:

- `security-sites.txt` — one `SEC-<n> <path>:<line>[-<line>]` line per `open` `## Security review` entry in the
  `--pr-body` file, from the entry's anchor. An entry whose anchor has no line gets no line (the script falls back
  to its anchor path). No open entry → pass no file.
- `plan-threads.txt` — one `<path>:<line>[-<line>] — <deviation>` line per `## Session summary` "Decisions and
  deviations" entry of this phase that departs from the plan at a code site in its shipped diff (a `## Changes`
  entry built differently, a settled item fixed with no card, a refinement built on). A card answer or an override
  record with no code site goes in the review body. So does every deviation the operator decided on a card — this
  session's, or an earlier session's that the PR body's `## Decided deviations` records — which never gets a line
  here: the pause review's body lists it ([`../../_shared/review-threads.md`](../../_shared/review-threads.md)
  §12; no trust read — this is this account's own PR). None → pass no file.

Then:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/review_threads.py pause "<facts.workspace.path>" \
  --repo <owner/repo> --pr <pr-number> --head <the pushed 40-hex head> \
  --base-ref <facts.workspace.base_ref> --phase <N> \
  --assess "<facts.scratch>/assess-shipped.json" --pr-body "<the body this S5.2 posted>" \
  --scratch "<facts.scratch>/pause-<N>" --reasons-trusted <true|false> --rigor <facts.rigor.level> \
  [--security-sites "<facts.scratch>/security-sites.txt"] [--plan-threads "<facts.scratch>/plan-threads.txt"] \
  [--design-verdict "<facts.scratch>/design-comparison.md" --design-sites "<facts.scratch>/design-sites.txt" \
   --design-target <facts.design.record.fingerprint> --design-states "<facts.scratch>/design-states.json" \
   --design-build "<facts.scratch>/design-build" \
   [--design-explanations "<facts.scratch>/design-explanations.json" \
    --design-classification "<facts.scratch>/design-classification.md"]]
```

- The design inputs (#206) ride only on the build-check phase's pause, after §2's design check ran and
  compared; pass all five or none. `--design-build` (#237) names step 2's capture directory, `<facts.scratch>/design-build`,
  since this call's own `--scratch` is `pause-<N>`. The two classification inputs (#241) go together, only with them
  and whenever this run's `design-classification.md` exists (written by `explain` or by design-check step 3.2); without them every difference is unexplained. They add one
  `design` thread per state with an unexplained difference (one design group for states sharing an anchor) and one
  design summary for the explained ones, stamped ` · target <fingerprint>` and exempt from the cap; a state it now
  reports `match` retires its own earlier design thread (`design-matched`), one whose every difference is now
  explained `design-explained`, and, on a settled run ([`../../_shared/design-check.md`](../../_shared/design-check.md) "What the threads
  do"), a summary explaining nothing any more `summary-emptied`. Write each body per the
  evaluator's §3 bullets (a design thread, a design group, a design summary). `uncovered_design` (a recorded state the verdict did not cover),
  `unanchored_design` (a differing state with no site in the diff) and a `DESIGN_VERDICT_UNREAD` or
  `DESIGN_TARGET_MISMATCH`, `DESIGN_CLASSIFICATION_UNREAD` or `DESIGN_DEPARTURES_UNTRUSTED` notice go in the review
  body, as the anchorless triggers do.
- `--rigor` (#198; `full` when `facts.rigor` is `null`) sets which thread sources post: the script keeps only the
  kinds the level's `thread_sources` names, and keeps every kind when the `--assess` payload reports `full_rules`
  (a late switch included, `review-level.md` §5). The `full` value keeps all seven; `design` posts at every level. A pass its loop-entry payload put on
  `full` rules passes `--rigor full`, not `--rigor <facts.rigor.level>`, since the shipped payload alone may no longer
  report them (a fix round reverted the sensitive file), and the pass's steps are `full`'s either way.

- `--assess` is the shipped-diff `assess` envelope S5.2 saved ([`review-level.md`](review-level.md) §5), so only
  what this phase shipped is flagged. The script anchors on the PR's whole diff itself.
- `--pr-body` is the body this S5.2's PR-body write posted: `create-pr`'s `<facts.scratch>/pr.md` in fresh mode,
  the file `edit-pr-body` staged in continue mode, or that write's `posted_body_path` when it reports one (it does
  only with `--attach`). Every non-final pass makes the write, to refresh `## Risk`.
- `--reasons-trusted` is `facts.out_of_plan.reasons_trusted`; on a fresh first phase pass `true` — this session's
  own `create-pr` opened the PR.
- The script reads the threads itself at the pushed head, posts no out-of-plan thread (#218) — it opens no
  per-file out-of-plan thread, no batch and no rider, and a successor keeps an `out-of-plan:` key only when its
  predecessor carried one beside another flag — and leaves every out-of-plan and batch chain head to the
  evaluator's S4.6, and always writes `review-spec.json` with `phase` when it writes one.

`threads_available: false` (`REVIEW_THREADS_UNAVAILABLE`) or `diff_available: false` writes no spec, and nothing
posts: without every thread each flag would look new and reuse a live `F` id. Otherwise, when the spec carries a
design thread with `captures`, first run the upload step, design-check step 6
([`../../_shared/design-check.md`](../../_shared/design-check.md), `<scratch>` = `<facts.scratch>/pause-<N>`):
`captures`, the `comment … --attach` post when it staged a body, then `apply-captures`, which writes the uploaded
URLs into the spec and reports `not_uploaded`. It comes before the review body, which names what it left at its
fallback, and an upload that does not land never holds the post. Then write each `new` thread's
`body` file per [`../../evaluator/references/review-threads.md`](../../evaluator/references/review-threads.md) §3,
to the thread template ([`../../_shared/review-threads.md`](../../_shared/review-threads.md) §2): the signal and
the change, **What to decide**, **Impact**, what you checked — the flags in a sentence each, the out-of-plan
`reason` only when `--reasons-trusted true`, a security thread's body opening with its `Claim:` line, a successor's predecessor
link; the script adds the diff links and the closing line — and the review body, `review-body.md` in the spec's
directory: `Review pause — phase <N> @ <7-hex head>` and the phase link (§3), then one line per anchorless trigger,
named as in the `Checkpoint:` `<why>` (the plan's checkpoint trigger in §2.1's form — `checkpoint pause · <category>`,
`checkpoint pause (no category)` or `no checkpoint key` — a failed sensitive-path read, each
warning-sign card, each override or failure record, a card answer or deviation with no code site, each
card-decided deviation the `plan-threads.txt` bullet left out), then the `overflow` and `unanchored_security` entries,
and each capture the upload step left at its fallback (`apply-captures`' `not_uploaded`, or `DESIGN_CAPTURES_UNREAD`). A `rejected` line (a `security-sites.txt` or `plan-threads.txt` line
that did not parse, or names a site outside the PR's diff) is fixed and the call re-run, or dropped — and a dropped
deviation goes in the review body, so nothing named goes unsaid. Then post it:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py review-post <owner/repo> <pr-number> "<spec_path>"
```

The receipt's `url` is the pause review, which the Review card's question carries with its status (§4 step 2). The `pause` payload's
`waiting` counts the threads `/ctrl-freaq:review --phase <N>` will walk once this review posts: the phase's earlier
threads still waiting on a person plus every `new` one, leaving out every thread a trusted review stamp retired
(`threads[].retired`) and every one this run retires, since the review that stamps them (` · retires`) is this one. A cut-short read makes that a floor (`waiting_truncated`). **Threads wait** when `waiting` is above zero or `waiting_truncated` is true. Every pause posts one
review, threads or none: an empty `new` list posts a body-only review, which the spec's `phase` permits. Pause
threads are ordinary pipeline threads, gating the PR like the evaluator's until each is `accepted` — resolved in
GitHub, or accepted or dismissed by the operator's decision reply; a reply in one asks for changes and keeps it
gating (`changes-requested`) — and the evaluator's later `flags` posts no duplicate of one. No pause path passes `--decision` — **Reviewed,
continue** is not a per-thread decision — and the resolver never resolves or unresolves a thread (the contract's
§11). A failed read, `REVIEW_PENDING_CONFLICT:` or any non-zero `review-post` exit changes nothing else in the pass:
say so in the `## Session summary` and in the Review card's pause-review status (§4 step 2: that the review could not be posted, and why), and the card still renders — the review is owed either way.

**The design-only review** (#206) — the one final-pass post. On the **final** pass of a phase that is
`facts.design.check_phase` (the last or only build-check phase, which carries no `checkpoint:` key), or of the last
phase when `facts.design.check` is `hold` with a `null` `check_phase` — a revision run ships no phase and posts none,
since the evaluator compares again at the gated head — run the design
check ([`../../_shared/design-check.md`](../../_shared/design-check.md)) at the pushed head, last in S5.2 after the
thread replies, and post its threads as a phase-stamped review:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/review_threads.py pause "<facts.workspace.path>" --design-only \
  --repo <owner/repo> --pr <pr-number> --head <the pushed 40-hex head> \
  --base-ref <facts.workspace.base_ref> --phase <N> --pr-body "<the body this S5.2 posted>" \
  --scratch "<facts.scratch>/pause-<N>" --reasons-trusted <true|false> --rigor <facts.rigor.level> \
  [--design-verdict "<facts.scratch>/design-comparison.md" --design-sites "<facts.scratch>/design-sites.txt" \
   --design-target <facts.design.record.fingerprint> --design-states "<facts.scratch>/design-states.json" \
   --design-build "<facts.scratch>/design-build" \
   [--design-explanations "<facts.scratch>/design-explanations.json" \
    --design-classification "<facts.scratch>/design-classification.md"]]
```

It gathers only design flags (no `--assess`: the final pass runs no shipped-diff call), re-cuts no batch or sensitive
group — it re-cuts design groups and the summary as any run does (#241), after design-check steps 3.1 and 3.2 ran as
§2 says — and writes the spec with `phase`; run the upload step (design-check step 6) first when the spec carries a design
thread, then write each `new` body and `review-body.md` (`Design review — phase <N> @ <7-hex head>`, then the
`uncovered_design` / `unanchored_design` entries, any notice, and the captures `apply-captures` left at their fallback)
as above, then `review-post` it.
That review is a **review pause** by definition (`docs/prd.md` §5.4 (f)), so the resolver still opens threads only
at a review pause — but it raises **no Review card** and holds nothing: the last phase still ends with the ready flip
and the evaluator handoff, and the `## Session summary` names the review's URL and each state's result. When it
cannot compare (§2's branches but `check: none`, which posts nothing), run the same call **without** the design
inputs: it posts a phase-stamped review with no new design thread (a superseded design head still takes its successor, whose body you write as above, or, its file gone from the diff,
keeps gating), its `review-body.md` naming the reason and its route (§2's list), and the `## Session summary` names them too; the evaluator, which compares again at the gated head,
holds on the same conditions.

## 3. The phase link

`<pr-url>/files/<entry-sha>..<head-sha>` — the PR's Files-changed view scoped to **this phase's** push.
`<entry-sha>` is this pass's prep `facts.workspace.upstream_sha` — the pushed tip the phase started
from, which is `facts.workspace.sha` unless an interrupted run left commits unpushed (those are this
phase's work, so the link must include them). It is not the session-entry anchor the handoff's
`Changes:` line uses. `<head-sha>` is `git rev-parse HEAD` in `facts.workspace.path` after S5.2. When
the entry SHA is not a commit in the PR — fresh-mode phase 1, where it is the PR's base commit and the
whole PR is this phase — link `<pr-url>/files`: the discriminating test of
[`../../_shared/handoff-format.md`](../../_shared/handoff-format.md)'s `Changes:` rule. The PR url is
`facts.prior_pr.url`, or the `create-pr` envelope's `url` on a fresh first phase; SHAs in the text are
7-char. Use the whole-PR form too when an epic run's drift rebase rewrote the entry SHA out of the history
(GitHub 404s the range form there).

The link and a link per file the summary's "What to check" names are a script's, so the model never
assembles a Files-view anchor:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/phase_review.py links --pr-url "<pr-url>" \
  --entry <entry-sha> --head <head-sha> <path>...
```

Omit `--entry` and `--head` for the whole-PR form. `phase_url` is the phase link; each `files[].url` opens
its file in that view (`#diff-<sha256 of the path>`, GitHub's anchor — if that convention changes, the link
still opens the phase view). A changes-required pass links from the shipped phase's entry SHA to its new head
(§4.1).

## 4. A trigger raises a review

A review is a human-review checkpoint: one of §2's triggers says a human should look at this phase before
the next one builds on it. The card says so in its header and question, so an operator answering a stream
of cards cannot read it as a routine "carry on?". Whether the session then has room to go on is not the
card's question; the context rule answers it from the usage reading at the answer (§4.2).

**`end`** (`--pause`, a `context` end, a trigger on the no-usage path, or a re-route end) asks nothing and ends the
session. Print one line, so the link is clickable in the transcript, ending in the one that applies:

> **Phase <N> — <title> shipped** (<K> of <M>) · <phase link> · paused: `--pause`
>
> **Phase <N> — <title> shipped** (<K> of <M>) · <phase link> · ended: context at <share>% of auto-compact[ · review required: <trigger>]
>
> **Phase <N> — <title> shipped** (<K> of <M>) · <phase link> · review required: <trigger>
>
> **Phase <N> — <title> shipped** (<K> of <M>) · <phase link> · ended: re-route to <the planner|the drafter>[ · review required: <trigger>]

The second and fourth forms add `· review required: <trigger>` when a trigger also held; the third is the no-usage
path's. Then the
`## Session summary` block ("The `## Session summary` block"), then the handoff (§6) — the non-final handoff, or a
re-route end's re-route handoff. Nothing
follows the handoff. A trigger ending the session this way still owes the operator the review: the summary's
"What to check" carries the phase link and its file links, and, when §2.2 posted the pause review,
`/ctrl-freaq:review #<issue> --phase <N>` with its folder — the in-chat review the card would have offered. Threads
need not wait: with none, the review tool prints the pause's review body, which holds the anchorless triggers, so a
body-only review still reaches a person. In a coordinator-started session, send that
command to the coordinator before the handoff, as a milestone update whose first line is
`review owed: /ctrl-freaq:review #<issue> --phase <N> in <facts.workspace.path>`, the update's `context:` reading (§4.2)
on a line of its own after it, so the operator gets the review as a button rather than a line in a relayed summary.

**review**, in this order:

1. In one message, print the line ending `· review required: <the trigger>` (the plan's checkpoint trigger in
   §2.1's form — `checkpoint pause · <category>`, `checkpoint pause (no category)` or `no checkpoint key` — the
   warning sign, the raise, or `changes required` after §4.1), then the card's brief (step 2), then the
   `## Session summary`, then the non-final handoff (§6), then render the card (step 2). Whatever happens to the card, the operator has the
   ending they would have had. In a coordinator-started session (the stage brief is in the opening prompt),
   the host mirrors that message to the coordinator
   ([`../../_shared/asking-the-user.md`](../../_shared/asking-the-user.md) "Relayed cards"), and the handoff
   carries `(provisional: a review card is open)` on its own line above its heading, outside the block.
2. The consent card, `header: "Review"`. Its brief prints with the `## Session summary` in step 1's message,
   before the card ([`../../_shared/asking-the-user.md`](../../_shared/asking-the-user.md) "The brief"): after the
   review-required line and ahead of the summary (its supporting block) and the handoff. Its question carries the
   compact core. After the relayed-card identity line (`resolver · #<N> · review`, in a coordinator-started
   session) comes `Decide: whether phase <N> is ready for phase <N+1> to build on, or needs changes first`, which
   recommends nothing. Then come its own short plain-text lines: `Human review required before phase <N+1>`, the trigger, the phase link (§3), the summary's "What to check" items by file path, and the
   pause review's link (§2.2's receipt `url`) with its status. Last is the closing line. The status says the
   review's threads gate the PR until each is resolved in GitHub (a reply there asks for changes, and keeps it
   gating), or that the review could not be posted, and why. The links stay in the `## Session summary` printed
   in the same message, its supporting block, which the question names: a plain-text card would show them as raw
   URLs, so only the summary lists the items each linking its file in that view (§3's `links`). The brief says that changes can be written in the card's notes, and
   that unresolved review threads on the PR count too. At the build-check phase it lists each recorded state's
   design result, each difference explained or unexplained as §2 says (#241), with its two captures (#237): for a state with a design thread in this pause's spec, its spec
   `captures` — a `url` where an upload landed or a capture comment was reused, else its fallback (the build's local path,
   the record's repo path) for a capture `not_uploaded` names — and for every other state (`match`, already threaded,
   uncovered) the record's reference as `design-states.json` states it and its `<facts.scratch>/design-build` path; or
   why the comparison could not run and its route (§2). Offer, in this order, **Reviewed, continue** (ship the next
   phase in this session, when the context rule leaves room), **Reviewed, changes required** (a fix round on this
   phase first, §4.1), **Review with Claude** (review this pause's threads in a chat session first, step 3) and
   **End session** (the printed handoff stands). **Review with Claude** is offered only when §2.2's `review-post`
   posted this pause's review and threads wait (§2.2), labelled with `waiting` (`Review with Claude (5 threads)`, `(1 thread)`; no count when `waiting_truncated`): `/ctrl-freaq:review #<issue> --phase <N>` (`<issue>` the issue, `<N>` the shipped phase) walks the threads of phase `<N>`'s
   pauses that wait on a person, so with none the card keeps its three answers. Once picked, it stays off every re-raise of
   this card until a new pause review posts (§4.1 step 6's re-raise after a push does; step 3's empty change set
   does not). **Reviewed, continue** is listed first,
   never marked "(Recommended)" ([`asking-the-user.md`](../../_shared/asking-the-user.md), the Review entry). A "more" answer re-asks the same card. That re-ask, and every re-raise (step 3, §4.1 steps 3 and 6), prints the card's brief again, brought up to date (its trigger, the pause review's current status), then the summary's current "What to check" with its links, before the card, as its supporting block ([`../../_shared/asking-the-user.md`](../../_shared/asking-the-user.md) "Supporting blocks"); a "more" re-ask adds the evidence after them ("More context").
3. On the answer, take the `answer` usage reading first (§4.2) — except on **Review with Claude**, which takes
   none: the re-raised card's answer takes it. At the **design-check Review card**, when the answer's notes or
   Other text state a reusable UX convention, run §4.4 next, before acting on the answer. Then:
   - **Review with Claude** → print the line
     `review requested: /ctrl-freaq:review #<issue> --phase <N> in <facts.workspace.path>`, then the command
     `/ctrl-freaq:review #<issue> --phase <N>` in its own fenced `bash` block and the folder `facts.workspace.path` to
     run it in. In a coordinator-started session, send that printed line verbatim to the coordinator as a milestone
     update, its first line, the update's `context:` reading (§4.2) on a line of its own after it: a copy of what this stage printed, which the coordinator turns into a button that starts the review
     session — a stage never starts a session itself. Then re-raise the Review card with the other three answers,
     **Review with Claude** left off so a second pick cannot send a second request (a second review is the printed
     command). This re-raise is not a "more" re-ask: same header, the three other answers only.  Its brief, reprinted before it as
     step 2 says for every re-raise, names the command printed above, says to answer once the review session has
     printed its summary, and says that the review's decisions land on the pause's threads, where **Reviewed, changes required** reads them (§4.1 step 3). Its
     answers are this step's, unchanged; a host question timeout on it leaves the printed handoff standing, its one
     line also naming the requested review, and the next pass's review loop reads the same threads.
   - **Reviewed, continue** → §5 only when the band is `under` and `projection_crosses_wrap` is false. Any
     other reading → one line, `context at <share>% — ending here`, and the printed handoff stands as the
     session's.
   - **Reviewed, changes required** → §4.1 at any band below `wrap`. At `wrap` → record the notes
     (§4.1 step 1), post the pending-round record (§4.2 "90% wrap-up"), print one line saying the round is
     recorded for the next session, and the printed handoff stands.
   - **End session**, or the host's question timeout → one line saying so; the printed handoff stands.

   Whenever the printed handoff stands, nothing follows it, except §4.4's reprint after a filed convention. In a coordinator-started session, the finishing
   message to the coordinator is that handoff, verbatim, without the `(provisional: …)` line (no card is open
   any more): the session ended cleanly at its checkpoint, so the brief's "When you finish, send your full
   `## Handoff` block" applies, not its "stop early (a card left unanswered …)" one-liner, which is for a
   session that stopped without a handoff. On **Reviewed, continue** within the context rule the printed
   handoff is superseded, and the session's final handoff, with the session-wide `Changes:` line, is the one
   that counts.

**`continue`** → print the same line ending `· continuing to Phase <N+1> — <title> (checkpoint:
continue)`, and continue (§5).

### 4.1 Changes required

**Reviewed, changes required** runs a new pass of the **shipped** phase, not the next one — a revision of
work already pushed, like the spine's revision run (S4):

1. **Record the notes first.** When the answer carries notes (the card's notes field, or an Other answer's
   text), stage them to `<facts.scratch>/review-notes-<k>.md` (`<k>` counting this session's rounds) under
   the heading `Review — phase <N> @ <short-sha> — changes required`, and post them before any edit:

   ```bash
   ${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py comment <owner/repo> issue <N> "<facts.scratch>/review-notes-<k>.md"
   ```

   Add the comment's URL to the session's **own-comments list** (§5 step 4).
2. **Re-run prep in full** (§5 steps 1–2), so `facts.review_threads` is read at the pushed head. Take the
   `start` reading for phase `<N>` (§4.2): below `wrap` it ends nothing and runs no projection test — the
   round finishes the shipped phase rather than starting a new one; at `wrap` take the pending-round path
   (step 3 of §4, at `wrap`).
3. **The change set** is the notes plus every thread the resume hint already takes
   ([`review-fix-round.md`](review-fix-round.md) "Resume hint": `changes-requested`, or `operator-thread`
   without `pending_reply`) — the pause threads a person replied to among them. A **Changes required** answer the
   in-chat review recorded (`/ctrl-freaq:review #<issue> --phase <N>`, step 3's **Review with Claude**) is one of them:
   its `changes` decision reply reads `changes-requested`, its notes as `reply_reason`. Empty → one line saying nothing was asked for, and the Review card re-raises.
4. **A change that contradicts a locked plan decision** (`## Architecture decisions`, a `[user decision …]`)
   is the existing **Re-plan** re-route to the planner, quoting the decision.
5. **Otherwise** S5.1 runs at the phase-delta scope of the shipped phase — base = that phase's **entry SHA**
   (the `<entry-sha>` its phase link used), never `facts.tracker.last_shipped`, which is the shipped phase
   itself — with iteration 1's input the change set. Then S5.2 pushes once, the loop comment posts a new pass
   for phase `<N>`, S6 re-projects the phase's tracker row and DoD ticks onto the new head, and the threads get
   their replies.
6. **After the push**, the `end` reading decides: `under` with no crossing projection → `Checkpoint: phase
   <N> · review — changes required` and the Review card re-raises (trigger `changes required`, phase link from
   the shipped phase's entry SHA to the new head); `finish`, `wrap` or a crossing projection → `Checkpoint:
   phase <N> · end — context; review required: changes required`, no card, the review printed in §4's `end`
   shape (its `ended: context at <share>% of auto-compact · review required: changes required` line, the
   summary with the phase link, the handoff). The push has happened, so this is a
   normal `context` end, never an interruption.

### 4.2 Context usage

The resolver reads its own context usage from the host's context-usage tool. If the host has one — on Claude
Desktop, `get_usage` with `session_id: "self"`, which returns `context.tokensUsed`, `contextWindow`,
`percentUsed` and `autoCompactsAtPercent` — read it at each **milestone**; otherwise take the **no-usage
path**. The coordinator never reads usage on the resolver's behalf.

**Milestones**, and the `--point` each passes: a pass's prep (`start`), after each S5.1 round (`round`), S5.2
after the push (`end`), and a Review card answer (`answer`). Each reading goes through the script, which keeps
this session's ledger (`<facts.scratch>/context-usage.jsonl`) and does the arithmetic; the session's **first**
reading passes `--new-session`, because the scratch dir outlives the session. The `start` reading's `--phase` is
S1's focus phase; the script pairs a pass's `start` with its next `end` whatever phase S4 settled on:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/phase_review.py context --scratch "<facts.scratch>" --phase <N> \
  --point <start|round|end|answer> --used <tokensUsed> --window <contextWindow> \
  --auto-compact-pct <autoCompactsAtPercent> [--new-session]
```

Omit `--auto-compact-pct` when the host reports no auto-compact point: the band is then `unknown`, which is
the no-usage path. In a coordinator-started session, quote every reading in the next milestone update as
`context: <share>% of auto-compact` (`context: no reading` on the no-usage path).

**Bands** — `share` is used tokens over the auto-compact point (`limit_tokens`), never the raw window:
`under` (below 65%), `finish` (from 65%: finish the current phase, then end), `wrap` (from 90%: wrap up now).
The thresholds are the script's `FINISH_SHARE` / `WRAP_SHARE`, the one source. `projected_share` adds the
largest growth a completed phase has shown this session; `projection_crosses_wrap` says the next phase would
likely reach 90%, and counts as `finish`.

What each reading decides:

- **`start`** — `under` with no crossing projection → build the phase. `finish`, `wrap` or a crossing
  projection → `end` (`context`) with **no record**: nothing of the phase is built, so there is nothing to
  resume, and the next session starts it from the tracker cursor (§4's `end` shape, without a phase line,
  since this pass shipped nothing). The changes-required round's `start` is the exception §4.1 step 2 names.
- **`round`** — `wrap` → the 90% wrap-up, below. Any other band continues the loop: past 65% the phase is
  finished, not abandoned.
- **`end`** — §2 (`context`). A `wrap` reading here is a `context` end, not a wrap-up: the phase is complete
  and pushed.
- **`answer`** — §4 step 3.
- **No-usage path** — no milestone ends a session on usage: phases run as §2 decides, and every trigger ends
  the session with its review printed.

**90% wrap-up** — on a `wrap` reading mid-phase, stop without completing the phase:

1. Commit every uncommitted edit locally — `wip: phase <N> interrupted at <share>%` — and never push.
2. Append to `<facts.scratch>/loop-comment.md` (open it with the marker and the `## Review loop — phase <N>`
   heading if no loop entry did) the line

   ```
   Interrupted: phase <N> @ <40-hex HEAD> · build — <where it stopped>
   ```

   (`<where it stopped>` says so when the wrap-up lands in a revision run, which builds no phase; record it
   under the ledger's phase number — the last `kind: code-shipping` phase, `1` on a single-phase issue)

   or, when the reading lands during a changes-required round (§4.1), or at a changes-required answer
   (§4 step 3, the pending-round record),

   ```
   Interrupted: phase <N> @ <40-hex HEAD> · changes from <40-hex entry SHA> — <notes comment url, or `threads only`>
   ```

   (`<entry SHA>` the shipped phase's entry, §4.1 step 5's base), then close it with
   `Review runs: phase <N> · <count> · interrupted` (`0` for a pending round). No `Checkpoint:` line.
3. Post it, led by `<!-- review-loop:v1 -->`, on the PR when one exists, else on the issue (a fresh first
   phase opens its PR only at S5.2):

   ```bash
   ${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py comment <owner/repo> <pr|issue> <N> "<facts.scratch>/loop-comment.md"
   ```

   Then delete it, as S5.2 does: the posted comment is now the seed (§4.3, `facts.interrupted.url`), and a
   surviving `loop-comment.md` would open the resumed pass's comment with this `Interrupted:` line, so that
   comment, not a later one, would hold the latest record and the settled pass would never retire it.

4. Print `## Session summary` — "Why": context at `<share>%`, phase `<N>` interrupted at `<where it
   stopped>` — and the resolver re-entry handoff ([`handoff-renderings.md`](handoff-renderings.md), the
   wrap-up shape). No S6 tick, no S7, no thread replies.

The next session's prep reports the record as `facts.interrupted`, and its first pass resumes that phase
(§4.3). The record format is
[`../../_shared/review-loop-record.md`](../../_shared/review-loop-record.md)'s "Interrupted passes".

### 4.3 Resuming an interrupted phase

A session whose prep reports `facts.interrupted.active` resumes that phase first (spine S4: it overrides the
tracker cursor). Read the fact from the pass's **full** prep: a `--refresh` prep has no workspace, so it cannot
retire a record by its closed PR or report `head_contains`.

- `kind: build` and `facts.revision.active` — the phase already shipped (every phase ticked, or a single-phase
  issue whose PR is open: spine S4's revision-run test), whatever `head_contains` says: the wrap-up landed in a revision run, which builds no phase → resume that revision run (spine S4 "Revision run"): nothing to build,
  S5.1 at the final scope over the local commits (`head_contains`), or from `facts.workspace.upstream_sha`,
  said in one line.
- `kind: build`, not `facts.revision.active`, `head_contains` → resume the **build** at S5: implement what the
  phase still owes (its remaining `ships`; the plan's work on a single-phase issue) from the record's `note` and
  the local commits, then S5.1 as usual. Seed the loop from the record's own comment
  ([`review-fix-round.md`](review-fix-round.md) "Resume hint").
- `kind: build`, not `facts.revision.active`, not `head_contains` (the local commits are gone) → rebuild the
  phase from `facts.workspace.upstream_sha`, and say so in one line.
- `kind: changes` → the changes-required round (§4.1 steps 2–6): its notes from the comment the record's `note`
  links (or `threads only`), `facts.interrupted.entry` as step 5's base and step 6's phase-link entry. With
  `head_contains`, step 5 continues from the local wip commits; otherwise it starts from
  `facts.workspace.upstream_sha`, said in one line — the same rule as `build`. Steps 3 and 4 run no loop, so
  before step 3's line (nothing asked for) or step 4's re-route, post the record's closing comment — the marker,
  `## Review loop — phase <N>`, then `Checkpoint: phase <N> · review — changes required` and
  `Review runs: phase <N> · 0 · settled` for an empty change set, or `Checkpoint: phase <N> · end — Re-plan` and
  `Review runs: phase <N> · 0 · re-plan` — with `gh_persist.py comment` on the PR, and delete it: only a later
  pass of the phase retires a `changes` record.

A record stops being active once a later trusted pass of its phase settles (any exit but `interrupted`), or —
a `build` record only — once a closed PR this account opened from the work branch has a head past its SHA:
only a completed pass's S5.2 pushes past a wrap-up, so that head records the work done.

### 4.4 Conventions at the design-check review

The **design-check Review card** is the Review card of the build-check phase (`facts.design.check_phase`), or one
whose trigger is `checkpoint pause · experience`. Like §2's build check it keys on `facts.design.check_phase`, so a
build-check phase that names an earlier category still counts; an `experience` category on any other phase counts
too. The final pass of a last or only build-check phase raises no Review card (§2.2's
design-only review), so nothing asks there. A convention the operator states in that card's notes or Other text
files at once, because **End session**, a context end or a host timeout ends the session before any later
checkpoint, which would lose it.

1. Note each reusable UX convention the answer states, as
   [`../../_shared/follow-up-filing.md`](../../_shared/follow-up-filing.md) "UX conventions" defines one. On a
   re-raise of the card, propose only conventions not yet offered this session. **Review with Claude** carries no
   notes, so it raises nothing; the threads the review tool decides are that tool's.
2. Render the `Convention` consent card per that section, its question opening `resolver · #<N> · conventions`
   in a coordinator-started session, its brief naming the target doc from `facts.grounding_docs` (the first
   `role: ui-design` entry, or none declared).
3. On **File as follow-up**, file the approved conventions per that section — one group, split at five, with
   the PR, the issue and its epic when it has one as the parent reference — then weave each URL per
   [`follow-up-tracking.md`](follow-up-tracking.md) "URL weaving" steps 2 and 3: a `- Filed:` line in the PR
   body's `## Follow-ups` and the handoff's "Follow-ups filed" bullet. The handoff printed before the card
   lacks that bullet: when it stands, print it once more, with the bullet, as the session's last output — the
   one exception to "nothing follows it" — and that copy is the one a coordinator-started session sends. Every
   handoff the session prints after the card carries it too: **Reviewed, continue**'s final handoff, and the
   summary and handoff a **Reviewed, changes required** round re-prints (§4.1). On **Don't file**, one line. A filing error
   is one line.
4. Act on the Review answer (§4 step 3), whatever the filing returned — a filing error included. The changes-required notes still go to §4.1
   unchanged, and the doc edit never joins §4.1's change set: it lands only through the follow-up's own PR.

### 4.5 A review an earlier session owed

The session that shipped a phase is the only one that raises its review. When it ends owing it — any `end` §2 says
still owes the review, a re-route end included — it leaves the review where a later session and the coordinator can
both find it: the phase's pause review on the PR (§2.2), whose threads gate the PR until each is `accepted`, the
`Checkpoint:` line's `review required:` in its loop comment (§2.1), and, in a coordinator-started session, the
`review owed:` update (§4), which the coordinator offers as a button ahead of the next session.

A later session — a resolver re-entry after the planner's revise, say — never raises that review again: no Review
card at its start and no wait before building the next phase, as after a `context` end. The threads carry it: a
person resolves or accepts them in GitHub or through `/ctrl-freaq:review #<issue> --phase <N>`, a reply asking for
changes reaches this session's review loop through the resume hint ([`review-fix-round.md`](review-fix-round.md)
"Resume hint"), and the evaluator approves nothing while one gates.

The prep reports each such review as a `facts.review_owed` entry (`null` with no continued PR): the phase's latest
trusted `Checkpoint:` line is an `end` carrying `review required:` (its `trigger`), and its threads, if it has any,
still wait. After S1.5, print one line per entry: phase `<phase>` still owes a human review, the `trigger`, then the
pause review's `review_url` and `/ctrl-freaq:review #<issue> --phase <phase>` with the folder
(`facts.workspace.path`) when `posted` is true; that no pause review was posted, linking `checkpoint_url`, when it is
false; or that the threads could not be read when it is `null`. Then go on. Send no `review owed:` update for it: the
coordinator reads that line as a session ending. A body-only or unposted review stays listed on every later
session, since nothing on GitHub records that a person read it; say so in its line.

### The `## Session summary` block

The operator reads it cold, so it stands alone, each section a few bullets. Written per
[`voice.md`](../../_shared/voice.md) (read it first if it is not already in context). It sits outside `## Handoff`, never a segment of it
([`../../_shared/handoff-format.md`](../../_shared/handoff-format.md)).

- **Why the session ended** — the trigger in plain words: the plan asked for a review after this phase,
  named in §2.1's form (`checkpoint pause · <category>` with the category in plain words,
  `checkpoint pause (no category)`, or `no checkpoint key`), the operator asked to stop after each phase (`--pause`), the
  warning sign — which card rendered and why, which override or failure record was written, or the
  thread comment that refines the plan (quoted) — or the shipped diff raised its review level (which
  path, which dimension and site the judgment cited, or that the judgment's verdict could not be read, which
  counts as a raise). Before a Review card it says a human review is required before the next phase, and
  that the session goes on only on **Reviewed, continue** while its context usage leaves room. A context end
  says the session's context reached `<share>%` of the auto-compact point (or that the next phase would
  likely cross 90%); a 90% wrap-up says where the phase stopped. A re-route end names the answer that sent the
  plan or the issue back, and, when a trigger held, that the shipped phase still needs a human review, which
  the next session will not ask for (§4.5).
- **What changed** — per phase this session shipped: what it does now that it didn't before, its phase link,
  and the DoD bullets it ticked.
- **Decisions and deviations** — every answer the operator gave on a card this session, every
  announced choice (`Did X because Y`), every override or failure record written to the PR body, and
  every place the build departs from the plan (a settled item fixed here, a refinement built on, a
  `## Changes` entry built differently) — each with its reason. `None — built as planned.` when empty,
  never omitted: a missing section reads as one left out.
- **What to check** — before the next session: the specific places a reviewer should look (the
  riskiest change, the code a warning sign touched, a deviation's effect), each with its file and the
  phase link, and what the next phase will build on top of them. When a pause review posted (§2.2), link it:
  the flagged code is a thread there — resolve it in GitHub once it is fine, or reply to ask for a change —
  and the rest of the list is in the review's body or here; when it could not post, say why. On an `end` that
  still owes the review (§4), when §2.2's review posted, add `/ctrl-freaq:review #<issue> --phase <N>` with its folder. End with how to
  steer it: a comment on the issue before the next session starts reaches it, and so does a reply in a pause
  thread — that session reads both from GitHub, and nothing else carries a note across.

## 5. Continue

1. Delete this phase's staging files from `facts.scratch` — `pr.md`, `pr.posted.md`, `shots/`,
   `issue-body-projected.md`, `review-diff.patch`, `cold-read-diff.patch`, any `slice-<M>-ticked.md`, and the pause
   review's `assess-shipped.json`, `security-sites.txt`, `plan-threads.txt` and `pause-<N>/` (§2.2) — but
   never `context-usage.jsonl`: it holds every completed phase's growth, which the projection reads (§4.2). A surviving fresh-mode
   `pr.md` restaged by a later `edit-pr-body` would overwrite the tracker tick S6 just wrote. The next
   pass's first PR-body write restages from `facts.tracker.body_path` — the PR body the new prep
   fetched, which at that point *is* the body this session last wrote — and S6's "restage from the body
   this run last wrote" rule governs every write after that pass's own S5.2.
2. Re-run prep **in full** — `prep_resolver.py <issue> <owner/repo>`, **no `--refresh`**. `--refresh`
   skips the workspace assertion, so it returns no `facts.workspace` and no reachable
   `facts.tracker.last_shipped` (the next phase's review base). The setup hooks re-run, deliberately: a
   phase can change what setup installs (a new dependency), and a new session would re-run them too, so
   skipping them would break the rule above. The new facts block replaces the old one wholesale — it now
   reads `vector.mode: continue` on this session's own PR — with one value carried over: the **first**
   prep's `facts.workspace.upstream_sha`, the session-entry anchor of the handoff's `Changes:` line. Note
   it before the first re-run; every later prep reports the next phase's start instead.
3. Re-enter the spine at **S1** in continue mode (S2 skips there, as it always does) and skip S1.5 —
   the printed line already named the phase. Every per-run state in the spine and its references starts
   over, seeded only from GitHub as a new session's would be: S5.1's loop-entry SHA, the addressed- and
   refuted-items lists, defect counts, the grace round and the ceiling count, the record's run count and
   id counters (`review-fix-round.md`), the cold read, and any guard rail's settled answer.
4. **Warning sign before building.** The thread may have moved during the phase or at the card. Compare
   this pass's `facts.sections.thread_comment_count` with the previous prep's: when it rose **and** this
   pass's distiller reports `thread-vs-plan: refines` citing one of those new comments, print the
   refinement and end the session before S3 (§4's `end` shape: no phase line — this pass shipped nothing —
   then the `## Session summary`, its "Why" quoting the new comment, and the handoff). A refinement the thread
   already carried when the session started never pauses a later pass: the session's first pass built
   on it, and `refines` is a whole-thread judgment, so it would otherwise fire on every pass. Ignore every
   comment whose URL is in the session's **own-comments list** (§4.1's changes-required notes): the notes are the operator's, but this session already acted on them,
   so they cannot be news.

## 6. Ending the session

A session that ends at a checkpoint (`end`, a `context` end, a review not continued past, or a hard stop) →
the routed playbook's handoff, composed per
[`handoff-renderings.md`](handoff-renderings.md): it owns the session-wide `Changes:` line (anchored on
the value step 2 carried, with per-phase ranges when the session shipped more than one phase) and the
trailing `--pause` on resolver re-entry commands. A 90% wrap-up (§4.2) ends with the re-entry handoff
too, its `Why:` naming the interrupted phase and where it stopped. A re-route end (§2) ends with the routed
playbook's re-route handoff, its `Why:` also naming the review the shipped phase still owes, when a trigger held,
and where it waits (the pause review, §2.2).
