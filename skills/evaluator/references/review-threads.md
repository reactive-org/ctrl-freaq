# Review threads — evaluator S4.6

The evaluator's rendering of [`../../_shared/review-threads.md`](../../_shared/review-threads.md) (#145): which
code gets a review thread, the text each thread carries, and how the threads gate APPROVE. The contract owns
the marker, the stamps, the `F<n>` ids, the five states, trust, the hunk rule, the flag kinds and the cap; this
file does not restate them. **Facts by script, meaning by model**: `blast_radius.py assess` and
`review_threads.py flags` decide which code gets a thread and where it anchors; you write each thread's text,
propose plan-adherence threads, pick the line for a security finding, and judge what a reply asks for.

S4.6 runs on every evaluation that reaches it, whatever the health result, after S4.5 and before S5, so one
revision run fixes everything. When CI is still pending at the opening prep, §1–§4 run while CI runs and §5 waits for
the CI join ([`ci-overlap.md`](ci-overlap.md)), which resumes this step from §2 as **Re-check** does. The pipeline never resolves or unresolves a thread (contract §11): the human
does, in GitHub.

## 1. The signals at the gated head

Every step value here is `facts.rigor.steps`, the opening prep's (#198; a `--refresh` carries none, so a **Re-check**
reads the same values). On `facts.rigor.full_rules` (a forced `ask` over the PR's range, or an untrusted author's PR below `full`,
`RIGOR_UNTRUSTED_PR`) it is `full`'s row, so a sensitive match, or an outsider's PR, runs every step of §1 and §2
whatever the level.

1. **The plan.** The first closing issue, in `closingIssuesReferences` order, whose `facts.plans[<issue>]` is
   `present` and not `ambiguous`, supplies the plan: its `body_path`. With no closing issue on a base other than the
   default branch (every story PR), the branch's own issue does (`facts.review_issue`, whose plan `facts.plans` then holds). Every other closing issue's present,
   unambiguous plan is an extra `--plan`, so its spans count as planned. An `ambiguous` plan has no
   `body_path` and is never passed.
2. **The diff.** Reuse `<facts.scratch>/security-diff.patch` when S4.5 staged it. Otherwise (the
   `covers_head` skip, or the carried one on `facts.carry_forward.security_skip`) run `git -C "<facts.workspace.path>" fetch origin <facts.pr.baseRefName>` and stage
   `git diff origin/<base>...HEAD` to `<facts.scratch>/blast-radius-diff.patch`.
3. **The judgment** — per `facts.rigor.steps.judgment`: true (the `full` value) dispatches it; false dispatches
   none, and §1's assess call takes no `--judgment`. Under `facts.carry_forward.holds` dispatch none: the carried
   file is already at `<facts.scratch>/blast-radius-judgment.md`, or, carried `null`, the call takes no `--judgment`
   ([`base-update.md`](base-update.md) §4). Dispatch [`../../resolver/references/blast-radius-judgment-prompt.md`](../../resolver/references/blast-radius-judgment-prompt.md)
   (`subagent_type: Explore`) over that diff, and write its verdict verbatim to
   `<facts.scratch>/blast-radius-judgment.md`. Fill `<<workspace_path>>` and `<<grounding_path>>` with
   `facts.workspace.path`, `<<diff_path>>` with the diff, `<<base_ref>>` with `origin/<facts.pr.baseRefName>`,
   `<<plan_path>>` with the chosen plan's `body_path`, `<<plan_shipped_path>>` with its `.shipped.body_path` or
   `(none)`, `<<phase>>` with the plan's last `## Phases` number (1 for a single-phase plan), `<<final>>` with
   `true`, and `<<catalogue_entries>>` with `facts.grounding_docs` as `security-review.md` step 1 renders them.
   An empty diff dispatches none.
