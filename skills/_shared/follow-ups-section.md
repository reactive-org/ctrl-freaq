# `## Follow-ups` section — shared contract

The `## Follow-ups` section of a PR body records what the PR deferred: one line per **filed** issue, one per
finding still **to file**, plus any **procedural notes** the pipeline captured instead of filing. This file is the single source
of truth for its line format. Three skills write it — the `resolver` (its URL weave,
`resolver/references/follow-up-tracking.md`), the `evaluator` (its residual filing after a merge, or its
`To file:` lines on an approval the merger will merge) and the `merger` (which files those lines) —
and one script reads it: `scripts/parse.py` `scan_follow_ups`, which `prep_evaluator` composes into an
epic-integration PR's `facts.epic.residue` (the deferrals the epic's merged story PRs left).

## Why it exists

The residue reads every merged story PR's section to find the deferrals that may block the epic's
integration. Without a line grammar the reader cannot tell a filed deferral from a note that merely
mentions an issue (an open `question` issue cited in a procedural note read as an open deferral), and
cannot tell which polish ledger entries a filed issue carries — so a `file` entry kept blocking the
epic after its issue had shipped.

## Format

```
## Follow-ups
- Filed: #301 — cache invalidation on cold start · covers P1.2, P2.1
- Filed: https://github.com/octo/widgets/issues/302 — retry budget for the sync client
- To file: bug — the retry timer keeps running after a cancelled sync (`scripts/sync.py`)
- Note: the importer's batch size was tuned against the staging data set; revisit once #61 is answered
```

- **`- Filed: <ref> — <title>`** — one line per filed issue, which is one per filing **group**
  (`follow-up-filing.md` "Grouping"), never one per item. `<ref>` is `#<N>` or the issue's full URL in
  this repo — no other form is read.
- **` · covers <ids>`** — appended when the group files `## Polish` ledger entries
  ([`polish-ledger.md`](polish-ledger.md)): every ledger id the issue carries, comma-separated. It is
  what ties a `file` entry to its issue, so the residue reads the deferral once, through the issue, and
  sees it resolved when the issue closes or is adopted as a story. Omit it for a group with no ledger
  entries (a review-deferred defect, a retry-ladder deferral).
- **`- To file: <type> — <item>`** — one line per finding, or per `Note:` line that warrants an issue, that an approval leaves for after the merge (#287).
  `<type>` is one of [`follow-up-filing.md`](follow-up-filing.md)'s `Type:` values, and `<item>` is the finding on
  one line, in that file's item terms. The `evaluator` writes it when it approves a PR the `merger` merges, because
  its own session ends before the merge. The `merger` files each one after the merge and replaces the line
  with the `Filed:` line. An issue the item mentions is **not** a filed deferral. The writer keeps the bullet to one
  line; a reader takes indented text under it as part of the item, and the `Filed:` line replaces all of it.
- **`- Note: <text>`** — a procedural note (`follow-up-tracking.md` "capture in PR body"): something
  the next session should know that is not worth an issue. An issue it mentions is **not** a deferral.

## Rules

- **Writers add, never rewrite.** Each filing appends its `Filed:` lines, except that one covering `To file:` lines replaces
  them. An evaluation that approves again re-checks the `To file:` lines an earlier approval
  left when the `merger` merges the PR: it adds no second line for a finding, or for a `Note:` line that warrants an issue, that one already records, and removes one that no longer holds at head or that a
  `Filed:` line covers: the PR was reworked in between, and
  the merger files what it finds without judging it. On a standard PR since retargeted to
  another branch that is not an epic's, the `evaluator`'s residual filing after its own merge takes them (`evaluator/playbooks/standard.md`).
  Retargeted onto an epic branch it is a story PR, whose route reads no `To file:` line: nothing files them and the epic's
  residue does not list them, so they stay in the body for the operator to file, until the merger merges story PRs too (#290). A `Filed:` line is never removed when
  its issue closes — the issue's state is the live fact, read at evaluation time.
- **Writes go through the single write path** — the staged body through `gh_persist.py edit-pr-body`,
  or the resolver's staged `pr.md` on a fresh PR.
- **Reading is lenient.** `scan_follow_ups` takes `Filed:` lines, `To file:` lines (as `to_file`; one whose type is
  not in the set keeps its text and reads with no type) and, for PR bodies written before this
  contract (4.37.0), any other bullet's issue references — but never a `Note:` line or its indented
  continuation, nor a line under a legacy *Procedural notes* label. `Filed:` and `To file:` bullets are the exception:
  they are read wherever in the section they stand, nested or under that label included, since the merger replaces one
  with the other in place. It never raises.
