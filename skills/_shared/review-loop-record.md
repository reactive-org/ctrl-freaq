# Review-loop record — shared contract

The **review-loop record** is the fixed-shape part of the loop comment the resolver posts on a PR at each
phase's push (an interrupted pass posts at its wrap-up instead, on the PR or else on the issue —
"Interrupted passes"): one line per finding the loop classified, and one line per loop pass counting its
`code-review` runs. It is the single source of truth for that shape. The writer is the **resolver**:
`resolver/references/review-fix-round.md` step 8 stages the lines, and `resolve-spine.md` S5.2 posts them (an interrupted pass's wrap-up posts its own,
`resolver/references/phase-continuation.md` §4.2).
The readers are **`review-report`**, through `parse.scan_review_loop` and `scripts/review_report.py`,
and **`setup`**'s recurring-class proposals (`prep_setup.py --repo`, #99), which compose that core in-process. Those readers take a loop comment only when its author's
`authorAssociation` is `OWNER`, `MEMBER` or `COLLABORATOR` (`pipelib.trust.TRUSTED_ASSOCIATIONS`,
re-exported as `review_report.TRUSTED_ASSOCIATIONS`; SEC-1, #99), and a PR body's ledger and security record only when the PR author's is; other or unknown
authors' text is counted in `skipped` and never reaches a record, so a loop comment posted under an app
or bot token outside that set is not read. The resolver reads its own record
back too, under the same rule (#139): `prep_resolver` reads the latest `Interrupted:` record from the
trusted PR and issue comments as `facts.interrupted`, and on resume it seeds its settled items, defect fixes, `Cold read:`
record and the next `R` id only from the trusted comments its prep stages (`facts.resume`), never from
an untrusted author's (`review-fix-round.md` "Resume hint" and "What you hold at round entry"), so a change to
the line shape reaches it.

## Why it exists

Evidence for the loop's design, such as the 503-issue audit behind the rubric's provenance axis and the
retros behind its fix disciplines, used to be gathered once, by hand, from prose. A loop comment recorded
each item's provenance and tier in a prose parenthetical and never recorded its bucket, so no script
could say which findings were fixed, which were wrong, which the plan intended, and which did not matter.
The record fixes the facts on one line per finding. Judgment stays with the model, which picks the
bucket, the tier and the class key at classification. The script only counts (CLAUDE.md "facts by
script, meaning by model"). The loop comment is not a frozen artifact (`docs/prd.md` §7), so this format
is a story's change, not a contract break.

## Format

The first line of **every** loop comment the resolver posts is the marker `<!-- review-loop:v1 -->`, and
that includes each per-round comment a `BODY_TOO_LONG` split produces. The marker tells a reader that
the comment carries record lines. A comment without it is never read for them, so a human quoting a
finding line elsewhere is not counted. A verdict record ([`verdict-record.md`](verdict-record.md)) is never read as a
loop comment, a pre-contract one included, whatever the PR summary it quotes holds. Under the marker, the comment uses two pinned headings:
`## Review loop — phase <N>`, then `### Round <k>` for each staged round section, `<k>` being the round's
number as S5.1 counts it (its **Reset** rule restarts the count, so a heading can repeat within a pass). The pass's loop entry
opens `loop-comment.md` with the marker, the phase heading and its `Review level:` line
(`resolver/references/review-level.md` §3), so **every pass posts a comment**: at least the marker, the
phase heading, its `Review level:` line (a pass with no loop entry — a pending round, or a resumed round's
closing comment — has none: "Interrupted passes"), a non-final pass's `Checkpoint:` line (an interrupted pass
writes `Interrupted:` instead — "Interrupted passes") and its `Review runs:` line. Each comment a split produces repeats the marker and the phase
heading above its round, so its rounds count under their phase. Only the last comment carries
`Review runs:`.

```
<!-- review-loop:v1 -->
## Review loop — phase 1
Review level: phase 1 · high — plan declares `medium` for phase 1; raised to `high`: sensitive path `scripts/` matched `scripts/importer.py`

### Round 1
Defect count: 2
- R1.1 · addressable · introduced · defect · fixed · review · class: stale-read-after-write · site: scripts/importer.py — the cache is read before the write lands: the read now follows the write
- R1.2 · addressable · introduced · polish · ledger P1.1 · review · class: misleading-name · site: app/helpers/date_helper.rb — `format_short` returns the long form
- R1.3 · refuted · pre-existing · defect · settled · review · class: missing-nil-guard · site: Sources/Sync/SyncClient.swift · check: upheld — a nil token crashes `refresh`: the guard at its call site makes it unreachable
Defect fixes: phase 1 @ 3f9c2ab — scripts/importer.py:load_rows

### Round 2
Defect count: 0
- R1.4 · plan-settled · introduced · polish · settled · cold-read · class: config-read-vantage · site: (none) — config is read from the working tree, not a pinned ref

Settled (not addressed):
- refuted — a nil token crashes `refresh` — evidence: guard read at the call site — check: upheld
- plan-settled — config is read from the working tree — cites: ## Architecture decisions "<bullet>"
Review runs: phase 1 · 3 · settled
```

(The example's paths mix Python, Ruby and Swift on purpose: the format is stack-neutral.)

### The finding line

```
- R<phase>.<seq> · <bucket> · <provenance> · <tier> · <action> · <source> · class: <key> · site: <path>[ · check: <verdict>] — <item>
```

One line per classified item, written in the section of the round that classified it. The fields are
separated by ` · ` and end at the first ` — `. Everything after that is the item, so the item may itself
contain ` · ` or ` — `.

- **`R<phase>.<seq>`** is a stable id, minted at classification. It mirrors the ledger's `P<phase>.<seq>`:
  `<phase>` follows the ledger's rule (`polish-ledger.md` "Format"), so a revision run records under the
  last `kind: code-shipping` phase and an epic integration PR records under `1`. `<seq>` continues from
  the highest `R` id that phase already has, on the PR's trusted loop comments (the resolver's resume seed, `facts.resume`) or staged this pass. An id is never reused or
  renumbered. A line repeating an id already seen is unparsed: `parse.scan_review_loop` catches a repeat
  within one comment, and the report core catches one across the PR's comments, keeping the first in
  comment order.
- **`<bucket>`** is the item's **final** bucket, after the dismissal check ("Buckets").
- **`<provenance>`** is `introduced`, `adjacent` or `pre-existing`.
- **`<tier>`** is `defect` or `polish`. For an Addressable item it is the tier. For every other bucket it
  is the rubric's **claim tier**: the claim read as if true. So the field is never empty.
- **`<action>`** records where the item ended this round, after any card's answer ("Actions").
- **`<source>`** is where the finding came from ("Sources").
- **`class: <key>`** is a kebab-case slug, `[a-z0-9]+(-[a-z0-9]+)*`, one to five words. It names the
  failure class, not the site (`stale-read-after-write`, `doc-overclaims-code`; never a path or a
  symbol). The model chooses it at classification and reuses it for the same class within the PR.
  Recurrence is judged by the model: the report counts exact keys, and whether two keys describe the same
  finding coming back is the model's judgment, in `setup`'s proposals (#99). A closed enum would put meaning in the script and could not fit
  every stack.
- **`site: <path>`** is one repo-relative file, never `path:line` (the ledger's durable-anchor rule). It
  is the first file the finding names. A class finding's other sites stay in the item text. Write
  `site: (none)` when the finding names no file.
- **`check: <verdict>`** is present only when step 4's dismissal check returned a verdict on this item. It
  is absent otherwise, including when the check returned none; the item text says so instead.
- **`— <item>`** is the finding in one line, then optionally `: <what changed>`. It is free text to the
  end of the line.

**No line** is written for:

- an `apply` ledger item being fixed — its ledger entry's `applied` is its record;
- a security-pass finding — its record is the PR body's `## Security review`;
- a `## Polish` entry finalisation's re-check reclassifies as a defect and fixes
  (`resolver/references/finalisation.md` "3. Triage") — its ledger `drop` with the `reclassified: defect`
  note is its record, read under the "Outcomes" table's rule 4b;
- a verbatim repeat that step 3 re-settles silently — its `Settled (not addressed):` entry carries the
  repeat count, and, when the dismissal check ran on it again, an upheld verdict as its ` — check: upheld`
  suffix. A verdict that overturns it puts it back into classification, so it gets a new line.
- a finding the resolver's CI step classifies in a fix cycle's `code-review` — the PR body's `## CI failures`
  records it, as the finding line's fields with no `R` id (`resolver/references/ci-watch.md` §8), since a loop comment would count as a second pass of the
  final phase.
- a test failure the resolver's §8 gate left for a fix round (#301, `resolver/references/test-overlap.md` §5) — the
  round's `Test gate:` line records it, since no reviewer found it and `<source>` is a closed set.

A repeat that brings new evidence is classified fresh and gets a new line.

**Items recorded outside a fix round.** A light re-review's polish (`resolve-spine.md` S5.1 step 3),
the findings of a cold read run on an **Accept current** exit, and the findings of a review a rigor level runs once
with no fix round after it (#198: the re-review after the cold read's or the security round's one fix round, and an
`apply` round's or finalisation's bounded light re-review — a defect it finds `deferred`, its polish ledgered) are
recorded without a fix round. They are
written the same way, in a `### Round <k>` section of their own that continues the round count, and their
`R` and `P` ids are minted there. So every classified item gets its line, and every ledger entry gets its
id, before S5.2.

The loop comment's other fixed lines keep their shapes, and the record adds to them, never replaces
them. The resume hint seeds from `Settled (not addressed):`, `Defect fixes:` and `Cold read:`.
`Security review:` and `Finalisation:` summary lines stay as they are. The reader skips those two,
because the PR body's `## Security review` and `## Polish` sections hold what they summarise.

A round that fixed a failed §8 test run's failures carries one more line, which the reader also skips:

```
Test gate: failed @ <40-hex gate commit> — <tests>
```

It is the round's history only. Whether a commit is tested is read from the PR body's own `Test gate:` line, never here.

The record also carries the pass's review level, as one line directly under its phase heading, written at
loop entry from that pass's own `blast_radius.py assess` call (an interrupted run's surviving line is
replaced; `resolver/references/review-level.md` §3):

```
Review level: phase <N> · <low|medium|high|xhigh> — <why>
```

`<why>` names the level the plan declared and its source, then each signal that raised it
(`resolver/references/review-level.md` §3). `low` appears only when the script issues it, from a rigor level whose
`fixed_level` is set (#198, `resolver/references/review-level.md` §1); a plan's own `## Review level` grammar never
carries it. The reader skips this line too: it matches neither a finding line nor `Review runs:`.

A **non-final** pass also records its phase checkpoint (an interrupted pass, which never reaches S5.2, records
none), as one line immediately before its `Review runs:` line, staged at S5.2 (`resolver/references/phase-continuation.md` §2):

```
Checkpoint: phase <N> · <continue|highlight|end|changes> — <why>
```

When the plan's checkpoint is a trigger, the `<why>` names it with its category (#219):
`checkpoint highlight · <category>`, `checkpoint highlight (no category)` for a bare `highlight` or a legacy bare
`pause` (`parse.py` reads every `pause` form as `highlight`, #257), or `no checkpoint key`, so a highlight's reason
can be audited across PRs. The line's shape is unchanged.
`highlight` (#257; `review` before it, when a trigger raised the Review card it retired) records that the phase
review posted with its `highlight` thread and the session went on, the context rule permitting: no card, no stop.
A **changes round** — a pass that reworks an already-shipped phase `<P>`, because a thread on it reads
`changes-requested` (`facts.phase_changes`) or the operator's chat notes asked for it — records
`Checkpoint: phase <P> · changes — <F ids>[; notes <url>]`, or `Checkpoint: phase <P> · changes — notes <url>` when only
the operator's held notes ask for it, under its own `## Review loop — phase <P>` heading.
`end` records `--pause`, a terminating answer (which stages the line on a final pass too), a re-route after the
phase shipped (`re-route to <the planner|the drafter> (<the answer that sent it>)`), an operator-phase hard
stop, or a `context` end (the session's context usage leaves no room for another phase); all but a terminating
answer add `; highlighted: <trigger>` when a trigger also held, which says the phase review posted all the same — the
`<why>` forms are `resolver/references/phase-continuation.md` §2.1's. A record posted before #257 may carry
`review`, `review — changes required` or `; review required: <trigger>`; they keep their old meaning. The reader
skips this line as well.

### Interrupted passes

A pass the resolver wraps up before its phase is complete — its context usage crossed the wrap-up
threshold (`resolver/references/phase-continuation.md`) — never reaches S5.2: nothing is pushed, and its
loop comment is the next session's resume seed. Its comment has the record's shape up to the point it
stopped — the marker, the `## Review loop — phase <N>` heading, its rounds if any — then, with no
`Checkpoint:` line, one `Interrupted:` line immediately before its `Review runs:` line, which stays the
comment's last line:

```
Interrupted: phase <N> @ <40-hex HEAD> · build — <where it stopped>
Interrupted: phase <N> @ <40-hex HEAD> · changes from <40-hex entry SHA> — <notes comment url, or `threads only`>
Review runs: phase <N> · <count> · interrupted
```

`build` is a phase whose build stopped part-way, or a revision run's pass (recorded under the ledger's phase
number — `resolver/references/phase-continuation.md` §4.3 resumes it as a revision run); `changes from <entry>` is a changes round on an
already-shipped phase (#257: a `changes-requested` thread on it, or the operator's chat notes; before #257, the
resolver's Review card asked for it), `<entry>` the round's diff base — the pushed head the round started from
(the shipped phase's entry SHA in a record posted before #257). Chat notes held for an earlier phase when the
session ends before its round runs post the same record with no rounds — a pending round, `changes from` the
pushed head, `Review runs: phase <N> · 0 · interrupted`. A resumed `changes` round
that ends before its loop (nothing asked for, or a **Re-plan**) posts a closing comment with no rounds and no
`Review level:` line, `Review runs: phase <N> · 0 · settled` or `· 0 · re-plan`, so the record retires. Both SHAs are
full 40-hex: a short SHA never names a commit to resume from. The record posts on the PR when one exists,
else on the issue (a fresh first phase opens its PR only at S5.2). `prep_resolver` reads the latest
record from the trusted PR and issue comments as `facts.interrupted` (`parse.scan_interrupted`). Two
things make it inactive: a later trusted pass of the same phase that exits other than `interrupted`, and —
a `build` record only — a closed PR this account opened from the work branch whose head strictly descends
from the record's SHA (only a completed pass's S5.2 pushes past a wrap-up). A push of the wip SHA alone
retires nothing.

### The run-count line

```
Review runs: phase <N> · <count> · <exit>
```

This is the **last line** of each loop pass's comment (the last comment, when the pass is split), staged
at S5.2 before the post, or at the wrap-up for an interrupted pass. `<count>` is every
`code-review` invocation the pass made: S5.1's rounds, its light re-reviews, the run after the cold read,
and finalisation's light re-review. The last of these is excluded from S5.1's emergency ceiling, but it
counts here. The line has to be explicit, because a round that settles with nothing to record stages no
section, so counting `### Round` headings would undercount. A phase can have several passes, for example
a revision run, and each pass writes its own line.

## Closed sets

### Buckets

| Bucket | Rubric bucket (`review-fix-round.md` "Classification rubric") |
|---|---|
| `addressable` | Addressable |
| `pre-existing` | Pre-existing |
| `no-shown-cost` | No shown cost |
| `explicitly-deferred` | Explicitly-deferred |
| `decision-required` | Decision-required |
| `grounding-violation` | Grounding-violation |
| `plan-settled` | Plan-settled |
| `refuted` | Refuted |
| `deferred-by-plan` | Deferred-by-plan |

### Actions

| Action | Meaning |
|---|---|
| `fixed` | this round's edit addressed it — a card answered with a fix included |
| `ledger P<phase>.<seq>` | recorded for the `## Polish` ledger under that id, minted here at step 8 and written unchanged at S5.2; finalisation reads the id, never re-mints it |
| `settled` | it stands Plan-settled, Refuted or Deferred-by-plan, including an item a `Decision` card's "as it stands" answer settled and marked `kept` |
| `deferred` | Explicitly-deferred, or a defect a continuing answer (**Accept current**, **Accept + defer**) left unfixed, or one a rigor level left open (`resolver/playbooks/resolve-spine.md` S5.1 "Limit", #198) |
| `decision` | only when its card's answer ended the run with the item unresolved: **Re-plan**, **Restructure**, **Abort** or **Abort loop** |

### Sources

| Source | Meaning |
|---|---|
| `review` | a `code-review` verdict, light re-reviews included |
| `cold-read` | the cold-read audit's findings |
| `evaluator` | the evaluator's soft-reject review, folded in on iteration 1 |
| `human` | any other PR comment or review folded in on iteration 1 |

### Check verdicts

| Verdict | Meaning |
|---|---|
| `upheld` | the dismissal check upheld the dismissal |
| `overturned` | the dismissal check overturned it; the line records the bucket it moved to |

### Exits

| Exit | Meaning |
|---|---|
| `settled` | the loop settled |
| `accepted` | **Accept current** |
| `re-plan` | **Re-plan** |
| `restructure` | **Restructure** |
| `abort` | **Abort** or **Abort loop** |
| `interrupted` | the context wrap-up stopped the pass before S5.2 ("Interrupted passes") |
| `budget` | the round limit a lower rigor level sets ended the loop with a defect the last permitted round fixed and no later S5.1 round checked (#198); never an operator's answer, unlike `accepted` |

## Outcomes

The report sorts every finding into one of four outcomes: `fixed`, `wrong`, `intentional`,
`did-not-matter`. Everything else is excluded under a named category. The outcome is a total function of
the line's action, then its bucket, then, for a ledgered item, its ledger entry. The rules are evaluated
in order and the first match wins:

| # | When | Outcome |
|---|---|---|
| 1 | action `fixed` | `fixed` |
| 2 | action `deferred` | excluded `deferred` |
| 3 | action `decision` | excluded `decision` |
| 4a | action `ledger P…`, entry `applied` | `fixed` |
| 4b | action `ledger P…`, entry `drop` whose note leads `reclassified: defect` | excluded `reclassified` |
| 4c | action `ledger P…`, any other entry `drop` | `did-not-matter` |
| 4d | action `ledger P…`, entry `file` | excluded `deferred` |
| 4e | action `ledger P…`, entry `open` or `apply` | excluded `pending` |
| 4f | action `ledger P…`, entry `unasked` | excluded `unasked` |
| 4g | action `ledger P…`, no entry with that id | excluded `unlinked` |
| 5a | action `settled`, bucket `refuted` | `wrong` |
| 5b | action `settled`, bucket `plan-settled` | `intentional` |
| 5c | action `settled`, bucket `deferred-by-plan` | `intentional` |
| 6 | anything else | excluded `unmapped` |

A ledgered item's outcome is read from the ledger because the ledger holds the operator's later answer. A
`no shown cost` drop that the operator revived reads `applied`, not `drop`, and a `no-shown-cost` item
reaches did-not-matter through its `drop`. Deferred-by-plan is `intentional` because the code under review
is what the plan intends at that phase. Mapping it to `deferred` would file a phase's planned future work
beside real follow-ups. An overturned check needs no rule of its own: the line already records the item's
final bucket and action. A `reclassified: defect` drop is excluded: it records only that the entry turned out to be a
defect, and what happened next is in no shape the report reads. Finalisation's round fixes it and leaves
only a `Defect fixes:` site, an **Accept current** files it as a follow-up, and the evaluator records its own
call in its review.

**Ledger-only records.** A `## Polish` entry that no record line names becomes a record of its own. Its
bucket is `no-shown-cost` when its note leads `no shown cost:`, else none, and its site is the anchor's
path. It enters at rule 4 with its own disposition. This is how a legacy PR's ledger, and the `apply`
items that get no line, reach the outcome table exactly once. The join is once per entry too: a second
line whose action names a `P` id another line already named is unparsed, as a repeated `R` id is.

**Security is counted beside, not in.** The `## Security review` record (`security-review.md`) is a
separate pass, not the code reviewer. Mixing it into the outcome table would misstate the reviewer's
precision, and a `dismissed` entry is distinguished only by the operator's prose reason, so splitting it
into wrong, intentional or didn't-matter would put meaning in the script. The report counts it in its own
tally: PRs carrying the record, entries by disposition, and unparsed lines. A section counts as the record
only when `scan_security` chooses it: the first marked section (`<!-- security-review:v1 -->` as the first
non-blank line under a heading exactly `## Security review`), else the first exact-heading section holding a line in the
pipeline's grammar (`security-review.md` "Which section is the record"). A consuming repo may carry its
own section under that heading, such as a PR-template checklist; on a PR with no record that is counted as
`other_sections`, never read as an empty record, and on a PR that has one the PR counts once, toward the
record.

## Legacy loop comments

Every repo the report meets first holds only loop comments written before this format, so the reader
takes them leniently, into a tally labelled **`legacy`** that is never pooled with the record tally. A
comment without the marker is a legacy loop comment when it carries a `## Review loop — phase <N>`
heading (or the `## Phase <N> review loop` form some pre-contract comments used), or a `Settled (not addressed):`, `Defect fixes: phase` or `Cold read: phase` line. (A comment
whose rounds only fixed polish carries just the heading.) From such a comment the reader takes only the
shapes step 8 already fixed:

- each `Settled (not addressed):` entry: the bucket from its lead word, `check: upheld` from its suffix,
  deduplicated per PR on bucket and item text;
- each `Defect fixes:` site: bucket `addressable`, tier `defect`, action `fixed`, `site` being the part
  before `:`;
- the count of rounds under each phase heading: `### Round` headings, and the `**Round <k>**` lines some
  pre-contract comments opened a round with (rounds before any phase heading count under phase `None`).

Its prose item lines are never parsed. Their parentheticals had no pinned shape, so parsing them would be
guessing.

Every summary figure is reported per **basis**, `record` and `legacy`, never pooled. A record line takes
the `record` basis and a legacy entry the `legacy` basis. A ledger-only record takes the basis of its own
(PR, phase), the phase being the one in its `P<phase>` id: `record` when that pair has a record-format
loop comment, else `legacy`. So on a PR whose early phases predate this format, those phases' ledger
entries stay `legacy`. When a PR's comments were truncated (`REVIEW_COMMENTS_TRUNCATED`), a ledger-only
record whose phase has no record-format comment among those read has no knowable basis. It takes none
and is counted in neither tally, and the notice says so. A PR whose comments did not read at all
(`REVIEW_COMMENTS_UNAVAILABLE`) has an unknown author, so its body is not read and counts in
`skipped.pr_bodies`.

## Rounds-to-pass

Rounds are counted per (PR, phase), summing every pass's `Review runs:` count for that pair. The phase
**passed** when its last pass, in comment order, exited `settled`, so a phase whose last pass is
`interrupted` has not passed until its resumed pass settles. An interrupted record posted on the issue (a
fresh first phase with no PR yet) is a resume seed only: the report reads PR comments, so its runs are not
counted. The record basis reports the median,
mean, maximum and a histogram over passed phases, plus the **five-or-more share** over every phase that
has a `Review runs:` line, passed or not. A revision run's passes land on the last code phase's pair, so a
phase that needed a revision counts the runs the revision took. The legacy basis records no exit, so it
has no pass/fail split. It reports the same figures over every legacy (PR, phase), each pair's round
count (as the legacy read counts rounds) summed across that PR's legacy comments. A pair whose comments show no countable round is not
measured at all, never counted as zero. The legacy figure is a floor, because a round that staged
nothing wrote no heading.
