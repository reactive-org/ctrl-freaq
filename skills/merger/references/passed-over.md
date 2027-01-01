# Passed over

What clears each reason the run could not act on a PR for. Its approval stands, and nothing is written for it: another
evaluation would not fix any of these. Read it when a queue entry or a `check` carries a `pass_reason`.

| `pass_reason` | What clears it |
|---|---|
| `no-worktree` | `/ctrl-freaq:workspace-open #<issue>`: the merger never opens one. With a detail from `check`, the worktree is open but its setup commands failed: fix what the detail names, then the same command runs them again |
| `dirty-worktree` | commit or discard the changes in the PR's worktree. With a detail, it says what was found there and left alone while a conflict was being resolved. A merge that a stopped run left in progress is cleared with `git merge --abort` in that worktree, never by committing it: nobody has judged what is there. A commit that run made and never pushed (check that it is the merge of the target) is dropped with `git reset --keep <the PR's head>`, never pushed; a person's own commit is theirs to keep or drop |
| `unpushed-worktree` | push or drop the worktree's extra commits; pushing them needs a fresh evaluation |
| `stale-worktree` | pull the PR's branch in its worktree |
| `fork` | a person merges it on GitHub: this run cannot push to a fork's branch |
| `review-required` | the review another person still owes on GitHub |
| `waits-on` | every story the detail (or the entry's `waits_on`) names having its record in the epic's delivery log, which its own merge writes. Not merged yet: it merges first. Merged with no record, or with two: `/ctrl-freaq:merger #<its PR>` writes a missing one, and a second one has to be deleted. Never going to merge (closed as deferred): `/ctrl-freaq:planner #<epic>` revises the epic plan so that nothing waits for it. Or name this PR (`/ctrl-freaq:merger #<N>`): its card then asks to merge it ahead of them |
| `no-checks` | CI, or static checks declared through `/ctrl-freaq:setup`: nothing here can test the merged result |
