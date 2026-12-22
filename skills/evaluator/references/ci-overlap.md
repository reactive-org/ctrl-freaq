# CI overlap — evaluator

How the evaluator runs its evaluation while CI is still running, then joins CI's result before the threads gate and
the verdict (#258). The spine points here from S3, S3.2, S4-untick and S4.6. Without the overlap, a slow CI run
added its whole duration to the time before the operator saw a review thread; with it, the operator can answer the
threads while CI finishes. Nothing here changes what the gates decide, only when the CI-independent work runs.
**Facts by script, meaning by model**: whether CI has finished, whether the head moved and whether the base moved
are always the refreshed prep's facts, never read from the watch's exit code or its log.

## §1 When

Only when the **opening prep** reads `facts.ci.class` `pending` and S3.1 missed. The opening prep is the session's
first full run, or, after a base update, the full prep at the new head (`base-update.md` §3), which is the session's
new opening run, so a `pending` there overlaps again. Everything else keeps the spine's order unchanged:

- a health-cache hit (S3.1) skips to S4 and never reaches the overlap;
- an opening `green`, `red` or `none` runs S3.2–S3.5 first, then S4–S4.6, exactly as before;
- a `pending` read on a later refresh (the S7-gate step 1, S7-queued or S7-merge refresh) is not an opening read and starts no
  overlap.

## §2 The watch

Start the watch at once, as a **harness-tracked background command** (`run_in_background: true`) that this
evaluator's **main loop** owns — not a sub-agent, because a sub-agent can end its turn while the watch still runs and
have its session torn down, losing the result (the same reason the resolver owns its long suite runs from its main
loop, `../../resolver/references/epic-flow.md`). The command is unchanged:

```bash
gh pr checks <PR> --repo <owner/repo> --watch --interval 30 > "<facts.scratch>/ci-watch.log" 2>&1
```

`--watch` returns when every check is terminal, and the wait is unbounded. The output stays in the scratch log so
its redraws never flood the context. The session never polls the watch — no `sleep`, no reading the log to see how
far it got: the harness notifies the session when the command exits, and the background command outlives the turn.
If the overlap finishes first, wait for that notification.

## §3 What runs while CI runs

With the watch started, run, in the spine's order:

1. **S4** — all five dimensions and the catalogue `confirm` consent card. On a clear semantic mismatch, stage the
   S4-untick's corrected body to `<facts.scratch>/issue-body-corrected.md` but do **not** apply it (§5).
2. **S4.5** — the security pass and its record write (`../../_shared/security-review.md` evaluator "Write"). Under
   `facts.security.covers_head`, or the carried skip on `facts.carry_forward.security_skip`, no pass runs; the
   record is written only when that section says.
3. **S4.6 §1–§4** ([`review-threads.md`](review-threads.md)) — the signals, the highlight backstop's sites from the
   opening prep's `facts.highlights` (#257), `flags` over the opening prep's thread read, the thread text, then
   design-check step 6's captures comment and `review-post` when `flags` wrote a spec.

The overlap ends there, before S4.6 §5 (the `## PR summary`, the `## Review items` and the gate). Under
`facts.carry_forward.holds` it runs only what `base-update.md` §4's still-run list leaves at S4–S4.6, the carried
files copied in place first, exactly as without the overlap.

**Failures and cards during the overlap.**

- A `needs_decision` envelope is carded at once, under the router's universal rule.
- A `review-post` that exits non-zero (`REVIEW_PENDING_CONFLICT` included) raises no `Threads` card yet: the join
  re-runs S4.6 from §2 and posts again, and `review-threads.md` §4's failure handling applies to that attempt.
- The `Threads` card, the `Security` card's first case and every S4.6 §5 gate wait for the join: S4.6 §5 asks them,
  and it runs only at the join, where the `Threads` card's "would otherwise approve" reads `HEALTH_OK`, which nothing
  knows until the join re-classifies CI.
- Cards are asked one at a time, by this main loop only (a sub-agent never asks). No local gate runs during the
  overlap: S3.4 runs only at the join, in the worktree the overlap's sub-agents, `assess` and the design capture
  read.

## §4 The CI join

The join starts once both are done, whichever is later: the overlap has finished S4.6 §4 (its `review-post`, or
none when `flags` wrote no spec), with every card it raised answered, and the watch has exited. Never earlier, even
when the watch exits first: joining mid-S4.6 would put the local gate and its cards in the middle of it. Then, in
order:

1. **Refresh** — `prep_evaluator.py --refresh --gated-head <gated head>`, with `--expect-ci` where `base-update.md`
   §3 says (a head a base update pushed, whose pre-update `facts.ci.class` was not `none`).
2. **`head-moved`** — `merge_guard.head_moved` true: the PR head advanced during the wait, to a commit this
   worktree does not hold. Stop at S7-skip as `head-moved`, with no verdict, and discard the evaluation (§6).
3. **`base-moved`** — `merge_guard.skip_reason` `base-moved` on a standard or story PR this session merges
   (`facts.merged_by` `evaluator`; on a standard PR the merger merges, go on to step 4, since the merger brings the base
   in, `base-update.md` §1): first delete
   `<facts.scratch>/out-of-plan-triage.md`, `design-comparison.md`, `design-explanations.json`,
   `design-classification.md`, `design-sites.txt` and `highlight-sites.txt` — the files S4.6 passes to `flags` only
   when this run wrote them, so a copy from the old head must not be read at the new one — and `<facts.scratch>/issue-body-corrected.md`,
   which drops the held S4-untick with the old head. (`base-update.md` §3 deletes them all again, the staged un-tick included, on every update that lands, wherever the check fired.) Then update the base per `base-update.md` §1–§3. Its full prep
   at the new head is the session's new opening run: a `pending` there overlaps again (§1), and every S4–S4.6 step
   `base-update.md` §4 does not carry runs again at the new head, a conditional step writing its file only when it
   runs. The new run applies only an un-tick it staged itself; under `facts.carry_forward.holds` it stages none, since
   S4 is carried, never re-judged. When the update finds the base already in the head (`sync_base.already_current`)
   and `base-update.md` §2's re-read clears the skip, the run goes on at the same head with those files gone: go back
   to §3 and run the overlap again at that head, only as far as it remakes what this step deleted. S4 stages its
   un-tick again from the judgments already made, when it staged one (none under `facts.carry_forward.holds`): no
   dimension is judged again, and no card answered at this head — the catalogue `confirm` — is asked again. S4.5 does
   not run again: its record, written at this head, stands. S4.6 §1 reuses the judgment, `assess.json` and
   `narrow.json`, and re-runs only a step that wrote a deleted file, and only if it ran before: step 6's triage
   (under `facts.carry_forward.holds`, the carried triage copied in place again, never dispatched) and step 7's
   design check from `design-check.md` step 3, over the record staging and build captures already in the scratch dir,
   with the opening run's block and fidelity level. Then §2–§4 as **Re-check** runs them, over the re-read's thread
   read and `facts.highlights`, never the opening prep's: `highlight-sites.txt` is written again from it, and `flags`
   matches each thread the overlap posted, so none posts twice — a triage or comparison that now reads differently
   supersedes or retires one as any later run would. Then start the join again at step 1. An epic-integration PR runs
   no base update and keeps today's route: the join goes on to step 4, and its `base-moved` skips at S7-gate step 1, routed to the
   resolver's drift rectification (`../playbooks/epic-integration.md`).
4. **Still `pending`** — whether the watch returned is this refresh's `facts.ci.class`, never the watch's exit code
   or log:
   - `pending` with no `CI_NOT_REGISTERED` notice: the watch was interrupted, or a check registered late. Start the
     watch again (§2), wait for it to exit, and start the join again at step 1. A restarted watch follows this same
     rule each time it exits.
   - `pending` with `CI_NOT_REGISTERED` (only on a head a base update pushed): `base-update.md` §3's `--expect-ci`
     re-read and its bound of three consecutive reads, which still ends the session on the `merge: not run` re-gate
     handoff. That re-read is this step 1 run again, with `--expect-ci` and no watch to wait for (it exited at once
     with no checks): start the join again at step 1, so the re-read takes every route a join read takes — a moved
     head or base at steps 2–3, checks registered and still running at this step's first bullet (start the watch
     again, wait for it to exit, and start the join again at step 1), checks finished at step 5. Only
     `CI_NOT_REGISTERED` reads in a row count toward the three; a read that finds checks registered ends that run of
     reads. Step 5 is never reached with `pending`, and under `--expect-ci` never with `none`.