4. **The assess call**, staged to `<facts.scratch>/assess.json`:

   ```bash
   ${CLAUDE_PLUGIN_ROOT}/scripts/blast_radius.py assess "<facts.workspace.path>" \
     --plan "<plan body_path>" [--plan "<.shipped.body_path>"] [--plan "<each other closing issue's body_path>"] \
     [--judgment "<facts.scratch>/blast-radius-judgment.md"] --phase <last phase> --final \
     --base-ref <facts.pr.baseRefName> --rigor <facts.rigor.level, or full on facts.rigor.full_rules> > "<facts.scratch>/assess.json"
   ```

   On `facts.rigor.full_rules` the call passes `--rigor full`, not `--rigor <facts.rigor.level>`, so `flags` keeps
   every thread source even when this read's own sensitive match differs from the prep's — and because the prep's
   `RIGOR_UNTRUSTED_PR` case sets `full_rules` without changing `level`, no script can see it (SEC-4 on PR #199).

   **No plan** (neither a closing issue nor, with none, the branch's own has a present, unambiguous plan), and every **epic-integration PR**: no
   judgment dispatch, and `assess "<facts.workspace.path>" --phase 1 --final --base-ref <base> --rigor <facts.rigor.level, or full on facts.rigor.full_rules>` with no `--plan`
   and no `--judgment` (an epic-integration PR's `facts.rigor` is always `full`'s, `chosen_by: epic-integration`). Its `out_of_plan` is empty, so only sensitive matches and security entries thread; each
   story PR threaded and cleared its own files, and existing and operator threads still gate the integration PR.
   An empty diff, or a `false` `facts.rigor.steps.judgment`, passes no `--judgment` either.

   Take the sensitive signals from this call, never from `facts.config.sensitive_paths`, which is full-run only:
   a **Re-check** would otherwise gate on a stale match set.
Steps 5 and 6 run per `facts.rigor.steps.out_of_plan_triage`: true (the `full` value) runs both; false runs neither,
and `flags` takes no `--triage` — its `thread_sources` then holds no `out-of-plan` either, so no out-of-plan file
threads (`../../_shared/review-threads.md` §7).

5. **The narrow call**, staged to `<facts.scratch>/narrow.json`: the out-of-plan files left after the
   contract's exemptions (§7, a unique-basename planned file or one `linguist-generated` at both base and head),
   with `--pr-body` the body §2 passes to `flags`:

   ```bash
   ${CLAUDE_PLUGIN_ROOT}/scripts/review_threads.py narrow "<facts.workspace.path>" \
     --assess "<facts.scratch>/assess.json" --head "<merge_guard.gated_head>" --pr-body "<pr body>" \
     --reasons-trusted <facts.out_of_plan.reasons_trusted> --scratch "<facts.scratch>" > "<facts.scratch>/narrow.json"
   ```

   It is always `ok`. `files_path` is the list of files left, each with its recorded reason only when the
   reasons are trusted, or `null` when none is left; `flags` re-applies the same exemptions itself.
6. **The triage** (#163), only when `files_path` is not `null` and no triage was carried (`base-update.md` §4): dispatch
   [`out-of-plan-triage-prompt.md`](out-of-plan-triage-prompt.md) (`subagent_type: Explore`), filling
   `<<workspace_path>>` with `facts.workspace.path`, `<<diff_path>>` with the diff of step 2, `<<base_ref>>` with
   `origin/<facts.pr.baseRefName>`, `<<plan_path>>` with the chosen plan's `body_path`, and `<<files_path>>` with
   `files_path`, and write its verdict verbatim to `<facts.scratch>/out-of-plan-triage.md`. Pass it nothing else:
   none of the judgment's, the sensitive read's or the security record's signals. With no plan there is nothing out
   of plan, so it never runs.
7. **The design check** (#206) — when `facts.design.check` is `run`, compare the build at the gated head with the
   approved design record, by the one procedure the resolver also runs,
   [`../../_shared/design-check.md`](../../_shared/design-check.md): stage the record's captures
   (`design_record.py stage`, `--root "<facts.workspace.path>"`), capture the build's states at the gated head the
   way `facts.design.block.text` says, dispatch [`design-comparison-prompt.md`](design-comparison-prompt.md)
   (`subagent_type: Explore`) with the declared level (`facts.design.fidelity.level`) and the block's text verbatim
   (design-check step 3, #241), then run design-check steps 3.1 and 3.2 (#241): `review_threads.py explain` with
   `--pr-body "<facts.design_departures.body_path>"`, `--plan` the chosen plan's `body_path` and `--trusted
   <facts.design_departures.trusted>`, and, unless its envelope's `files.classification` is set (nothing to classify:
   `explain` wrote the verdict), the departure
   classification ([`design-departure-prompt.md`](design-departure-prompt.md), `subagent_type: Explore`) over the two
   files it staged. Write `design-comparison.md`, `design-explanations.json`, `design-classification.md` (written by
   `explain` or by 3.2) and `design-sites.txt`, which §2 passes to `flags`.
   It runs at every rigor level (`design` is in every level's `thread_sources`) and whatever `facts.design.check_phase`
   names: at the gated head every phase has shipped. `facts.design` is `null` on an epic-integration PR (each story
   checked its own build) and with no planned issue — the closing issues, or with none on a PR into a non-default base (every
   story PR; GitHub records no closing reference there) the branch's own issue, `facts.review_issue` —: no check.
   **It cannot compare** when
   `facts.design.check` is `hold` (the plan cites a record that is `revised`, `unapproved` or `missing`, or its
   `## Phases` or `Build check:` line cannot be read), when `facts.design.block.present` is false (the repo declares no
   `<!-- ui-prototype -->` block; a `--refresh` reads no block, so a **Re-check** reuses the opening run's inputs), when
   the block declares no readable fidelity level (`facts.design.fidelity.level` null: its `**Fidelity:**` line is
   missing, or malformed with `findings`, #241 — ctrl-freaq assumes no default level; a `--refresh` reads no
   `fidelity` either, so a **Re-check** reuses the opening run's), or
   when a step fails (a `DESIGN_CAPTURE_UNAVAILABLE` notice, a capture that failed — `design-check.md` step 2: the
   tooling, not a state the build does not reach — an unread verdict): pass no design input, and §5 holds the approval,
   naming the reason and its route (`/ctrl-freaq:planner #<issue>` for `revised`, or for a build-check phase the plan
   cannot place — `citation: current`, `check_phase: null` —, `/ctrl-freaq:designer #<issue>` for `unapproved` /
   `missing`, `/ctrl-freaq:setup` for no block or no level). `check: none` runs no comparison and adds no hold of its own: a design
   thread an earlier comparison posted still gates by its state (§5), and an `accepted` one gates nothing.

## 2. Which code gets a thread

`facts.review_threads` includes the resolver's phase-review threads (`phase` set, #170) and its highlight threads
(`highlight:<N>`, #257), which `flags` matches like its own: a live one gets no duplicate, a superseded one its one
successor, and a highlight matches on its key alone, wherever it is anchored.

Run this step only on an `available` `facts.review_threads` read: without every thread, each flag looks
new, and posting would duplicate live threads and reuse their `F` ids. A failed read
(`REVIEW_THREADS_UNAVAILABLE`, which an incomplete thread list also is) posts nothing; say so in the summary,
and do not approve (§5). `flags` refuses a missing `--threads` file for the same reason.
`REVIEW_THREADS_TRUNCATED` alone (the oldest conversation comments, or a long thread's oldest comments, cut)
still runs it: every thread is listed.

**Pass each optional file only when this run wrote it**, or copied it in place from the carried ones ([`base-update.md`](base-update.md)
§4): `facts.scratch` is one folder per PR and outlives a session, so an earlier run's triage, sites or design files can
still be there, about another head. That holds for §1's `--judgment` too.

Write the model inputs, one line each, to files in `facts.scratch`:

- `security-sites.txt` — for each `open` `## Security review` entry, the line its finding is on:
  `SEC-<n> <path>:<line>[-<line>]`. An entry with no line takes its anchor's path, as a file signal.
- `plan-threads.txt` — each finer plan deviation S4 item 5 would otherwise pass:
  `<path>:<line>[-<line>] — <one-line deviation>`. A reversal S4 item 5 soft-rejects on stays a soft-reject.
  Under `facts.carry_forward.holds` it is the carried file, never rewritten ([`base-update.md`](base-update.md) §4).
  Leave out a deviation you match to a `facts.decided_deviations` entry when `facts.decided_deviations.trusted`
  holds — the operator decided it on a resolver card ([`../../_shared/review-threads.md`](../../_shared/review-threads.md)
  §12) — and list it in the review body instead (when no review posts, §5's PR summary carries it). Untrusted,
  it keeps its line. Write it at every level, as the resolver's phase review does: `flags --rigor` is the one filter
  (`../../_shared/review-threads.md` §7, "Which kinds post"). A line whose path no `plan:<path>` key in `flags`' `new`,
  `matched` or `overflow` carries, and which `rejected` does not list, is one `--rigor` dropped: name each such line
  in S4 item 5's assessment in the verdict review (spine S5's body, which posts on every verdict), so nothing named
  goes unsaid.
- `highlight-sites.txt` (#257) — the backstop for a highlighted phase that shipped with no highlight thread (a
  resolver session that crashed or ran out of context before its phase review posted one). Only on an `available`
  `facts.highlights`: for each `phases[]` entry whose `thread` is `null` and either `reviewed` is false or `retired` is
  set (an earlier run — a later phase review, or an earlier evaluation — retired its highlight because its file left the
  diff), one line
  `<phase> <path>:<line>[-<line>] — <what to look at>`, the site a line in the gated diff among the files that phase's
  `## Changes (file-level)` entries name (any changed file of the phase when the plan names none in the diff), and
  the text what the phase's category (`category`, a `null` one naming none) asks the operator to look at there. An
  entry with `reviewed` true and no `retired` already had its phase review (a pre-#257 pause review answered on a card,
  or a phase review whose highlight could not post, `HIGHLIGHT_UNPOSTED`) and gets no line; one with a `thread` is matched by `flags`. `flags` has no fallback site: a line it `rejected` is fixed and the call re-run,
  never dropped. **Its file left the diff:** when `flags` `retired` a head `path-left-diff` whose ref is a
  `facts.highlights` entry's `thread`, that phase is left with no highlight; add its line now, whatever its
  `reviewed` reads, and run `flags` again — the second run's payload is the one §3 and §4 use.
- `splits.txt` — for each batch chain head (every flag key `routine:`, `superseded_by` null), one `F<m> <path>`
  line per member its trusted human comments ask to split out, read from **every** such comment in that
  thread's `comments` in `facts.review_threads.threads_path` — never from `reply_reason` alone, which resets once
  the resolver replies. Read the history as a whole: a later comment withdrawing a split ("keep `a.py` in the
  batch") cancels it. A marked comment is never a split request — the operator's decision reply (`marked`, with
  `decision` set in `threads_path`) included, whatever its notes say (#169). **Exception:** while the head is
  `changes-requested` and its latest trusted human comment asks for more than a split, write no line for it this
  run, nor while its standing decision is `changes` — it soft-rejects (§5), the resolver answers and replies, and the
  next run writes the split from the history; re-cutting now would replace the batch and let that request stop
  gating (`../../_shared/review-threads.md` §7 "Batch membership").

Then:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/review_threads.py flags "<facts.workspace.path>" \
  --pr-body "<pr body>" --assess "<facts.scratch>/assess.json" \
  --threads "<facts.review_threads.threads_path>" --base-ref <facts.pr.baseRefName> \
  --head "<merge_guard.gated_head>" --scratch "<facts.scratch>" \
  --reasons-trusted <facts.out_of_plan.reasons_trusted> --rigor <facts.rigor.level, or full on facts.rigor.full_rules> \
  [--security-sites "<facts.scratch>/security-sites.txt"] [--plan-threads "<facts.scratch>/plan-threads.txt"] \
  [--triage "<facts.scratch>/out-of-plan-triage.md"] [--splits "<facts.scratch>/splits.txt"] \
  [--highlights "<facts.scratch>/highlight-sites.txt"] \
  [--design-verdict "<facts.scratch>/design-comparison.md" --design-sites "<facts.scratch>/design-sites.txt" \
   --design-target <facts.design.record.fingerprint> --design-states "<facts.scratch>/design-states.json" \
   --design-build "<facts.scratch>/design-build" \
   [--design-explanations "<facts.scratch>/design-explanations.json" \
    --design-classification "<facts.scratch>/design-classification.md"]]
```

The design inputs ride only after §1 step 7 compared; pass all five or none (`--design-build` is step 2's capture
directory, #237), and the two classification inputs together, whenever this run's `design-classification.md` exists (written by `explain` or by design-check step 3.2)
(#241; without them every difference is unexplained). With them, every design thread in the spec at this run's target
carries `captures`, which §4 uploads before posting; a successor keeping an older record's target carries none. Each
state with an unexplained difference posts one `design` thread, keyed `design:<state-id>:<path>`, stamped
` · target <fingerprint>` and listing only its unexplained differences, exempt from the cap; states whose sites share
one anchor post one design group (`group: design`). The explained differences post one design summary per target
(`design-departure:<id>` keys, `summary` set). A state the verdict now reports `match` retires its earlier thread at
the same target (`design-matched`), one whose every difference is now explained `design-explained`, and, on a settled run
([`../../_shared/design-check.md`](../../_shared/design-check.md) "What the threads do"), a summary nothing is explained
by any more `summary-emptied`. A classification `flags` cannot read, or one made over other
differences than this verdict's, is `DESIGN_CLASSIFICATION_UNREAD` (every difference unexplained), and untrusted
departures `DESIGN_DEPARTURES_UNTRUSTED` (from `explain`): name each in §3's review body; neither holds §5.
A recorded state the verdict did not cover lands in `uncovered_design`, a differing state with no site in the diff in
`unanchored_design`, and a verdict `flags` cannot read is the `DESIGN_VERDICT_UNREAD` notice; a staging whose
`fingerprint` is not `--design-target` is `DESIGN_TARGET_MISMATCH`, read as an unread verdict (every recorded state
`uncovered_design`, nothing posts or retires). Each holds §5.

`--rigor` drops every thread kind outside `facts.rigor.steps.thread_sources` unless the assess payload's `full_rules`
holds (`full`, the default, drops none); pass `--rigor full` on `facts.rigor.full_rules`, as for `assess`. A dropped kind
posts nothing, and the code it would have flagged is judged by S4's dimensions as any other change.

With no `--triage`, an unreadable verdict, no `## Triage` section or `code: AMBIGUOUS`
(`OUT_OF_PLAN_TRIAGE_UNREAD`), every out-of-plan file keeps its own thread, as without the triage.

`--pr-body` is S4.5's `<facts.scratch>/pr-body-polish.md` when S4.5 changed the record this run (its new
`SEC-<n>` entries thread now), else the PR body from `facts.sections`, staged to a file when it is inline; at the CI join, that refresh's body, which already carries S4.5's record ([`ci-overlap.md`](ci-overlap.md) §5). The envelope is always `ok`.
`diff_available: false` (`REVIEW_THREADS_DIFF_UNAVAILABLE`) means the gated diff could not be read: nothing is
posted or retired, and the run must not approve. Otherwise:

- `new` — the threads to post, successors first: each with its `f`, anchor, flag keys, `reason` (the
  out-of-plan reason, or `null`), `claims` (`{SEC-<n>: claim}`, the record's claim for each security key — the
  `Claim:` line §3 writes), `supersedes`/`predecessor` on a successor (and on a fresh design thread naming a design head whose file left the diff), `members` on a batch (`[{path, kind,
  reason}]`, `reason` only when the reasons are trusted; `null` on any other thread), `advisory` (a batch of
  tests and fixtures only, #181), `group` and `pattern` on a sensitive group, `riders` (`[{path, subject, reason}]`, the
  tests riding this thread, `reason` only when the reasons are trusted), `target`, `summary` and `design` on a design
  thread, group or summary (#206, #241), and `body`, the path you write. A highlight thread (`highlight:<N>` key,
  #257) is exempt from the cap and stamped with its own phase `<N>`; the payload's `highlights` lists each one posted,
  with every site's text.
- `matched` — flags an existing chain head already covers; nothing posts for them.
- `exempt` — out-of-plan files that get no thread, each `{path, rule: basename | generated}`; nothing posts for
  them. `generated_read: "failed"` (`OUT_OF_PLAN_GENERATED_UNREAD`) exempted nothing as generated this run, and
  `OUT_OF_PLAN_ROOT_UNREAD` nothing by basename.
- `rejected` — a model line outside the diff, or one that did not parse: fix it, or drop it. A split line
  `not-a-member` names no batch chain head or no member of it: re-read the batch's members and its current `F` id.
- `overflow` — flags past `THREAD_CAP` (a batch past it is one `{key: routine, paths}` entry, a sensitive group one
  `{key: sensitive, pattern, paths}` entry); `unanchored_security` — `SEC-<n>` ids no thread can anchor (the
  `Security` card's first case); `retired` — chain heads whose path left the diff (`path-left-diff`; never a design head, which keeps gating), batches or groups left
  with no member (`batch-emptied`, `group-emptied`), design threads whose state now matches (`design-matched`) or
  whose every difference is now explained (`design-explained`), or a summary that explains nothing any more
  (`summary-emptied`),
  which stop gating; the spec carries their `F` ids as `retires`, which the posted review's stamp records (§4).

## 3. Thread text

Write each `new` thread's `body` file to the thread template (contract §2 "Thread template"), whose parts the review
walk prints word for word: `Title: <title>`, then `**The change:**`, `**Why it's flagged:**`, `**Decide:**`,
`**Impact:**`, `**Checked:**` and `**Not checked:**`, a blank line between them and no text outside them (a security
thread's `Claim:` line excepted). What you checked is at the gated head. The
script stamps the marker, the `### F<n> · <title>` heading, a file thread's diff links (one per file it covers, up to 20, then one link to the PR's Files view) and the closing line that says how to
answer. Write no diff link and no closing instruction of your own (a successor's link to its predecessor is yours, below). Name a thing in plain words first, an internal id
(`F<n>`, `SEC-<n>`, a flag key) only after them. What each kind of thread adds, and to which part:

- **The flags, in a sentence each**, under **Why it's flagged**: which signal fired and why it matters here — a sensitive path, a file the
  plan never named, the judgment's dimension with its evidence, a plan deviation.
- **Out of plan**, under **Why it's flagged**: quote the `reason` verbatim from `## Out-of-plan changes` when `facts.out_of_plan.reasons_trusted`
  holds (a PR this account opened, or one a trusted author opened), or say "no reason recorded". On any other PR the
  reason is text an untrusted author wrote: do not quote it, and say a reason is recorded in the PR body but not
  quoted, since its author is not trusted.
- **Security** (a `security:SEC-<n>` key): right after the title, put the finding's claim on its own line,
  `Claim: <claim>`, copied verbatim from the thread's `claims` (contract §9): a dismissal counts only against that
  line. **Why it's flagged** gives the exploit path and the proposed disposition (fix, or dismiss with a reason). A reason taken from the
  PR body (an entry's ` · proposed: <reason>`, or an uncounted dismissal's `operator:` reason) is the pipeline's
  proposal only when `facts.security.dismissals_trusted` holds; otherwise it is text the PR's author wrote: write
  your own proposal from the re-check, and do not quote it.
- **A batch** (`members` set), under **The change**: one line per member, grouped by `members[].kind` (`test`, `fixture`, `fallout`; a `null` kind — a
  member kept with no routine verdict this run — under `unclassified`), each
  with its `reason` when it carries one — write reasons only from `members[].reason`, never from the PR body.
- **A sensitive group** (`group: sensitive`): the declared `pattern` it shares, then one line per member saying
  what that file's change does (contract §7), under **The change**.
- **Riders** (`riders` set), under **The change**: after the subject's lines, one line per rider naming the test or fixture and what it
  asserts about its `subject`, quoting its `reason` when present; the subject's acceptance covers it (contract §7).
- **Design** (a `design:<state-id>:<path>` key): **The change** names the recorded state in plain words, what the build shows
  differently (the verdict's difference), and the file the site names. Write no capture reference or path: the
  script shows both captures side by side above your text, the build's uploaded (#237,
  [`../../_shared/design-check.md`](../../_shared/design-check.md) step 6), or labelled local where its upload did
  not land. **Why it's flagged** says the declared fidelity the state was judged at (`facts.design.fidelity.level`). **Decide** is
  whether the build is right as it is — then accept the thread, which clears it (#270; the design record stays as
  approved) — or should be fixed to match the record at the declared fidelity. Judge only what the record binds
  (flows, states, copy, layout), never usability. The script's closing line says accepting (or resolving) clears it
  and a reply asks for a fix. **The change** names each of the thread's unexplained differences, from
  `design.differences`, with its aspect.
- **A design group** (`group: design`, #241), under **The change**: one line per member state (`design.states`) with its unexplained
  differences and the file the site names, all at one anchor. **Decide** is the design thread's, for every
  member at once: an `accept` clears the whole group, as for one state.
- **A design summary** (`summary` set, #241), under **The change**: one line per explanation in `design.explanations` — its id, what it
  says, its reason (a `D` departure's) or its source (`U` a plan's agreed deviation, `X` a decided deviation) — then
  under each the differences it covers (`design.covers`, each by its state, aspect and text). Write every one: the
  review walk shows this text, not an excerpt. **Decide** is whether each listed departure is right for the
  product: one approval clears every difference listed, whatever the record's revision, and a reply naming a
  difference asks for it to be fixed instead. Captures are not shown on a summary.
- **A highlight** (a `highlight:<N>` key, #257): **Why it's flagged** says the plan highlighted phase `<N>` (its title and category, from
  `facts.highlights`) and that it shipped with no highlight thread; **The change** lists each place to look from the
  payload's `highlights` entry for it (`texts`), and **Checked** what you checked there at the gated head. **Decide** is whether
  phase `<N>`'s code is right as built: accept it, or ask for a change.
- **A successor**, under **Why it's flagged**: link the predecessor (`predecessor.url`) and say its code changed after it was posted,
  replied to or accepted (resolved, or by the operator's decision reply — contract §4, #169), or —
  for a batch re-cut while unresolved — which members joined or left it; for a human-opened one, quote
  `predecessor.first_line`. A fresh design thread that names a predecessor links it the same way and says its file
  left the diff, so this thread now carries that state's difference.

The review body (`<facts.scratch>/review-body.md`): one line naming the gated head, then the `overflow` flags
grouped by reason, so nothing the cap dropped goes unsaid, then one line per decided deviation §2 left out of
`plan-threads.txt` (`` `<path>` — <deviation> — decided on a resolver card: <answer> ``), then one line per thread
`flags` retired this run (`` F<n> — <reason>: <what that means here> ``), since the stamp that records them is
invisible on the PR (#206), then the design check's state (#206): each `uncovered_design` and `unanchored_design`
entry, a `DESIGN_VERDICT_UNREAD`, `DESIGN_TARGET_MISMATCH`, `DESIGN_CLASSIFICATION_UNREAD` or
`DESIGN_DEPARTURES_UNTRUSTED` notice (#241), or why the check could not run and its route,
and each capture §4's upload left at its fallback (`apply-captures`' `not_uploaded`, its state, side and reason;
`DESIGN_CAPTURES_UNREAD` when the PR's comments could not be read), which is why §4's upload step runs before you
write this body.

## 4. Post

Post whenever `flags` wrote a spec (`spec_path` set): new threads, or a run whose only change is a retirement, whose
`retires` the review's stamp records so later reads see it (`../../_shared/review-threads.md` §2, #206). When `new`
is non-empty, first make sure the record names every `SEC-<n>` a thread cites: when S4.5 changed
the record this run, its write (`../../_shared/security-review.md` evaluator "Write") lands now, before the
post, so an End session at the card never leaves a thread citing an id the record lacks. When the spec carries
a design thread with `captures`, run design-check step 6 first
([`../../_shared/design-check.md`](../../_shared/design-check.md), `<scratch>` = `<facts.scratch>`) — `captures`,
the `comment … --attach` post when it staged a body, then `apply-captures` — before §3's review body, which names
its `not_uploaded`, is written. The upload never holds the post. Then:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py review-post <owner/repo> <PR> "<spec_path>"
```

Stderr `REVIEW_PENDING_CONFLICT:` → tell the operator to submit or discard their draft review on the PR and
re-run; record no thread state this run and do not approve (the `Threads` card, its brief naming the draft). A
`needs_decision` envelope (`BODY_TOO_LONG`, `EMPTY_BODY_FILE`, `AUTH_REQUIRED`) is SKILL.md's "Decision card rule":
render its card, fix what it names (a thread text too long or empty, the sign-in), and post again. Any other non-zero
exit, or a decision left unanswered, means the threads did not land: the code `flags` meant to thread never reached
the operator, and a review a failed run left pending is invisible to the reader. Do not approve: show the `Threads`
card, its brief naming the failure verbatim; **Re-check** re-runs this step. An `ok` envelope is the confirmation:
never re-read it to check it landed.

## 5. Summary, then the gate

Render `## PR summary` and `## Review items` per [`pr-summary.md`](pr-summary.md) from the facts in hand, the
`review-post` payload included, then gate. The gate reads the opening facts plus that payload; after a **Re-check** or the CI join's refresh,
that refresh's facts stand in for the ones a `--refresh` re-derives, while the step values, config, `<!-- ui-prototype -->`
block and fidelity level stay the opening run's ([`ci-overlap.md`](ci-overlap.md) §4). A thread just
posted is `unreviewed` by construction. **No prep refresh between `review-post` and the gate** except the
card's **Re-check** and the CI join's refresh, which sits between the overlap's `review-post` and the gate
([`ci-overlap.md`](ci-overlap.md) §4).

- **No APPROVE** while `facts.review_threads.available` is false, `flags` reported
  `diff_available: false`, `flags` wrote a spec — new threads, or a retire-only one — whose `review-post` did not return an `ok` envelope (§4), or any gating thread is `unreviewed`, `changes-requested`, `operator-thread`, or
  `superseded`. **Gating rule** (`../../_shared/review-threads.md` §4): a thread is not gating when it is
  `replaced` (a trusted successor replaced it), when it is `retired` (a trusted review stamp retired it and no
  trusted human comment on it is newer, #206), when this run's posted `new[].supersedes` names it, or when `flags`
  listed it in `retired`; nor is an `advisory` batch — the read's field, or a `new` entry's posted this run — while
  `unreviewed` or `superseded` (#181; a `changes-requested` advisory batch gates). Every other thread gates by its state — one a successor names but a trusted human
  commented on after it (`replaced: false`) included, and one a person commented on after its retirement
  (`retired: null`); never read `superseded_by` as a gate. An `open` security entry whose dismiss proposal
  waits on its thread holds here, at the card, never as a soft-reject: the operator answers it.
- **The design gate** (#206) — **no APPROVE** while `facts.design.check` is `hold`, the repo declares no
  `<!-- ui-prototype -->` block, or a block with no readable fidelity level (#241), while a target is cited, or a step of §1 step 7 failed (the check could not run); while
  `flags` reports `DESIGN_VERDICT_UNREAD` or `DESIGN_TARGET_MISMATCH`, or a non-empty `uncovered_design` or
  `unanchored_design`; or while a design thread gates. **A design thread's gating rule**: it gates by its state as
  any thread does, so an `accepted` one — resolved in GitHub, or by the operator's `accept` decision reply — gates
  nothing (#270), and a design group (`group: design`, #241) the same for all its states at once. **A design
  summary** (`threads[].design.summary` true, #241) keeps its rule: an `accepted` summary gates nothing, since the
  operator approved its departures; one `unreviewed` or `changes-requested` gates as any thread does. Read `summary`
  from the fact, never from the keys. A thread `flags` retired `design-matched`, `design-explained` or
  `summary-emptied` this run, or a trusted stamp retired (`retired`), gates nothing.
  The decision-reply set is unchanged (`accept` / `changes` / `dismiss`). A **hold** (`facts.design.check` `hold`, or
  no block or no fidelity level while the plan cites a target) is a soft-reject (spine S5's COMMENT), routed by its reason: the planner
  revise (`/ctrl-freaq:planner #<issue>`) for `revised` or a build-check phase the plan cannot place (`citation:
  current`, `check_phase: null`), the designer (`/ctrl-freaq:designer #<issue>`) for
  `unapproved` / `missing`, setup for no block or no level — its brief says the one fix, re-run `/ctrl-freaq:setup`
  to record the `**Fidelity:**` line, naming a missing line or the malformed line's findings
  ([`handoff-renderings.md`](handoff-renderings.md)). The other
  conditions are the `Threads` card's, its brief naming them: a failed or unread comparison, `DESIGN_TARGET_MISMATCH`,
  `uncovered_design`. A non-empty `unanchored_design` is the
  soft-reject below.
- **Soft-reject** when any gating thread, by the gating rule above, is `changes-requested` — a batch `flags`
  re-cut this run on a split line is not one: this run's `new[].supersedes` names it — or an `operator-thread`
  without `pending_reply`:
  the verdict is COMMENT, listing those threads by `F<n>` (an operator thread by `O<n>` with its URL), the IDs
  `## Review items` uses. It routes to the resolver (`#<issue>`), or to the planner when a reply would reverse
  a `## Architecture decisions` entry. **So does** a non-empty `unanchored_design` (#206): a real difference the PR's
  diff has no site for — typically a recorded state the build never reaches. The COMMENT names each state with its
  difference and routes to the resolver, which builds or matches the state (an entry carrying `explained_by`, #241, is
  a declared departure the summary had no file to anchor on — the PR's diff holds none: name it, and ask no build
  change); when the state should not be built, the
  `Why:` names the designer's revision and a planner revise (or a revise that withdraws the target).
- **Otherwise**, when the verdict would otherwise approve, render the `Threads` judgment card:
  **Review with Claude** (answer the waiting threads in a chat session first), **Re-check** (the operator has
  resolved or replied on GitHub, or a review session has recorded its decisions) or **End session** (the handoff
  re-runs `/ctrl-freaq:evaluator #<PR>`). **Re-check** re-runs prep with `--refresh --gated-head <gated head> --gated-base-file "<facts.carry_forward.base_path>"`,
  then, unless the head moved or the base changed (SKILL.md §1), repeats this step from §2 (`flags`) onward, reusing `assess.json` (same head, no new judgment) — and, when the
  design gate held on a failed or unread comparison, `DESIGN_TARGET_MISMATCH` or `uncovered_design`, first re-runs §1
  step 7, since the operator may have fixed what failed: from the refreshed prep's `facts.design` (it re-reads the
  record, so a staging that mismatched stages the record that now stands, a `check` now `hold` is the hold
  above, and one now `none` runs no comparison), with the opening run's block (a refreshed prep reads none). When
  this run passed the design inputs and re-runs no comparison, it re-runs design-check steps 3.1 and 3.2 over the
  opening run's `design-comparison.md`, from the refreshed prep's `facts.design_departures` (#241), so a departure
  declared since is read and an edited one never stands on its old text. Then it posts
  any successor a newly resolved, already-changed thread needs, re-renders the summary, and gates again.
- **Review with Claude** is offered only when a gating thread waits on a person — `unreviewed`, or an
  `operator-thread` with `pending_reply`, the threads the review tool selects — and `facts.review_issue` is set; never
  on a read that did not complete or a `REVIEW_PENDING_CONFLICT` draft. On it, print the line
  `review requested: /ctrl-freaq:review #<issue> in <facts.workspace.path>` (`<issue>` is `facts.review_issue`, the
  issue the PR's branch names, which is the one the review tool accepts in this worktree), then the command `/ctrl-freaq:review #<issue>` in its own
  fenced `bash` block and the folder to run it in. In a coordinator-started session, send that line verbatim to the
  coordinator as a milestone update: it turns the line into a button that starts the review session, since a stage
  never starts a session itself, and never run the skill in this session. Then re-raise the card with **Re-check** and **End session**. Its brief adds the
  printed command and says to answer **Re-check** once the review session has printed its summary, even when that
  summary names a resolver run: a change request it recorded soft-rejects here, which routes to the resolver. The
  option stays off every re-raise until a **Re-check** posts new threads; a second review is the printed command.
- **The `Security` card's first case** — each `unanchored_security` id — is asked here, after posting and
  before the gate (`../../_shared/security-review.md` step 5); its second case at §6.
- **A read that did not complete** (`available: false`, or `diff_available: false`) holds the same way: the
  `Threads` card, its brief naming the failed read instead of a thread; **Re-check** retries it, and **End
  session** hands off as for an unresolved thread, its `Why:` naming the failure.
- **All clear** → the `Approve PR` card and the merge gate run unchanged.

The operator may ask about any item by its ID, in chat or in the card's Other: answer from the facts, diff and
thread text in hand, then re-ask the same card. Discussion never changes an item.

## 6. Record thread dismissals

When every gating thread is `accepted`, record a dismissal for each security thread whose `SEC-<n>` entry is
still `open` — never a `fixed` or `dismissed` one — through S4.5's one record write (contract §9):
`- SEC-<n> · dismissed — <claim> — <anchor> — operator: <reason> · thread: <root comment url>`, written
then with `edit-pr-body` (restaged from the body last written), so it lands even when no other write follows.
Record it only for a thread whose `dismiss_reason` is set — a `dismiss:` reply by the viewer or a
resolution-grade author, after the pipeline's last marked comment, or the viewer's standing `dismiss` decision
reply (contract §9, #169) — whose `claim` equals the entry's claim and
whose `path` is the entry's anchor path; `<reason>` is `dismiss_reason`, which later runs re-read to confirm it.
A thread accepted with no such reply — resolved, or by the operator's `accept` decision reply (contract §4, #169) —
(`dismiss_reason` null, a `claim` or path that does not match) leaves its
entry `open`: ask for the reason on the `Security` card, its second case (`../../_shared/security-review.md` step 5),
and record that answer as a card dismissal, citing no thread.
