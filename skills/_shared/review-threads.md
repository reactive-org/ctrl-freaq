# Review threads — shared contract

A **review thread** is a GitHub PR review comment pinned to code, which a person can reply in and
resolve. The evaluator posts threads on the code most worth the operator's attention and does not propose
APPROVE until a trusted human has accepted them (#145, #169); the resolver posts its own at a phase review (#170;
a review pause until #257 made it a highlight the resolver posts without stopping), so a phase's review is on the PR
as soon as the phase ships. This file is the single source of truth for what
the pipeline writes in a thread, how a thread's state is derived, and whose comment or resolution counts.

- **Writers:** the **evaluator**, which posts one review carrying the threads at the head it gates
  (`gh_persist.py review-post`), the **resolver**, which posts one review per phase review at the head it
  pushed (`review_threads.py pause`, then `review-post` with the spec's `phase`;
  `skills/resolver/references/phase-continuation.md` §2.2) and replies in each thread its fix or revision round
  addressed (`gh_persist.py review-reply`) — never a decision reply, and it never resolves or unresolves a
  thread (§11) — and any session that records an operator's consent-card answer
  as a **decision reply** (`review-reply --decision`, §10, #169): the **review** tool (`skills/review/`, #171)
  posts one per `Thread` card answer that records a decision (**Skip for now** posts none), and one per thread its design page showed for the `Design page` card's one answer, at the PR head it showed the operator.
- **Readers:** `scripts/review_threads.py`'s `read_threads`, composed by `prep_evaluator.py` and
  `prep_resolver.py` as `facts.review_threads`, and by `scripts/prep_review.py`, which orders the threads
  waiting on a person into the review tool's `items`.
- **Renderings:** the resolver's in `skills/resolver/references/review-fix-round.md`, the evaluator's in
  `skills/evaluator/references/review-threads.md`, the review tool's in `skills/review/playbooks/review-flow.md`. Render this file; never restate it.

## 1. Why it exists

`scripts/blast_radius.py` already knows which code a change put at risk: a sensitive-path match, a file
the plan never named, a site the blast-radius judgment cited. Open `## Security review` findings were also
known. None of that reached the person reviewing the PR, and nothing on GitHub recorded that a person
looked at the flagged code. The operator is often the PR's author, and GitHub won't let an author approve
their own PR. A resolved thread is the record. It lives in the tool built for reviewing code, and the
reply a person types there reaches the resolver as data instead of chat.

A thread is pinned to a line at one commit, so a thread opened mid-flight would go stale as later fix rounds
and phases move the code. The supersession rules keep it live: an accepted thread whose code moves reads
`superseded` (§4 rules 2–3), and since #169 so does an unreviewed pipeline thread (rule 7), and the next post — the next pause's or the evaluator's — gives it one
successor (§7). That is why the resolver can post at a phase review (#170) as well as the evaluator at the head
it gates. Otherwise the resolver only replies.

## 2. Marker and stamp

Every comment the pipeline writes in a review thread starts with the literal line
`<!-- review-thread:v1 -->`, and so does the body of the review that carries the threads. The second line
is a stamp the **script** writes. The model writes only the text after it.

```
<!-- review-thread:v1 -->
<!-- F3 · head 4f1c…(40 hex) · anchor scripts/importer.py:41-58 · flags sensitive:scripts/importer.py,judgment:trust:scripts/importer.py -->
**F3**
```

| Comment | Second line | Third line |
|---|---|---|
| A thread's root | `<!-- F<n> · head <40-hex> · anchor <path>:<start>-<end>\|<path>:file · flags <key>,<key>[ · supersedes F<m>\|<human root comment url>][ · group sensitive\|design][ · advisory][ · target <12 hex>][ · summary <12 hex>][ · phase <N>] -->` | `**F<n>**`, the visible heading |
| A reply | `<!-- reply F<n>\|reply · head <40-hex>[ · decision accept\|changes\|dismiss] -->` (bare `reply` in a thread with no `F` id) | the reply text: on a decision reply, `accept: <text>`, `changes: <notes>` or `dismiss: <reason>` |
| The review body | `<!-- review · head <40-hex>[ · retires F<n>(,F<n>)*][ · phase <N>] -->` | the review text |

`head` is the commit the comment was written against: the gated head on a root, the pushed commit on a
reply. `anchor` is where the root sits at that head: a line range, or `file` for a whole-file thread.
`flags` lists the flag keys (§7) the thread carries, comma-separated. A key embeds a path, so a `%` or
`,` inside one is written `%25` / `%2C`; spaces stay as they are.

`phase` (#170) appears on a resolver **phase review**'s review and on every root it carries: the phase whose
shipped diff the phase review read, a positive integer, last on the line. It is how a reader selects one phase's
threads and its review body (`threads[].phase`, a review entry's `phase`, Facts). One phase can have several phase
reviews (a review pause before #257 posted again after a changes-required round): a reader takes the union of their
threads. A **highlight** root (`highlight:<N>`, §7, #257) carries its own phase, `<N>`, the phase it highlights,
whoever posts it — on a later phase review's successor and on the evaluator's backstop review too — so a highlight
is always read under the phase it highlights. A phase review's body opens with the line
`Phase review — phase <N> @ <7-hex head>`, which the resolver writes (a pre-#257 body opens `Review pause — …`);
readers select by the stamp's `phase`, never by that line. A stamp without the field is byte-identical to one written
before it, which is what the evaluator writes on every root but a highlight.

`group sensitive` and `advisory` (#181) appear only on a root, after `supersedes` and before `phase`, and only
where the script writes them: `group sensitive` on a **sensitive group** (§7), every key `sensitive:`, `group design`
on a **design group** (§7, #241), every key `design:`, and `advisory` on an **advisory batch** (§7), every key
`routine:`. A reader counts each only on a trusted pipeline
root whose keys carry it (`read_threads`' `group` / `advisory`), never inferring either from the keys or the
members' kinds: a thread without the field is never a group and never advisory. `review-post` refuses a field on a
key set that cannot carry it. A stamp without them is byte-identical.

`retires` (#206) appears only on a review body: the `F` ids of the threads the run that posted it **retired** (§7:
`design-matched`, `design-explained`, `summary-emptied`, `batch-emptied`, `group-emptied`, and `path-left-diff`, which never names a design head), ascending and de-duplicated, before `phase`
so `phase` stays last as on a root stamp. It is what makes a retirement durable: a later read sets
`threads[].retired` from it (§4), so the pause's waiting count, the review walk and the evaluator all see what a run
retired, not only that run. A head with no `F` id (a URL ref) cannot be named and is left out. `review-post` refuses
an entry that is not `F<n>`. A stamp without the field is byte-identical.

`target` (#206) appears only on a **design** thread's root (a `design:` key, §7, or a design summary's keys, every
one `design-departure:`, #241), after `advisory` and before `phase`: the 12-hex fingerprint of the design record the
build was compared against (`design_record.fingerprint`). A reader counts it only on a trusted pipeline root whose
keys carry a `design:` key or are all `design-departure:` (`read_threads`' `target`), never inferring it.
`review-post` refuses a `target` on any other thread, or one that is not 12 hex. A stamp without it is
byte-identical.

`summary` (#241) appears only on a **design summary**'s root (§7), after `target` and before `phase`: the 12-hex
hash of what the summary approves (`review_threads.summary_hash`: the run's target and, per explanation it lists, its
id, source, states, aspect, text and reason with the (state, aspect) pairs it covers — never a difference's text). A
reader counts it only on a trusted pipeline root whose every key is `design-departure:` and which carries a `target`
(`read_threads`' `summary`). `review-post` refuses it on any other thread, without a `target`, or when it is not 12
hex. A stamp without it is byte-identical.

### Thread template

Every pipeline root, the evaluator's and a resolver phase review's alike, has one shape (#181). The script
(`review_threads.stamp_root`, called by `review-post`) writes the fixed lines, and the model writes the body
between them:

```
<!-- review-thread:v1 -->
<!-- F4 · head … · anchor docs/setup.md:file · flags out-of-plan:docs/setup.md -->
### F4 · <title>

[View the change](https://github.com/<owner/repo>/pull/<pr>/files#diff-<sha256 of the path>)

**The change:** <what the code now does>

**Why it's flagged:** <the signal, and why it matters here>

**Decide:** <the one question this thread asks>

**Impact:** <affected party> — <what changes for it>

**Checked:** <what the poster verified at that head>

**Not checked:** <what it could not verify>

<the closing line>
```

- **Script lines.** The marker, the stamp and the heading: `### F<n> · <title>`, the title lifted from the `Title:` line that opens the
  model's body file (`review_threads.split_title`), or the bare `**F<n>**` when the body has none. Then, on a `file` subject only, a link to each file's
  diff in the PR's Files view: one `[View the change](…)` line on a single-file thread; on a multi-file thread (a
  batch, a sensitive group, a subject with riders) one line per file it covers, up to 20
  (`review_threads.LINK_LINE_CAP`), the anchor's first, its path after it —
  ``[View the change](…) — `<path>` `` — at the name GitHub shows at head (`flags`' `link_paths`; key paths stay
  raw); past 20, one script line ``[View all files](…/files) — <k> more in this thread`` to the PR's Files view, so
  the script's own text stays bounded and a root never fails the size gate (§10) on links alone. Each is
  `review_threads.diff_link`, whose anchor `diff_anchor(path)` is the one copy of the
  formula `phase_review.py links` also uses. `review-post` builds the URL from its own `<owner/repo>` and `<pr>`
  arguments with no read, so the size gate stays ahead of the first `gh` call (§10). A line thread needs no link:
  GitHub shows its hunk with it. Last, one closing line from `review_threads.CLOSINGS`, the first that applies
  (`closing_kind`): any `security:` key → how to dismiss or ask for a fix; a design summary (every key
  `design-departure:`, #241) → resolving or accepting it approves every departure listed, and a reply naming a
  difference asks for it to be fixed instead; any `design:` key, a design group's included → accept the thread (or
  resolve it) if the build is right as it is, or fix the build to match the record, and reply saying what to change
  to ask for a fix (#206, #270); a sensitive group → resolving accepts
  every file; a batch → resolving accepts every file, a reply naming one splits it out, and on an advisory batch
  that it does not hold approval while it waits; otherwise → resolve once the code is fine, or reply for a change
  (a highlight's, #257, included).
  The script writes it, so a thread's instruction always matches how §4 reads the answer. The model writes no
  closing instruction of its own.
- **Design captures** (#237). A design root whose spec entry carries `captures` gets three more script parts,
  after the link line and before the model's body:

  ```
  <!-- captures · record <url|path|none> <ref|-> · build <url|local|none> <ref|-> -->
  | Approved design | Build at `<7-hex head>` |
  | --- | --- |
  | <record cell> | <build cell> |

  **Difference:** <the thread's unexplained differences>
  ```

  The captures line is what a reader parses (`review_threads.parse_captures_line`), never the table. Each `<ref>`
  is written `urllib.parse.quote(ref, safe="/:")`, so the line always splits, and a bare `-` stands for `none`.
  The cells:

  | Kind | Cell |
  |---|---|
  | `url` | an image of the attachment URL |
  | `path` | a link to the record's repo file at the judged head |
  | `local` | the build's local path, labelled local to the checkout that captured it and not uploaded |
  | `none` | `no capture` (record) or `the build does not reach this state` (build) |

  The difference is model text, made safe: a newline becomes a space, and `<!--`, `-->` and `|` are escaped, so it
  can never forge a script line; and `review-post` refuses a model body holding a captures line, so a root's only
  captures line is the script's. Phase 2's review tool reads the line only from a root the reader counted (§5). Three
  kinds of design root have no captures line: one posted before #237, a design successor posted with no comparison,
  and a successor that keeps an older record's `target` than the run's (`design-check.md` "The captures comment").
  A design group shows its first member's captures (verdict order), and a design summary none (#241): its subject is
  its explanations, not a state.
- **Model lines.** The review walk prints these parts word for word, so the thread and the walk show one finding in one
  layout, written once by the session that examined the code. The body file opens with `Title: <title>` — the finding
  in under about ten words, plain text — which the script moves into the heading. Then the labelled parts, in this
  order, a blank line between them:
  - `**The change:**` — what the code now does, in two or three plain sentences a reader who has not seen the diff can
    follow. It comes before the reason because "this departs from the plan" cannot be judged until "this" is known. A
    thread that covers several things (a batch's or group's members, riders, a highlight's places to look, a design
    summary's explanations) lists them here.
  - `**Why it's flagged:**` — the signal that raised it and why it matters here, in two or three sentences, with the
    plan's own position where the plan is what the code is judged against. A successor's link to its predecessor goes
    here.
  - `**Decide:** <the one question this thread asks>`, on one line.
  - `**Impact:** <affected party> — <what changes for it>, or None outside the code — <what it touches>`, on one line
    (the party whoever is actually affected if this code is wrong: customers, on-call, stability, the business).
  - `**Checked:**` — what the poster verified at that head — and `**Not checked:**` — what it could not, left out when
    there is nothing to say.

  Put no text outside these parts, since the walk would not show it, with one exception: a security root's `Claim: <claim>`
  line (§9), right after the title. A reader finds the claim by its label (`root_claim`), never by position, and the walk
  prints it from the item's `claim`. Name a thing in plain words first; an internal id (`F<n>`, `SEC-<n>`, a flag key)
  only after them.
- **Read back.** The `review` tool's prep (`prep_review.template_parts`) reports `title`, `change`, `why_flagged`,
  `what_to_decide`, `impact`, `checked` and `not_checked`, from a pipeline root the reader counted (§5) and never from
  anyone else's, each `null` when its label is absent. **Older roots** live on open PRs, so they are read with no
  expiry: one posted before this layout has a bare `**F<n>**` heading, `**What to decide:**` where `**Decide:**` now
  goes and none of the new parts, which the walk then writes itself from the root's text; one posted before #245
  carries `**For users:**` for `**Impact:**`.

`decision` (#169) appears only on a **decision reply**: the operator's answer on a consent card in a chat
session, recorded by `review-reply --decision` (§10). The closed set is `accept`, `changes` and `dismiss`
(`review_threads.DECISIONS`). The script writes the field and the visible word that opens the reply text;
the model writes only the acknowledgement, the notes or the reason after it. Readers key on the stamp field,
never on the visible word, so a hand-typed `accept:` is a human's comment like any other. A decision counts
only on a trusted, marked reply **by the viewer** (`review_threads.annotate_decisions`): another account's
decision stamp, a resolution-grade one's included, is read as a plain marked reply (moving the reference
commit when its author may mark, §5) and carries no decision.

**A marked comment is the pipeline's only when its author is trusted** (§5) and its second line is a stamp
this grammar reads. A marked comment by any other author is untrusted text, ignored like any other: it
neither resets a state nor moves a thread's reference commit. A trusted author's marked comment also counts
as the pipeline's only when that author is the viewer or holds a resolution-grade permission (§5): a marked
reply moves the reference commit a resolution is judged against (§6), so an author trusted to comment but
not to resolve could otherwise re-base a write-holder's resolution onto code no one reviewed (SEC-3).
Anyone else's marked comment is read as their human text. A trusted comment carrying the marker with
no stamp under it (a pasted pipeline comment, say) is a human's text, and a thread it opens is the
human's. The pipeline writes as the operator's own GitHub account, so the marker is what tells
its comments from the operator's. That is why the script, never the model, stamps it.

## 3. `F<n>` ids

Each pipeline-rooted thread carries `F<n>`, stable and never reused. The next id is one more than the
highest `F<n>` any trusted root's stamp carries in the PR, a root demoted under §2 included, so no id is
reused (`facts.review_threads.next_f`). A thread posted to
replace a superseded one takes a new id and stamps `supersedes F<m>`, or `supersedes <url>` when the old
thread was a human's. Its visible text links the old root comment. A thread a trusted human opened carries
no stamped id. `read_threads` numbers those `O<n>`, 1-based, by root `createdAt`.

## 4. States

`scripts/review_threads.py`'s `derive_state` derives each thread's state, a closed set, from GitHub's
thread-resolution data, its trusted comments (§5) and the hunk check (§6):

| State | When | Gates APPROVE |
|---|---|---|
| `unreviewed` | unresolved, with no trusted human comment after the pipeline's last marked comment, and its anchored hunk unchanged since | yes, unless advisory |
| `accepted` | resolved by a trusted human, or carrying the viewer's standing `accept` or `dismiss` decision reply, its anchored hunk unchanged since | no — a design thread, group or summary included ("Design threads" below, #206, #241, #270) |
| `changes-requested` | unresolved, with a trusted human comment after the pipeline's last marked comment, or the viewer's standing `changes` decision reply | yes |
| `operator-thread` | a thread a trusted human opened that is still unresolved and carries no standing decision | yes |
| `superseded` | accepted (by a resolution or a decision), or an unreviewed pipeline thread, whose anchored hunk changed after the reference commit (§6) | until a fresh thread replaces it, unless advisory |

The **standing decision** (#169, `review_threads.standing_decision`) is the decision of the thread's latest
trusted comment, when that comment is the viewer's decision reply (§2). Any later trusted comment ends it: a
person's unmarked comment, which then reads `changes-requested` by rule 6 (`operator-thread` by rule 5 on a
thread a person opened), or another marked reply.

**Precedence**, first match wins:

1. Resolved with trust, hunk unchanged → `accepted`.
2. Resolved with trust, hunk changed → `superseded`. A resolution outranks any reply.
3. A standing `accept` or `dismiss` decision → `accepted` while the hunk is unchanged since the reference
   commit (the decision reply's own `head`, §6), else `superseded`.
4. A standing `changes` decision → `changes-requested`.
5. Unresolved, rooted by a trusted human → `operator-thread`. It carries `pending_reply: true` while the
   latest trusted comment is a marked one: the resolver has answered and a human is still to look.
6. Unresolved, with a trusted human comment after the latest marked comment that counts (§2) → `changes-requested`.
7. A pipeline thread whose hunk changed since the reference commit → `superseded`; otherwise → `unreviewed`.

Rules 3 and 4 apply on either origin, and rank above rule 5, so the operator can answer a thread they opened
in GitHub from a chat session. So `operator-thread` outranks `unreviewed` and `changes-requested`, and a
standing decision outranks `operator-thread`. `pending_reply` is false on every other state. An untrusted
resolution reads as unresolved. A thread whose root is untrusted, marked or not, gates nothing: it is counted
in `untrusted.threads` and listed nowhere else.

Rule 7 (#169) keeps a thread posted mid-flight from going stale at its old anchor: an `unreviewed` pipeline
thread whose code moves is replaced by a successor (§7), as a resolved one is. It never applies to a
`changes-requested` or `operator-thread` thread. Those carry a person's words, and the resolver's fix commit
changes the hunk before its fix reply lands, so superseding them would replace a request the resolver is about
to answer with a successor that carries keys, never words. A thread re-based by a fix reply is not re-posted:
the reply's `head` becomes the reference commit, so the check reads only changes after the fix.

**What a successor replaces** (#163). A successor (§7 "Successors") carries a predecessor's keys or members,
never a person's words. A thread a trusted pipeline successor names (`superseded_by` set) is **`replaced`**,
and gates nothing, exactly when it is `superseded`, or it is a batch (every key `routine:`), a sensitive or design
group (§2, #181, #241) or a design summary (#241) in `unreviewed` or
`changes-requested` — or a design summary in `accepted`, since its successor carries a changed set of explanations
the approval never saw — and no trusted human (unmarked) comment, and no viewer's decision reply (§2, #169), on it is
newer than its successor's root (with
several successors naming it, the earliest root). Every other thread gates by its state, named or not: a
person's newer request on a replaced thread — a batch or group commented or decided on after its re-cut, a superseded thread
someone unresolved and commented on again — still gates. A gate reads `replaced`, never `superseded_by`,
whose one job is deciding chain heads (§7 "Idempotence"); a gate also treats a thread this run's posted
`new[].supersedes` names as replaced, since every comment on it predates that successor. Only `read_threads`
sets both fields, `superseded_by` only from a trusted pipeline root's stamp and `replaced` only against
trusted comments, so an outside account can neither un-gate a thread by naming it nor re-gate a named batch.

**The merger's one exception** (#289). When the merger resolves a conflict in a file the repo declares sensitive, that change
reopens the file's own whole-file thread. At the heads that hold that resolution the merger does not count such a thread, nor the
flag that would replace it: it asks the operator about the resolution on its own card, and nothing merges until they
answer (`merge_route.asked_about`, `merger/references/conflict-resolution.md` §4; the operator's decision on 2026-12-31). It covers a
`superseded` pipeline `file` thread whose every key is `sensitive:` and whose every file either has not changed since the approved head or
is as that resolution left it. Any later change to the file ends it. The thread's own state is never rewritten, and the
exception excuses no thread at an approval: an evaluator gating the same head reads it `superseded`.

**Retired threads** (#206, R1.11). A pipeline thread whose `F` a marked review stamp's ` · retires` names (§2) is
**`retired`** (`threads[].retired` = `{review, head}`, the stamping review's URL and stamp head, else `null`) and gates
nothing: it waits on no one, the review walk leaves it out under its own `left_out` key, and the evaluator does not
count it. Only a stamp a marked review carries counts — this account's, or a resolution-grade author's (§5, the
SEC-3 rule a marked root follows); granting it trusts no one new, since an account that may write it may resolve
the thread. A **design** thread is the exception: a design retirement records a comparison's verdict
(`design-matched`, `design-explained`, `summary-emptied`), which only the script's own run establishes, so only this
account's stamp retires it, and a design summary's too (#241); a resolution-grade author's hand-written stamp naming
it is ignored. (Accepting a design thread clears it by its state, below — never by a retirement, #270.) The stamping review is the latest marked review naming that `F`. A trusted human comment, or this
account's decision reply, on the thread newer than that review (a comment with no `createdAt` counts as newer)
drops the retirement, so a person's later request is never dropped; a thread retired again after it reads
`retired` once more. A retired thread is **never a chain head** (§7) and never a `supersedes` target: a signal that
returns — the state differs again at the same target, a member re-enters, a path re-enters the diff — posts a fresh
thread, which gates. A gate also treats every ref in this run's `flags` / `pause` `retired` list as retired, since
the review that stamps them posts after it reads. Reviews are read from the latest `PR_REVIEWS` (100): a stamp
beyond that window is lost, its thread reads waiting again and gates by its state (fail safe), and the read is
already `truncated`.

**Advisory batches** (#181). A thread `read_threads` reports `advisory` (§2) gates nothing while `unreviewed` or
`superseded`; it still gets its successor (§7), and `changes-requested` gates and soft-rejects as on any batch, so a
person's request is never dropped. This is the one exception to "every routine file acknowledged by a person"
(#163), agreed with the operator on 2026-10-30 to keep test churn off the gate. **Its accepted cost:** a wrong `test`
or `fixture` triage verdict can let a file merge with no one having acknowledged it. One `fallout` member, or one
kept with no verdict this run, keeps the batch gating, and the field is script-written when the batch is cut,
because member kinds are not durable and a reader must never infer advisory from them. It is computed afresh on
every cut, fresh or successor. A run with a readable triage also re-cuts an `unreviewed` advisory batch that is no
longer advisory (§7) — in that one direction only: a non-advisory batch whose unchanged members became all tests
and fixtures is not re-cut for that. A run with no readable triage never re-cuts for advisory (a phase review never
reaches a batch, #218), and any batch it re-cuts for another reason (a member leaves, the head is superseded) loses the field, since every
member's kind is unknown that run: its successor gates.

**Design threads** (#206). A design thread (a `design:` key, §7) reads its state by these rules like any other, and
gates by them like any other: an `accepted` one — resolved by a trusted account, or carrying this account's standing
`accept` decision reply, its anchored hunk unchanged — gates nothing (#270, the operator's decision on 2026-12-03:
the operator approved the build as it is; the design record stays as approved and is not rewritten). That holds for
a thread accepted before #270 too: nothing is re-read or re-stamped. A moved hunk still makes it `superseded` (§6),
which gates and gets its successor. A design thread also clears by a fix: a later comparison at the same target
reports its state `match`, and an `unreviewed`, `accepted` or `superseded` thread is retired `design-matched` (§7),
gating nothing. The third way is a declared departure (#241, [`design-check.md`](design-check.md) "The departures
section"): once every difference of the thread's states is explained, the thread retires `design-explained` on the
same terms, and the differences move to the summary. A **design group** (` · group design`) clears as a design
thread does, for all its states at once: accepted, it gates nothing; it retires once every member is clear, and a
member that is clear leaves it through a re-cut. A **design summary** (every key `design-departure:`) keeps its own
rule: an `accepted` summary clears every difference it lists (`threads[].design.summary`), since its subject is the
explanations, which the operator approved and its hash pins (§2), not the record; its hunk check never runs (§6). A
`changes-requested` design thread, group or summary gates until the resolver replies, as any does. Whether a revise
adopted a revised record, or withdrew the plan's target, decides no gate any more: an `unreviewed` design thread gates
either way, and a comparison at a new target posts its own threads; the clearance reports no `adopted` (#270). The
decision set (`accept` / `changes` / `dismiss`) is unchanged; the gate reads the thread's state and `design.summary`,
never a reply's text.

GitHub's native "Request changes" review state is not used. The design gates on thread resolution instead.

## 5. Trust

- **A comment** counts by its author's `authorAssociation`: `OWNER`, `MEMBER` or `COLLABORATOR`
  (`pipelib.trust.is_trusted`, the SEC-1 rule).
- **A resolution** carries no association, so it counts by the resolving account's permission on the repo,
  read through `gh api repos/<repo>/collaborators/<login>/permission`. It counts when that permission is
  `admin`, `maintain` or `write` (`pipelib.trust.TRUSTED_PERMISSIONS`, `is_trusted_permission`). GitHub
  lets the PR's opener or anyone with write access resolve, and on a public repo any account reads `read`,
  so only write and above separate a maintainer from a stranger. **The viewer's own resolution** counts
  with no lookup, because the pipeline never resolves or unresolves a thread (§11), so a resolution by
  this account is a human's.
- **A marked comment** (§2) additionally needs its author to be the viewer, or to hold one of those same
  permissions, read by the same lookup. A trusted author without one (`triage`, `read`) has the comment
  read as their human text: it moves no reference commit and resets no state as the pipeline's, and it
  does count as a human comment. A failed lookup for such an author makes the whole read
  `available: false` (`REVIEW_THREADS_UNAVAILABLE`): demoting their roots would cost them their `F<n>` and
  their chain heads, so `flags` would post their signals again.
- **A decision reply** (§2, #169) counts as the operator's answer only from the viewer: a trusted, marked
  reply by this account whose stamp carries `decision`. No permission lookup applies, because the op that
  writes it is the pipeline's own and the account is the operator's. This widens the #145 rule, under which
  only a GitHub resolution could accept a thread. The operator chose the trade to remove the trip to GitHub:
  a card-backed decision is as trustworthy as the evaluator's `Security` consent card, and weaker than a
  resolution, because a model that misreads an answer could record a decision the operator didn't make. That
  is why `--decision` carries only an answer the operator gave on a consent card in the same session (§10),
  and why a decision from any other account, a resolution-grade one included, is never read as one.
- **Unknown is untrusted.** A missing association, a permission of `read` or `none`, any other value, and
  a failed lookup (`THREAD_PERMISSION_UNAVAILABLE`) all count as untrusted.

## 6. Hunk unchanged

Whether a thread's code changed since is a script `git diff`, never GitHub's `isOutdated`, whose
meaning is undocumented. `isOutdated` would also mark a thread the resolver fixed and a human then
resolved as superseded, so every fix cycle would post a duplicate.

- **Reference commit:** the `head` on the thread's latest marked comment that counts as the pipeline's
  (§2, §5: by the viewer or a resolution-grade account), or the root comment's
  `originalCommit` when it has none. On a standing decision (§4) that is the decision reply's own `head`,
  so the decision holds for the code the operator reviewed and no later code. The op cannot check that the
  `head` it is given is that commit; its caller owns passing the head it showed the operator (§10).
- **Which threads are checked:** a trusted resolution, a standing `accept` or `dismiss` decision, and an
  unreviewed pipeline thread (§4 rules 1–3 and 7). A `changes-requested` or `operator-thread` thread runs no
  `git`. **A design summary** (#241, a trusted root whose `summary` is read, §2) runs no check at all and never reads
  changed: its subject is the explanations its hash pins, not code, so a moved anchor never supersedes its approval,
  and a changed explanation re-cuts it through a successor instead (§7). The exemption is the summary's alone: every
  other thread, a design group and a single-state design thread included, keeps the hunk-unchanged rule.
- **Reference range:** the root's anchor (its stamp, or `originalStartLine`..`originalLine` on a human
  root), mapped from the root's commit to the reference commit (`review_threads.map_range`). Lines outside
  a hunk shift by the running delta; a hunk whose old side intersects the range widens it to the hunk's
  new side.
- **A multi-file thread** (#163, #181) — any pipeline thread whose subject is `file` — runs the `file` check below
  once per distinct path its anchor and its keys name (a security key names none), and reads changed when any one
  did: a batch's members, a sensitive group's members and a rider's test (§7) alike, so a new hunk in any of them
  after the acceptance supersedes the whole thread, as one file thread per path would have been. On a single-file
  thread that is its one path, as before.
- **Changed:** any hunk of `git diff -U0 <reference> <judged head> -- <path>` whose old side intersects the
  reference range. `<path>` is matched literally, never as a pattern, and diffed raw (no textconv). A
  `file` anchor counts any hunk. So do a path absent at the reference or at the judged head that was
  present at the thread's root commit (deleted or renamed after the thread was opened), a reference
  commit missing locally (`git cat-file -e` fails, after a force-push, say), and a binary or mode-only
  change, whose diff has no `@@` hunk. A human comment on the diff's base (`LEFT`) side numbers its lines
  in the base file, so it is checked as a `file` anchor. A `file` check whose path was absent at the root
  commit too (a base-side comment, or a file thread, on a file the PR deletes) was opened on the
  deletion, so the diff alone decides: absent at both is unchanged, restored is changed. A root commit
  missing locally keeps the path rule. The check stays conservative: an accepted thread re-threads, it
  never wrongly counts as accepted. On an unreviewed pipeline thread the conservative side costs a
  successor (§7), never a wrong acceptance: outside a checkout every reference commit is missing, so every
  unreviewed pipeline thread reads `superseded`.

The judged head is the evaluator's gated head, or the resolver's workspace HEAD, or the review tool's PR head.

The reference commit is what the human last heard about before resolving only because **the pipeline
never replies in a resolved thread** (§10): GitHub keeps a thread resolved when someone replies, and
records no resolution time to order the two. A reply posted after a resolution would move the
reference, so the resolution would count for code the human never saw. The one residual is a human
resolving in the instant between `review-reply`'s check and its post. The pipeline also posts no plain reply in
a thread whose standing decision is an `accept` or `dismiss` (§10, `refused: decided`), for a different reason: a
decision stands only while it is the thread's latest trusted comment (§4), so a later pipeline reply would void
the operator's recorded acceptance and put the thread back under review. The refusal holds only while the
decision stands. Once a person comments after it, the acceptance no longer counts, so a reply voids nothing.

## 7. Flags, grouping and the cap

A **flag** is one reason a piece of code gets a thread. Its key names the kind and the code:

| Key | Source |
|---|---|
| `sensitive:<path>` | a sensitive-path match (`blast_radius.py assess`'s `sensitive.matches`); one per member on a sensitive group (#181) |
| `out-of-plan:<path>` | a changed file no planned span matches (`out_of_plan`), less the exemptions below, that the triage did not call routine; on a subject's thread, also one per rider (#181) |
| `routine:<path>` | a member of the batch: an out-of-plan file the triage called routine (#163) |
| `judgment:<dimension>:<path>` | a site the blast-radius judgment cited (`judgment.signals`) |
| `security:SEC-<n>` | an `open` `## Security review` entry |
| `plan:<path>` | a finer plan deviation the evaluator's plan-adherence check proposed, or one the resolver's phase review names |
| `design:<state-id>:<path>` | a recorded state with a difference the build check's comparison reports and no explanation covers (#206, #241, [`design-check.md`](design-check.md)), at the build file that renders it; one per member on a design group (#241) |
| `highlight:<N>` | a highlighted phase `<N>`'s request that a person look at its code (#257): the site a `--highlights` line names (below), or, on the resolver's phase review with no usable line, the phase's first shipped file with new-side lines. It names no path, as a security key names none: identity is the key alone, its hunk check reads only its anchor path (§6) |
| `design-departure:<id>` | an explanation (`D<n>` a declared departure, `U<n>` a plan's agreed UI deviation, `X<n>` a decided deviation) covering at least one explained difference, one per explanation on the **design summary** (#241). It names no path, as a security key names none: it adds no link line, no hunk-check path (§6) and no excerpt. It is a key kind of the `design` source, never a source of its own |

A resolver **phase review** (#170; a review pause until #257) reads the same sources for the phase it shipped — S5.2's shipped-diff
`assess`, the open `## Security review` entries and the deviations its `## Session summary` names — bar the
out-of-plan signal (#218): it raises no `out-of-plan:` or `routine:` flag of its own, so it opens no per-file
out-of-plan thread, no batch and no rider, reads no exemption, and dispatches no triage. Every pipeline chain head whose keys are all
`out-of-plan:` or `routine:` (a per-file out-of-plan head, or a batch) is left to the evaluator's S4.6: the pause
neither matches, succeeds, re-cuts nor retires it, though it still reserves its `F` id and counts toward the
pause's waiting threads. A head carrying any other key beside them is handled as any head, its successor keeping
every key, `out-of-plan:` ones and riders included: the one way a pause posts such a key. The `assess` payload's raw `out_of_plan` list still keeps a sensitive file out of a group at the pause
(`group_blockers`, no key), as the evaluator's out-of-plan flag later does, so the evaluator matches that per-file
`sensitive:` thread instead of re-cutting a group around it; the evaluator then posts the file's out-of-plan flag
as a thread of its own, since the pause thread carries no `out-of-plan:` key to match it. Sensitive groups apply at a pause as anywhere, with one exception: a pause's patterns come from its phase-scoped `assess`,
so a group head none of whose members this phase touched has no pattern and takes no fresh members, and the pause
may open a second group of that pattern, which the evaluator's run never merges. It adds no
key: a pause thread is an ordinary chain head, matched, superseded and capped like any other, so the evaluator's
later flags post no duplicate of it.

**Which kinds post** (#198) is the run's `steps.thread_sources` (`scripts/rigor.py` `STEPS`): `flags` and `pause`
take `--rigor <level>` and drop every key whose kind is outside it, after the signals are gathered and before the
flags are built. Its `full` value holds all eight kinds, so nothing drops. The filter keys on the assess payload's
`full_rules`, never on the sensitive signal (`design` and `highlight` are in the sources at every level, #206, #257,
so `--rigor` never drops a design flag or a highlight): when it holds — a sensitive match, or a failed sensitive read, whose
signal is empty — every kind is kept, and so is a payload with no `full_rules` key (a failure resolves upward). When
`out-of-plan` drops, the triage inputs drop with it, so no file joins a batch or rides a thread. A pause reads the
same filter over its phase's `assess`, after its own out-of-plan drop. A dropped kind is not a gate the run skipped: it posts nothing, and every
existing thread still gates as §4–§5 say.

A failed sensitive-path read has nothing to anchor, so it gets no flag. It still forces the merge gate to
`ask`; at a phase review it goes in the review body.

- **Out-of-plan exemptions** (#163). Two kinds of out-of-plan file get no `out-of-plan:` flag; each is reported
  in `flags`' `exempt` list as `{path, rule}`, and nothing else about it changes — `blast_radius.out_of_plan` and the
  resolver's `## Out-of-plan changes` list keep it:
  - `basename` — its basename equals a planned span with no `/` (the assess payload's `planned_spans`), and it
    is the only changed file with that basename. Files sharing the basename all keep their flags. A span that
    names an entry (a file or a directory) at the repo root at the gated head is a literal path, not a
    basename, and exempts nothing: a plan naming the root `README.md` does not exempt `docs/README.md`. A
    failed listing of the root exempts nothing by this rule (`OUT_OF_PLAN_ROOT_UNREAD`, a notice). This is a
    thread-side exception to the literal planned-span rule: it never widens the grammar `out_of_plan` and the
    sensitive gate share.
  - `generated` — the repo marks it `linguist-generated` (`.gitattributes`) at **both** the merge base and
    the gated head, read from the committed `.gitattributes` files, never the working tree or the user's or
    system attribute files (the checkout's own `.git/info/attributes`, which no PR can write, still counts). A
    PR that adds the attribute
    cannot exempt the file it adds it to, as a PR cannot loosen its own sensitive-path gate. A failed read on
    either side exempts nothing by this rule (`OUT_OF_PLAN_GENERATED_UNREAD`, a notice).

  A file named `.gitattributes` is never exempt, by either rule: it decides what the generated rule reads. A
  file both rules exempt is reported under `basename`. `review_threads.py narrow` applies the same
  exemptions on their own and writes the files left as `out-of-plan-files.txt`, one per line, with its
  `## Out-of-plan changes` reason appended only when the evaluator says the reasons are trusted
  (`facts.out_of_plan.reasons_trusted`, §8); `flags` re-applies the same rules to the same assess payload
  itself, so the two lists agree unless one of the two runs' git reads fails (each failure is its notice).

- **Anchoring** reads `git diff -U0` over the gated range (`origin/<base>...HEAD`, at `assess`'s merge base).
  A phase review anchors on the PR's whole diff too — from the merge base of `origin/<base>` and the pushed
  head, never `assess`'s phase-scoped range — so an earlier pause's thread whose code this phase moved gets its
  successor rather than retiring, and GitHub accepts every line (it takes a
  review comment only on a line in the PR's diff).
  A site anchors on its range when that range lies wholly inside one hunk's new side, else on its whole
  file. A file signal (`sensitive`, `out-of-plan`, or a security entry with no site) anchors on its whole file, so
  its thread's hunk check reads every later change to the file: a hunk pushed anywhere in it after the
  resolution supersedes the thread (SEC-2, where a first-hunk anchor let a later hunk pass unread).
  A model-written line whose path is not in the diff is `rejected`; a security entry whose path is not in it
  is `unanchored_security`.
- **Grouping.** Flags in the same hunk share one thread, with the union of their ranges and keys.
- **The triage and the batch** (#163). After the exemptions, the evaluator's out-of-plan triage
  (`skills/evaluator/references/out-of-plan-triage-prompt.md`) calls each remaining file `routine` (kind `test`,
  `fixture` or `fallout`) or `consequential`. A consequential file keeps its own `out-of-plan:` thread. Every
  routine file shares **one batch**: a file thread whose stamp carries one `routine:<path>` key per member, anchored
  on the first member, in sorted path order, with new-side lines (else the first in the diff). A file carrying a
  `sensitive`, `security` or `judgment` flag is never routine. With no readable verdict
  — none dispatched, unreadable, no `## Triage` section, or `code: AMBIGUOUS` (`OUT_OF_PLAN_TRIAGE_UNREAD`) — and
  for any file the verdict omits or leaves unparsed, every out-of-plan file keeps its own thread, as before #163.
  Each `new` batch entry carries `members` (`[{path, kind, reason}]`, `reason` only when
  `facts.out_of_plan.reasons_trusted`).
- **Advisory batches** (#181). A batch whose every target member's triage kind this run is `test` or `fixture` is
  stamped ` · advisory` (§2) and gates per §4, which states the accepted cost. A `fallout` member, or a member kept
  with no `routine` verdict this run (`kind: null`), means no field. The script computes it once, over a batch's
  final target set (`review_threads._advisory`), whether the batch is fresh or a successor, so it is re-derived on
  every re-cut; a `new` entry reports it as `advisory`. On a run with a readable triage, an `unreviewed` head stamped
  advisory whose target set is no longer advisory gets a successor even when its members are unchanged, so a stale
  stamp never keeps it from gating; a run without one (no verdict) never re-cuts for advisory, and any
  batch it re-cuts for another reason gets no field (§4).
- **Riders** (#181). The triage names a consequential test or fixture's **subject** — another listed file — by
  opening its evidence with ``subject `<path>`; `` (`parse.scan_out_of_plan_triage`'s `subject`; a subject no line
  lists is dropped). Such a file rides its subject's thread as one more `out-of-plan:<path>` key, adding no key kind,
  when all hold: the subject's `out-of-plan:` thread posts this run (fresh, or a successor); the file carries no
  `sensitive`, `security` or `judgment` flag; no split line names it; and its own flag matched no chain head.
  Otherwise it keeps its own thread. A subject counts only when it posts its own thread: a test whose subject
  itself rides another file's thread, this run or from an earlier one, keeps its own thread (riders never chain). A rider never joins a live head: re-cutting a thread a person may be reading
  would save one acknowledgement at the cost of their place. On later runs the rider's key matches the subject's
  thread by kind and path (Idempotence). Each `new` entry reports its `riders` (`[{path, subject, reason}]`, `reason` only when the reasons are trusted); a generic successor lists every `out-of-plan:` key on another file than its anchor, the predecessor's riders as well as those joining, its `subject` the anchor path when this run names none.
- **Sensitive groups** (#181). A file whose only flag this run is a sensitive match joins the group of the first
  declaration entry it matches, in `sensitive.matches` order (declaration order, self-edit pairs first): one file
  thread stamped ` · group sensitive`, one `sensitive:<path>` key per member, anchored like a batch. A match with no
  pattern names no group, so its file keeps its own thread. The group's pattern is recomputed every run from its
  kept members' first matches (the first member in sorted order with one decides), never stored. Group chain heads
  re-cut through `supersedes` successors as batches do: a member leaves when it gains another flag (it takes its own
  thread) or its path left the gated diff, and one merely no longer sensitive stays; an `unreviewed` or `superseded`
  head takes its kept members plus the fresh members of its pattern (the first such head in `F` order), an
  `unreviewed` one only when that set differs; an `accepted` or `changes-requested` one is left as it is, and fresh
  members of its pattern form a new group; an emptied group `retires` (`group-emptied`). There is no split for a
  group. Each `new` entry reports `group` (`sensitive` or `null`) and the group's `pattern`.
- **Design** (#206). `flags` and `pause` take the build check's inputs ([`design-check.md`](design-check.md)):
  `--design-verdict` (the comparison's `## Comparison` verdict, `parse.scan_design_comparison`), `--design-sites`
  (`<state-id> <path>[:<line>[-<line>]]` lines, the build file that renders each differing state), `--design-target`
  (the record fingerprint the comparison read) and `--design-states` (`design_record.py stage`'s envelope, the
  recorded states); all but the sites come together. Two more (#241) come together and only with them:
  `--design-explanations` (`review_threads.py explain`'s envelope) and `--design-classification` (the departure
  classification's `## Classification` verdict, `parse.scan_design_classification`). Each difference the verdict
  reports is **explained** or **unexplained** by the coverage rule ([`design-check.md`](design-check.md) "What the
  threads do"); without the two inputs every one is unexplained, and a classification `flags` cannot read, one made
  over other differences than this verdict reports, or one whose explanations' departures or decided deviations differ
  from `--pr-body`'s (the envelope's `sources_sha256`), is the `DESIGN_CLASSIFICATION_UNREAD` notice and reads the same.
  - **Unexplained.** Each recorded state with an unexplained difference gets **one** thread, keyed
    `design:<state-id>:<path>` and stamped ` · target <fingerprint>` (§2), listing only that state's unexplained
    differences, anchored like a site (a bare path on its whole file), never grouped with another flag, and **exempt
    from the cap**: every difference is a thread, and the record bounds how many there are. Fresh states with no
    predecessor whose sites resolve to one anchor (path and line range) post one **design group** instead, stamped
    ` · group design`, one `design:` key per state. A group chain head at this target re-cuts as a sensitive group
    does: an `unreviewed` or `superseded` one keeps its members that are not clear and whose sites still resolve to
    its first kept member's anchor (a member whose site moved elsewhere leaves and posts as fresh), takes a fresh state
    whose anchor equals that one (the first such group in `F` order), and takes a successor when that set differs
    (a superseded one always); an `accepted` or `changes-requested` one is left as it is. A superseded group the
    block does not take — no readable comparison this run, or one stamped with another target — rides the generic
    successor, keeping its keys, group and target, as a superseded single-state design head does. A thread without the group
    field is never a group, so a head posted before #241 stays a single-state thread, read and cleared as before.
  - **Explained.** Every explanation covering at least one explained difference is one `design-departure:<id>` key on
    **one summary** per target, stamped ` · target <fingerprint>` and ` · summary <12 hex>` (§2), exempt from the cap,
    anchored on the first covered state's site (verdict order), else on the first site of any differing state, else on
    the first file in the diff (its subject is its explanations); only on an empty diff do its differences join
    `unanchored_design`, each marked `explained_by` (the explanation ids), and an existing summary head keeps gating.
    A summary head moves (takes a successor, or retires) only on a **settled** run — no recorded state uncovered, and either no
    difference at all or the classification read for every difference with no line unparsed and no untrusted
    departure dropped (the envelope's `departures_dropped`) ([`design-check.md`](design-check.md) "What the threads
    do"); on
    any other run every summary head stays as it is. A summary head at this target with the same hash matches; a
    `changes-requested` one keeps gating and no new summary posts; the first `unreviewed` or `accepted`
    one with another hash takes a successor through `supersedes`, which replaces it (§4); every other summary head at
    this target, and every one bar a `changes-requested` one when no difference is explained, is `retired`
    `summary-emptied`.

  A differing state with no site line, or a site outside the diff, is listed in `unanchored_design`
  (`[{state, difference}]`, plus `explained_by` on an explained difference the summary could not anchor), never dropped; a recorded state the verdict does not cover is listed in
  `uncovered_design` (every one when the verdict is unread, the `DESIGN_VERDICT_UNREAD` notice). **Idempotence:** a
  design flag matches a chain head carrying a `design:` key with the same state **and** the same `target`; the key's
  path never decides it, since the comparer may name another file on a later run. A live match posts nothing; a
  superseded one, its file still in the diff, rides that head's successor, which keeps the head's `target`; a
  superseded one whose file left the diff is named in `supersedes` by the fresh thread the flag posts at its site. A
  flag at a new target posts a fresh thread, and a head stamped with the old target is never matched or retired by
  it: it gates by its own state until it clears (§4). **Retirement:** a single-state chain head or a design group
  whose `target` is this run's, whose every state is clear (the verdict reports it `match`, or `differs` with every
  difference explained), and which reads `unreviewed`, `accepted` or `superseded`, is `retired` with the reason
  `design-matched` when every state matches, else `design-explained` (#241), and gets no successor; a group whose
  re-cut keeps no member retires `design-explained`; a `changes-requested` one keeps gating until the resolver
  replies. With no readable verdict, or a state the verdict does not cover, nothing retires, and a superseded head
  gets its generic successor (fail closed) — a design head whose file left the diff takes none and keeps gating. The
  design block re-cuts a design group and the summary at its own target; a superseded design group it does not take
  (no readable comparison, or one stamped with another target) gets the generic successor, keeping its keys, group
  and target, and a summary is never superseded (its hunk check never runs). The staged states
  must stand for the target (R1.10): `design_record.py stage` pins its capture read to the staged record and reports
  that record's `fingerprint`, and a `--design-states` whose `fingerprint` is not `--design-target`, or has none, is
  the `DESIGN_TARGET_MISMATCH` notice and reads as an unread verdict — no design thread posts or retires, and every
  recorded state is in `uncovered_design`. `pause
  --design-only` is the resolver's final-pass design review: it gathers design flags alone, gives only design heads
  a successor and re-cuts no batch or sensitive group — design groups and the summary re-cut as on any run (#241) —
  and needs no `--assess` (the final pass runs no shipped-diff `assess`); with none of the design inputs (a hold) it
  gathers nothing and posts a body-only review naming the hold.
  That review is a phase review, phase-stamped like any, with no Review card. Each `new` entry carries `target` (a
  design thread's, `null` on any other), `summary` (a design summary's hash, `null` on any other) and `design`
  (`{state, states, difference, differences}` on a design thread or group, `differences` its unexplained ones as
  `[{id, state, aspect, text}]`; `{explanations, covers}` on a summary, `covers` the explained differences with the ids
  covering each as `by`; `null` on any other); a design root's closing line is the `design` one, a summary's the
  `design-summary` one (`CLOSINGS`). With `--design-build` (#237, step 2's
  directory, going with the other three inputs) and a verdict it read, every design thread in the spec stamped with
  this run's target, fresh or successor, also carries `captures` at its fallback values (a successor keeping an older
  target carries none; a group carries its first member's, a summary none). The upload step
  ([`design-check.md`](design-check.md) step 6: `captures`, `gh_persist.py comment … --attach`, `apply-captures`)
  turns them into attachment URLs before `review-post`.
- **Site lines.** One site per input: a second `--design-sites` line for one state is `rejected` `duplicate-state`,
  and a second `--security-sites` line for one `SEC-<n>` `duplicate-finding`; the first line stands (#206).
- **Retirements are durable** (#206, R1.11). Every reason above (`design-matched`, `design-explained`,
  `summary-emptied`, `batch-emptied`, `group-emptied`, `path-left-diff`) lists the head in `retired`, and the spec carries their `F` ids as `retires`,
  which `review-post` stamps on the review (§2) so the next read sets `retired` (§4). A run whose only change is a
  retirement still writes the spec and posts its review. A thread a trusted stamp retired is never a chain head:
  every matching path below, and every successor, skips it.
- **Existing threads are never re-covered.** A thread without the `group` field is never a group, so an old per-file
  `sensitive:` head keeps matching its file (Idempotence) and keeps gating by its state, and a superseded one gets
  the one-file successor below. An old per-file `out-of-plan:` head likewise matches its file, so the file never
  rides another thread.
- **Batch membership.** Resolving the batch accepts every member. A comment naming members asks to split them
  out. The evaluator reads split requests from **every** trusted human comment on a batch chain head (its
  `comments` in `threads_path`), never from `reply_reason` alone, which resets once the resolver replies; a later
  comment withdrawing a split cancels it. A marked comment is never a split request, the operator's decision
  reply (§2) included: a `changes` decision's notes never split a member out (#169). It writes one `F<m> <path>` line per member to split (`flags
  --splits`; a line naming no batch chain head, or no member of it, is `rejected` as `not-a-member` and moves
  nothing), and the split file gets its own thread. **One exception:** while a head is `changes-requested` and
  its latest trusted human comment asks for more than a split, or its standing decision (§4) is `changes`, it
  writes no line for that head this run — the
  resolver answers the change and replies, and the next run writes the split from the history; re-cutting now
  would replace the batch and let that request stop gating. Each batch chain head has a **target set**: its
  members, minus each member that **leaves**, plus, on the first eligible head in `F` order, every routine file
  no batch carries. A member leaves only when a split line names it, when it takes its own out-of-plan thread
  this run (reclassified consequential, omitted or unparsed by the verdict, carrying a `sensitive`, `security`
  or `judgment` signal, or no readable verdict), or when its path, followed through a rename, left the gated
  diff. A member merely no longer out of plan — now planned, now exempt, or a run with no plan — stays: it
  still waits on a person's acknowledgement, so an absent signal never empties a batch. An `unreviewed` batch
  and a `changes-requested` one a split line names get a successor stamped `supersedes F<m>` carrying exactly
  the target set when it differs from the members; a `superseded` one always gets one (re-anchored on another
  member if its anchor left the diff); an empty target set `retires` it (`batch-emptied`: every member split
  out, took its own thread, or left the diff). An `accepted` batch, or a `changes-requested` one no split line
  names, is never re-cut — that would discard a person's acceptance or answer — so a newly routine file never
  joins it, and a member that leaves it gets its own thread now. On an accepted batch the stale key holds no
  member's acknowledgement, though the member still feeds the batch's hunk check (§6): a later change to it
  supersedes the batch, whose successor drops the key. A `changes-requested` one still gates by its state until
  the resolver replies, and a later re-cut drops the key. A split request posted on a batch a successor names
  is not applied there (splits are read on chain heads): the resolver's reply points the person to the chain
  head. A routine file whose own `out-of-plan:` chain head exists stays with that head. Members the leave
  rule keeps with no `routine` verdict this run carry `kind: null` in `members`.
- **Highlights** (#257). A highlighted phase — one the plan marks `checkpoint: highlight · <category>` (a legacy
  `pause`, or no key, reads the same), or one a warning sign or a raise turned into a highlight — asks a person to
  look at its code through one **highlight thread**, keyed `highlight:<N>`. Its sites come from `--highlights`, on
  `flags` and on `pause`: a file of lines, one per site, `<N> <path>:<line>[-<line>] — <what to look at>`
  (`review_threads._HIGHLIGHT_RE`). The phase's first line that anchors (above) anchors its thread; every anchored
  line's text reaches the payload's `highlights` entry (`{phase, f, path, subject, start_line, line, supersedes,
  fallback, texts}`), so the thread body can name each place. A line that does not parse is `rejected` `bad-line`,
  one whose path is not in the diff `not-in-diff`. On `pause` (the resolver), a line naming another phase or a path
  outside the phase's shipped diff (the `--assess` payload's `changed_paths`) is `rejected` `not-in-phase`; and when
  `--highlights` is given and no line for the phase anchors, the highlight anchors on the whole file of the first
  path, sorted, of the shipped diff that is in the PR's diff with new-side lines, else the first in the diff at all
  (`fallback: true`), so a highlighted phase posts its highlight thread whenever its shipped diff reads — a script
  guarantee, never a prompt's; when no path is left to fall back on (an empty or unread `changed_paths`) and no live
  head carries the key, the payload's `HIGHLIGHT_UNPOSTED` notice says the phase posts no highlight. Without `--highlights` a phase review posts no highlight,
  and `--design-only` never does. On `flags` (the evaluator's backstop, `facts.highlights`) a line may name any
  phase and nothing falls back: a rejected line is fixed and the call re-run, never dropped. A highlight matches as a
  security key does (Idempotence): any live chain head carrying the same `highlight:<N>` matches wherever it is
  anchored, so a re-run posts nothing; a superseded head matches only on its own file and takes its successor (a
  site on another file then posts its own thread beside that successor, as a security key's does). It uses the ordinary hunk check (§6): an `accepted` highlight whose code a
  later phase rewrites is superseded and its successor gates again. It is never hunk-grouped with another flag,
  adds no signal to a file's sensitive grouping, is exempt from the cap as design threads are, and closes on the
  `general` line (§2). Every `highlight:<N>` spec entry carries its own `phase`, `<N>` (§10), so the root is stamped
  with the phase it highlights whoever posts it (§2).
- **Cap.** At most `THREAD_CAP` (8) new threads per review. Over the cap, a file with several threads
  collapses them into one file thread (never the batch or a sensitive group, each one candidate, #181). If that is
  still over, threads are kept in priority order security > sensitive > judgment > out-of-plan > routine > plan (a
  group ranks `sensitive`); the rest are `overflow`, listed in the review body, a new batch past the cap as one
  `{key: routine, paths}` entry, a new group as one `{key: sensitive, pattern, paths}` entry, a rider beside its
  subject's as `{key, path, subject}`, and a security flag among them joins `unanchored_security`.
- **Idempotence.** A flag matches a **chain head** — a trusted pipeline thread no successor names
  (`superseded_by: null`) and no trusted review stamp retired (`retired: null`, §4), carrying a key of the same kind and path (the same `SEC-<n>` for security, the same `highlight:<N>` for a highlight, #257; a `routine`
  flag also matches an `out-of-plan:` key on its path, and a batch or group head only through its target set). A file
  signal matches on that alone, since it names a file, not a site; a site
  matches when it lies inside the head's range mapped to the gated head, a file head matching any site, and
  a head whose range cannot be mapped matching on kind and path, so nothing posts twice. Any matched head
  not `superseded` → nothing posts. Every matched head `superseded` → the flag rides that head's successor.
- **Successors.** Every gating chain head that is `superseded` gets exactly one fresh thread, whatever fires
  now — a human-rooted one included. It takes a new `F<next>`, is stamped `supersedes F<m>` (or the human
  root's URL), carries the predecessor's keys plus any flag riding it (none for a human root), and anchors at
  the predecessor's range mapped to the gated head, falling back to the whole file when the mapped range
  leaves every hunk, cannot be mapped, or numbers the base side (a human `LEFT` comment). When the
  predecessor's path is no longer in the gated diff there is nothing to anchor: a security head's `SEC-<n>`
  joins `unanchored_security`, and every such head is `retired` (it stops gating: no successor can replace
  it) — except a design head, which is never retired `path-left-diff`: it keeps gating until a comparison at its
  target retires it `design-matched` or `design-explained` (#241), or a fresh design thread for its state at its target names it in
  `supersedes` (§7). An accept does not clear it: an `accepted` design thread clears only while its anchored hunk is
  unchanged (§4, #270), and a file gone from the diff has moved its hunk, so it reads `superseded`. A head on a renamed file is followed to its new name. Successors are exempt
  from the cap: they exist to unblock the gate. A batch or group head never takes this generic successor: its
  successor carries its target set, never its raw keys (Batch membership, Sensitive groups); nor does a design group
  the design block re-cuts at this run's target, nor a design summary, which is never superseded (#241) — a superseded
  design group it does not take does take it, keeping its group and target.

`review_threads.py flags` computes all of this (`narrow`, the exemptions alone); the evaluator's S4.6 runs it
(`skills/evaluator/references/review-threads.md`). `review_threads.py pause` (#170) runs the same over a pause's
signals bar the out-of-plan one (#218), after reading the threads itself at the pushed head (the resolver's prep read them before the push),
and always writes the spec, carrying `phase`, when the read and the diff succeed; a failed read writes none
(`REVIEW_THREADS_UNAVAILABLE`), since every flag would look new and reuse a live `F` id. Its payload's `waiting` is
the count `/ctrl-freaq:review --phase <N>` will walk once the spec posts: the phase's waiting threads, less those a new
thread supersedes or the run retires, plus every new entry whose **effective phase** is `<N>` — its own `phase` (a
highlight's, #257), else the spec's — so a highlight of an earlier phase this run re-cut is walked under that earlier
phase, never this one. `recut_highlights` (#257) lists those earlier phases, ascending: an accepted highlight whose
code this phase moved gates again, and the phase-end announcement names each as a re-review.

`review_threads.phase_changes(threads, shipped_phases)` (#257) is the read the resolver's changes round starts from,
composed by `prep_resolver.py` as `facts.phase_changes` (Facts): one entry per shipped phase (a checked main
`## Phase tracker` row) that has a pipeline thread stamped with that phase in `changes-requested`, neither `replaced`
nor `retired`, ascending, each `{phase, threads: [{f, url, path}]}`. A highlight thread is one of these, and so is
any other thread that phase's review posted. It reads state and writes nothing.

## 8. `## Out-of-plan changes`

A resolver-written PR-body section, read by a script (`parse.scan_out_of_plan`). It has one line per file
`blast_radius.py` reported as out of plan, saying why the change departs from the plan:

```
## Out-of-plan changes
- `scripts/importer.py` — the retry needed a shared backoff helper the plan's file list did not name
```

The section is kept across phases, keyed by path. The evaluator quotes the reason in that file's thread, but only
when `facts.out_of_plan.reasons_trusted` holds: it is body text, trusted on the #144 terms (a PR this account opened,
or one whose author's association is trusted), since the thread is posted under this account. The resolver's
`facts.out_of_plan.reasons_trusted` reads no association: it holds on this account's own PR, as
`facts.polish.dispositions_trusted` does, and is `false` with no PR read; a fresh first phase's pause passes
`true`, since that session's own `create-pr` opened the PR (#170).
`## Plan override` keeps its own meaning: the PR proceeded without a plan.

## 9. Thread-cited security dismissal

A security thread's root carries the finding's claim on its own line, `Claim: <claim>`, verbatim from the record
(`flags` reports it as each new thread's `claims`); the reader reports it as the thread's `claim`. The operator
dismisses by replying `dismiss: <reason>` and resolving. When every gating thread is `accepted`, that reply
(`dismiss_reason`: by the viewer or a resolution-grade author, §5 — a trusted author who could not resolve the
thread cannot dismiss through it either, SEC-4) on a security finding's own thread — a pipeline thread whose flags carry
`security:SEC-<n>` — becomes that entry's dismissal in the `## Security review` record, its reason the text after
`dismiss:` (`review_threads.dismissal_reason`). The line cites the thread:

```
- SEC-<n> · dismissed — <claim> — <anchor> — operator: <reason> · thread: <root comment url>
```

The reason is normalised to one line (`review_threads.reason_line`). Later runs re-read the reason from the
cited thread, not from the body, so an edited body line counts only while the thread still says it. It counts
only when the reply leads `dismiss:`, the thread's `claim` equals the entry's claim (SEC-1) and the entry's anchor
path is the thread's path (SEC-5: a rename after the dismissal un-confirms it, and the operator is asked again):
any other trusted
reply — a fix request included — is never a dismissal, whatever a body line later cites it as, and a body line
rewritten to describe another finding cannot borrow the thread. A security thread accepted with no `dismiss:`
reply — resolved, or by the viewer's `accept` decision reply (§4) — leaves its entry `open`, and the evaluator
asks for the reason on its `Security` card
(`skills/_shared/security-review.md`).

The second way to dismiss on the thread (#169) is the viewer's **`dismiss` decision reply** (§2), recorded
when the operator dismisses the finding on a consent card in a chat session. While it stands (§4) the thread
is `accepted` with no resolution, and its `dismiss_reason` is the reason after `dismiss:`. Everything else
above holds unchanged: it counts only on the finding's own thread (claim and anchor path), it is re-read from
the thread on every run, and it is recorded with the same line. `review-reply` refuses a `dismiss` decision
on a thread whose root stamp carries no `security:` key, the root read as the reader reads it (`refused:
not-security`, §10).

## 10. The two write ops

Both live in `scripts/gh_persist.py`. Each stamps every body itself into `<body>.stamped.md`, size-gates it
before the first `gh` call, reports its hash in the receipt, and passes it as `-F body=@<stamped path>`.

- `review-post <owner/repo> <pr> <spec.json> [--dry-run]` posts one `COMMENT` review carrying every thread
  in the spec. The spec is `{head, phase?, retires?, review_body, threads: [{f, path, subject, start_line, line, flags,
  supersedes, group, advisory, target, summary?, link_paths, captures?, body}]}` (`group` and `advisory` the §2 fields, #181; `target` (#206) a
  design thread's 12-hex record fingerprint, refused on a thread with no `design:` key and not a design summary, §2;
  `summary` (#241), optional, a design summary's 12-hex hash, refused on any thread whose keys are not all
  `design-departure:` or that carries no `target`, §2; `link_paths`, optional,
  the head-name files a `file` root covers, the first 20 linked, §2 "Thread template"; `captures` (#237),
  optional, a design thread's `{state, record: {kind, ref}, build: {kind, ref}, caption}`, stamped as the root's
  captures line and table (§2). `review-post` refuses it as a usage error before any `gh` call on a thread with no
  `design:` key, a `state` that is not its key's, an unknown kind, a thread body holding a captures line (on any
  thread), or a ref the line cannot carry: a `url` must be a
  durable attachment, `review_threads.is_attachment_url` — `github.com/user-attachments/…` or the public
  `user-images.githubusercontent.com` host, within `design_record.allowed_capture_url`, never a signed
  `private-user-images` URL or another `github.com` page, and holding no whitespace, `(`, `)`, `<`, `>` or `|`. The
  upload step writes only such URLs into a spec, so an upload outcome never makes the op refuse one. A spec without it stamps a byte-identical root.) `phase` (#170), a positive integer, is a resolver phase review's: the op stamps it on
  the review and on every root, and the receipt reports it (`null` without). A thread entry's own `phase` (#257), a
  positive integer validated the same way, is stamped on that root in place of the spec's: `flags` and `pause` write
  it on every `highlight:<N>` entry, `<N>`, and on no other, so every other spec is byte-identical. `retires` (#206), a non-empty list of
  `F<n>` ids, goes on the review stamp only (§2), sorted and de-duplicated, and the receipt reports it (`[]`
  without). `threads` may be empty only with `phase` or `retires` — every phase review posts its review, so its anchorless
  triggers reach the PR, and a run that retired a thread posts the stamp that records it — and an empty list
  without either, a `phase` that is not a positive integer, or a `retires` entry that is not `F<n>`, is a usage
  error before any `gh` call, so the evaluator's rule — post only when a thread is new or a retirement is to be stamped — holds. `review_body` and each thread's `body` are **paths** to the text the model wrote.
  `subject` is `line` (`start_line`..`line`) or `file`. Each entry names its own body file, since each is
  stamped beside it; a spec naming one file twice, a missing or wrong-type field, or a value the stamp
  cannot carry is a usage error, with nothing written. Each root is stamped to the thread template (§2), its
  file link built from the op's own `<owner/repo>` and `<pr>`, so stamping reads nothing. The review is created pending at `head`, each
  thread is added to it (a line range on the diff's right side, or the whole file), then it is submitted.
  If this account already has a pending review on the PR, review-post checks it first. One whose body
  carries the review stamp and whose every comment carries a thread-root stamp is the pipeline's own,
  stranded by a failed run, and is deleted. Any other is the operator's: their draft, or a stranded
  review they added line comments to in GitHub's UI (those go into the pending review). The op then
  exits 1 with stderr `REVIEW_PENDING_CONFLICT:` and touches nothing; the operator submits or discards
  it and re-runs. A submit that exits non-zero is read back: a review no longer pending landed, and is
  reported `ok`.
- `review-reply <owner/repo> <pr> --thread <node-id> --head <pushed sha> [--f <n>] <body>
  [--decision accept|changes|dismiss] [--dry-run]` replies in one thread. `--thread` is the thread's `id` from
  `facts.review_threads.threads`. It reads the thread first and refuses a resolved one, one on another PR, or a
  node that is not a thread: `ok` with `posted: false` and `refused: resolved | other-pr | not-a-thread`
  (`decided | not-security` below), nothing written — a human may
  resolve an addressed thread between the caller's read and its reply, and the caller skips it. Any
  resolved thread is refused, an untrusted resolution included; the operator unresolves that one by hand.
  `--decision accept|changes|dismiss` (#169) makes it a decision reply (§2): the op opens the reply text
  with `<decision>: ` (unless the caller's file already does) and writes the decision into the stamp, and the
  caller's file is the acknowledgement
  (`accept`), the notes (`changes`) or the reason (`dismiss`), required and size-gated like any reply. Two
  more refusals follow `resolved`, on the same `ok` / `posted: false` terms. A plain reply (no `--decision`)
  in a thread whose standing decision (§4) is an `accept` or `dismiss` is refused `decided`, and a decision
  reply never is, since it is the operator's own later word and re-bases the thread on the code they just
  reviewed. A `dismiss` decision on a thread whose root stamp carries no `security:` key is refused
  `not-security`; a root stamp counts only as §5 has `read_threads` count it — this account's, or a
  resolution-grade author's (one permission lookup; a failed one refuses) — so the op and the reader agree
  on which threads are security findings. The receipt reports `decision` (`null` on a plain reply). **A caller passes `--decision`
  only to record the answer the operator gave on a consent card in that same session.** The op cannot tell a
  card answer from a model's choice, so this rule is what the trust trade in §5 rests on: the resolver's
  fix-round replies, and every other pipeline reply, never pass it. `--head` must be the commit the operator
  reviewed, since it becomes the reference commit (§6); the op cannot check it.

## 11. Never resolve

The pipeline never resolves or unresolves a review thread, by any route. That is what lets a reader count
this account's resolution as a human's (§5): if the pipeline could resolve a thread, a resolution would
prove nothing. No op in `gh_persist.py` offers it. `tests/test_review_threads_contract.py`
(validator 8) fails on the mutation's name anywhere under `skills/` or `scripts/`, in prose and code alike.
So describe the rule in words. The GraphQL names live only under `tests/`.

## 12. Decided deviations

A resolver-written PR-body section, read by a script (`parse.scan_decided_deviations`), #181. A plan deviation the
operator already decided on a card during the resolver run should not come back to them as a `plan:<path>` thread
(§7) asking the same question, and before this section the answer reached only the resolver's session summary,
which the evaluator never sees. One line per deviation:

```
## Decided deviations
- `src/importer.py` — retries on 429 as well as 503 — operator: keep both; the API returns 429 under load
```

- **Grammar.** The path is the backticked span before the first ` — `; the answer is the text after the **last**
  ` — operator: `, so a deviation that itself holds ` — ` still splits once. A line that does not parse is
  `unparsed`, never an entry.
- **Writer.** The resolver, for every operator answer on a card this run — a `Settled item` or `Decision` card in a
  fix round, finalisation's `Decision` card — that makes the build depart from the plan at a code site in the PR
  diff by a finer deviation, one that leaves every locked decision true. A reversal of a locked decision is never
  recorded here: the evaluator's S4 item 5 soft-rejects an undisclosed reversal whatever this section says. The
  section is kept across phases, keyed by path plus deviation text, as §8's is keyed by path; a repeated key
  replaces its line in place, since the scanner keeps a key's first line.
- **Evaluator.** `facts.decided_deviations` is `{present, entries: [{path, deviation, answer}], unparsed, trusted}`.
  Matching a proposed deviation to an entry is the evaluator's judgment at S4 item 5. A matched deviation is left
  out of `plan-threads.txt` and listed in the review's body when a review posts (and in the PR summary either
  way), only when `trusted` holds. `trusted` is §8's
  `reasons_trusted` value, on the same #144 terms: it is body text, and planted text would suppress a thread. A
  parsed entry is itself a trigger of the one association read, so a trusted author's PR whose only body
  record is this section still reads trusted. Untrusted, every deviation the check proposes gets its thread.
- **Phase review.** The resolver leaves out of its phase review's `plan-threads.txt` (#170; a review pause until
  #257) any deviation the PR body's `## Decided deviations` already records, or the operator decided on a card this
  session, and lists it in the phase review's body. The review runs on this account's own PR, so no trust read applies.

Script-filtering `plan-threads.txt` by path was rejected: one file can carry a decided and an undecided deviation.

## Facts

`facts.review_threads` (both preps; the review tool's prep reads it the same way, at the PR head, and reports its
selection of it as `items`): `{present: false}` when no PR is read — the evaluator on a PR that is
not open, the resolver with no continued PR or integration PR, and on its `--refresh` — else

```
{present, available, viewer, head, threads_path, threads: [{id, url, f, o, origin, state, pending_reply, path,
 subject, range, reference_sha, flags, supersedes, group, advisory, target, summary, phase, superseded_by, replaced,
 retired, reply_reason, dismiss_reason, claim, design}],
 counts,
 untrusted: {comments, threads, resolutions}, conversation_path, next_f, truncated}
```

- `head` is the commit the threads were judged at (§6).
- `origin` is `pipeline` or `operator`. `superseded_by` is the `F<n>` of the trusted pipeline thread whose
  stamp names this one (every thread carrying that `F` id, should one id name two); a thread with
  `superseded_by: null` is a **chain head**. `replaced` says whether that successor replaced it (§4): the field
  every gate reads; `false` on every thread no successor names. `retired` is `{review, head}` when a trusted review
  stamp's ` · retires` names the thread and no trusted human comment or decision reply on it is newer (§4, #206),
  else `null`; a gate reads it beside `replaced`, and a `retired` thread waits on no one. A marked review's
  conversation entry carries its `retires` list.
- `group` (`sensitive`, `design` (#241) or `null`) and `advisory` (a bool) are the root stamp's fields (§2, #181),
  read only on a trusted pipeline root whose keys carry them; `null` / `false` on every other thread. A gate reads `advisory` (§4).
- `phase` is the phase review that posted the thread, from its trusted root stamp (§2, #170), or, on a
  `highlight:<N>` thread, `<N>`, whoever posted it (#257); `null` on any other evaluator thread and an operator one.
- `target` is a design thread's record fingerprint, from its trusted root stamp (§2, #206), a design summary's
  included; `null` on every other thread. `summary` is a design summary's 12-hex hash (§2, #241), from a trusted root
  whose every key is `design-departure:` and which carries a `target`; `null` on every other thread, and it is what
  exempts the thread from the hunk check (§6). `design` is `{target, summary}` on a design thread (a design
  group and a design summary included) and `null` on every other, `summary` true only on a design summary, set by
  `review_threads.design_clearance` from the threads alone in every prep that reads them (§4, #206, #241). It carries
  no `adopted` since #270: an `accepted` design thread clears by its state, whatever record the plan now cites.
- `claim` is a pipeline thread root's `Claim:` line, normalised; `null` when it has none and on an operator
  thread (§9).
- `reply_reason` is the latest trusted human comment after the pipeline's last counted marked comment (on an
  operator thread with no reply, its root), normalised to one line; `null` when the pipeline answered last.
  A comment the pipeline has since answered is not the human's last word, so it never reads as a reply. On a
  standing decision (§4) it is instead a `changes` decision's notes, the text after `changes:`, and `null` on
  an `accept` or `dismiss`.
- `dismiss_reason` is the text after `dismiss:` in that same comment, normalised, only when its author is the
  viewer or holds a resolution-grade permission (§5, SEC-4); `null` otherwise. On a standing `dismiss` decision
  it is that reply's reason instead. Only it can dismiss (§9).
- Comments of this account's own unsubmitted (`PENDING`) review are skipped, and so is that review in the
  conversation: no one else can see them, so a review a failed `review-post` left pending never gates.
- `counts` counts every state over the listed threads.
- `threads_path` holds each listed thread with its trusted comments, each `{author, body, createdAt, url, marked,
  decision}`: `decision` is the viewer's decision reply's value (§2), `null` on every other comment. `conversation_path` holds the PR's
  trusted top-level comments and review bodies, each `{kind, author, body, createdAt, url, marked, phase, state}`;
  a review body is `marked` on a review stamp by the viewer or a resolution-grade author (§2, §5), and `phase` is
  a marked review's phase (`null` otherwise, #170). A verdict record ([`verdict-record.md`](verdict-record.md)) is
  left out and counted nowhere, so the PR summary it quotes never reads as a person's request (#287).
- `flags`' `new[]` entries (not a fact, the subcommand's payload) each carry `group`, `pattern`, `advisory` and
  `riders` (`[{path, subject, reason}]`, `reason` only when trusted, `[]` when none), as §7 defines them (#181), and
  `target` / `design` (#206) and `summary` (#241), and a `highlight:<N>` entry its own `phase` (#257); its payload
  also reports `unanchored_design` and `uncovered_design` (§7), and `highlights` (§7 "Highlights", #257).
- `facts.phase_changes` (the resolver's prep, #257) is `review_threads.phase_changes` over these threads and the PR's
  checked main tracker rows (§7): `[]` with no PR read, and `[]` with a `PHASE_CHANGES_UNREAD` notice on a failed
  read, which says nothing about whether a change was asked for.
- `facts.decided_deviations` (the evaluator's prep) is §12's record and its trust value; it is separate from
  `facts.review_threads`.
- A failed or partial read is `available: false` with `REVIEW_THREADS_UNAVAILABLE`, and no gate may approve
  on it. More data than one read carries is `truncated: true` with `REVIEW_THREADS_TRUNCATED`. These are
  notices, never a decision code.