5. **Re-classify** by the spine's S3.2 `green` / `red` / `none` bullets, unchanged, then S3.3–S3.5: the
   `Health check` card, the local gate, the `CI vs local` card and the cache comment. The local gate's commands
   complete before step 6, even when the stack profile has them run in the background.
6. **The held S4-untick** — when §3 staged one, stage `<facts.scratch>/issue-body-corrected.md` again from the issue
   as it reads now, never §3's copy, which would revert any edit made to the issue while CI ran (`edit-body` replaces
   the whole body): read the issue through the issue-fetch envelope, `gh_gather.py <issue> <owner/repo> ""
   "<facts.scratch>"` (its body in `issue_body`, or at `issue_body_path` when it spills), and replace only the bullet
   lines S4 rejected with the spine's sticky-veto form. A rejected bullet that this refresh's `facts.dod[<issue>]` no
   longer reads as S4 judged it — re-worded, un-ticked or gone — gets no un-tick: the verdict review names it, and S4
   is not judged again. Then apply the file with the spine's S4-untick `edit-body`. It still lands before the verdict
   review posts.
7. **S4.6 from §2**, exactly as **Re-check** does (`review-threads.md` §5): `flags` over this refresh's thread read,
   reusing `assess.json`, the triage and the design files a **Re-check** reuses — `design-comparison.md` and the
   captures; design-check steps 3.1 and 3.2 re-run from this refresh's `facts.design_departures` when **Re-check**
   would, rewriting `design-explanations.json` and `design-classification.md` — so a reply the operator gave while CI
   ran is read before the gate. `--pr-body` is this refresh's PR body (§5). `highlight-sites.txt` is written again from this refresh's `facts.highlights`, which already sees any
   highlight thread the overlap posted. The step values, the `<!-- ui-prototype -->` block and the fidelity level stay the opening run's, since a
   `--refresh` carries none. Any successor or new thread posts (with its captures comment first, as §4 says), then
   §5's summary and gate, then §6.
