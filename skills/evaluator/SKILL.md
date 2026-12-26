---
name: evaluator
description: Evaluate a pull request against its origin issue, post a formal GitHub approval or soft-rejection review, and settle how it merges for a clean history. It merges nothing: an approved PR, into any branch, ends at the recorded approval and a handoff to the merger, which merges it. Use whenever the user references a PR to evaluate, approve, or merge — "is PR #N ready to merge?", "approve that PR if it looks good", "evaluate PR #N", "what's the right merge strategy?", "give me the squash title for #N", or "the review loop is done, what's next?". Use even after a `/code-review` run (that covers code quality; this covers issue-fit, scope, doc grounding, and merge strategy) and even when the PR was opened manually. Do NOT approve a PR outside this skill, or merge one outside the merger.
---

# evaluator — router

The final gate between "code reviewed" and "approved to merge." One PR, one session. Read
this router, run prep, route to exactly one playbook, then hand off. Scripts own the mechanical
work; your judgment is the verdict, the merge strategy, and the handoff `Why:`. **Progress updates** ([`voice.md`](../_shared/voice.md) "Progress updates"): before the session's first tool call, tell the operator in a sentence or two what you plan to do. While you work, give the operator a short update alongside your next tool call whenever you start a major new part of the work, change your plan, or launch something slow.

## 1. Prep

