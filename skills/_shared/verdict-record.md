# Verdict record — shared contract

The **verdict record** is one PR comment marked `<!-- evaluator-verdict:v1 -->`. It records an APPROVE: the
head it was reached at, how it was reached, when it was first approved and the merge the evaluator's S6 decided. A
later evaluation reads it to carry that verdict over a base-only update (`facts.carry_forward`, #255), and the
`merger` (#287) reads it for what was approved, when, and how to merge it. This file is the single source of truth
for when a record is written, how it is replaced, which record counts and how it is voided. Every skill that
writes or voids a record renders it. Two do. The evaluator writes and voids it, in
[`../evaluator/references/base-update.md`](../evaluator/references/base-update.md) §5, which keeps the commands,
where each flag's value comes from and when in its spine they run. The merger only voids it, when an approved PR leaves
its queue, in [`../merger/references/leaving-the-queue.md`](../merger/references/leaving-the-queue.md) §1.

## What it holds

Its bytes are `carry_forward.py render`'s alone, and `carry_forward.parse_record` reads them back. No prompt
writes, edits or restates a line of it. The fields, by name:

- `Head` — the gated head the verdict was reached at, a full 40-hex SHA.
- `Base` (#290) — the branch the PR was into when it was judged. An APPROVE counts only while the PR is still into that
  branch.
- `Verdict` — `APPROVE`, or `COMMENT` once voided.
- `Rigor` and `Full rules` — the rigor level the evaluation ran at and whether it ran on `full` rules.
- `Inputs` — a digest of the issues and plans the verdict was judged against, or `none` when it can never be
  carried. The merger merges any PR but an epic-integration one approved with `none` only at the recorded head, with the target's tip in it;
  an edit to its issue since cannot be noticed, so its up-front card says so.
- `Carried from` — on a carried APPROVE, the head whose verdict it carried.
- `Approved at` (#286) — when the PR was approved: ISO-8601 UTC, `Z`-suffixed, whole seconds.
- `Merge` (#286) — the merge strategy the evaluator's S6 decided: `squash` or `merge`, or `rebase` only on S6's
  clamp to what the repo allows. On `squash` the record also holds `Squash subject` (one line) and a
  `squash-body` block (the squash commit's body, verbatim).
- Up to three carried judgment files, each verbatim in its own block: the blast-radius judgment, the
  out-of-plan triage and the plan-threads list.

A record written before #286 has no `Approved at`, `Merge`, `Squash subject` or `squash-body`, and still parses,
with `approved_at` and `merge` `null`. One written before #290 has no `Base`, and parses with `base` `null`. A record whose lines break their grammar does not parse, and reads as no
record: nothing carries it and nothing merges on it.

**An older reader.** A `carry_forward.py` from a release before #286 refuses any field label or block heading
it does not know, so it reads a record carrying the #286 lines as no record. An evaluator on such a release
never carries a newer record, and its COMMENT voids none, because with no counted record a COMMENT writes
nothing (§ "Voiding"). A release before #290 reads a record carrying `Base` the same way.

**An approval is for one branch** (#290). Changing a PR's base on GitHub moves no commit, but it changes what the merge
brings in: a PR approved into an epic branch and then pointed at `main` would carry the whole epic branch with it.
GitHub also changes the base by itself, when a PR's base branch is merged and deleted. So an APPROVE whose `Base` is not
the PR's current base, or that names none, approves nothing: the merger leaves the PR out of its queue
(`other-base`, or `no-approval-fields` when it names none) or sends it back, the coordinator starts an evaluator, and
the evaluator never carries it (`other-base` in `facts.carry_forward.reasons`). The change of base alone voids nothing:
back on the branch it was judged for, the PR is approved again, unless the record was replaced or voided meanwhile: a
merger run that sent the PR back voids it like any other `leave`, and an evaluation on the new branch replaces it with
its APPROVE or voids it with its COMMENT.

**What this does not cover.** GitHub's merge call can be pinned to a commit but not to a branch. A base changed in the
seconds between the merger's `check` and its merge is not caught: the PR merges into the new branch, and `post-merge`
then reports that it did not merge into the target.

## When it is written

**Every APPROVE writes one**, on every PR type: a carried APPROVE and an epic-integration PR's APPROVE included.
The one exception is an APPROVE whose record no comment can hold even without its carried blocks, or one whose post failed twice: it writes none
and voids the counted record instead (§ "The `BODY_TOO_LONG` fallback", **When the fallback is refused too**).
It is written once the verdict is settled and the merge is decided: **after S5.5**, whose answers can still turn the
verdict, and **after S6**, whose strategy, subject and body the record holds, after any confirmation S6 asked.

**It is written last** (#287), just before the review posts. A record puts the PR in
the merge queue, and the evaluator's `Approve PR` card is the operator's only say on a standard or a story one. So the record waits
for the operator's **Approve**, when that card is asked, and for a last refresh that still shows the gated head. A session
that ends at the card, a last refresh that failed, a PR turned back to draft, a PR pointed at another branch, a head that moved, a security dismissal its thread no longer confirms,
a code review with issues nobody has judged, and a PR an approval may not queue (one that already conflicts, or whose head moved) all leave no new record. Nothing is
lost by waiting: no PR takes a base update at the card.

## The approval time

`Approved at` is a script fact on both sides. The prep reports `facts.carry_forward.approved_at`: the counted
record's approval time when that record's verdict is `APPROVE` and its `Base` is the PR's base, otherwise `null` (no
record, a `COMMENT` record, an APPROVE for another branch or for none, or one written before #286). It is reported on every PR type, before any carry check. The writer passes it
as `--approved-at` when it is non-null. When the flag is absent, `render` stamps the current UTC time.

So the approval time is the first APPROVE's into this branch since the last void. Every later APPROVE that replaces a counted
APPROVE for the same branch keeps it, whether or not the verdict was carried. A void resets it, because a voided record never counts
again (§ "Which record counts"). The writer never composes a time, and never decides in prose whether to keep
one.

**Read it from the latest full prep.** Always take the value from the session's latest full prep: after a base
update, the full prep at the new head. The `--refresh` just before the record reports `null`, and passing that would
stamp a second, later time.

## The recorded merge

`--merge` is S6's strategy. On `squash`, the subject and the body reach `render` as files, never on a shell
line: the subject is built from the PR title, and anyone who opens a PR writes the title. The writer stages the
body and writes the one-line subject with the file-write tool. `render` strips one trailing line feed from the
subject file and refuses any other line break (a carriage return included), and a blank subject, so the merge
line's `$(cat …)` reads exactly the subject recorded. With `--verdict APPROVE`, `render` requires
`--merge` and `--base-file`. With `--verdict COMMENT`, it refuses `--merge`, `--approved-at`, `--base-file` and the squash files. It requires the
two squash files exactly when the strategy is `squash`. Each refusal is a usage error, so a record that would
not parse is never written.

**The branch reaches `render` as a file too** (#290): `--base-file` is `facts.carry_forward.base_path`, which the prep
wrote from GitHub's own answer, under a name made from the branch's, so no other session on the PR can change what this run
recorded. The last refresh before the approval compares the same file with the PR's branch (`--gated-base-file`). Git allows `$(…)` in a branch name, so neither `render` nor a refresh takes the name on a shell line, and the
writer never writes that file itself. The evaluator's `git` commands still take the base by name: that is #303's to close.

**An epic-integration PR's merge card.** The record holds S6's strategy, which the merger offers first on its own
**Merge commit** / **Squash** / **Leave it** card
([`../merger/playbooks/merge-flow.md`](../merger/playbooks/merge-flow.md) §5). The operator's answer there decides the
merge and can differ from the record, and nothing re-renders it.

## Replacing a record

A new APPROVE record replaces the counted one: it is posted with `--delete-marker-id` set to the counted
record's comment id, and `gh_persist.py` posts the new comment before it deletes the old one. Only a record
this account wrote is ever replaced, and only when it has a REST comment id (`comment_id` non-null). The
receipt's `comment_id` is the new record's. A second record survives when this account's delete failed, or
when an APPROVE posted beside a record it could not replace. The newest-wins read below takes the later one
either way.

## Which record counts

`carry_forward.find_record` counts one record per PR, and only one this account wrote:

- written by this account (`author.login` is the viewer) **and** by a trusted author association (`OWNER`,
  `MEMBER` or `COLLABORATOR`, `pipelib.trust`). The association is a further check, never the only one: anyone
  can comment on a PR, and a record decides whether a whole evaluation and its security pass are skipped;
- **never edited** (`includesCreatedEdit` false). An edit keeps the comment's author and `createdAt`, and anyone
  with write access can edit another account's comment, so an edited body is no proof this account wrote it;
- **parsing** (§ "What it holds");
- the **newest by `createdAt`** of this account's trusted records. When that newest one is edited or does not
  parse, no record counts: an older record never stands in for it.

A marked comment by an untrusted author is counted in `facts.carry_forward.untrusted` (with a `MARKER_UNTRUSTED`
notice), and one by another trusted login in `facts.carry_forward.other_account`. Neither is ever parsed.

## Voiding

**A COMMENT voids the record** whenever one is counted: the record the prep reported, or the record this
session posted. That covers the evaluator's own COMMENT verdict, the operator's **Needs Revision** /
**Reject** at S7-gate, and a PR that leaves the merger's queue (its `leave` and `eject` outcomes, and nothing else it
does: a PR it passes over keeps its record). The void renders a `COMMENT` record at the gated head (the
merger's: the head it checked, `Rigor` and `Full rules` copied from the counted record) with no blocks, no branch, no approval time and
no merge, and **rewrites the counted record in place** with `gh_persist.py edit-comment`.

That edit is what voids it. An edited record never counts again, so it is no longer the counted record, and
the next APPROVE posts a fresh record beside it, which stamps a fresh approval time. A counted record whose
comment id is `null` (its URL carried no `#issuecomment-` fragment) cannot be edited. The void then **posts the
COMMENT record as a new comment** with no `--delete-marker-id`, and the newest-wins read takes it over the
APPROVE. With no counted record, a COMMENT writes nothing. So among evaluators on a release carrying #286, an
older APPROVE never outlives a later COMMENT on the same PR, carried or not; an older evaluator reads a record
carrying the #286 lines as no record, so its COMMENT voids none (§ "What it holds", **An older reader**). An epic-integration PR's record is replaced and voided the same way.

## The `BODY_TOO_LONG` fallback

When `gh_persist.py comment` returns a `BODY_TOO_LONG` decision (the carried blocks push the record past the
per-comment cap), the writer handles it without a card. It re-renders with `--inputs none` and without the
three block files, and posts that. **The fallback keeps the approval time and the recorded merge**: the same
`--approved-at`, `--merge`, `--base-file` and squash files, because what was approved, and how to merge it, still has to be
read. The record still replaces the old one, but it can never be carried, so the next base update evaluates in
full. A record missing its blocks would carry an S4 whose plan-threads list no later run can rebuild.

**When the fallback is refused too.** The squash body is the PR body's `## Summary`, which the PR's author writes,
so it can be long enough on its own for the fallback record to pass the cap. A second `BODY_TOO_LONG` means no
record can be written for this APPROVE, and the writer handles it without a card: it voids the counted record, if
there is one, as § "Voiding" says, so no older record outlives this verdict; and it says in the review body that
this APPROVE has no verdict record, so nothing carries it and nothing merges on it, and the next evaluation runs in
full. The evaluator hands off to another evaluation instead of the merger
(`merge: skipped (no-record)`), naming the summary to shorten first. A record whose post failed twice voids the counted one the
same way. A void that fails leaves the older APPROVE counting, so the handoff names that record and says a merger run
could merge on it.