8. **S5** — the verdict.

The join's refresh is the one stated exception to S4.6's rule of no prep refresh between `review-post` and the gate —
whichever run of it: step 1 run again on each restart, and step 3's already-current re-read (`base-update.md` §2). It
sits between the overlap's `review-post` and the gate, and it is a **Re-check** in all but name. The gate then reads
the last run's refreshed facts (the step values, block and fidelity still the opening run's, step 7) plus the join's
own `flags` and `review-post` payload. Between the join's own
`review-post` and the gate there is still no refresh but **Re-check**.

## §5 Which writes wait

S4–S4.6 make five GitHub writes. They are coupled — a thread cites a security entry's id, a reader following the
verdict review's `## DoD verification` must find the un-tick already in place, and each PR-body write restages from
the last — so the split is by group, not write by write:

- **Early, during the overlap, in the existing order:** the S4.5 `## Security review` record, then the
  design-captures comment, then the S4.6 `review-post`. They post before CI settles so the operator can answer the
  threads while CI runs; a head that moves during the wait leaves them for the next session's own checks (§6).
- **Held until the join:** the S4-untick `edit-body`, written at step 6, restaged there from the issue as it then reads, after the head is confirmed unmoved and
  before the verdict review posts. It is the evaluator's ruling on what shipped, which the resolver reads as a sticky
  veto, so it is only ever written against a head the run goes on to gate.
- **After the gate, as today:** S4.6 §6's thread-dismissal record, and S5.5's dispositions and the verdict record
  after S5.

PR-body writes restage in sequence, as today: S4.5's `pr-body-polish.md` first, every later PR-body write restaged
from the body last written. After the join, the body last written is read from the newest refresh — the join's, or a
later **Re-check**'s — at `facts.design_departures.body_path` (prep stages the PR body there on every run, `--refresh`
included), which already carries S4.5's record. The next write (S4.6 §6's dismissal record, else S5.5's dispositions)
rewrites only its own section of that body, never S4.5's staged copy, so an edit made to the PR body while CI ran,
which the gate has read, stands. Each write after it restages from the body it wrote. Every PR-body read after the
join takes the same body (step 7).

## §6 Leaving before the verdict

**A head that moved during the wait discards the evaluation**: no verdict, no S4-untick, no dismissal record, no
S5.5 write. The `Why:` line names each early write the overlap made against the old head — the S4.5 record (its
`Reviewed:` short SHA), the captures comment's URL, the `F<n>` ids `review-post` posted — and says the S4-untick
was held and not written. The next session's own checks deal with them: a `Reviewed:` that is not its gated head
reruns the security pass (`covers_head` false), and each posted thread is matched or superseded by the hunk-unchanged
check (`../../_shared/review-threads.md`).

**Every other exit at the join before S5** names the same early writes in its `Why:`, and says the held S4-untick was
dropped when it leaves before step 6: a `base-moved` that ends in one of `base-update.md` §2's four cases, a base update that conflicts and ends on
`DIRTY`, and the three-consecutive-`CI_NOT_REGISTERED` exit. An exit from step 6 on — the
`Threads` card's **End session** — names the un-tick step 6 wrote instead. A base update that lands goes on at the new head instead
(§4 step 3), where the next join's exit, or the verdict, says what that run wrote.

**The `health:` marker** on an exit before S5, from the existing closed set only
([`handoff-renderings.md`](handoff-renderings.md)):

- `not run` for every exit before the join's step 5, since no health result exists yet for the gated head: an
  interrupted session, or a card left unanswered, before the join; a `head-moved` the join found (the CI read then
  describes a head this run never gated); a `base-moved` that ends in one of `base-update.md` §2's four cases; a
  base update that conflicts and ends on `DIRTY`; the three-consecutive-`CI_NOT_REGISTERED` exit.
- From step 5 on — the `Threads` card's **End session**, for example — `✅ at <short-sha>` or `❌ at <short-sha>`
  once `HEALTH_OK` is `true` or `false`, per the re-classified result and any local gate that ran; `not run` while it
  is unset or `null`: an exit inside step 5 before it settles (a `Health check` or `CI vs local` card left unanswered,
  the local gate unfinished) and S3.3's **Skip for now** (`HEALTH_OK=null`).

`review:` stays the verdict review's marker: the S4.6 threads review the overlap posts leaves it `not run` on an exit
before S5, as the End-session row already reads.
