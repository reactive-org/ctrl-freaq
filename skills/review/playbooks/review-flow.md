# Review flow

The one flow: prep (the router's §1) → each item, in `items` order → the closing re-read → the plain
summary. The thread states, the decision reply and its refusals are
[`../../_shared/review-threads.md`](../../_shared/review-threads.md)'s (§2, §4, §9, §10); this playbook
renders them. `<N>` is `facts.issue.number`, `<PR>` is `facts.pr.number`, `<head>` is `facts.review.head`.

## 1. Before the first item

- `facts.pr` is `null` → say the branch carries no open PR, and stop: there are no threads to review.
- `facts.review.available` is false → say the threads could not be read (quote the
  `REVIEW_THREADS_UNAVAILABLE` notice), and stop.
- `facts.items` is empty → in phase mode first print each `facts.pause.reviews` body, verbatim, under the heading
  `Phase review — phase <P>` — the phase review's anchorless triggers, context that asks for no decision and gets no
  card — so a phase review that posted only its body still shows it. Then say nothing waits on a person, give `left_out` by why (the summary's last
  bullet, §4), end with §4's phase-mode lines in phase mode (the opening read deciding, as §4's fallback), and stop.

Otherwise open with the **orientation**, one or two paragraphs in the router's voice ("Voice"): what is being
reviewed and why — the issue (`[#<N> <title>](<facts.issue.url>)`), the PR (`[#<PR>](<facts.pr.url>)`) and its
[Files view](<facts.pr.files_url>), `<head>` (7 characters), the phase in phase mode, how many items wait and of which
kinds, and which deserve the most attention (a security finding or design difference first; the gating items ahead of
an advisory batch, which holds no approval). Every notice follows (`REVIEW_THREADS_TRUNCATED`,
`REVIEW_EXCERPTS_UNAVAILABLE`, `THREAD_PERMISSION_UNAVAILABLE`, `MARKER_UNTRUSTED`, `PAUSE_REVIEW_NOT_FOUND`,
`REVIEW_CAPTURE_UNSTAGED`, `REVIEW_COMPARE_PAGE_UNWRITTEN` — every design item then takes its own `Thread` card), since each qualifies what follows. In **phase mode**
(`facts.phase` set) the phase review's bodies come next, each verbatim under the heading `Phase review — phase <P>`:
context that asks for no decision and gets no card. A resolver may still be building beside this session (#257): its later pushes change nothing this review records or what prep staged, all judged at `<head>`, but discussion reads the shared checkout (§2 step 5), which may already hold the resolver's later work: when an answer turns on code the PR head may not carry, say so. Then the **agenda**,
one line per item, `<seq>. <key> · <title> — <its kind>`, the title the item's `title` (its `path` when `null`), the kind from its rank in plain words: a security finding · a design difference (the build shows a recorded state differently from the approved design) · a design summary (the departures from the approved design the build declared, or the plan or the operator agreed, to approve at once) · a review-level raise (a sensitive path, or the blast-radius judgment) · a plan deviation · a file the plan never named · a thread no pipeline flag names (your own, answered, or the pipeline's re-post of one) · the routine batch. The items whose `on_page` is true share one line instead, at the first one's place: `<keys> · the design findings — one page, one card`, `<keys>` their keys in `items` order (§2b).

## 2. Each item

In `items` order, one item at a time. Hold a tally for the summary: each item's answer, or its refusal. The first
item whose `on_page` is true runs §2b instead, for every on-page item at once; a later on-page item is already
answered there, so skip it. Every other item — a design item the page does not show included — takes steps 1–6.

