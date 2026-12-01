# PR summary and review items — evaluator S4.6

Two blocks S4.6 prints before it gates on threads ([`review-threads.md`](review-threads.md) §5), for the
operator rather than a parser: what the PR changed, then every open review item under an ID the operator can
discuss. Modelled on [`../../_shared/plan-summary.md`](../../_shared/plan-summary.md): fixed bold-labelled
sections, bounded bullets, compress never extend, omit never pad. Only the evaluator renders them, so the
contract lives here. Both are written per [`voice.md`](../../_shared/voice.md) (read it first if it is not already
in context); a review-item line keeps its fixed
`<ID> · <kind> · <state>` shape.

## `## PR summary`

Sections, in this order:

```
## PR summary

**What changed:** <2–4 sentences, from the diff and the PR body>

**By phase:**                      (omitted when single-phase)
- Phase <N> — <title> — <one line>

**Decisions & deviations:**
- <decision or deviation> — <why>

**Risk:** <the PR body's `## Risk`, compressed, and the S4.6 assess envelope's `level` and `why`>
```

| Section | Source | Bound |
|---|---|---|
| `**What changed:**` | the diff and the PR body; when `facts.carry_forward.holds` or a base update ran this session, also [`base-update.md`](base-update.md) §6's carried-forward (or not-carried) line — what was carried, from which head, and the verdict record's link | 2–4 sentences, plus that line |
| `**By phase:**` | one line per `## Phase tracker` row | omitted when single-phase |
| `**Decisions & deviations:**` | the plan's `## Architecture decisions` the diff implements, `## Plan override`, `## Deviations from project docs`, the `## Out-of-plan changes` reasons (quoted only when `facts.out_of_plan.reasons_trusted`; otherwise say a reason is recorded but not quoted, its author untrusted), and each deviation S4 item 5 passed as decided on a resolver card (`facts.decided_deviations`, only when `trusted`) | at most 5 |
| `**Risk:**` | the PR body's `## Risk`, the `assess.json` `level` / `why` | a few lines |

## `## Review items`

One line per item:

```
- <ID> · <kind> · <state> — <one line> — <anchor> · <link>
```

The IDs are the existing stable ones, so the operator can name any item in chat:

- `F<n>` — a pipeline thread (its stamped id);
- `O<n>` — a human-opened thread (the reader's `o` ordinal);
- `SEC-<n>` — a `## Security review` entry;
- `P<phase>.<seq>` — a `## Polish` ledger entry.

**Order:** the items needing the operator first — `changes-requested`, `operator-thread`, `unreviewed`,
`superseded` with no fresh thread, an `accepted` design thread that still gates (no `threads[].design.adopted`: it awaits a revised record a planner revise adopts, or a revise that withdraws the target, #206; a design group's included, never an `accepted` design summary — `threads[].design.summary` true, which gates nothing whatever `adopted` reads, #241), `unanchored_security`, the design gate's holds (a design-check hold with its route, a failed or unread comparison, `DESIGN_TARGET_MISMATCH`, each `uncovered_design` state, and each `unanchored_design` state — the soft-reject's reason), then `open` polish. Other `accepted` and `fixed` items
collapse into one count line. `overflow` flags are listed under the reason they have no thread. A batch thread
(every flag key `routine:`, #163) is one item whose `<one line>` names its member count — `routine batch · 12
files`; a batch's overflow entry is one line naming its file count. An `advisory` batch (#181) that is `unreviewed`
or `superseded` is listed after every other item, its line saying it does not hold approval — `advisory batch · 4
test and fixture files · does not hold approval` ([`../../_shared/review-threads.md`](../../_shared/review-threads.md)
§4); an `accepted` one counts in the accepted line, and a `changes-requested` one is listed under its state like any
gating thread — the same set the review body's advisory lines cover ([`review-comment.md`](review-comment.md)). A sensitive group (`group: sensitive`) is one item naming its member count (its `sensitive:` keys), and its pattern when this run cut it (`flags`' `new[].pattern`) — ``sensitive group · `config/**` · 3 files``; a group not cut this run names its count only, since its pattern is never stored ([`../../_shared/review-threads.md`](../../_shared/review-threads.md) §7). A design group (`group: design`, #241) is one item naming its states — ``design group · `empty`, `error` ``; a design summary (`threads[].design.summary` true) is one item naming the explanations it approves — `design summary · D1, U2` (`design-departure:` keys) — and, `accepted`, counts in the accepted line. A `replaced` thread (or one this run's
`new[].supersedes` names) is not listed: its successor is. A `retired` one (#206) is not listed either: it gates nothing. A named thread that still gates (`replaced: false`)
is listed under its state.

## When it renders

From facts in hand — the opening facts, the S4.6 `assess` and `flags` envelopes, and the `review-post`
payload — after posting and before the `Threads` card or the soft-reject, and again after every **Re-check**.
Whenever the `Threads` card renders, in every run, both blocks print in the same message as the card, after
its brief and before the card, as its supporting blocks, and the card's question names them
([`../../_shared/asking-the-user.md`](../../_shared/asking-the-user.md) "Supporting blocks").

## Discussing items

The operator may ask about any item by its ID, in chat or in Other on the card. Answer from the facts, diff and
thread text already held, then re-ask the same card. Discussion never changes an item: threads resolve in
GitHub, and `SEC-<n>` / `P<phase>.<seq>` change only through their own cards.
