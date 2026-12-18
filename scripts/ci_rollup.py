"""ci_rollup.py — the one CI check-rollup classifier (#283), shared by the evaluator and the resolver.

**Why this module exists.** Two callers classify a check rollup: ``prep_evaluator`` (its S3.2 health gate's
``facts.ci``) and ``ci_failures.py`` (the resolver's CI step, #283, which classifies the pushed head and the
base tip). They must not disagree about what a rollup means, so both call :func:`classify` — the
``sensitive_paths.py`` / ``story_set.py`` promotion pattern: one core, composed in-process by several callers.
There is no CLI surface (no shebang, no ``main()``).

The classification is moved, unchanged, from ``prep_evaluator._classify_ci_rollup`` (which now binds this
module's :func:`classify` under that name), preserving v1's terminal-state vocabulary as
``docs/specs/evaluator.md`` §5.3 records it. :func:`classify_entry` is the per-entry rule factored out of its
loop, so a caller classifying one entry (``ci_failures.py``'s base-tip result for a failing check) applies the
same value sets.

The bounded re-read constants live here too, because both callers bound their wait for checks to register on a
just-pushed head the same way — ``EXPECT_CI_TRIES`` reads ``EXPECT_CI_DELAY`` seconds apart (about 150 s), after
which an empty rollup carries the ``CI_NOT_REGISTERED`` notice — though each runs its own loop and reports the
timeout its own way (the evaluator's ``ci.class`` reads ``pending``; ``ci_failures.py`` reports ``none`` with a
``presence``). A caller reads them from this module at call time, so a test's
patch of ``ci_rollup.EXPECT_CI_*`` reaches it (``prep_evaluator`` binds its own names, which its own tests patch).
"""

# CI rollup classification terminal-state vocabulary (docs/specs/evaluator.md §5.3, preserved
# verbatim from v1's classification rule).
_CI_RUNNING_CHECK_STATUSES = frozenset({"QUEUED", "IN_PROGRESS"})
_CI_RUNNING_CONTEXT_STATE = "PENDING"
_CI_SUCCESS_EQUIVALENT = frozenset({"SUCCESS", "SKIPPED", "NEUTRAL"})
_CI_FAILURE_EQUIVALENT = frozenset(
    {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "STALE"}
)

# The bounded re-read for checks to register on a just-pushed head (#255): ten reads fifteen seconds apart
# (about 150 s) cover a slow CI provider's registration.
EXPECT_CI_TRIES = 10
EXPECT_CI_DELAY = 15

# The notice a bounded re-read carries when no check registered on the head after its last read.
CI_NOT_REGISTERED = "CI_NOT_REGISTERED"

# The three per-entry classes :func:`classify_entry` returns.
ENTRY_RUNNING = "running"
ENTRY_FAILING = "failing"
ENTRY_PASSING = "passing"


def classify_entry(entry):
    """One rollup entry's class: ``"running"``, ``"failing"`` or ``"passing"``.

    A check run reports ``status`` / ``conclusion``; a status context reports ``state``. Queued or in-progress
    checks, a pending status context, and a completed check with no conclusion are ``running``. A terminal value
    in the failure set is ``failing``, one in the success set (skipped and neutral included) is ``passing``, and
    an unrecognised terminal value is ``running`` — still settling, never silently green or red."""
    status = entry.get("status")
    conclusion = entry.get("conclusion")
    state = entry.get("state")  # status-context shape uses `state` instead of `status`/`conclusion`
    if (status is not None and status in _CI_RUNNING_CHECK_STATUSES) or (
        state == _CI_RUNNING_CONTEXT_STATE
    ) or (status == "COMPLETED" and conclusion is None and state is None):
        return ENTRY_RUNNING
    terminal_value = conclusion if conclusion is not None else state
    if terminal_value in _CI_FAILURE_EQUIVALENT:
        return ENTRY_FAILING
    if terminal_value in _CI_SUCCESS_EQUIVALENT:
        return ENTRY_PASSING
    # An unrecognized terminal value defaults to "still settling" rather than silently
    # counting as green or red — matching the spirit of v1's exhaustive enumeration
    # (docs/specs/evaluator.md §5.3 names every value explicitly; an unnamed value is
    # never assumed success-equivalent).
    return ENTRY_RUNNING


def classify(status_check_rollup):
    """Classify a check rollup — ``statusCheckRollup`` (the raw list from gh_pr_gather's PR fetch), or the base tip's
    GraphQL ``statusCheckRollup.contexts`` nodes, which carry the same ``status`` / ``conclusion`` / ``state`` fields
    — into exactly one
    of ``green`` / ``red`` / ``pending`` / ``none``, plus the failing-check-name list when red.
    Preserves v1's exact terminal-state vocabulary (docs/specs/evaluator.md §5.3) — this is a
    CLASSIFICATION only; it never blocks/watches a pending rollup to settle it (v1's own rule:
    "Do NOT route this through the executor sub-agent ... run it from the main loop" — the v2 analogue is
    "not synchronously inside a one-shot prep script"; the evaluator playbook and the resolver's CI step
    decide whether/how to wait, using this fact as their starting point). The one CI wait a caller makes is
    narrower (#255): a bounded re-read (``EXPECT_CI_TRIES``) until any check has registered on a just-pushed
    head — never until one finishes.
    """
    if not status_check_rollup:
        return "none", []

    has_running = False
    has_failing = False
    fail_checks = []
    for entry in status_check_rollup:
        cls = classify_entry(entry)
        if cls == ENTRY_RUNNING:
            has_running = True
        elif cls == ENTRY_FAILING:
            has_failing = True
            fail_checks.append(entry.get("name") or entry.get("context") or "(unnamed check)")

    if has_running:
        return "pending", []
    if has_failing:
        return "red", fail_checks
    return "green", []