1. **Heading:** `### <key> · <title>`, then the line `` `<path>` · <seq> of <of> ``; a `null` title makes it `### <key> · <path>`, then `<seq> of <of>`.
2. **The change and why it's flagged** — the poster's own words, printed as step 3's fence lays them out, so the walk and the
   thread read the same. `**Claim:**` prints on a security item only, from its `claim`. A part that is `null` (an older root, or a thread a person
   opened) you write in that part's form (`review-threads.md` §2), two or three sentences: **The change** from the diff and the root text; **Why it's flagged** from the item's flags and its
   root text, `root_text_path`, in plain words, and what the plan said (what the staged
   plan, `facts.plan.body_path`, says about this file or change — or that the plan names no change to this file, on an
   out-of-plan item, or that there is no plan when `facts.plan.present` is false). `**Since then:**` prints just on a thread the resolver has
   answered (your own thread, or a pipeline thread back to unreviewed after a change request): that answer and what it
   answered, from the thread's trusted `comments` in `review.threads_path`, matched by `id`. `**Your answer covers:**` prints just on the kinds this step names next, in your words. A routine batch's says that
   **Accept** accepts every member, and that **Changes required** is the operator's notes, a change request the resolver
   answers on the batch — never a split: every member the notes name stays in the batch (§7 "Batch membership"). An `advisory`
   batch comes last, this line saying it does not hold approval while it waits (a change request does, §4). A sensitive group's **Accept** accepts every file. A **design summary** item (`design.summary` true, #241; every key `design-departure:`) is read first: **The change** lists each explanation its `explanations` names (`D<n>` a departure the build declared, `U<n>` a plan's agreed deviation, `X<n>` a decided deviation) with its reason and the differences it covers, from its root text, and this line says **Accept** approves every departure listed at once and clears every difference it covers, while **Changes required** names the difference to fix instead, and **File as follow-up** posts an `accept` too, so it approves them all. A **design** item (a `design:` key, #206) names in **The change** the recorded state and the difference (`captures.caption` when set), its captures shown at step 4, and this line says: **Accept** approves the build as it is and clears the thread (#270) — the design record stays as approved — while **Changes required** asks the build session to fix the build to match the record. A **design group** (`group: design`, #241) is one design item for every state it names: **The change** lists each state with its differences, and **Accept** or **Changes required** answers them all at once, on the same terms. A design difference's line may also say that, when the build is right, **Changes required** with notes asking for a departure has the build session declare it, and the next check moves it to the summary. The options are a non-security item's, unchanged.
3. **The item**, formatted markdown, a line with nothing to say left out:

   ```markdown
   **Claim:** <the item's `claim`>

   **The change:** <the item's `change`, verbatim>

   **Why it's flagged:** <the item's `why_flagged`, verbatim>

   **Since then:** <the resolver's answer>

   **Your answer covers:** <what an answer means for this kind>

   **Decide:** <the item's `what_to_decide`, verbatim; when `null`, the one question this thread asks>

   **Impact:** <the item's `impact`, verbatim; when `null`, in the Impact form: "<affected party> — <what changes for it>", or "None outside the code — <what it touches>">

   **Checked:** <the item's `checked`, verbatim>

   **Not checked:** <the item's `not_checked`, verbatim>

   [Thread](<url>) · [Change](<link>)
   ```

   The verbatim parts are the poster's (`review-threads.md` §2 template), words and markdown kept, never shortened or
   reworded. A `null` `checked` or `not_checked` prints no line: never claim a check the poster did not record.
   Both links are prep's, never a URL the session builds: `url` is the thread's root comment, `link` its change in the
   Files view, line-anchored where the thread's lines are in the PR's diff. An item with `members` (a batch, a sensitive
   group, a file and its riding tests: one thread) gives one change link per member, `[<path>](<member link>)`, an
   `elided` member's too, in place of `[Change](<link>)`: `[Thread](<url>) · [<path>](<member link>) · …`. Its own
   `link` is its anchor member's, so printing it as well would link that file twice. A design summary item (#241) links its thread and its file-level `link`.
4. **The excerpt and the captures.** The excerpt prints with every item, after step 3's links and before the
   `Thread` card, without the operator asking — on the first ask and on every re-ask: a `kind: code` excerpt's file
   printed verbatim, as it stands, never inside a fence of its own (a wrapping fence turns its labels, links and inner
   fences into literal text). Prep rendered it (#277): per change a label naming the file and its lines, the code
   fenced in the file's language — the added code alone (unchanged lines between two additions stay in it,
   unmarked), **Before** and **After** blocks for changed code, a **Removed** block for removed code (likewise), a
   small edit as a diff — and a link to that change's diff in the Files view. A `kind: none` excerpt is one line
   naming its `reason` (`binary`, `no-hunk`: the PR leaves the file unchanged in its range, `unread`); a multi-file
   item shows each member in turn: a `kind: code` member's file verbatim (its labels name the file), a `kind: none`
   member its path then that line, an `elided` member its path only. Never paste a whole file. A design summary item (#241) has no excerpt: its subject is its explanations, not code. A design item prints its excerpt first, then its captures.
   **An off-page design item's captures** (#237; `on_page` false, so §2b did not take it), when its `captures` is not `null`, show with steps 1–3, after the item's excerpt and before the `Thread` card, whose options are a non-security item's: print each side's `link` (`record` the approved design's, `build` the build's) and name each side whose `staged_path` is `null` with its `error`. A `link` is a GitHub URL, or `null` for a `local` capture (named by its `ref`, a path on the machine that captured it) and a `none` one; a design item whose `captures` is `null` (a root posted before #237, or with no comparison) shows only what its root text gives.
5. **The `Thread` card** — a consent card that recommends nothing
   ([`../../_shared/asking-the-user.md`](../../_shared/asking-the-user.md) "Consent vs judgment"): the
   operator's own review is the decision. `header: "Thread"`; the question is the compact core, plain text, a blank line
   between lines:

   ```text
   <key> · <title, or path when null> · <seq> of <of>

   Decide: <step 3's Decide line, markdown markers stripped>
   ```

   It opens with the identity line `review · #<N> · thread <key>` in a coordinator-started session ("Relayed cards"),
   and has no clear/close-call line and no "more" line: its evidence prints before it
   ([`../../_shared/asking-the-user.md`](../../_shared/asking-the-user.md) "The review tool's walk cards — the one
   exception"). When step 4 printed at least one `kind: code` excerpt (the item's own, or any member's), whatever its
   fences, one line right after the `Decide:` line names it: `The change is shown above.` — the supporting block the
   card relies on (`asking-the-user.md` "The card's question", item 3). An item that printed no code (a design summary;
   a `kind: none` excerpt; a multi-file item whose members are all `kind: none` or `elided`) carries no such line. On a
   design item whose captures show (step 4), a further line names them: `The approved design and the build are shown
   above.` — after the `Decide:` line and the change line, the question's last line. Steps 1–4 print in the same
   message, before it, and every re-ask (after discussion) prints them again before the card. The options are fixed per item kind and listed in this order, which is order, not a recommendation:
   - **Not a security item** (`security: false`): **Accept** / **Changes required** / **File as follow-up**
     / **Skip for now**.
   - **A security item** (`security: true`): **Changes required** / **Dismiss** / **File as follow-up** /
     **Skip for now**. No **Accept**: an accept leaves the finding `open` (`review-threads.md` §9), and
     the evaluator would then ask for the dismissal reason on its own card.

   Each option's description says what it posts on this thread. An answer is a pick of one of the four.
   Text typed in Other is never mapped to a decision: any text, "more", "why" and "I don't understand"
   included, is discussion. Answer it from `facts.workspace.path`, the staged plan and the item's root text
   (`root_text_path`, quoted verbatim when the operator asks for the thread's own words) — the router's read-only
   invariant — then re-ask the same card, steps 1–4 printed again before it.
6. **The write**, at once, before the next item — so a review stopped part-way keeps what it recorded.
   Stage the text after the op's `<decision>: ` prefix to `<facts.scratch>/reply-<seq>-<key>.md`:

   | Answer | `--decision` | The staged text |
   |---|---|---|
   | **Accept** | `accept` | `Accepted in a chat review at <head, 7 characters>.` |
   | **Changes required** | `changes` | the operator's notes, verbatim |
   | **Dismiss** | `dismiss` | the operator's reason, verbatim |
   | **File as follow-up** | `accept`, or `dismiss` on a security item | `Filed as #<M>.` |
   | **Skip for now** | — | nothing: post nothing |

   For **Changes required** and **Dismiss**, ask in one line of prose for the notes or the reason, after the pick and before the post — in a coordinator-started session take them from the card's notes field instead, since a prose ask is not mirrored. An empty answer posts nothing and re-asks the card.

   For **File as follow-up**, file first, through
   [`../../_shared/follow-up-filing.md`](../../_shared/follow-up-filing.md) with a group of one — one
   `general-purpose` sub-agent. The item is the thread's root text, its flags and its excerpt's anchor,
   in your words; the type is your classification of the finding as `bug`, `incomplete-feature`, `feature` or `deferred-test`, never `revise-existing`, which edits another issue and files none; the parent reference is the PR's URL,
   issue #<N>, and the parent epic when the issue names one. The item ends with the one line `File a new issue only: if the drafter proposes revising an existing issue, approve nothing and return "error: would revise #<M>".` Only a returned URL leads to the reply. A result whose final type is `revise-existing` filed nothing and edited an issue anyway: report that issue in one line, post nothing, keep it for the summary, and re-ask the same card. An
   `error:` posts nothing: report it in one line and re-ask the same card. On a security item, `Filed as
   #<M>.` becomes the dismissal reason the evaluator records.

   Then post:

   ```bash
   ${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py review-reply <owner/repo> <PR> --thread "<item id>" \
     --head "<head>" [--f <item f>] --decision <accept|changes|dismiss> "<facts.scratch>/reply-<seq>-<key>.md"
   ```

   `--thread` is the item's `id`; pass `--f` only on an item with an `f`. `posted: false` with
   `refused: resolved | decided | not-security | other-pr | not-a-thread` is one line naming the refusal,
   counted as refused, never retried. A `needs_decision` envelope (`EMPTY_BODY_FILE`, `BODY_TOO_LONG`, `AUTH_REQUIRED`) posted nothing:
   take the router's decision card rule (its §1), fix what it names (the notes or reason empty or too long: ask
   the operator again for them, never trim them; the sign-in), and post the same answer again (a File as
   follow-up's same `Filed as #<M>.`, never a second filing). Left unanswered, the item is not recorded. A
   non-zero exit posted nothing: report its stderr line and count the item as not recorded. After a File as
   follow-up's filing, a refusal or an item not recorded leaves the issue filed and no thread naming it: count
   it as refused or not recorded with that issue's URL.

## 2a. Conventions

When an item is a design item (a `design:` key, a design group or a design summary) or any item of a `--phase` walk whose `<P>` is `facts.design.check_phase` — the build-check phase, where the operator reacts to the interface the build shows — and its discussion, its **Changes required** notes or text typed in Other state a **reusable UX convention** ([`../../_shared/follow-up-filing.md`](../../_shared/follow-up-filing.md) "UX conventions": worded to hold beyond this issue), raise the `Convention` card per that section after the item's write (§2 step 6) and before the next item — for §2b's findings, once, after all of §2b's posts, which counts as its one offer for the session — since a review stopped part-way would otherwise lose it (#257: the resolver's design-check Review card did this before it retired). Its question opens `review · #<N> · conventions` in a coordinator-started session; its brief names the target doc, the first `facts.ui_design` entry, or says the repo declares none. Never offer a convention twice in a session. On **File as follow-up**, file the approved conventions as one group (split at five) through that file's drafter proxy, the parent reference the PR's URL, issue #<N> and its epic when it names one, each item saying where it was said (`phase <P> review`, or `PR review` outside phase mode); report each URL in one line and keep it for the summary. On **Don't file**, one line. A filing error is one line. The doc edit lands only through the follow-up's own PR: this session edits nothing.

## 2b. The design findings

Run once, at the first item whose `on_page` is true (#270), for every on-page item — each design difference, design group and design summary `design_page.ids` lists, in `items` order; §2 steps 1–6 do not run for them. Never post this step's answer on an item whose `on_page` is false. `<state-id>` is an item's `captures.state`, else the state of its first `design:` flag.

1. **Open the page** once: `file://<design_page.path>` with the host's browser pane tool when the session has one (in the Claude desktop app, its built-in browser's `preview_start` with that `url`), then print the path with one line saying to open it in their own browser to use **Flip** and **Overlay**: a pane may show a local file outside the project folder as a static snapshot, with no working controls, and one that runs it may not load its sibling images (the Claude desktop app's built-in browser does both, checked 2026-12-03 on #270); with no such tool, or when the call fails or is refused, print the path and go on — an unopened page never stops the walk.
2. **The brief** ([`../../_shared/asking-the-user.md`](../../_shared/asking-the-user.md) "The brief"), with no trade-off or clear/close-call line: how many findings the page shows, then one line per on-page item, `<key> · <state-id> — <its kind>` and its `[Thread](<url>)`, so the operator can name findings by key.
3. **The `Design page` card** — a consent card that recommends nothing: `header: "Design page"`, options **Build approved** / **Changes required** in that order with no suffix, and no "more" line: the page is its evidence ("The review tool's walk cards — the one exception"). The question is the compact core, opened by the identity line `review · #<N> · design` in a coordinator-started session; its last line reads `The design findings page is at <path>.` when step 1 did not open it:

   ```text
   Decide: whether the build is right for every design finding on the page

   The design findings page is open in the browser pane.
   ```

   Text typed in Other is discussion, answered as §2 step 5 answers it — from `facts.workspace.path`, the staged plan and the on-page items' root text; then re-ask the card, the brief printed again.
4. **Build approved** posts `--decision accept` on each on-page thread, in `items` order, with §2 step 6's command: `--thread` its `id`, `--f` its `f` when it has one, `--head "<head>"`, and `design_page.approve_reply_path` as the body file — prep's staged approval, which the session never rewrites.
5. **Changes required** first takes the notes: one line of prose asking for them and inviting the keys (`F<n>`) they concern — in a coordinator-started session, the card's notes field instead. Empty notes post nothing and re-ask the `Design page` card. Stage them verbatim to `<facts.scratch>/reply-design-changes.md`. With one on-page finding the notes cover it, and no pick card is asked. With two or more, **`Notes cover` cards** ask which findings the notes cover: consent cards that recommend nothing, with no "more" line, `header: "Notes cover"`, `multiSelect: true`; the on-page findings in `items` order cut into `ceil(n/4)` cards whose sizes differ by at most one, larger first (5 → 3 + 2, 6 → 3 + 3, 9 → 3 + 3 + 3), so every card has two to four options; each option labelled `<key> · <state-id>` (a design group: its first state and `+<k>` for the others; a design summary: `<key> · summary`); each question `Decide: which findings the notes cover — <i> of <n>` (`<n>` the number of cards), opened by `review · #<N> · design` in a coordinator-started session, their one brief quoting the staged notes. A card answered with no pick covers none of its findings. Text typed in Other on a pick card is discussion, and that pick card is re-asked. When every pick card comes back empty, post nothing and re-ask the `Design page` card. Otherwise post, in `items` order with step 4's arguments, `--decision changes` with the notes file on each picked thread, and the approval (`--decision accept`, `design_page.approve_reply_path`) on each unpicked on-page thread.
6. **Each post** is §2 step 6's, refusals and `needs_decision` envelopes included, handled per thread: one thread's refusal or failure never stops the posts to the others. A notes-level `needs_decision` (`EMPTY_BODY_FILE` / `BODY_TOO_LONG` on the notes file) is resolved once: ask for the notes again, restage `<facts.scratch>/reply-design-changes.md`, and post them again only to the threads that returned the envelope — never re-ask the `Design page` card, whose earlier posts would each be refused `decided`. Tally each thread under its own key: accepted for the approval, changes required for the notes, or its refusal.

## 3. The closing re-read

After the last item, re-read the threads at the same head:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/prep_review.py <N> <owner/repo> --refresh --head "<head>" [--phase <P>] --cwd "<facts.workspace.path>"
```

`--phase <P>` is passed when the opening run had it. `--cwd` names the worktree the opening prep asserted, because the shell's directory may have moved during §2 (a `cd` into `facts.scratch` to stage a reply), and run from outside the checkout the re-read fails.

It keeps the branch check, skips the at-or-ahead-of-head check, and judges at `<head>`, the commit every reply
recorded as its reference (`review-threads.md` §6): it shows whether each answer stands as recorded, and a
push past `<head>` is never something it reads. It ends one of two ways.

- **Re-read:** `pr.number` is `<PR>` and `review.available` is true. Match each answered item to its thread
  by `id` in the re-read's `review.threads_path`, which lists every thread with its `state`. A thread whose
  state is not what its answer records (`accepted` for Accept, Dismiss and File as follow-up;
  `changes-requested` for Changes required) is said so — and so is an on-page thread (§2b), matched by its `id` from
  the opening run's `design_page.ids` (the re-read's `design_page` is `null`), that does not read `accepted` after
  **Build approved** or the approval, or `changes-requested` after a design **Changes required** whose notes cover it, with the state it reads — most often a resolution or
  a later comment on the thread, which outranks or ends the decision (`review-threads.md` §4), or §6's
  conservative side on an anchor the check cannot follow. So is an answered `id` the list does not carry (a
  `REVIEW_THREADS_TRUNCATED` read). Neither is re-posted, or reported as a failed answer.
- **Not re-read:** exit 1 with no envelope (its stderr line); a `pr` that is `null` or names another PR —
  `<PR>` is no longer open, merged or closed during the review; or a re-read whose `review.available` is
  false (its `review.threads_path` is then `null`; its `REVIEW_THREADS_UNAVAILABLE` notice). Say the threads
  could not be re-read, with that line, and summarise from the tally alone — never report a recorded answer
  as failed for want of a re-read. A `needs_decision` envelope takes the router's decision card rule (its
  §1), then this re-read again; stopped there, the threads were not re-read.

A re-read `pr` of `<PR>` whose `head` is not `<head>` means the PR moved during the review: say so, with its
7 characters. The decisions still hold at `<head>`; an accepted one whose hunk the push changed reads
`superseded` on the next read at the new head (the evaluator's), the conservative outcome
(`review-threads.md` §6), never an error. A resolver building beside this review pushes as it goes, so a moved head is expected in phase mode: it changes nothing already recorded, and a `changes` answer stays `changes-requested` until the resolver's round replies.

## 4. Summary — plain, no `## Handoff`

- The PR, `<head>`, and how many items the review covered; the PR's new head when it moved (§3).
- Counts by answer: accepted, changes required, dismissed, filed as follow-up (each filed issue's URL),
  skipped — each design thread counted under the answer it received (§2b); then each convention filed (§2a), with its issue's URL; then each refusal and each item not recorded, by key, with the URL of any issue it filed, since
  no thread names that issue and a later review will offer the thread again: tell the operator to answer it
  then with **Accept** (on a security item, **Dismiss** with `Filed as #<M>.` as the reason), not with **File as
  follow-up**, which would file a second issue. Then each existing issue a follow-up filing edited instead
  (a `revise-existing` result), by URL, so the operator can check the edit.
- When §2b posted the approval on any finding: the design record on #<N> still shows the approved design for each
  finding answered Build approved (or left out of the notes), naming them (`<key> · <state-id>`) — this review
  changed no record.
- On a re-read, each answered thread whose state differs from its answer, with the state it reads, and each
  answered `id` it does not list. When the threads were not re-read, that line instead, with why (§3).
- What the review did not cover: `left_out` by why (replaced, retired — a trusted review stamp retired it, #206, changes requested — waiting on the resolver,
  superseded, accepted, an operator's thread waiting on the resolver), `review.untrusted`, and the notices; in
  phase mode also `outside_phase`, every listed thread outside phase `<P>` whatever its state.

When a change request waits on the resolver, end with the one line

```
Next: /ctrl-freaq:resolver #<N>
```

— the resolver run that picks the change requests up, on the issue (never `continue #<PR>`). Outside phase mode, put before it `If an evaluator waits at its Threads card for this PR, answer **Re-check** there first: it routes the change request to the resolver.` One waits when
a re-read shows any thread reading `changes-requested`. When the threads were not re-read, the tally's posted
Changes required answers and the opening read's `left_out` `changes-requested` count stand in for that,
except when `<PR>` is no longer open (§3): no resolver run picks its threads up.

**Phase mode**, while `<PR>` is open (no longer open, it adds no line): when a change request waits, the last lines are `The resolver's next pass reworks phase <P> before it builds further: it reads these change requests from the threads, whether that resolver is still running or starts fresh. Once the last phase has shipped, the evaluator sends them back for a revision run instead.` and then the `Next:` line, for when no resolver session is running. When none waits, the last line is `Phase <P>'s review is recorded: the resolver needs nothing more from it.` Where the opening read stands in, phase mode counts the `changes-requested` threads in `review.threads_path` (every thread's, not `left_out`'s), leaving out a `replaced` or `retired` one, which waits on no one (#206).