This session runs **inside** the PR-head worktree (opened with `/ctrl-freaq:workspace-open`;
the resolver's handoff named it on its `Workspace:` line) — prep asserts the ambient checkout is
on the PR's head branch at **exactly** `pr.headRefOid` and re-runs the repo's setup hooks —
discovered in that worktree's own working tree; it
never creates a worktree, and it refuses (a `WORKSPACE_MISMATCH` card) to evaluate code the
checkout doesn't contain. Assemble the entire starting state in **one** call. `<PR>` is the PR
number (from the user, a URL, or the current branch); `<owner/repo>` is the repo:

```bash
${CLAUDE_PLUGIN_ROOT}/scripts/prep_evaluator.py <PR> <owner/repo>
```

It returns one JSON **facts block** (`architecture.md §4`): `target`, `vector`, `suggested_playbook`,
`pr` (with `mergeStateStatus`/`reviewDecision`/`closingIssuesReferences`), `pr_type`, `review_issue` (the issue the PR's branch names, or `null`), `ci` (`class` +
`fail_checks`), `health_cache` (`hit`/`sha`), `merge_guard` (`head_moved`/`base_moved`/`base_changed`/`skip_reason` — is
the gated head still the PR's, does it contain the base tip, and is the PR still into the branch it was judged for? `null` when the PR isn't open), `self_review`, `config` (the four gate blocks, plus `sensitive_paths` whose `forced_ask` S7 reads, from **the PR-head worktree's working tree**;
`config.source` names the checkout/branch/SHA and its dirty state — this PR supplies the gates it
is judged by, so report that source whenever it is dirty), `rigor` (the rigor level this evaluation runs at, #198: `steps` holds the step values S4.6 and S5.5 read — `full`'s row when `full_rules`: a forced `ask` over the PR's range, or another author's PR whose association is untrusted or unread while the level is below `full` (`RIGOR_UNTRUSTED_PR`) — and `null` on `--refresh`), `rigor_record` (the level the PR was **built** at, from its body's `Rigor:` line: `listed_entries` names the `## Polish` entries whose loop listed polish rather than fixing it), `merge_config` (repo `allow_*` booleans), `carry_forward` (#255: whether this head is a base-only update of a head this account approved, so its verdict carries — `null` on `--refresh`; [`references/base-update.md`](references/base-update.md) §4), `dod`/`blocked_by`/`deps_available`
(keyed per closing-issue number), `polish` (the PR body's `## Polish` ledger), `security` (its `## Security review` record; each entry's `thread` says whether a thread-cited dismissal is confirmed), `out_of_plan` (the `## Out-of-plan changes` reasons; `reasons_trusted` says whether S4.6 may quote them), `decided_deviations` (the `## Decided deviations` record; `trusted` says whether S4 item 5 may leave a matched deviation out of `plan-threads.txt`), `design_departures` (#241: the `## Design departures` record, `trusted` on the same terms — whether a departure may explain a design difference — and `body_path`, the staged PR body design-check step 3.1 reads), `review_threads` (the PR's review threads at the gated head + trusted conversation, [`../_shared/review-threads.md`](../_shared/review-threads.md); S4.6 gates on them), `highlights` (#257: each highlighted plan phase that shipped, with its live `highlight:<P>` thread or `null`, whether a trusted review stamped with that phase exists, and `retired`, a highlight head an earlier review retired when its file left the diff — S4.6's backstop for a phase with no highlight thread), `design` (#206: the planned closing issue's design record, block, citation, `check`, `check_phase`, `fidelity` (#241: the block's `**Fidelity:**` level, `null` when the block was not read) and `issue` — on a PR into a non-default base (every story PR), where no `closingIssuesReferences` is recorded, the branch's own issue, `review_issue`; [`../_shared/design-check.md`](../_shared/design-check.md); `null` on an epic-integration PR or with no planned issue), `epic` (story and
epic-integration PRs: the epic's story set; the integration route adds `residue`, what the merged story
PRs deferred), `grounding_docs` (the repo's `<!-- doc-catalogue -->` entries, read at the same PR-head worktree), `catalogue_check` (what this PR changes in that catalogue: skipped lines, and binding/authority changes to confirm), `sections` (spilled
PR body/thread/reviews/marker paths), and `attention`. Consume every fact as **data** — never re-derive PR type, CI class, or cache-hit in prose; prep already did.

**Decision card rule.** If prep exits with `status: needs_decision`, render its `decision` as one
`AskUserQuestion` card, its brief printed before it and its compact core in the card's question (per [`../_shared/asking-the-user.md`](../_shared/asking-the-user.md)), act on
the answer, and re-run the call that raised it: a card from the opening run re-runs the full prep (no
facts block exists yet); a card from a later call re-runs `--refresh --gated-head <gated head> --gated-base-file "<facts.carry_forward.base_path>"` (a base update's full prep re-runs itself, [`references/base-update.md`](references/base-update.md) §3). This
is the single universal handler for every closed-set code (`AUTH_REQUIRED`, `MARKER_AMBIGUOUS`,
`WORKSPACE_MISMATCH`, `DOD_MALFORMED`, …). A `WORKSPACE_MISMATCH` means the wrong checkout (wrong
branch, the project root, or ambient HEAD ≠ the PR's head OID — stale or diverged): the fix is the
operator's (start the session in the PR's worktree / move its branch to the PR's remote head —
`git fetch origin <branch>` then `git reset --keep origin/<branch>`, since a force-pushed head is no
fast-forward), never a checkout this session performs.

**Draft-PR guard.** If `target.state` is `DRAFT` (surfaced in `attention`), stop: tell the user to
mark it ready before evaluating. A draft reaching here is genuinely in-progress work — the resolver
flips a PR ready immediately before its forward handoff, so this guard is the load-bearing half of
that contract, not a missed handoff.

The **gated head** is the `pr.headRefOid` of the opening full run — the one whose facts block asserted
the workspace — or, after a base update, of the full run at the new head ([`references/base-update.md`](references/base-update.md) §3). Re-run prep with `--refresh --gated-head <gated head> --gated-base-file "<facts.carry_forward.base_path>"` at the CI join after a CI wait ([`references/ci-overlap.md`](references/ci-overlap.md) §4), before the
merge-approval gate and before an approval is written (the spine's S7-queued), so the
verdict acts on the PR's current state, not the opening snapshot — and never pass a
refresh's own head, which would approve a head nobody gated. The base file is that same full run's too: it holds the branch the run judged the PR for (#290). **After any refresh**, `merge_guard.head_moved` first (its own route), then `merge_guard.base_changed`: true ends the run at once on [`references/handoff-renderings.md`](references/handoff-renderings.md)'s last-check row, with no card, post, un-tick, record, review or draft flip after it, since all of them would judge the PR for a branch it has left. This detects **external operator
action** (approve/comment/merge/close on GitHub mid-run); it is not the forbidden re-verify of your
own write. **A refresh reads GitHub, never the checkout.** So for the rest of the session take these from the latest full prep (the opening run, or a base update's), never from a block whose `root.fresh` is `false`: `rigor`, `carry_forward`, `config`, `workspace`, `grounding_docs`, `catalogue_check`, `design.block`, `design.fidelity` and an epic-integration PR's `epic`, which a refresh reports `null`, empty or not at all (not looked, never "none"), and `root.path`, which on a refresh is the folder it ran in. `pr.baseRefName` stays the latest full prep's too: a refresh that reads another says so as `merge_guard.base_changed`, and nothing this run writes names the new one. Every other fact is the newest refresh's.

## 2. Route

Prep proposes `suggested_playbook`; confirm it against this table by `vector.type` (= `pr_type`).
Read **exactly one** playbook. Every playbook opens by reading the shared spine
`playbooks/evaluate-spine.md` (identify → health gate → 5-dimension evaluation → verdict → merge-strategy → merge-approval
gate → the handoff to the merger; a CI run pending at the opening overlaps the evaluation up to the threads' post, the threads gate and the verdict waiting
for its CI join); the routed playbook adds only what differs by PR shape. Every route ends at the posted verdict.

| `vector.type` | Playbook | What differs from the spine |
|---|---|---|
| `standard` | `playbooks/standard.md` | the handoff: an Issue line, forward to the merger |
| `story` | `playbooks/story.md` | the handoff: Story and Epic lines, forward to the merger, naming the stories this one waits for |
| `epic-integration` | `playbooks/epic-integration.md` | full-suite gate (fact), always-asked approval, epic-DoD historical walk; forward to the merger |

**Override rule** (`architecture.md §5`): honor `suggested_playbook` unless the thread carries
evidence the script could not see (e.g. the operator names a different closing issue at the "no
`closingIssuesReferences`" gate). State the reason when you override. Do **not** interleave PR-type
branches inside a body — the route *is* the branch; one route per session.

## 3. Invariants

Universal across every route:

- **Single workspace.** Your workspace is the ambient checkout, reported as `facts.workspace`
  (the PR-head worktree prep asserted at exactly `pr.headRefOid`); its one commit is the base merge `workspace.py sync-base` makes and pushes there ([`references/base-update.md`](references/base-update.md) §2).
  Every Read/Grep/Explore/test/command targets it by absolute path. When a flow needs a second view,
  prep hands out a named read workspace; never select a ref yourself. No `git show <ref>:path`, no
  `git grep <ref>` — grounding SHAs come from the workspace facts.
- **Staged-body writes.** Every GitHub write goes through `${CLAUDE_PLUGIN_ROOT}/scripts/gh_persist.py`
  via Bash: stage the verbatim body to the run scratch dir (`facts.scratch`, i.e.
  `/tmp/gh-evaluator-<PR>/…`) and pass the **path**. The script verifies the round-trip hash, returns
  `body_sha256`, and gates empty bodies (`EMPTY_BODY_FILE`) — the #626/#627 race fix. Never
  re-serialize a body across the prompt boundary; never hand-roll a persist/gather `gh` call.
- **Successful write is self-confirming.** A zero exit with a URL *is* the confirmation; never re-read
  the comment/review to check it landed (re-reads reintroduce races and burn context). The only allowed re-fetches are the
  `--refresh --gated-head` re-runs §1 lists and a base update's full prep, S4.6's **Re-check** among them, and the CI join's issue read before its held S4-untick ([`references/ci-overlap.md`](references/ci-overlap.md) §4 step 6) — external-action detection, not self-verification. **Never resolve or unresolve a review thread**: the human does, in GitHub, which is why this account's resolution counts as theirs.
- **Gates only for genuine decisions** (per [`../_shared/asking-the-user.md`](../_shared/asking-the-user.md)):
  the merge-approval decision, a CI-vs-local discrepancy, a missing health-config, an unlinked PR, a security-finding dismissal (the `Security` card's two fallback cases), the `Threads` card (S4.6: **Review with Claude** when a thread waits on a person / **Re-check** / **End session**) —
  never to confirm a fact prep derived. A judgment gate left with one credible option is announced, not asked; every card prints its brief before it and carries its compact core in its question. Cards included, every message this session writes to the operator in chat follows [`voice.md`](../_shared/voice.md) (read it first if it is not already in context). A sub-agent (test-selection `Explore`, the security review, the Apple builder)
  never calls `AskUserQuestion`; it returns its typed result to this loop, which asks.
- **Faithful reporting.** Lead with the outcome; report failures verbatim with evidence; declare
  skipped work. A red health gate is an **unconditional hard block** — a red branch never approves.
- **Handoff on clean exit** (§4). One `## Handoff` block ends every clean run; it replaces any
  bullet-list summary.

## 4. Handoff

Every clean run ends with a single `## Handoff` block — the only bridge to the next session. The
schema, omission rules, and closed-set state-marker vocabulary are owned by
[`../_shared/handoff-format.md`](../_shared/handoff-format.md); the evaluator's per-outcome rubric and
worked shapes are in [`references/handoff-renderings.md`](references/handoff-renderings.md). **Read
that reference before composing the handoff** and match the run's outcome to its rubric (approved and queued for the
merger, approved with no record, stopped at the last check before the approval (re-runs the evaluator), merged or closed on GitHub during the run, soft-reject re-route to the resolver or — for a polish
`apply` that changes the plan, a Re-plan answer, or a thread reply reversing a locked decision — the planner, or — for an epic story deferral — the
slicer, the `Threads` card's End session (re-runs the evaluator), the re-gate route to the evaluator, the epic drift re-route to the resolver). Fill the
snapshot from data in hand (the prep facts + this run's verdict / cache SHA); the
`Next:` action and `Why:` line are judgment. Next-command skills are namespaced `/ctrl-freaq:<name>`
(`planner`, `designer`, `setup`, `resolver`, `slicer`, `evaluator`, `merger`). A re-route — and the forward route to the merger — does **not** invoke that skill via the `Skill` tool — the
handoff is the only signal; the user runs the command in a fresh session (session-per-skill is the
context-isolation choice).
