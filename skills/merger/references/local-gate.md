# The local gate

What to run when `check` answers `local-gate`: this PR's head has no CI, and the repo declares checks of its own. It is
the evaluator's own local gate, run on the head that would merge. Everything it needs is in the answer: `head`,
`worktree`, `base` and `gate`. `<folder>` is `<scratch>/pr-<N>`.

1. **Static checks.** Run `gate.static_checks` in `worktree`, in order, stopping at the first failure.
2. **Tests.** With a `gate.test_target`, dispatch the read-only `Explore` sub-agent per
   [`../../evaluator/references/test-selection-sub-agent.md`](../../evaluator/references/test-selection-sub-agent.md),
   unchanged, giving it `worktree`, `base`, `head`, `gate.pr_type`, `gate.escalation_label` and `gate.test_target`. Print its
   `RATIONALE:`, then run its `COMMAND:` in `worktree`; `(none)` runs nothing and is no failure. With
   `gate.test_target` null, the declared checks are the whole gate. They may include tests, so the summary names the
   commands that ran and does not say that no tests did.

Send each command's output to `<folder>/gate-<i>.log`, in the background when the repo's guidance calls it slow. **If a
command begins with `xcodebuild`** (or a wrapper that runs it), delegate it to the
`apple-platform-build-tools:builder` sub-agent, bounded to running that exact command there and reporting pass or fail
with the first error; otherwise run it inline. Fix nothing, and re-run nothing with other flags: this checks what was
approved.

Then run `check` again with the result and the head it ran at, and keep the flag on every later `check` at that head:

```text
--local-gate pass@<head>      every command exited 0
--local-gate fail@<head>      one did not
```

After a `fail`, `check` answers `eject` (`local-gate-red`). Its detail in the PR comment is the failing command and the
last lines of its log. Post no health-cache comment: the evaluator is its one writer.
