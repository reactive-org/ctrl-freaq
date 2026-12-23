# Test overlap — the first review runs while the §8 tests run

How the resolver runs the §8 gate's selected tests in the background while the review loop's first `code-review`
reads the same commit (#301). The spine's S5 starts the run, and S5.1 and S5.2 point here. Before #301 the tests ran
to completion before the first review, so a slow run added its whole duration to the phase while the session sat
idle, although most of what comes next only reads the code. Nothing here changes what the gate decides or which tests it
selects, only when the work beside it runs. This is a main-loop procedure, not a sub-agent prompt.

## §1 When

**The front half of the §8 gate always blocks**: the static checks, the test selection, the tree comparison between
them and the printed rationale ([`pre-push-test-selection.md`](pre-push-test-selection.md) "§8"). Only the selected
command overlaps. It overlaps on every pass that runs the §8 gate, at every rigor level, with three exceptions:

- **The host has no background-command option** → today's order: run the tests to completion, with the retry ladder
  at §8, then commit, then enter S5.1.
- **The spine delegates the selected command to `apple-platform-build-tools:builder`** → today's order too. The builder is a
  sub-agent, which can end its turn while the build still runs and lose the result, and stopping it does not prove
  that the build it launched stopped. Never run the command straight from the main loop instead: that would drop the
  delegation the gate requires.
- **The selection is `(none)`** → nothing starts. Commit the phase's work, take the outcome `none-selected` (§7), and
  enter S5.1.

In today's order the gate's result is known before S5.1 starts, so there is no join to take: §3 to §6 do not
apply (§4's no-result rule excepted), and §7 records the result.

**The owed gate.** S5.1 is entered only with a §8 run made this pass, or with `facts.test_gate.settles_head` true.
A pass that builds always runs the §8 gate, a resumed build and an interrupted prior run with nothing left to build
included. A pass that enters S5.1 without building — a revision run, a changes round, a resumed `changes` or
revision-run record, a resumed CI fix — runs it first when `settles_head` is false, over the whole branch and
overlapped like any other. The evidence is positive: a missing line, an older SHA, a `failed` or `unfinished`
outcome, or a body this account did not write each mean "run the gate", so a session that died mid-run leaves
nothing that reads as passed. The epic route is unchanged; its evidence is the `Baseline established` comment.

## §2 Start

1. **Commit the phase's work**, with nothing of it left uncommitted, anything a commit hook rewrote included. The
   **gate commit** is `git rev-parse HEAD` in the workspace after that; with nothing to commit, it is the current
   HEAD. The run's result belongs to that SHA.
2. **Start the selected `COMMAND:`** as a **harness-tracked background command** (`run_in_background: true`) that
   this **main loop** owns — not a sub-agent, which can end its turn mid-run and lose the result
   ([`epic-flow.md`](epic-flow.md) "Running the full canonical suite" has the same rule). Run it in
   `facts.workspace.path` by absolute path, its output in `<facts.scratch>/test-gate.log`, and keep its task id and its
   own exit status: a pipe or a trailing command that replaces the status would report a failed run as green. Delete any
   existing log first, in a call of its own (`rm -f "<facts.scratch>/test-gate.log"`): a process an earlier session left
   behind then keeps writing to the deleted file, never to this run's. Redirect the whole command,
   `( <COMMAND> ) > "<facts.scratch>/test-gate.log" 2>&1`, so a compound one is captured in full.
3. **Enter S5.1 at once.** Never poll the run — no `sleep`, no reading the log to see how far it got: the host's
   completion notice ends the wait.

This is **run 1** of the retry ladder's visit ([`retry-ladder.md`](retry-ladder.md)).

## §3 While the tests run

The suite may load a file before or after an edit, and a second run can contend for the same test database or other
shared state. So while the run is going the session leaves the worktree unchanged and runs no other test.

**Allowed:** the loop-entry `assess` call and the blast-radius judgment, the first `code-review`, classification,
decision cards, the unrelated-failure search, the dismissal check, the fix plan, the fix design, the cold read, and
writes to `<facts.scratch>`.

**Not allowed:** a worktree edit, a commit, a defect injection or a throwaway probe; any other test run, a
reproduction meant as Refuted evidence included; a push. An operator's change request
([`phase-continuation.md`](phase-continuation.md) §4.4) waits for the join.

The reviewer is held to the same rule by the fixed sentence in S5.1's `<context>` (the spine's "Invocation"), and the
four sub-agents that may run meanwhile (the blast-radius judgment, the dismissal check, the fix design and the cold
read) by a sentence in their own prompts.

When no allowed work is left, wait at the join. The turn may end on that wait, since the completion notice resumes it:
that is a wait, not a stop.

## §4 The join

Take the run's result at whichever of these comes first, and never go past one without it:

- the first worktree edit;
- any other test run;
- the loop being done (a settle, `budget` or **Accept current** exit);
- S5.2's push.

A completion notice that arrives during a review changes nothing until then: the result never interrupts a review in
progress. A terminating answer and the 90% wrap-up do not wait; they stop the run (§6).

Read the exit status first, then the log. The result is one of three:

- **`passed`** — green, or every failure is a known pre-existing one after the unrelated-failure triage
  ([`retry-ladder.md`](retry-ladder.md) "Triage unrelated failures").
- **A failed run** — failures left after the triage (§5). A build error is a failure.
- **No result** — the host killed the run, or it ended with no test verdict and no build error. Run the same command
  once more on the same commit, and wait for it; the ladder does not count this re-run. A verdict it gives replaces
  the missing one. A second no-result asks the `Tests red` card. Note how the first attempt ended before the re-run
  replaces its log (§2 step 2).

**An accepted no-result leaves the built work without a verdict**, so the next §10.6 gate with a fix to test runs the
whole command that gave none, plus what the round's own diff selects. That is **run 1 of a fresh ladder**, since there
are no earlier failures to compare. It holds for every later gate of the pass: a loop round's, finalisation's, a CI fix
cycle's.

- **A verdict clears the no-result**: green → `passed`; red → the triage and the ladder as usual.
- **No result again** → do not re-run it and do not ask again: the operator's answer stands for the pass. Run the round's
  own selection alone as that round's gate, and select from the round's diff in later rounds. A green there does not
  clear the no-result, so the outcome stays `accepted`.

A later session that enters on an `accepted` line with a `No test result` entry in `## Known failures` follows the same
rule, taking the command from a fresh §8 selection, never from the PR body's text.

## §5 A failed run

**The failures join the first fix round.** Each one left after the triage is an **Addressable**, **introduced**
**defect** of the round about to edit. It counts in that round's defect count, takes a fix-plan line, and its fix
site goes on the `Defect fixes:` line. Add these lines to a fix plan already written and check the set again before the
first edit. The loop cannot settle while one stands.

**Their fix always gets a review.** A round that carries a gate failure goes on to `code-review` at every rigor level,
including where `steps.cold_read` at `final-once` or `every-phase-once` would end the loop after its one fix round.
Which review depends only on the count:

- `steps.review_rounds` is `null`, or the pass has a round left → S5.1 step 1, an ordinary counted round under step 3's
  rules. When the round also fixed cold-read findings, this review replaces `every-phase-once`'s one-time review.
- The pass has spent its rounds (this one was the last permitted, or a resumed pass entered at the limit) → one uncounted
  run at the pass's level over the round's commit (`<round sha>^...HEAD`), with no Reset. A defect it finds is left open,
  polish is recorded unfixed, and a dismissal takes the dismissal check under the pass's `steps.dismissal_check`. The
  loop then exits as its last counted round left it.

A resumed pass whose record ends on a round with a `Test gate: failed @` line, no later round after it, still owes that
review and runs it by the same rule.

**A first review with nothing to fix settles provisionally.** The cold read may run, then the session waits at the
join. `passed` makes the settle final, and so does a continuing `Tests red` answer to a second no-result (**Push with
reds**, or **Defer the tests** once any skip annotation it adds is committed). A failure reopens the loop with a fix round of its own under S5.1's **Reset**
rule; under a set `steps.review_rounds`, which has no Reset, its re-review is the next counted round. A cold read that
already ran **still counts for the phase**: it is never dispatched twice for one phase, and the later commits get
`code-review`. Cold-read findings and test failures that are both waiting share one fix round. Finalisation starts
only after a final settle.

**The ladder continues the same visit** in that round's §10.6 gate. A fresh ladder there would allow four runs on one
set of failures.

| Run | What it runs |
|---|---|
| 1 | The background run. |
| 2 | The round's §10.6 gate: every test that failed in run 1 (known pre-existing failures excepted), plus what the round's own diff selects. When a build error named no tests, the whole §8 command. |
| 3 | §10.6 main-conversation selection over the round's diff, plus run 1's failed tests (the whole §8 command when a build error named none). Never the §8 sub-agent. |

Run 2 sticky or grown against run 1's failures → the research breakpoint. Strictly changed → one more cheap fix. Run
3 red → the `Tests red` card. Every later round's gate starts a fresh ladder.

**The round's record.** A gate failure gets no `R<phase>.<seq>` finding line; the round's section carries one line
instead, which the record's reader skips ([`../../_shared/review-loop-record.md`](../../_shared/review-loop-record.md)):

```
Test gate: failed @ <40-hex gate commit> — <tests>
```

## §6 Stopping

Stop only the run this session started, with the host's own stop for its task id, then wait until that task is
reported ended before going on. Never stop by process name, and never a run this session did not start: a process an
earlier session left behind cannot be identified safely, and the unrelated-failure triage handles what it disturbs.

- **Re-plan with no independent defects to fix, Abort, Abort loop** → stop the run, then leave through S5.2, which
  pushes what is committed as it always has.
- **Re-plan that first fixes independent defects** → take the join before the first edit. A test failure you cannot
  show is independent counts as coupled, so it is left for the planner.
- **Restructure** comes from the `Tests red` card, after the join, so there is nothing to stop.
- **The 90% wrap-up** ([`phase-continuation.md`](phase-continuation.md) §4.2) → stop the run first, then follow its
  own steps; it still pushes nothing. Its `<where it stopped>` note says the tests did not finish.

A run that had already ended before the stop is recorded by its result, never as `unfinished`. A stopped run is
`unfinished` even when its log looks green so far.

## §7 The record

A **Re-plan** or **Abort** can push commits whose tests failed or never finished, so the outcome has to outlive the
session. Each S5.2 PR-body write (the epic route excepted) carries one line, directly under the `Rigor:` line:

```
Test gate: <outcome> @ <40-hex sha>
```

`<sha>` is the HEAD S5.2 pushes, and the line says what the gate established for it: on `unfinished`, or an accepted
no-result, no gate judged its tree, and **Defer the tests**' skip annotations are committed after the last run. A script writes the line, never the
model. Run it over the body just staged, after `parse.py rigor-line`, which re-inserts the second line:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/parse.py test-gate-line "<the staged body>" --outcome <outcome> \
  --head <40-hex HEAD> --out "<the staged body>"
```

The outcomes are a closed set, `parse.TEST_GATE_OUTCOMES`. When a pass's gate visits differ (§8 and each §10.6), the
**first** of these that holds is the outcome:

1. `unfinished` — the pass left with a run it stopped, or with a no-result that neither a later run replaced nor an
   operator answer accepted.
2. `failed` — the pass left with a failure no operator answer accepted.
3. `accepted` — a red or a second no-result the operator accepted on the `Tests red` card (**Push with reds** or
   **Defer the tests**) still stands: no later run has cleared it (a no-result is cleared only by a verdict from that
   whole command, §4).
4. `passed` — a gate of this pass ran tests.
5. `none-selected` — no gate of this pass had a test to run.

`passed`, `none-selected` and `accepted` are **settled** (`parse.TEST_GATE_SETTLED`). S5.2 pushes only on a settled
outcome, or on a terminating exit, whose outcome may be `failed` or `unfinished`. **Restructure** records `failed`
when failures stand, and `unfinished` when the card was asked for a second no-result.

- **A no-result whose re-run gives a verdict takes that verdict.**
- **A red on edits that were then reverted or discarded does not stand** — finalisation's reverts, a CI fix round's
  discarded edits, a **Re-plan** pass whose gate escalated. HEAD is back on a tree the gate already judged, so the
  outcome is the one that tree had.
- **A pass that entered on a settled line** starts from that line's outcome, so an `accepted` or `passed` carries
  through a round that selects nothing, and one that commits nothing leaves the line as it was. A pass that ran the
  owed gate writes its outcome even when it commits nothing. A CI fix cycle starts from the line S5.2 wrote, by the same rule ([`ci-watch.md`](ci-watch.md) §7 step 7).
- **On `failed`**, `## Known failures` lists each failing test as not fixed, with the answer that ended the run. On
  `failed` and `unfinished`, the handoff's `Why:` says so ([`handoff-renderings.md`](handoff-renderings.md)). The later
  pass whose gate passes those tests, or gets a verdict from a command recorded as `No test result`, drops their lines
  from `## Known failures` in the PR-body write that records it.

The next prep reads the line as `facts.test_gate`: `{outcome, sha, trusted, settles_head}`. `settles_head` is true only
when this account opened the PR, the outcome is settled and `sha` is the workspace HEAD. It is `null` on an epic
target, a gated row and a comment-only one.
