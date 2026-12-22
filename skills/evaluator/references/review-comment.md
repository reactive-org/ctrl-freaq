# PR review-body rendering

The PR review is a GitHub-native review object (no marker; the body is prose), posted via
`gh_persist.py comment … pr-review <PR> --review-action <approve|comment>`. The body always leads with
`HEALTH_BODY`, then a dimension-by-dimension assessment (spine S5).
Four structured fragments have a fixed shape: the `## DoD verification` section and the operator-attribution
header are byte-compatible with the S1 baseline behavior; the `## Security review` fragment (#95) and the
`## Review threads` fragment (#145) postdate it.

## Carried-forward line

Included **only** when `facts.carry_forward.holds`, or a base update ran this session ([`base-update.md`](base-update.md) §6): one line, directly
after `HEALTH_BODY`, saying what the verdict carried forward from which head with the verdict record's link, or that
the base was updated and the evaluation ran in full, with `facts.carry_forward.reason` — the two forms
`base-update.md` §6 gives. Under a carried S4 the line stands in for the dimension-by-dimension assessment, which is not
restated; the gates that still ran at the new head (`base-update.md` §4) are reported as on any run.

## No-record line

Included **only** on an APPROVE that no verdict record could be written for
([`../../_shared/verdict-record.md`](../../_shared/verdict-record.md) "When the fallback is refused too"): one line, after
the carried-forward line's place — `This approval has no verdict record: <why>. Nothing carries it forward<, and the merge
queue cannot see it, so it needs another evaluation>.` — the bracketed part on a PR the merger merges.

## `## DoD verification` section

Included **only** when the spine's per-phase verification ran (projection annotations were present)
and produced at least one un-tick — or, in the all-clean case, a single summary line. Omit the section
entirely when no per-phase verification ran (a historical-path issue) or when every projected tick
verified clean with nothing to surface. Per un-ticked bullet:

```markdown
- **Bullet <index>** — <verbatim bullet text>
  - **Resolver claimed:** phase <N>, commit `<short-sha>`
  - **Evidence:** <file:line range or short diff excerpt showing the mismatch>
  - **Why rejected:** <one-sentence rationale>
```

When the section is present but every projected tick verified clean, use a single line instead:
`All <K> projected DoD ticks verified against their attributed phase diffs.` Don't surface
operator-phase bullets here unless the verdict turns on them — the `verification: operator-phase claim
— accepted on faith` note belongs in the bullet-walkthrough body, not this summary.

Each un-ticked bullet must already have been written to the issue body via the spine's S4-untick
(`gh_persist.py edit-body`) **before** the review posts — a reader following this section to the issue
must see the un-tick already in place. `<short-sha>` values are 7-char, matching
[`../../_shared/dod-annotations.md`](../../_shared/dod-annotations.md).

## `## Security review` section

Included **only** when the PR body's `## Security review` record
([`../../_shared/security-review.md`](../../_shared/security-review.md)) holds an entry still `open` after
S4.5's card (an `unparsed` `SEC-` line counts as open), or when S4.5's pass did not complete: either is
what made the verdict COMMENT, and the reader needs each one to fix it. Omit the section when neither holds;
a `fixed` or `dismissed` entry stays in the PR body's record only. A pass that did not complete is one line,
`- **Security pass did not complete** — <the sub-agent's evidence>`. An unparsed line renders under the id
S4.5's write gave it (`security-review.md` "Format"). Per open entry:

```markdown
- **SEC-<n>** — <claim> — <anchor>
  - **Exploit path:** <how attacker-controlled input reaches it: this run's finding, else the entry's note>
```

The record must already have been written to the PR body (S4.5's `edit-pr-body`) **before** the review
posts, so a reader following an id from the review finds the entry in place.

## `## Review threads` section

Included **only** when S4.6 soft-rejected on threads: one line per gating `changes-requested` thread and per
`operator-thread` without `pending_reply` that gates by [`review-threads.md`](review-threads.md) §5's gating rule —
never a `replaced` or `retired` one (#206) or one this run's `new[].supersedes` names, which gate nothing; a named thread a person
commented on after its successor still gates and is listed — the threads the resolver must answer, by the IDs
`## Review items` uses
([`pr-summary.md`](pr-summary.md)):

```markdown
- **F<n>** — <path>:<range | file> — <the latest trusted reply, one line> · <thread url>
- **O<n>** — <path>:<range | file> — <the latest trusted comment, one line> · <thread url>
```

The resolver replies in each and leaves it unresolved; the human resolves it in GitHub.

Every `advisory` batch (#181) the thread read reports `unreviewed`, `superseded` or `accepted` (never a `replaced`
one: its successor is listed; nor a `retired` one, #206) gets one line in the review body whatever the verdict; an `unreviewed` or `superseded`
one does not hold approval ([`review-threads.md`](review-threads.md) §5). A `changes-requested` advisory batch is a
soft-reject line above, as any batch is, and not this line —
`- **F<n>** — advisory batch · <count> test and fixture files · <its state: `unreviewed` or `superseded` — not acknowledged by a person; `accepted`> · <thread url>` — so the record
shows what merged without a person's acknowledgement.

## `## Design check` section

Included **only** when the design gate held or `unanchored_design` is non-empty ([`review-threads.md`](review-threads.md) §5, #206), so the verdict
names what the S4.6 review body may not carry — no design thread posts on a hold. A hold for no fidelity level (#241)
names its one fix, re-running `/ctrl-freaq:setup` to record the `**Fidelity:**` line: ctrl-freaq assumes no default
level, so every design check in a repo whose block predates the line holds until then. One line per condition:

```markdown
- Design check held — <`facts.design.citation`: `revised` | `unapproved` | `missing`, `current` with no readable build-check phase, no `<!-- ui-prototype -->` block, or no fidelity level (the block's `**Fidelity:**` line missing, or malformed: <its findings>)> — next: <`/ctrl-freaq:planner #<issue>` | `/ctrl-freaq:designer #<issue>` | `/ctrl-freaq:setup`>
- Design check did not complete — <the failed step or notice: a capture unavailable, `DESIGN_VERDICT_UNREAD`, `DESIGN_TARGET_MISMATCH`, or each `uncovered_design` state>
- Design difference with no site in the diff — `<state-id>`: <difference> — next: `/ctrl-freaq:resolver #<issue>` (build or match the state; or revise the record and re-plan)
- Declared departure with no file to anchor its summary on — `<state-id>`: <difference> (explained by <its `explained_by` ids>) — the PR's diff holds no file; no build change asked (#241)
```

## Operator-attribution header (S7-gate step 3)

Prepended to the staged review body when the merge-approval gate ran (on the epic-integration PR too, whose one
**Approve** says nothing about how it merges: that is the merger's card, #287), so an override of the automated
verdict is visible in the PR's audit trail as a **human** decision — mirroring the `operator action
<ISO-date>` form in [`../../_shared/dod-annotations.md`](../../_shared/dod-annotations.md):

```
**Operator decision: <Approve | Needs Revision | Reject>** — operator action <ISO-8601 UTC>

<rationale: the operator's reason from the gate's free-text / notes, or "confirmed the evaluator's <APPROVE|COMMENT> verdict" when they took the recommended option with no added note>
<when it overrides the run's verdict, add: "Overrides this run's automated verdict (<APPROVE|COMMENT>).">

_Recorded by `github-pr-evaluator` on behalf of the human operator._
```

The `_Recorded by `github-pr-evaluator`._` footer is preserved **verbatim** — a frozen contract
string a reader recognizes on the PR, unchanged by the v2 skill rename. This same operator-attributed
shape is what you post when the operator instructs a decision directly in chat ("approve #N", "reject
it") outside a full run: capture the decision + rationale, post it with this shape, act on it.
