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
ends the **session** (SKILL.md §4), never a pass: a pass that continues emits none.

Two questions meet here and stay apart. **Review** is whether a human should look at the shipped phase
before later phases build on it (§2's triggers). Since #257 it never stops the session: the phase is
**highlighted** — its phase review posts a merge-gating `highlight` thread (§2.2), the phase-end line
announces it (§4), and the session goes on. The operator answers when they choose, on GitHub or in a review
session, and an answer asking for changes makes the next pass rework that phase first (§4.1). **Session
length** is whether this session has room for another phase, a rule the resolver applies to its own context
usage (§4.2) and never asks about.

## 1. Hard stops — no card, the existing handoff

The next phase is the first unticked row of the `## Phase tracker` S6 just wrote whose `depends-on` is
satisfied — never selected by title, and never by `facts.tracker.last_shipped.phase`, which after a changes
round (§4.1) names the reworked phase.

- The next phase is `operator` / `decision-only` — mid-plan, or trailing the last code phase → the
  operator-phase handoff. The resolver cannot run it, and the PR stays draft: the ready flip waits for
  every phase to be ticked (the spine's "Return to the routed playbook").
- The run is exiting on a re-route, or is a revision run → that run's own handoff; there is nothing to
  chain. A re-route after this pass's phase shipped is §2's **re-route** end: it still posts the phase review a
  trigger asks for (§2.2) and prints the phase-end line (§4) before that handoff, since the next session builds on
  the phase and no later step posts a warning sign's highlight.

Only a shipped **last planned** phase skips this file — nothing remains, and the spine's ready flip and
forward handoff own it.

## 2. Highlight, continue or end

Decide **continue**, **highlight** or **end** at S5.2, after the push and its `end` usage reading (§4.2) and before
the loop comment posts, and record it there as the pass's `Checkpoint:` line (§2.1). A changes round (§4.1)
records `changes` instead and takes none of these.

- `end` when the session ends here: it holds `--pause` (SKILL.md §1), the operator asked to stop after
  every phase; the pass is leaving on a terminating answer (**Re-plan**, **Restructure**, **Abort**, **Abort
  loop**), so its routed playbook's handoff follows; a **re-route** end — S5.1 exited by settle, `budget` or
  **Accept current**, so the phase shipped, and an answer this session already gave sends the plan or the issue
  back before the next phase (an `Audit` override whose reason lets this phase ship and re-routes to the planner
  before the next, as on PR #256), so the routed playbook's re-route handoff follows; the next unshipped phase in
  `facts.phases` (by `depends-on`) is `operator` / `decision-only`, §1's hard stop; or **`context`** — the `end`
  reading's band is `finish` or `wrap`, or its `projection_crosses_wrap` is true: the session has no room for another
  phase (§4.2). An `end` other than a terminating answer — a re-route end included — still posts the phase review when a trigger below holds,
  recorded `; highlighted: <trigger>` (§2.1) — never on a final pass (§2.2), which the last `code-shipping` phase is
  even when an operator or decision-only phase follows it.
- Otherwise **highlight** when **any** of these holds — a **trigger**, each meaning a human should review this
  phase before later phases build on it:
  - the shipped phase's `checkpoint` (`facts.phases`) is not `continue`: `highlight` (`parse.py` reads every
    legacy `pause` form as `highlight`, #257), or `null` (absent: a plan authored before the key, or a phase the
    planner left unmarked). Its category is `facts.phases[].checkpoint_category` (#219; `null` on a bare
    `highlight` or `pause`, a plan authored before the category), which the record names (§2.1);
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
    recorded, never a raise, #218). This is a trigger per the pass's `steps.pause_signals` (the key keeps its name,
    #257): at `all` (the `full` value) it is; at `checkpoint-and-warning` it is not, and only the `checkpoint` and
    warning-sign triggers highlight the phase. Below `full` a raise means the pass is on `full` rules (a sensitive
    path, or a failed sensitive read), so a pass §5 switched to `full` rules reads `full`'s value.
- Otherwise `continue`.

`highlight` posts the phase review (§2.2), announces it (§4) and then continues exactly as `continue` does (§5): the
`end` reading already found room, and no answer is awaited. There is no card.

**The build-check phase** (#206). When the shipped phase is `facts.design.check_phase` and it is not the final
pass, and the pass posts its phase review (a **highlight** value, or an `end` recorded `; highlighted:`), run the design check
([`../../_shared/design-check.md`](../../_shared/design-check.md)) at the pushed head before the phase review (§2.2),
whose `pause` call carries its four inputs; its comparison receives the declared level (`facts.design.fidelity.level`)
and the block's text verbatim (design-check step 3, #241). Then run design-check steps 3.1 and 3.2 (#241): `explain`
with `--pr-body` the body this S5.2 posted (the file the `pause` call passes, whose `## Design departures` S5.2 just
wrote), `--plan "<facts.distiller_bundle.plan_marker_path>"` (omitted when it is `null`) and `--trusted
<facts.design_departures.trusted>` — `true` on a fresh first phase pass, since this session's own `create-pr` opened
the PR — then, unless its envelope's `files.classification` is set (nothing to classify), the departure classification over the two
files it staged; the `pause` call then carries the two classification inputs too. The check keys on `facts.design.check_phase` — the plan's
`- Build check: phase <N>` line — never on `checkpoint_category`: a build-check phase can name an earlier category
than `experience`. Its comparison adds no trigger of its own: the plan highlights that phase (`highlight · experience`, or
an earlier category), and a plan whose build-check phase says `continue` was the reviewer's BLOCKER. The phase
review's body and the phase-end line (§4) list each recorded state's result — `match`, or `differs` with each difference marked
**explained** (naming the explanations that cover it, on the summary) or **unexplained** (on the state's design thread
or group) — with its two captures: for a state with a design thread in this review's spec, its spec `captures` (a
`url` where an upload landed or a capture comment was reused, else its fallback, which `not_uploaded` names), and for
every other state (`match`, already threaded, uncovered) the record's reference as `design-states.json` states it and
its `<facts.scratch>/design-build/<state-id>.<ext>` path. Read each class from the `pause` payload, never from
`design-classification.md`, since the script's coverage rule can overrule the classifier: a summary's
`design.covers` (explained, with `by`), a design thread's or group's `design.differences` (unexplained); a difference
no `new` entry lists is either in `unanchored_design` (name it so) or on a thread `matched` names (the summary's
`design-departure:` keys, or the state's `design:` key), so name that thread.
**When it cannot compare**, no design input is passed and nothing else in the pass changes: `facts.design.check`
`none` runs nothing and says nothing; `hold`, no `<!-- ui-prototype -->` block (`facts.design.block.present: false`
from this pass's full prep), a block with no readable fidelity level (`facts.design.fidelity.level` null — its
`**Fidelity:**` line missing, or malformed with `findings`; there is no default level, #241) or a failed step (a `DESIGN_CAPTURE_UNAVAILABLE` notice, a capture that failed —
`design-check.md` step 2: the tooling, not a state the build does not reach — an unread verdict) is named, with its route, in the phase review's body and the phase-end line —
`/ctrl-freaq:planner #<issue>` for `revised` (and for a `current` hold whose `check_phase` is `null`, below),
`/ctrl-freaq:designer #<issue>` for `unapproved` / `missing` (whatever its `check_phase`), `/ctrl-freaq:setup` for no block or no level (naming a missing line or the malformed line's findings). None adds a stop:
the session goes on as §2 decided. The final pass of a last (or only) build-check phase is §2.2's
design-only exception. A `hold` whose `facts.design.check_phase` is `null` (with a `current` citation, the plan's
`Build check:` line names no phase that ships code; a `## Phases` this prep cannot parse stops earlier,
`PHASES_MALFORMED`) matches no phase: the final pass names it, by §2.2's design-only review, with its route — `/ctrl-freaq:planner
#<issue>` for `current` or `revised`, the designer for `unapproved` / `missing`. A reusable UX convention the operator
states about the build is captured where they now review it: the review tool's walk of this phase or of a design
item ([`../../_shared/follow-up-filing.md`](../../_shared/follow-up-filing.md) "UX conventions").

On the **no-usage path** (§4.2: the host has no usage tool, or its reading carries no auto-compact point,
band `unknown`) there is no `context` end: a `highlight` posts its review and continues as `continue` does, so the
session runs to the last phase or an operator phase (§1), or to `--pause`.

Signals only add highlights: each turns `continue` into `highlight`, and nothing in this list turns a highlight into
`continue`. The context rule only ends a session earlier — it never skips a highlight's phase review, which an `end`
still posts. The planner's key and the operator's flag are the floor, and "this phase was routine" is a
judgment about your own work. Not warning signs: the S7 follow-up confirmation, settled findings (Plan-settled,
Deferred-by-plan, Refuted), and cold-read findings the loop fixed. S6 and S7 run after this decision and
raise no card that is a warning sign, so deciding at S5.2 loses nothing.

### 2.1 The record

Stage, immediately before the pass's `Review runs:` line, on a **non-final** pass (and on any pass leaving
on a terminating answer, which records `end`):

```
Checkpoint: phase <N> · <continue|highlight|end|changes> — <why>
```

`<why>` names each trigger: the plan's checkpoint trigger, in one of three forms — `checkpoint highlight · <category>`
(`checkpoint_category` set), `checkpoint highlight (no category)` (a bare `highlight`, or a legacy bare `pause`, a plan
authored before #219) or `no checkpoint key` (the key absent) — each warning sign (the card's header, the record's
heading, `budget` for that exit, or `left open: <R ids>` for a defect the pass left open), and the S5.2 call's `why`
when it raised. `end` names which ending: `--pause`, the terminating answer, a re-route end as `re-route to <the
planner|the drafter> (<the answer that sent it>)`, §1's operator-phase hard stop, or `context` (with the reading's
share). A `--pause`, re-route, operator-phase or `context` end adds `; highlighted: <trigger>`
when a trigger also held, so the record shows the phase review §2.2 posted; a terminating answer never does, since
no phase review posts on one. A changes round records `changes — <F ids>[; notes <url>]` under its own phase,
or `changes — notes <url>` when only held notes ask for it (§4.1). The shape is
[`../../_shared/review-loop-record.md`](../../_shared/review-loop-record.md)'s, whose reader skips the line.

### 2.2 The phase review

A review the operator owes is left on the PR, as review threads a person resolves or replies to in GitHub
([`../../_shared/review-threads.md`](../../_shared/review-threads.md), #170; a review pause until #257). **It posts
exactly when the pass highlights the phase**: one of §2's triggers held — the `Checkpoint:` value is **highlight**,
or an `end` recorded `; highlighted:`. It never posts on a final pass (the evaluator posts there: its backstop highlights the last `code-shipping` phase
only when the plan marks it `highlight` or a legacy `pause` outright, never by the no-key default) — bar one exception, the **design-only review** below — on `continue`, on an `end` with no trigger, on a
terminating answer, or on a changes round (§4.1), whose threads get replies instead. It runs **last in S5.2**, after
the thread replies: a reply re-bases the thread it answers (the contract's §6), so the review reads a thread the round
just fixed as `unreviewed` at its new reference, never as `superseded`, which would post a needless successor.

Write the model inputs to `facts.scratch`, one line each, only from records this pass already wrote:

- `highlight-sites.txt` — the phase's **highlight**: one `<N> <path>:<line>[-<line>] — <what to look at>` line per
  place in this phase's shipped diff a reviewer should look at for the trigger — the code the plan's category is
  about (the changed contract, the migration, the security boundary, the experience a build-check phase shows), the
  code a warning sign touched, the site the raise cited — `<N>` this phase, the text a sentence in plain words. Write
  at least one line. A line whose path is not in the phase's shipped diff is `rejected` `not-in-phase`, and a line
  that does not parse `bad-line`; with no valid line the script anchors the highlight at file level on the first
  shipped path, sorted, in the PR's diff (one with new-side lines first), so every highlighted phase posts its
  `highlight:<N>` thread whenever its shipped diff reads. When it cannot (an unread shipped diff), the
  `HIGHLIGHT_UNPOSTED` notice says so: name it in the review body, the phase-end line and the `## Session summary`,
  since the evaluator's highlight backstop skips a phase whose phase review posted.
- `security-sites.txt` — one `SEC-<n> <path>:<line>[-<line>]` line per `open` `## Security review` entry in the
  `--pr-body` file, from the entry's anchor. An entry whose anchor has no line gets no line (the script falls back
  to its anchor path). No open entry → pass no file.
- `plan-threads.txt` — one `<path>:<line>[-<line>] — <deviation>` line per `## Session summary` "Decisions and
  deviations" entry of this phase that departs from the plan at a code site in its shipped diff (a `## Changes`
  entry built differently, a settled item fixed with no card, a refinement built on). A card answer or an override
  record with no code site goes in the review body. So does every deviation the operator decided on a card — this
  session's, or an earlier session's that the PR body's `## Decided deviations` records — which never gets a line
  here: the phase review's body lists it ([`../../_shared/review-threads.md`](../../_shared/review-threads.md)
  §12; no trust read — this is this account's own PR). None → pass no file.

Then:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/review_threads.py pause "<facts.workspace.path>" \
  --repo <owner/repo> --pr <pr-number> --head <the pushed 40-hex head> \
  --base-ref <facts.workspace.base_ref> --phase <N> \
  --assess "<facts.scratch>/assess-shipped.json" --pr-body "<the body this S5.2 posted>" \
  --scratch "<facts.scratch>/pause-<N>" --reasons-trusted <true|false> --rigor <facts.rigor.level> \
  --highlights "<facts.scratch>/highlight-sites.txt" \
  [--security-sites "<facts.scratch>/security-sites.txt"] [--plan-threads "<facts.scratch>/plan-threads.txt"] \
  [--design-verdict "<facts.scratch>/design-comparison.md" --design-sites "<facts.scratch>/design-sites.txt" \
   --design-target <facts.design.record.fingerprint> --design-states "<facts.scratch>/design-states.json" \
   --design-build "<facts.scratch>/design-build" \
   [--design-explanations "<facts.scratch>/design-explanations.json" \
    --design-classification "<facts.scratch>/design-classification.md"]]
```

- The design inputs (#206) ride only on the build-check phase's review, after §2's design check ran and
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
  (a late switch included, `review-level.md` §5). The `full` value keeps all eight; `design` and `highlight` post at
  every level. A pass its loop-entry payload put on
  `full` rules passes `--rigor full`, not `--rigor <facts.rigor.level>`, since the shipped payload alone may no longer
  report them (a fix round reverted the sensitive file), and the pass's steps are `full`'s either way.

- `--assess` is the shipped-diff `assess` envelope S5.2 saved ([`review-level.md`](review-level.md) §5), so only
  what this phase shipped is flagged, and its changed paths are the phase's shipped diff `--highlights` checks against.
  The script anchors on the PR's whole diff itself.
- `--pr-body` is the body this S5.2's PR-body write posted: `create-pr`'s `<facts.scratch>/pr.md` in fresh mode,
  the file `edit-pr-body` staged in continue mode, or that write's `posted_body_path` when it reports one (it does
  only with `--attach`). Every non-final pass makes the write, to refresh `## Risk`.
- `--reasons-trusted` is `facts.out_of_plan.reasons_trusted`; on a fresh first phase pass `true` — this session's
  own `create-pr` opened the PR.
- The script reads the threads itself at the pushed head, posts no out-of-plan thread (#218) — it opens no
  per-file out-of-plan thread, no batch and no rider, and a successor keeps an `out-of-plan:` key only when its
  predecessor carried one beside another flag — and leaves every out-of-plan and batch chain head to the
  evaluator's S4.6, and always writes `review-spec.json` with `phase` when it writes one. A `highlight:<N>` entry
  carries its own `phase`, the phase it highlights, so a successor re-cut for an earlier phase's highlight is
  stamped with that phase, not this one (`recut_highlights`).

`threads_available: false` (`REVIEW_THREADS_UNAVAILABLE`) or `diff_available: false` writes no spec, and nothing
posts: without every thread each flag would look new and reuse a live `F` id. Otherwise, when the spec carries a
design thread with `captures`, first run the upload step, design-check step 6
([`../../_shared/design-check.md`](../../_shared/design-check.md), `<scratch>` = `<facts.scratch>/pause-<N>`):
`captures`, the `comment … --attach` post when it staged a body, then `apply-captures`, which writes the uploaded
URLs into the spec and reports `not_uploaded`. It comes before the review body, which names what it left at its
fallback, and an upload that does not land never holds the post. Then write each `new` thread's
`body` file per [`../../evaluator/references/review-threads.md`](../../evaluator/references/review-threads.md) §3,
to the thread template ([`../../_shared/review-threads.md`](../../_shared/review-threads.md) §2): the `Title:`
line, then **The change**, **Why it's flagged**, **Decide**, **Impact**, **Checked**, **Not checked** — the flags in a sentence each, the
out-of-plan `reason` only when `--reasons-trusted true`, a security thread's `Claim:` line right after its title, a successor's predecessor
link; the script adds the diff links and the closing line. A **highlight** thread's **Why it's flagged** names the phase and why it
is highlighted (the trigger, the category in plain words), and its **The change** each place to look — every text the payload's
`highlights` entry for it carries, the fallback said as such — and its **Decide** asks whether phase
`<N>`'s change is right for the phases after it to build on. Then the review body, `review-body.md` in the spec's
directory: `Phase review — phase <N> @ <7-hex head>` and the phase link (§3), then one line per anchorless trigger,
named as in the `Checkpoint:` `<why>` (the plan's checkpoint trigger in §2.1's form — `checkpoint highlight · <category>`,
`checkpoint highlight (no category)` or `no checkpoint key` — a failed sensitive-path read, each
warning-sign card, each override or failure record, a card answer or deviation with no code site, each
card-decided deviation the `plan-threads.txt` bullet left out), then the `overflow` and `unanchored_security` entries,
a `HIGHLIGHT_UNPOSTED` notice, and each capture the upload step left at its fallback (`apply-captures`' `not_uploaded`, or `DESIGN_CAPTURES_UNREAD`). A `rejected` line (a `security-sites.txt`, `plan-threads.txt` or `highlight-sites.txt` line
that did not parse, or names a site outside the PR's diff or the phase's) is fixed and the call re-run, or dropped — and a dropped
deviation goes in the review body, so nothing named goes unsaid. Then post it:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py review-post <owner/repo> <pr-number> "<spec_path>"
```

The receipt's `url` is the phase review, which the phase-end line carries (§4). The `pause` payload's
`waiting` counts the threads `/ctrl-freaq:review --phase <N>` will walk once this review posts: the phase's earlier
threads still waiting on a person plus every `new` one stamped with this phase, leaving out every thread a trusted
review stamp retired (`threads[].retired`) and every one this run retires, since the review that stamps them
(` · retires`) is this one. A cut-short read makes that a floor (`waiting_truncated`). **Threads wait** when `waiting`
is above zero or `waiting_truncated` is true. `recut_highlights` lists the earlier phases whose `highlight` successor
this review posted — an accepted highlight whose code this phase moved gates again, under its own phase's walk. Every
phase review posts one review, threads or none: an empty `new` list posts a body-only review, which the spec's
`phase` permits. Its threads are ordinary pipeline threads, gating the PR like the evaluator's until each is
`accepted` — resolved in GitHub, or accepted or dismissed by the operator's decision reply; a reply in one asks for
changes and keeps it gating (`changes-requested`), which the next pass reads as a changes round (§4.1) — and the
evaluator's later `flags` posts no duplicate of one. No phase-review path passes `--decision` — a decision reply
records an operator's card answer, and the resolver asks none here — and the resolver never resolves or unresolves a
thread (the contract's §11). A failed read, `REVIEW_PENDING_CONFLICT:` or any non-zero `review-post` exit changes
nothing else in the pass: say so, and why, in the phase-end line (§4) and the `## Session summary`, and go on as §2
decided. With no phase review posted, the evaluator's highlight backstop posts the phase's highlight at the gated head.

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

It gathers only design flags (no `--assess`: the final pass runs no shipped-diff call, and posts no highlight), re-cuts no batch or sensitive
group — it re-cuts design groups and the summary as any run does (#241), after design-check steps 3.1 and 3.2 ran as
§2 says — and writes the spec with `phase`; run the upload step (design-check step 6) first when the spec carries a design
thread, then write each `new` body and `review-body.md` (`Design review — phase <N> @ <7-hex head>`, then the
`uncovered_design` / `unanchored_design` entries, any notice, and the captures `apply-captures` left at their fallback)
as above, then `review-post` it.
That review is a **phase review** too (`docs/prd.md` §5.4 (f)), so the resolver still opens threads only
at a phase review, and it holds nothing: the last phase still ends with the ready flip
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
still opens the phase view). A changes round links from its base — the pushed head it started from — to its new
head (§4.1).

## 4. The phase-end line

Every non-final pass prints one line after S5.2, so the link is clickable in the transcript. It opens
`**Phase <N> — <title> shipped** (<K> of <M>) · <phase link>`, then:

- on **highlight**, the highlight: `· highlighted: <trigger> · <T> thread(s) · review: /ctrl-freaq:review #<issue>
  --phase <N> in <facts.workspace.path>`, `<trigger>` named as in §2.1's `<why>` and `<T>` the `pause` payload's
  `waiting` (`<T>+` when `waiting_truncated`), then ` · re-review: phase <P>` for each `recut_highlights` entry. When
  no thread waits, the line says `· highlighted: <trigger> · no thread waits` with no command — a review session
  would have nothing to walk. When the review could not post, `· highlighted: <trigger> · review not posted: <why>`
  (§2.2), and a `HIGHLIGHT_UNPOSTED` notice is named after the count. Then the continuation clause below. On the
  build-check phase, each state's design result (§2) prints as a block after the line, never on it;
- on **continue**, the continuation clause alone;
- on **end**, the ending — `· paused: --pause`, `· ended: context at <share>% of auto-compact`, `· ended: re-route
  to <the planner|the drafter>`, or `· next: phase <N+1> is an operator phase` — and, when the phase review posted,
  the highlight as above before it.

The **continuation clause** is `· continuing to Phase <N+1> — <title>`, plus `· highlighted (<category>): watch <what
to watch>` (`· highlighted: watch …` with no category, or no key) when that next phase's normalised `checkpoint` is
`highlight`, or `null` on a phase that is not the last `code-shipping` one (the final pass posts no highlight, §2.2): S1.5 runs only on a session's first pass (§5 step 3 skips it), so this is where every later
highlighted phase is announced as it starts. `<what to watch>` comes from that phase's `deliverable` and the plan's
`## Risks & watchpoints` entries that name it, in a few plain words. A trigger the pass finds later (a warning sign, a
raise) is named on its own phase-end line. When chat notes are held for an earlier phase (§4.4), the next pass is
its changes round, so the clause names that round instead — `· next: changes to Phase <P> — <title>`. A round the next
prep finds in `facts.phase_changes` is not yet known here: that pass announces it, in §4.1 step 6's line, when it
ends.

**The `highlight:` update.** In a coordinator-started session, when the phase review posted and threads wait, send
the coordinator a milestone update right after the line, before the next pass builds, whose first line is
`highlight: /ctrl-freaq:review #<issue> --phase <N> in <facts.workspace.path>`, the update's `context:` reading (§4.2)
on a line of its own after it: the coordinator turns it into a button that starts the review session beside this
one, and this session never waits for it. A re-review of an earlier phase (`recut_highlights`) is named in the
update's text with its own `--phase <P>` command. When the review could not post, or no thread waits, the update
says so and why, and carries no `highlight:` line — there is no button to a review with nothing to walk.

Then: **highlight** and **continue** → §5. **end** → the `## Session summary` block ("The `## Session summary`
block"), then the non-final handoff (§6), or a re-route end's re-route handoff; nothing follows the handoff, and in a coordinator-started session the
finishing message to the coordinator is that handoff, verbatim.

### 4.1 The changes round

A **changes round** reworks an already-shipped phase `<P>` — a revision of work already pushed, like the spine's
revision run (S4) — because the operator asked for a change to it after it shipped: a thread stamped with `<P>` reads
`changes-requested` (a reply in GitHub asking for a change, or a `changes` decision reply a review session recorded,
its notes as `reply_reason`), or chat notes named `<P>` (§4.4). It never stops to ask: there is no card.

1. **When it runs.** At a pass's start, spine S4: after an active `facts.interrupted` (which still wins — a
   `kind: changes` record is this round, interrupted), a non-empty `facts.phase_changes` — the shipped phases with a
   thread in `changes-requested`, ascending — or notes held for an earlier phase (§4.4) makes this pass a changes
   round on the lowest such phase `<P>`, before any later phase builds. A `PHASE_CHANGES_UNREAD` notice means the
   threads could not be read, so `[]` is unknown, not clear: say so in one line and build the cursor's phase — the
   threads still gate the evaluator, and the next pass's prep reads them again. With every phase shipped there is no
   later phase to protect: the pass is spine S4's revision run, whose iteration 1 already takes those threads
   ([`review-fix-round.md`](review-fix-round.md) "Resume hint"), never a changes round. When S4 selects the round,
   print one line before any edit: `**Reworking Phase <P> — <title>** · changes asked on <F ids>[ · notes <url>]`, or, when
   only held notes ask for it, `**Reworking Phase <P> — <title>** · changes asked in notes <url>`.
2. **The `start` reading** is the pass's own, taken at spine S1 with `--phase <P>`, which knows the pass is a changes
   round from the same facts step 1 reads (S1 runs before S4): below `wrap` it ends nothing and runs no projection
   test — the round finishes shipped work rather than starting a new phase; at `wrap`, post the pending-round record
   (§4.2 "90% wrap-up", `changes from` the pushed head) and end.
3. **The change set** is that `facts.phase_changes` entry's threads and the notes held for `<P>`. Threads stamped with
   another phase wait for their own round; an operator thread with no phase stays the next build pass's iteration-1
   input ([`review-fix-round.md`](review-fix-round.md) "Resume hint").
4. **A change that contradicts a locked plan decision** (`## Architecture decisions`, a `[user decision …]`)
   is the existing **Re-plan** re-route to the planner, quoting the decision.
5. **Otherwise**, first run the §8 gate when `facts.test_gate.settles_head` is false (the owed gate,
   [`test-overlap.md`](test-overlap.md) §1): the round builds nothing, so nothing else tests the head it starts from. Then S5.1 runs at `<P>`'s declared review level, at the phase-delta scope of the round itself — base = the
   pushed head the round starts from, this pass's `facts.workspace.upstream_sha`, never `<P>`'s entry SHA (it now spans
   later phases' code) and never `facts.tracker.last_shipped` — with iteration 1's input the change set. The same base
   is the loop-entry `assess` range (`--phase <P> --since <base>`, [`review-level.md`](review-level.md) §2) and the
   cold read's (spine S5.1 step 4): a `Cold read: phase <P> @ <sha>` record from the phase's first ship predates the
   later phases' code, so it never sets the base here. Then S5.2 runs no shipped-diff call ([`review-level.md`](review-level.md)
   §5 — a changes round takes no checkpoint, §2), names any warning sign the round raised or the loop-entry `raised`
   on its `changes` line and in the `## Session summary`, pushes once and posts **no** phase review, the loop comment posts `## Review loop — phase <P>` with
   `Checkpoint: phase <P> · changes — <F ids>[; notes <url>]` (`changes — notes <url>` when only held notes ask for it), the threads get their replies (which re-base them,
   the contract's §6), and S6 re-projects `<P>`'s tracker row and DoD ticks onto the new head.
6. **After the push**, print `**Phase <P> — <title> changes pushed** · <link from the round's base to the new head> ·
   answered: <F ids>[ · notes <url>]` (`answered: notes <url>` when only held notes asked for the round) and the continuation clause (§4), naming the tracker cursor's next phase (§1),
   never `<P>+1`, and the `end` reading decides: `under` with
   no crossing projection → §5, whose next prep may find another changes round; `finish`, `wrap` or a crossing
   projection → a `context` end (§4's `end` shape: the summary, the handoff). The push has happened, so this is a
   normal `context` end, never an interruption.

The next pass's `facts.tracker.last_shipped` names `<P>`, the nearest ticked ancestor of HEAD, so the next phase's
review base is the round's new head; the next phase itself is still the tracker cursor's (§1).

### 4.2 Context usage

The resolver reads its own context usage from the host's context-usage tool. If the host has one — on Claude
Desktop, `get_usage` with `session_id: "self"`, which returns `context.tokensUsed`, `contextWindow`,
`percentUsed` and `autoCompactsAtPercent` — read it at each **milestone**; otherwise take the **no-usage
path**. The coordinator never reads usage on the resolver's behalf.

**Milestones**, and the `--point` each passes: a pass's prep (`start`), after each S5.1 round (`round`), and S5.2
after the push (`end`); on a final pass the CI step ([`ci-watch.md`](ci-watch.md)) takes two more `round` readings,
before its fix-design dispatch (§6 step 3 there) and inside a fix cycle after its `code-review`'s fix round (§7 step 5). The script's `answer` point has no caller since the Review card retired (#257). Each reading goes through the script, which keeps
this session's ledger (`<facts.scratch>/context-usage.jsonl`) and does the arithmetic; the session's **first**
reading passes `--new-session`, because the scratch dir outlives the session. The `start` reading's `--phase` is
S1's focus phase; the script pairs a pass's `start` with its next `end` whatever phase S4 settled on:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/phase_review.py context --scratch "<facts.scratch>" --phase <N> \
  --point <start|round|end> --used <tokensUsed> --window <contextWindow> \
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
  since this pass shipped nothing). The changes round's `start` is the exception §4.1 step 2 names.
- **`round`** — `wrap` → the 90% wrap-up, below. Any other band continues the loop: past 65% the phase is
  finished, not abandoned. The CI step's reading before its fix-design dispatch is the exception: `wrap` there
  dispatches and edits nothing, and its reproduced checks join that run's **Tests red** card (`ci-watch.md` §6).
- **`end`** — §2 (`context`). A `wrap` reading here is a `context` end, not a wrap-up: the phase is complete
  and pushed.
- **No-usage path** — no milestone ends a session on usage: phases run as §2 decides, a highlight continuing as
  `continue` does.

**90% wrap-up** — on a `wrap` reading mid-phase, stop without completing the phase. A §8 test run still out is stopped
first ([`test-overlap.md`](test-overlap.md) §6), and `<where it stopped>` then says the tests did not finish; one that
ended red says they failed:

1. Commit every uncommitted edit locally — `wip: phase <N> interrupted at <share>%` — and never push.
2. Append to `<facts.scratch>/loop-comment.md` (open it with the marker and the `## Review loop — phase <N>`
   heading if no loop entry did) the line

   ```
   Interrupted: phase <N> @ <40-hex HEAD> · build — <where it stopped>
   ```

   (`<where it stopped>` says so when the wrap-up lands in a revision run, which builds no phase; record it
   under the ledger's phase number — the last `kind: code-shipping` phase, `1` on a single-phase issue; a
   wrap-up inside the CI step's fix cycle reads `CI fix for <check>` and opens the file afresh, since S5.2 already
   posted and deleted the pass's, `ci-watch.md` §7)

   or, when the reading lands during a changes round (§4.1), or at its `start` (§4.1 step 2, the pending-round
   record),

   ```
   Interrupted: phase <N> @ <40-hex HEAD> · changes from <40-hex entry SHA> — <notes comment url, or `threads only`>
   ```

   (`<entry SHA>` the round's base, §4.1 step 5's: the pushed head it started from), then close it with
   `Review runs: phase <N> · <count> · interrupted` (`0` for a pending round; a CI-cycle wrap-up counts the cycle's
   `code-review` runs, as any interrupted pass's count does). No `Checkpoint:` line.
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
tracker cursor and `facts.phase_changes`). Read the fact from the pass's **full** prep: a `--refresh` prep has no workspace, so it cannot
retire a record by its closed PR or report `head_contains`. A wrap-up pushes nothing and records no gate outcome, so
every kind below runs the §8 gate before S5.1: a build always does, and the kinds that build nothing (a revision run, a
changes round, a CI fix) do unless `facts.test_gate.settles_head` is true ([`test-overlap.md`](test-overlap.md) §1).

- `kind: build` and `facts.revision.active` — the phase already shipped (every phase ticked, or a single-phase
  issue whose PR is open: spine S4's revision-run test), whatever `head_contains` says: the wrap-up landed in a revision run, which builds no phase → resume that revision run (spine S4 "Revision run"): nothing to build,
  S5.1 at the final scope over the local commits (`head_contains`), or from `facts.workspace.upstream_sha`,
  said in one line.
- `kind: build`, not `facts.revision.active`, `head_contains` → resume the **build** at S5: implement what the
  phase still owes (its remaining `ships`; the plan's work on a single-phase issue) from the record's `note` and
  the local commits, then S5.1 as usual. Seed the loop from the record's own comment
  ([`review-fix-round.md`](review-fix-round.md) "Resume hint"). A `note` naming `notes held for phase <P>: <url>`
  holds those notes again (§4.4), for `<P>`'s changes round once this phase ships. A record whose `<where it
  stopped>` reads `CI fix for <check>` (a trailing operator or decision-only phase left unticked, so the run is no
  revision run) resumes the CI step's cycle, not a build: nothing to build, S5.1 at the final scope over the local
  commits, then S5.2's push, which runs the CI step again ([`ci-watch.md`](ci-watch.md)).
- `kind: build`, not `facts.revision.active`, not `head_contains` (the local commits are gone) → rebuild the
  phase from `facts.workspace.upstream_sha`, and say so in one line.
- `kind: changes` → the changes round (§4.1 steps 3–6): its change set the notes from the comment the record's
  `note` links (or `threads only`) and `facts.phase_changes`' threads for that phase (a `notes held for phase <Q>: <url>`
  clause in the note holds those notes again for `<Q>`, §4.4), `facts.interrupted.entry` as
  step 5's base and step 6's link base. With `head_contains`, step 5 continues from the local wip commits; otherwise
  it starts from `facts.workspace.upstream_sha`, said in one line — the same rule as `build`. Steps 3 and 4 run no
  loop, so before an empty change set's one line (nothing asked for any more) or step 4's re-route, post the
  record's closing comment — the marker, `## Review loop — phase <N>`, then `Checkpoint: phase <N> · changes —
  nothing asked for` and `Review runs: phase <N> · 0 · settled` for an empty change set, or
  `Checkpoint: phase <N> · end — Re-plan` and `Review runs: phase <N> · 0 · re-plan` — with `gh_persist.py comment`
  on the PR, and delete it: only a later pass of the phase retires a `changes` record.

A record stops being active once a later trusted pass of its phase settles (any exit but `interrupted`), or —
a `build` record only — once a closed PR this account opened from the work branch has a head past its SHA:
only a completed pass's S5.2 pushes past a wrap-up, so that head records the work done.

### 4.4 Chat during a phase

The operator may write in this chat (or, in a coordinator-started session, have a message relayed) while a phase
builds. Act on it once the **current fix round finishes and commits** — or, before the loop starts, once the phase's
build is committed — never by abandoning work in flight. A question is answered then and changes nothing; a change
request becomes changes-required notes. A change request also waits for the join while the §8 tests run
([`test-overlap.md`](test-overlap.md) §4), since acting on it edits the worktree:

- **On the current phase**, or naming no phase → the next S5.1 round's input, the way a finding is, classified by the
  rubric like any item ([`review-fix-round.md`](review-fix-round.md)); a loop that has settled re-opens on it as
  round 1 (S5.1's Reset). The exception: on the final pass, a note naming `## Polish` ledger ids after
  finalisation's announcement is a disposition answer, handled by [`finalisation.md`](finalisation.md) §3 ("A
  redirect before the push") — never the next round's input, and never a Reset.
- **On an earlier shipped phase `<P>`** → stage the notes, verbatim, to `<facts.scratch>/review-notes-<k>.md`
  (`<k>` counting this session's notes) under the heading `Review — phase <P> @ <short-sha> — changes required`,
  and post them at once:

  ```bash
  ${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py comment <owner/repo> issue <N> "<facts.scratch>/review-notes-<k>.md"
  ```

  Add the comment's URL to the session's **own-comments list** (§5 step 4) and hold the notes: they join `<P>`'s
  changes round at the next pass's start (§4.1), the pass after the current phase ships. Never run `<P>`'s round
  inline mid-phase — its fix would land inside the current phase's review scope.
- **The session ends before the held round runs** at a pushed phase (a `context` end, `--pause`, a hard stop, a
  terminating answer) → post the pending-round record for `<P>` — the lowest phase notes are held for, when there are
  several, its note naming every other held notes comment's URL (`…; notes held for phase <Q>: <url>`), which the
  resumed round holds again, since prep keeps only the latest record — on the PR: the marker, `## Review loop — phase <P>`,
  `Interrupted: phase <P> @ <40-hex pushed head> · changes from <40-hex pushed head> — <notes comment url>` and
  `Review runs: phase <P> · 0 · interrupted`, through `gh_persist.py comment` as §4.2 step 3 does, then delete the
  file. The next session's `facts.interrupted` resumes it (§4.3). It is the existing `changes` record; no other
  `Interrupted:` kind exists.
- **A 90% wrap-up** with notes held → post no pending-round record: prep keeps only the latest `Interrupted:` record
  (the last one wins), and the wrap-up's own `build` record must survive, since its unpushed commits are the current
  phase's work. Name the notes in that record's `<where it stopped>` instead — `…; notes held for phase <P>: <notes
  comment url>`, one such clause per held phase — and §4.3's build resume holds them again for `<P>`'s round once the current phase ships.

### The `## Session summary` block

The operator reads it cold, so it stands alone, each section a few bullets. Written per
[`voice.md`](../../_shared/voice.md) (read it first if it is not already in context). It sits outside `## Handoff`, never a segment of it
([`../../_shared/handoff-format.md`](../../_shared/handoff-format.md)). It prints when the session ends, never at a
highlight that goes on.

- **Why the session ended** — in plain words: the operator asked to stop after each phase (`--pause`), the next
  phase is an operator phase, a terminating answer, the answer that sent the plan or the issue back after the phase
  shipped (a re-route end), the thread comment that refines the plan (quoted), the session's
  context reached `<share>%` of the auto-compact point (or the next phase would likely cross 90%), or a 90% wrap-up
  and where the phase stopped.
- **What changed** — per phase this session shipped: what it does now that it didn't before, its phase link,
  and the DoD bullets it ticked; per changes round, what it changed and which threads it answered.
- **Decisions and deviations** — every answer the operator gave on a card this session, every
  announced choice (`Did X because Y`), every override or failure record written to the PR body, and
  every place the build departs from the plan (a settled item fixed here, a refinement built on, a
  `## Changes` entry built differently) — each with its reason. On a final pass it names the CI step's outcome —
  green, each fix with its commit, known failures, card answers — or the skip and its reason ([`ci-watch.md`](ci-watch.md) §9). `None — built as planned.` when empty,
  never omitted: a missing section reads as one left out.
- **What to check** — for each phase this session highlighted, why (the trigger in plain words: the plan's checkpoint
  in §2.1's form with the category in plain words, the warning sign — which card rendered and why, which record was
  written — or the raise (which path, which dimension and site the judgment cited, or that the judgment's verdict
  could not be read, which counts as a raise)), its phase review's link — the flagged code is a thread there: resolve it in GitHub
  once it is fine, or reply to ask for a change — and, when threads wait, `/ctrl-freaq:review #<issue> --phase <N>`
  with its folder; when the review could not post, or no highlight thread posted, say why. Then the specific places a
  reviewer should look (the riskiest change, a deviation's effect), each with its file and the phase link, and what the
  next phase will build on top of them. End with how to steer it: a change asked for on a phase's thread makes the
  next pass rework that phase before building further (§4.1), and a comment on the issue before the next session
  starts reaches it — that session reads both from GitHub, and nothing else carries a note across.

## 5. Continue

1. Delete this phase's staging files from `facts.scratch` — `pr.md`, `pr.posted.md`, `shots/`,
   `issue-body-projected.md`, `test-gate.log`, `review-diff.patch`, `cold-read-diff.patch`, any `slice-<M>-ticked.md`, and the phase
   review's `assess-shipped.json`, `highlight-sites.txt`, `security-sites.txt`, `plan-threads.txt` and `pause-<N>/`
   (§2.2) — but never `context-usage.jsonl`: it holds every completed phase's growth, which the projection reads (§4.2). A surviving fresh-mode
   `pr.md` restaged by a later `edit-pr-body` would overwrite the tracker tick S6 just wrote. The next
   pass's first PR-body write restages from `facts.tracker.body_path` — the PR body the new prep
   fetched, which at that point *is* the body this session last wrote — and S6's "restage from the body
   this run last wrote" rule governs every write after that pass's own S5.2.
2. Re-run prep **in full** — `prep_resolver.py <issue> <owner/repo>`, **no `--refresh`**. `--refresh`
   skips the workspace assertion, so it returns no `facts.workspace` and no reachable
   `facts.tracker.last_shipped` (the next phase's review base). The setup hooks re-run, deliberately: a
   phase can change what setup installs (a new dependency), and a new session would re-run them too, so
   skipping them would break the rule above. The new facts block replaces the old one wholesale — it now
   reads `vector.mode: continue` on this session's own PR, and its `facts.phase_changes` reads the threads a
   review session or a GitHub reply answered meanwhile — with one value carried over: the **first**
   prep's `facts.workspace.upstream_sha`, the session-entry anchor of the handoff's `Changes:` line. Note
   it before the first re-run; every later prep reports the next phase's start instead.
3. Re-enter the spine at **S1** in continue mode (S2 skips there, as it always does) and skip S1.5 —
   the printed line already named the phase. Every per-run state in the spine and its references starts
   over, seeded only from GitHub as a new session's would be: S5.1's loop-entry SHA, the addressed- and
   refuted-items lists, defect counts, the grace round and the ceiling count, the record's run count and
   id counters (`review-fix-round.md`), the cold read, and any guard rail's settled answer. S4 makes the pass a
   changes round when §4.1 step 1 says so.
4. **Warning sign before building.** The thread may have moved during the phase. Compare
   this pass's `facts.sections.thread_comment_count` with the previous prep's: when it rose **and** this
   pass's distiller reports `thread-vs-plan: refines` citing one of those new comments, print the
   refinement and end the session before S3 (§4's `end` shape: no phase line — this pass shipped nothing —
   then the `## Session summary`, its "Why" quoting the new comment, and the handoff). A refinement the thread
   already carried when the session started never pauses a later pass: the session's first pass built
   on it, and `refines` is a whole-thread judgment, so it would otherwise fire on every pass. Ignore every
   comment whose URL is in the session's **own-comments list** (§4.4's notes): the notes are the operator's, but this session already acted on them,
   so they cannot be news.

## 6. Ending the session

A session that ends at a checkpoint (`end`, a `context` end, or a hard stop) →
the routed playbook's handoff — a re-route end's is its re-route handoff — composed per
[`handoff-renderings.md`](handoff-renderings.md): it owns the session-wide `Changes:` line (anchored on
the value step 2 carried, with per-phase ranges when the session shipped more than one phase), the
trailing `--pause` on resolver re-entry commands, and the `Why:` naming each highlighted phase whose threads still
wait. A 90% wrap-up (§4.2) ends with the re-entry handoff
too, its `Why:` naming the interrupted phase and where it stopped.
