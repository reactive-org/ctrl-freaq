#!/usr/bin/env python3
"""merge_route.py — what a merger run does next with one approved PR (#287).

``prep_merger.py`` locks a target branch and builds the queue; this script is called once per step for each PR in
it. Every answer is read from GitHub and the PR's own work worktree at that moment, so a gate is never judged from an
older read. The prompt runs the step it is told and never chooses one.

Subcommands, all ``merge_route.py <subcommand> <owner/repo> [<PR>] --target <branch> --token <lock token>``:

- ``check`` answers with one ``step`` (:data:`STEPS`) and, at ``route``, one ``outcome`` (:data:`OUTCOMES`) with its
  ``reasons``. It composes the evaluator prep's own assembly (``prep_evaluator.assemble_facts``) at the PR's current
  head, so the merger and the evaluator read each live gate the same way. :func:`derive_route` holds the table.
- ``update`` brings a moved base into the PR's branch (``workspace.py sync-base``'s core) in the PR's worktree.
- ``resolve-start``, ``resolve-commit`` and ``resolve-push`` bring in one that conflicts (#289): they begin the merge, commit
  what a sub-agent made of it, and push that once three others have judged it.
- ``post-merge`` reports what a merged PR still owes: slices to close, findings and polish groups to file, and, into an
  epic branch, the story to record in the epic's delivery log and close.
- ``delivery-entry`` renders that record and answers which write puts it on the epic (:data:`WRITES`).
- ``release`` gives the target's lock back.

**Nothing merges on an unread fact.** ``merge`` is reached only by falling through every rule. (A merge state GitHub has not
computed yet, ``UNKNOWN``, is not one: it falls through, and GitHub itself refuses a pinned merge it blocks.) A fact missing from the
assembled block, and a read that failed twice, is ``leave``: as ``gate-unread``, or under the reason of the gate or step it
feeds (``threads-unread``, ``rigor-raised``, ``forced-ask``, ``update-refused``). The narrow re-check is such a read, and so is the PR's branch, read again
last, just before ``merge`` or ``ask`` is answered: the merge call cannot pin it. The
evaluator's assembly turns some failed
reads into a strict value and a notice: those facts are assembled once more before they can cost an approval.

**The narrow re-check** (#288). An approval whose only carry-forward failures are :data:`RECHECK_REASONS` still covers the
PR when :func:`narrow_recheck` passes: its own change to every file is the one approved, and the target changed none of
its tests: the files it changes that its plan's test plan names by a path, folder, file name or test id, in prose, a
command or a link as well as in backticks (:func:`_names_file` says which forms count). A test the plan names and the PR
did not change is not one of them. It compares and runs nothing: CI on the combined head, or the declared checks where
there is no CI, is all that tests the two together. Every live gate a moved head owes is read there too.

**A conflict is resolved, measured and then pushed** (#289). ``check`` sees it before anything is touched and answers
``resolve``, unless the PR could not merge on the result anyway (:func:`resolution_refusal`). One sub-agent edits the
conflicted files and nothing else. The commit's remerge diff, what it changed beyond git's own merge, is what the others
judge, before the push. What they said is kept in a ledger by merge commit, so the approval covers a head holding a
resolution only when this tool made and measured that very commit; ``resolved-conflict`` then goes through the same narrow
re-check, which skips only the files the resolution wrote, and only across its own merge. A reason to ask
(:data:`ASK_REASONS`) makes the last answer ``ask`` until ``--accept-resolution`` names that commit.

**The target is any branch** (#290). Into an epic branch a story also waits for the stories its epic plan puts before it
(``facts.epic.waits_on``): until they merge it is passed over, its approval kept, unless the operator accepted that very
wait on the up-front card (``--accept-waits-on``). GitHub records no closing reference on a PR into a branch other than
the default one, so there the branch's own issue is the PR's (:func:`_judged_issues`, :func:`_pr_issues`).

**Only ``leave`` and ``eject`` remove an approval**, and this script removes none itself: it writes nothing to GitHub
but the push of ``update`` and of ``resolve-push``. ``pass-over`` and ``gone`` leave the record standing.

**The lock.** Every call takes ``--token`` and is refused (``TARGET_LOCKED``) once the lock file no longer holds it,
tested again before the answer: a ``check`` can wait minutes, and a run whose lock was taken over meanwhile must not
be told to merge.

State lives in ``<scratch>/pr-<N>/``: ``state.json`` (the two counts and the accepted resolutions, which a new token resets),
``resolving.json`` (the one resolution in flight, and whose it is), ``resolutions.json`` (the ledger), ``resolution-<sha>.diff``
and ``resolution-<sha>-files.txt`` (the evidence of each),
``checks.json`` (the CI checks an updated head must show again, until that head is itself approved), ``check.json`` (the
whole facts block an answer was derived from, ``evidence_path``), the squash subject and body to merge with, and the
stderr of a read that failed. Only the compact answer reaches stdout.

Always ``ok`` but for ``TARGET_LOCKED`` and ``AUTH_REQUIRED``. Exit 2 on a usage error; exit 1, stderr and no envelope
on an untrusted lock path or scratch dir.
"""

import argparse
import contextlib
import fnmatch
import html
import io
import json
import posixpath
import re
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import blast_radius  # noqa: E402
import branching  # noqa: E402
import carry_forward  # noqa: E402
import ci_failures  # noqa: E402
import ci_rollup  # noqa: E402
import delivery_log  # noqa: E402
import doc_catalogue  # noqa: E402
import gh_gather  # noqa: E402
import merger_lock  # noqa: E402
import parse  # noqa: E402
import plan_parts  # noqa: E402
import prep_evaluator  # noqa: E402
import review_threads  # noqa: E402
import rigor  # noqa: E402
import sensitive_paths  # noqa: E402
import story_set  # noqa: E402
import workspace  # noqa: E402
from pipelib import atomic, process, trust  # noqa: E402
from pipelib.decisions import AUTH_REQUIRED, TARGET_LOCKED, WORKSPACE_MISMATCH, needs_decision  # noqa: E402
from pipelib.envelope import EXIT_OK, emit_needs_decision, emit_ok  # noqa: E402
from pipelib.spill import read_section  # noqa: E402
from pipelib.thread import load_thread  # noqa: E402

# What the run does next. `route` is the only one that carries an outcome.
STEPS = ("update", "resolve", "wait-ci", "local-gate", "pass-over", "route", "gone")

# Where a PR ends up. A later rule story adds conditions under which a PR reaches one, never another outcome.
OUTCOMES = ("merge", "ask", "leave", "eject")

# Why the run cannot act on a PR though its approval stands: conditions another evaluation would not fix. `no-worktree` is no
# usable one: none open, or one whose setup commands failed, which only `check`'s own assembly runs and can see. `waits-on`
# is a story whose epic plan puts a story that has not merged before it.
PASS_REASONS = ("no-worktree", "dirty-worktree", "unpushed-worktree", "stale-worktree", "fork", "review-required",
                "no-checks", "waits-on")

# Why an approval no longer holds, beside the `carry_forward.CARRY_REASONS` names. `operator` and `merge-refused` are
# the prompt's: the operator's Leave it answer, and a merge GitHub refused twice at one head.
LEAVE_REASONS = (
    "draft", "no-record", "head-moved", "operator", "threads-unread", "threads", "security-open", "blocked-by",
    "changes-requested", "code-review-open", "design-hold", "design-check-owed", "highlight-owed", "new-flags",
    "forced-ask", "gate-unread", "blocked", "update-bound", "update-refused", "ci-not-registered", "merge-refused",
    "recheck-failed",
)

# The carry-forward reasons a passed narrow re-check stands in for (#288, #289). Any other one still leaves.
RECHECK_REASONS = ("resolved-conflict", "base-touches-pr-file")

# Why a PR goes back to the resolver. `conflict` is one nobody tried to resolve, `resolution-failed` one this run did.
EJECT_REASONS = ("ci-red", "local-gate-red", "conflict", "resolution-failed", "base-moved")

# Why a resolved conflict needs the operator's answer before it merges (#289): the only three things they are asked about.
ASK_REASONS = ("resolution-sensitive", "resolution-raised", "resolution-not-mechanical")

# What a resolve call answers beside a null `step`. `clean`: there is nothing to resolve (any more), so `check` decides.
# `unread`: the sub-agents' replies named in `resolution.unread` could not be read, and the commit is kept.
RESOLVE_RESULTS = ("started", "clean", "committed", "unread", "pushed")

# How a story's record reaches its epic, one `gh_persist.py` command each: a new comment, its own comment rewritten, the
# legacy comment reposted with its line changed, or nothing, since the record names the PR or one that merged later.
WRITES = ("comment", "edit-comment", "replace-legacy", "none")

# Base updates of one PR in one run, and consecutive reads of one head with a check still missing.
BASE_UPDATE_BOUND = 3
UNREGISTERED_BOUND = 3

EPIC_INTEGRATION = "epic-integration"
STORY = "story"

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
# What a target may be called. Git allows `$(...)` and backticks in a branch name, and the prompts put it on a shell line.
_TARGET_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_LOCAL_GATE_RE = re.compile(r"^(pass|fail)@([0-9a-f]{40})$")
# The marketplace `code-review` command's comment, with or without its heading; "No issues found" never matches.
_CODE_REVIEW_RE = re.compile(r"\A\s*(?:#+[ \t]*Code review[ \t]*\r?\n)?\s*Found [1-9][0-9]* issues?:", re.IGNORECASE)
_ALL_GREEN = "all green ✅"
# Beside `inputs-changed` when nothing changed: such an approval always reads so.
_NO_INPUTS_DETAIL = ("the approval recorded no issue or plan, so it holds only at the head it was given at, with the "
                     "target's tip in it")
# A polish note's `group: <filing group>`, wherever the note's writer put it: after `auto: `, a `;`, a ` · ` or a ` — `.
_GROUP_RE = re.compile(r"(?:^|[\s;])group:\s*(.+?)\s*(?:;| · | — |$)")

_PR_FIELDS = ("number,title,url,state,isDraft,isCrossRepository,baseRefName,baseRefOid,headRefName,headRefOid,reviewDecision,"
              "author,body,closingIssuesReferences,mergeCommit,mergedAt,mergeStateStatus,statusCheckRollup")

# What a composed core raises when a read fails. A programming error is none of these and stays a crash.
_READ_FAILURES = (SystemExit, OSError, RuntimeError, ValueError)


class _Decision(Exception):
    """A decision this script passes on: ``AUTH_REQUIRED``."""

    def __init__(self, decision):
        super().__init__(decision["code"])
        self.decision = decision


class _Unread(Exception):
    """A fact the route needs is missing."""


# ---------------------------------------------------------------------------
# Shared with prep_merger.py
# ---------------------------------------------------------------------------


def locked_decision(target, holder):
    """The ``TARGET_LOCKED`` decision (architecture.md §3): who holds ``target``, or, with no ``holder``, that nobody
    does any more."""
    holder = holder or {"token": None, "started_at": None, "pr": None}
    if holder["token"] is None:
        summary = "this merger run does not hold %s, and no other run does any more" % target
        options = ["start the merger again without a token; it takes the lock and reads the queue afresh"]
    else:
        summary = "another merger run holds %s (started %s)" % (target, holder["started_at"])
        options = [
            "wait for the other merger to finish, then start this one again",
            "take the lock over, only once you have confirmed that merger's session is gone",
        ]
    return needs_decision(
        TARGET_LOCKED, summary=summary,
        context={"target": target, "started_at": holder["started_at"], "pr": holder["pr"],
                 "holder_token": holder["token"]},
        options=options,
    )


def lock_unreadable(repo, target, lock_dir):
    """Exit 1 on a lock path that cannot be trusted: it is never read as "no merger is running"."""
    sys.stderr.write("MERGER_LOCK_UNREADABLE: %s cannot be trusted, read or written\n"
                     % merger_lock.lock_path(repo, target, lock_dir))
    sys.exit(1)


def trusted_dir(path):
    """``path`` as a directory only this account could have written, created when missing; else exit 1."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    if not ci_failures.scratch_trusted(path):
        sys.stderr.write("MERGER_SCRATCH_UNTRUSTED: %s is not owned by this user, is a symlink, or is writable by "
                         "another account\n" % path)
        sys.exit(1)
    return path


def safe_target(name):
    """Whether a branch may be a merge target: its name is safe on a command line."""
    return _TARGET_RE.fullmatch(name) is not None


def read_default_branch(repo, root):
    """The repo's default branch. Raises :class:`_Decision` on ``AUTH_REQUIRED``; any other failed read exits 1 or raises."""
    _config, branch, decision = prep_evaluator._fetch_repo_merge_config(repo, root)
    if decision is not None:
        raise _Decision(decision)
    if not branch:
        raise RuntimeError("GitHub reported no default branch for %s" % repo)
    return branch


def read_pr(repo, number, cwd=None):
    """One PR's own fields (:data:`_PR_FIELDS`). Raises :class:`_Decision` on ``AUTH_REQUIRED`` and exits 1 on any
    other failed read."""
    result = process.run(["gh", "pr", "view", str(number), "--repo", repo, "--json", _PR_FIELDS], cwd=cwd)
    if result.auth_required:
        raise _Decision(prep_evaluator._auth_decision(result))
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        sys.exit(1)
    return json.loads(result.stdout)


def waits_unread(epic):
    """Why ``facts.epic.waits_on`` is ``None``, and what clears it: the epic was not read, or it carries two plans. Pure."""
    if epic.get("stories_source", "unavailable") == "unavailable":
        return "epic.waits_on: the epic could not be read"
    return ("epic #%d has more than one plan comment, so what its stories wait for is unknown: delete the stale one first"
            % epic["number"])


def read_issue(number, repo, folder):
    """One issue's ``gh_gather`` envelope, its spills in ``folder``. Raises :class:`_Decision` on ``AUTH_REQUIRED``, and
    :class:`_Unread` on any other failed read, a number that is no issue included."""
    _code, envelope = gh_gather.run(str(number), repo, scratch_dir=str(folder), stream=prep_evaluator._DiscardStream())
    if envelope is None:
        raise _Unread("#%s could not be read" % number)
    if envelope["status"] == "needs_decision":
        if envelope["decision"]["code"] == AUTH_REQUIRED:
            raise _Decision(envelope["decision"])
        raise _Unread(envelope["decision"]["summary"])
    return envelope


def read_pass_reason(root, pr, expected_head=None):
    """``(worktree path | None, reason | None)``: every :data:`PASS_REASONS` condition but ``no-checks`` and ``waits-on``, for ``pr``
    (its ``isCrossRepository``, ``headRefName``, ``headRefOid`` and ``reviewDecision``).

    ``expected_head`` is the head this run just pushed, which GitHub may not report yet. The fork test comes first,
    since a fork's branch name can match a local worktree of another branch's work."""
    if pr["isCrossRepository"]:
        return None, "fork"
    branch = pr["headRefName"]
    path = workspace._work_path(root, branch)
    entry = workspace._find_worktree_at_path(workspace._list_worktrees(root), path)
    if entry is None or entry["branch"] != branch or not path.is_dir():
        return None, "no-worktree"
    path = str(path)
    if workspace._is_dirty(path):
        return path, "dirty-worktree"
    head = expected_head or pr["headRefOid"]
    if workspace._current_sha(path) != head:
        # A head this clone does not have reads as not contained: the worktree is behind it.
        return path, "unpushed-worktree" if workspace.contains_commit(path, head) is True else "stale-worktree"
    if pr["reviewDecision"] == "REVIEW_REQUIRED":
        return path, "review-required"
    return path, None


# ---------------------------------------------------------------------------
# The counts
# ---------------------------------------------------------------------------


def _read_state(folder, token):
    """``state.json``, or fresh counts when it is absent, unreadable or another run's."""
    fresh = {"token": token, "updates": 0, "unregistered_head": None, "unregistered": 0, "accepted": []}
    try:
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fresh
    if not isinstance(state, dict) or set(state) != set(fresh) or state["token"] != token:
        return fresh
    if type(state["updates"]) is not int or type(state["unregistered"]) is not int or not isinstance(state["accepted"], list):
        return fresh
    return state


def _write_json(path, value):
    atomic.write_text(path, json.dumps(value, ensure_ascii=False, indent=1) + "\n", ".%s-" % path.stem)


def _count_unregistered(folder, token, head, missing):
    """How many consecutive reads of ``head``, this one included, ended with a check still ``missing``: none at all
    registered (the assembly's ``CI_NOT_REGISTERED``), or not every one the head before the update had."""
    state = _read_state(folder, token)
    if missing:
        state["unregistered"] = state["unregistered"] + 1 if state["unregistered_head"] == head else 1
        state["unregistered_head"] = head
    else:
        state["unregistered"], state["unregistered_head"] = 0, None
    _write_json(folder / "state.json", state)
    return state


def _accept(folder, token, merges):
    """Record the resolutions the operator has just accepted, and give the PR its base updates back: one that spent
    :data:`BASE_UPDATE_BOUND` before the card would otherwise lose its approval straight after they said to merge it. Only
    the first ``check`` that carries an answer does so."""
    state = _read_state(folder, token)
    fresh = merges.difference(state["accepted"])
    if fresh:
        _write_json(folder / "state.json", dict(state, updates=0, accepted=sorted(fresh.union(state["accepted"]))))


def _check_names(rollup):
    """``{(kind, workflow, name)}`` of every check registered in ``rollup``."""
    return {ci_failures._head_entry_key(entry) for entry in rollup or []}


def _expected_checks(folder, worktree, head, pushing=False):
    """The checks the head before ``head`` had, when ``head`` is the base update made on it, else an empty set.

    ``pushing`` is a call about to push onto ``head``: a list that names ``head`` itself is then one that an earlier such call
    wrote and was stopped before its push landed, and what it listed is still owed. To any other call that list is the
    newer head's, and a check of this one must neither read nor remove it.

    They belong to the head and not to the run that made it: a run that died after its push leaves the next one the
    same half-registered checks. :func:`build_update` names the updated head, which is its merge commit's first
    parent. They end once ``head`` is itself approved: :func:`build_check` then removes the list."""
    try:
        kept = json.loads((folder / "checks.json").read_text(encoding="utf-8"))
        names = {tuple(name) for name in kept["names"]}
        if pushing and kept["head"] == head:
            return names
        return names if workspace._git_stdout(["rev-parse", head + "^1"], worktree) == kept["head"] else set()
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def _fetch(worktree, *branches):
    """Fetch ``branches`` from ``origin``; a failure is a failed read."""
    fetched = workspace._git(["fetch", "origin", *branches], worktree)
    if fetched.returncode != 0:
        sys.stderr.write(fetched.stderr)
        raise _Unread("%s could not be fetched" % " and ".join(branches))


def _late_checks(repo, number, root, expected, pr, facts):
    """``(late, missing)``: the ``expected`` checks not registered when the facts were read, and those still not
    registered after a bounded wait.

    Checks register on a pushed head one by one, so a rollup holding only the fast ones can read ``green`` before the
    slow ones exist. ``pr`` was read before the facts, so a check it lists at this head was in their rollup too. A late
    check that appears during the wait still needs a fresh read, since the facts' ``ci.class`` never saw it."""
    head = facts["pr"]["headRefOid"]

    def absent(view):
        return expected - _check_names(view["statusCheckRollup"]) if view["headRefOid"] == head else expected

    late = missing = absent(pr)
    if not late or facts["ci"]["class"] in ("pending", "red"):
        return late, set()  # a running rollup still grows, and a red one is already decided
    for _ in range(ci_rollup.EXPECT_CI_TRIES):
        time.sleep(ci_rollup.EXPECT_CI_DELAY)
        missing = absent(read_pr(repo, number, cwd=root))
        if not missing:
            break
    return late, missing


def _settled_merge_state(repo, number, root, head):
    """GitHub's merge state once it no longer reads ``DIRTY`` at ``head``, or ``DIRTY`` after a bounded wait.

    GitHub works it out in the background, and a PR whose conflict was just resolved was ``DIRTY`` until that push. It is
    asked only when ``head`` holds the target's tip, where ``git`` says that nothing conflicts."""
    for _ in range(ci_rollup.EXPECT_CI_TRIES):
        time.sleep(ci_rollup.EXPECT_CI_DELAY)
        now = read_pr(repo, number, cwd=root)
        if now["headRefOid"] != head or now["mergeStateStatus"] != "DIRTY":
            return now["mergeStateStatus"]
    return "DIRTY"


# ---------------------------------------------------------------------------
# The route table
# ---------------------------------------------------------------------------


def _need(value, *keys):
    """``value[key][key]…``, or :class:`_Unread` naming the path when a key is absent or anything on it is ``None``."""
    for index, key in enumerate(keys):
        value = value.get(key) if isinstance(value, dict) else None
        if value is None:
            raise _Unread(".".join(str(k) for k in keys[:index + 1]))
    return value


def _setup_detail(setup):
    """What a failed ``<!-- worktree-setup -->`` run says of itself. Its output stays in the evidence file."""
    failure = setup.get("first_failure") or {}
    return "the worktree is open but its setup failed%s" % (
        " at step %s: %s" % (failure.get("step"), failure["command"]) if failure.get("command") else "")


def gating_threads(threads):
    """The threads that hold an approval, by the evaluator's gating rule
    (``skills/evaluator/references/review-threads.md`` §5)."""
    return [
        t for t in threads
        if t["state"] != "accepted" and not t["replaced"] and not t["retired"]
        and not (t["advisory"] and t["state"] in ("unreviewed", "superseded"))
    ]


def _thread_ref(thread):
    return "F%d" % thread["f"] if thread.get("f") is not None else thread.get("url")


def _security_open(security):
    """The ``SEC-<n>`` ids that still hold the merge, and any line of the record no reader could parse."""
    held = list(security["unparsed"])
    for entry in security["entries"]:
        if entry["disposition"] == "open":
            held.append(entry["id"])
        elif entry["disposition"] == "dismissed":
            cited = entry["thread"]
            if not (cited["confirmed"] is True if cited else security["dismissals_trusted"]):
                held.append(entry["id"])
    return held


def _code_review_open(conversation, since):
    """The ``code-review`` comments that found issues and postdate the approval, whoever posted them: the command posts
    under whichever account ran it, a bot's included. One with no time counts as newer."""
    return [c.get("url") for c in conversation
            if (not c.get("createdAt") or c["createdAt"] >= since) and _CODE_REVIEW_RE.match(c.get("body") or "")]


def uncovered_reasons(reasons, inputs, tip_missing):
    """Why the approval does not cover any PR but an epic-integration one as it stands: ``[]`` when it does, else ``reasons`` unchanged.

    ``reasons`` is ``facts.carry_forward.reasons`` and ``inputs`` the record's. An approval that recorded no issue or
    plan (``Inputs: none``) always reads ``inputs-changed``, so without this exception it could never merge, and
    neither could the next one. It covers the head it was given at, while the target's tip is in that head
    (``tip_missing`` false, from the tip as ``git`` just fetched it), and no other head: it can never be carried. What
    that gives up is noticing an issue edited or linked since. An approval that did record them keeps the plain rule.
    Pure."""
    if reasons in ([], ["same-head"]):
        return []
    if (inputs == carry_forward.NO_INPUTS and "same-head" in reasons and not tip_missing
            and set(reasons) <= {"same-head", "no-inputs", "inputs-changed"}):
        return []
    return reasons


def needs_recheck(reasons):
    """Whether the narrow re-check decides for the approval: ``reasons`` (``facts.carry_forward.reasons``) is non-empty and
    holds nothing outside :data:`RECHECK_REASONS`. Pure."""
    return bool(reasons) and set(reasons) <= set(RECHECK_REASONS)


def _recheck_detail(recheck):
    """Which comparison of a failed re-check failed, and on which files."""
    said = []
    if recheck["moved"]:
        said.append("this PR's own change is not the one approved in %s" % ", ".join(recheck["moved"]))
    if recheck["tests"]:
        said.append("the target changed files of this PR that its test plan names: %s" % ", ".join(recheck["tests"]))
    if not recheck["plan"]:
        said.append("no plan that could be read in full says which files are this PR's tests")
    return "; ".join(said)


def _live_gates(facts, record, conversation, flags, author_trusted, asked):
    """``[(reason, detail)]`` for every live gate that fails at this head: the evaluator's
    ``skills/evaluator/references/base-update.md`` §4 "Still run at the new head" list. A missing fact raises
    :class:`_Unread`. ``asked`` (:func:`asked_about`) names the threads and flag keys the operator is asked about on the
    resolution's own card instead; ``None`` excuses nothing."""
    failed = []
    asked = asked or {"threads": [], "keys": []}
    # `same-head` is listed whenever the approved head is this one, so this holds whichever rule let a moved head through.
    # `holds` would not: it is false at a re-checked head, and every gate below would be skipped.
    moved = facts["pr_type"] != EPIC_INTEGRATION and "same-head" not in _need(facts, "carry_forward", "reasons")

    threads = _need(facts, "review_threads")
    if not _need(threads, "available") or _need(threads, "truncated"):
        failed.append(("threads-unread", None))
    else:
        refs = [_thread_ref(t) for t in gating_threads(_need(threads, "threads")) if t["url"] not in asked["threads"]]
        if refs:
            failed.append(("threads", ", ".join(refs)))
        owed = [str(p["phase"]) for p in _need(facts, "highlights", "phases")
                if p["thread"] is None and (not p["reviewed"] or p["retired"])]
        if owed:
            failed.append(("highlight-owed", "phase %s" % ", ".join(owed)))

    _need(facts, "security", "entries")
    held = _security_open(facts["security"])
    if held:
        failed.append(("security-open", ", ".join(held)))

    blockers = ["#%s" % b.get("number") for listed in _need(facts, "blocked_by").values() for b in listed
                if (b.get("state") or "OPEN").upper() == "OPEN"]
    if blockers:
        failed.append(("blocked-by", ", ".join(blockers)))

    if "reviewDecision" not in _need(facts, "pr"):
        raise _Unread("pr.reviewDecision")
    if facts["pr"]["reviewDecision"] == "CHANGES_REQUESTED":
        failed.append(("changes-requested", None))

    open_reviews = _code_review_open(conversation, _need(record, "created_at"))
    if open_reviews:
        failed.append(("code-review-open", ", ".join(str(url) for url in open_reviews)))

    if "design" not in facts:
        raise _Unread("design")
    if facts["design"] is not None:
        check = _need(facts, "design", "check")
        if check == "hold":
            failed.append(("design-hold", None))
        elif check == "run" and moved:
            failed.append(("design-check-owed", None))

    if moved:
        if flags is None:
            # They are read over the threads, so unread threads already say why.
            if not any(reason == "threads-unread" for reason, _detail in failed):
                raise _Unread("flags")
        elif flags.get("unread"):
            failed.append(("gate-unread", flags["unread"]))
        else:
            owed = [key for key in flags["new"] if key not in asked["keys"]] + flags["untriaged"]
            if owed:
                failed.append(("new-flags", ", ".join(owed)))
        # A sensitive match puts the record on `full` rules, so a forced ask first seen here has already failed
        # carry-forward (`rigor-raised`), and one seen before was asked on the evaluator's Approve card. Below `full`,
        # one other thing puts a record on `full` rules and so hides which it was: an author who was not trusted, or not
        # read, at the approval. The author is read now, so one trusted since then merges unasked: an accepted gap (#287).
        policy = _need(facts, "config", "merge_policy").get(facts["pr_type"], "ask")
        if (_need(facts, "config", "sensitive_paths", "forced_ask") and policy == "auto"
                and _need(record, "rigor") != "full" and not author_trusted):
            failed.append(("forced-ask", None))
    return failed


def derive_route(facts, *, pass_reason, record, conversation, flags, updates, unregistered, cache_green, tip_missing,
                 author_trusted, late_checks=False, local_gate=None, recheck=None, accepted_waits=frozenset(), conflict=None,
                 asked=None):
    """``(step, outcome | None, [(reason, detail)])``: the route table, the first rule that matches deciding.

    ``facts`` is ``prep_evaluator.assemble_facts``' block. The rest is what it does not carry: ``pass_reason`` from
    :func:`read_pass_reason`; ``record`` from ``carry_forward.approved_record`` over ``conversation``, this read's PR
    comments; ``flags`` from :func:`rerun_flags`, or ``{"unread": why}``, ``None`` unless the approval may
    still cover a moved head; ``recheck`` from :func:`narrow_recheck`, or ``{"unread": why}``, ``None`` unless
    :func:`needs_recheck`; the two counts; ``cache_green``, whether the evaluator's health cache reads all green at this head;
    ``tip_missing``, whether the head lacks the target's tip as ``git`` just fetched it, since GitHub's compare can lag
    the merge before this one; ``author_trusted``, from :func:`_author_trusted`; ``late_checks``, whether a check of the
    head before the update was not registered yet (:func:`_late_checks`); ``local_gate``, the ``(result, head)`` the run
    passed back; ``accepted_waits``, the stories the operator let this PR merge ahead of; ``conflict``, from
    :func:`read_conflict` or ``{"unread": why}``, ``None`` when the head holds the target's tip; ``asked``, from
    :func:`asked_about`, ``None`` when it was not read.

    At rule 3 a passed re-check goes on to rule 4 like an approval that carried; a failed one is ``recheck-failed`` alone,
    one not read is ``gate-unread``, and one that found a resolution this tool did not measure leaves with the
    carry-forward's own reasons. At rule 5 a conflict is resolved, or ejects when :func:`resolution_refusal` says it
    could not merge anyway. Rule 8 asks about each measured resolution that has a reason and no answer yet. Rules 3 and 4 come before the base update and CI, so a PR that cannot merge is never told to update or to wait for
    CI. Reading its facts can still take one bounded wait for late checks (:func:`_late_checks`), before this table runs.
    Every later check reads them again, so they hold at the head that merges. Pure."""
    try:
        return _derive(facts, pass_reason, record, conversation, flags, updates, unregistered, cache_green,
                       tip_missing, author_trusted, late_checks, local_gate, recheck, accepted_waits, conflict, asked)
    except _Unread as exc:
        return "route", "leave", [("gate-unread", str(exc))]


def waits_detail(waits):
    """The stories ``waits`` names, each with its gate and its condition."""
    return "; ".join("#%d (%s)%s" % (wait["story"], wait["gate"],
                                     ", if %s" % wait["condition"] if wait["condition"] else "") for wait in waits)


def _derive(facts, pass_reason, record, conversation, flags, updates, unregistered, cache_green, tip_missing,
            author_trusted, late_checks, local_gate, recheck, accepted_waits, conflict, asked):
    # 1. No longer open.
    if _need(facts, "target", "state") != "OPEN":
        return "gone", None, []
    integration = _need(facts, "pr_type") == EPIC_INTEGRATION
    head = _need(facts, "pr", "headRefOid")
    ci = _need(facts, "ci", "class")
    base_moved = _need(facts, "merge_guard", "base_moved") or tip_missing
    runnable_checks = bool(_need(facts, "config", "static_checks"))  # the legacy block's list when only it is declared

    # 2. The run cannot act on it. A setup that failed comes first: it can leave files behind, and `dirty-worktree` would
    #    name the wrong remedy. With the base moved, an update would push a head nothing can check, whatever the
    #    cache says of this one. A late check proves there is CI to wait for. An integration PR is never updated, so
    #    rule 5 decides it.
    setup = _need(facts, "workspace", "setup")
    if not _need(facts, "workspace", "setup", "succeeded"):
        return "pass-over", None, [("no-worktree", _setup_detail(setup))]
    if pass_reason is not None:
        return "pass-over", None, [(pass_reason, None)]
    if base_moved and not integration and ci == "none" and not runnable_checks and not late_checks:
        return "pass-over", None, [("no-checks", None)]
    if facts["pr_type"] == STORY:
        epic = _need(facts, "epic")
        if epic.get("waits_on") is None:
            raise _Unread(waits_unread(epic))
        waits = [wait for wait in epic["waits_on"] if wait["story"] not in accepted_waits]
        if waits:
            return "pass-over", None, [("waits-on", waits_detail(waits))]

    # 3. The approval does not cover this PR as it stands.
    if _need(facts, "pr", "isDraft"):
        return "route", "leave", [("draft", None)]
    if record is None:
        # An approval for another branch, or for none it names, is no approval of this PR; the assembly's reasons say so.
        other_base = "other-base" in ((facts.get("carry_forward") or {}).get("reasons") or [])
        return "route", "leave", [("other-base" if other_base else "no-record", None)]
    if integration:
        if record["head"] != head:
            return "route", "leave", [("head-moved", None)]
    else:
        inputs = _need(record, "inputs")
        reasons = uncovered_reasons(_need(facts, "carry_forward", "reasons"), inputs, tip_missing)
        if needs_recheck(reasons):
            if recheck is None:
                raise _Unread("the narrow re-check")
            if "unread" in recheck:
                return "route", "leave", [("gate-unread", recheck["unread"])]
            if _need(recheck, "unmeasured"):
                by_hand = {"resolved-conflict": "resolved outside the merge queue, in %s"
                           % ", ".join(merge[:7] for merge in recheck["unmeasured"])}
                return "route", "leave", [(reason, by_hand.get(reason)) for reason in reasons]
            if not recheck["passed"]:
                return "route", "leave", [("recheck-failed", _recheck_detail(recheck))]
        elif reasons:
            unrecorded = {"inputs-changed": _NO_INPUTS_DETAIL} if inputs == carry_forward.NO_INPUTS else {}
            return "route", "leave", [(reason, unrecorded.get(reason)) for reason in reasons]

    # 4. The live gates.
    failed = _live_gates(facts, record, conversation, flags, author_trusted, asked)
    if failed:
        return "route", "leave", failed

    # 5. The base.
    if base_moved:
        if integration:
            return "route", "eject", [("base-moved", None)]
        if updates >= BASE_UPDATE_BOUND:
            return "route", "leave", [("update-bound", None)]
        if conflict is not None and "unread" in conflict:
            return "route", "leave", [("gate-unread", conflict["unread"])]
        if conflict is not None and conflict["files"]:
            if conflict["refusal"]:
                return "route", "eject", [("conflict", "%s; not resolved by the queue: %s"
                                           % (", ".join(conflict["files"]), conflict["refusal"]))]
            return "resolve", None, []
        return "update", None, []

    # 6. CI on this head, or the local gate where there is none.
    if ci == "red":
        return "route", "eject", [("ci-red", ", ".join(facts["ci"].get("fail_checks") or []) or None)]
    if ci == "pending" or late_checks:
        if unregistered >= UNREGISTERED_BOUND:
            return "route", "leave", [("ci-not-registered", None)]
        return "wait-ci", None, []
    if ci == "none":
        result = local_gate[0] if local_gate is not None and local_gate[1] == head else None
        if result == "fail":
            return "route", "eject", [("local-gate-red", None)]
        if result != "pass" and not cache_green:
            return ("local-gate", None, []) if runnable_checks else ("pass-over", None, [("no-checks", None)])
    elif ci != "green":
        raise _Unread("ci.class")

    # 7. What GitHub says of the merge itself.
    state = _need(facts, "pr", "mergeStateStatus")
    if state == "DIRTY":
        return "route", "eject", [("conflict", None)]
    if state == "BLOCKED":
        return "route", "leave", [("blocked", None)]

    # 8. Every rule passed.
    if integration:
        return "route", "ask", []
    asks = {}
    for resolution in recheck["resolutions"] if recheck else ():
        for reason, detail in ({} if resolution["accepted"] else resolution["ask"]).items():
            asks.setdefault(reason, []).append(detail)
    return "route", "ask" if asks else "merge", [(reason, "; ".join(asks[reason])) for reason in ASK_REASONS
                                                 if reason in asks]


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------


def _judged_issues(facts):
    """The numbers of the issues this PR was judged against: its closing issues, or, with none, the branch's own when the
    evaluator's assembly read it as the PR's (a PR into a branch other than the default one, #290)."""
    numbers = [issue.get("number") for issue in facts["pr"]["closingIssuesReferences"]]
    return numbers or [number for number in (facts["review_issue"],) if str(number) in facts["plans"]]


def _plan_texts(facts):
    """``(plan text | None, [record texts])`` as the evaluator's assess call takes them (its
    ``references/review-threads.md`` §1): the plan of the first of :func:`_judged_issues`, then its legacy
    records and every other one's plan."""
    plans = [facts["plans"].get(str(number)) or {} for number in _judged_issues(facts)]
    plans = [plan for plan in plans if plan.get("present") and not plan.get("ambiguous") and plan.get("body_path")]
    if not plans:
        return None, []
    paths = [(plans[0].get("shipped") or {}).get("body_path")] + [plan["body_path"] for plan in plans[1:]]
    return (Path(plans[0]["body_path"]).read_text(encoding="utf-8"),
            [Path(path).read_text(encoding="utf-8") for path in paths if path])


# A plan revised before 4.35.0 can keep a shipped phase's entries in a record comment, behind a bullet that says so.
_SHIPPED_POINTER_RE = re.compile(r"\bshipped on #\d|\bshipped-phase record", re.IGNORECASE)


# Forms a test plan can name a test in that `parse.plan_path_findings` does not report: a slashless file pattern in the
# middle of a bullet, and a test runner's `path::id`. Each counts only against the PR's own files (an extension one of them
# has, a name one of them has), since a field like `threads[].state` and a symbol like `Foo::Bar` have the same shape.
_PATTERN_NAME_RE = re.compile(r"`[^`\s/]*[*?\[{}<>][^`\s/]*\.(\w+)(?=[`:])")
_NODE_ID_RE = re.compile(r"`([^`\s:]+)::")

# How :func:`_test_names` reads a test plan. A `?` is a separator too, so that a link's query ends its path.
_ESCAPE_RE = re.compile(r"\\(?=[!-/:-@\[-`{-~]|\s|$)")
_SEPARATOR_RE = re.compile("[\\s\"'`,;|=:#?()\\[\\]{}<>\u2018-\u201f\u00ab\u00bb\u2012-\u2015\u2190-\u21ff\u27f0-\u27ff\u2026]+")
# The same split at everything a plain path does not hold, so that no other mark, script or ellipsis beside a name hides it.
_PLAIN_RE = re.compile(r"[^A-Za-z0-9_./*-]+|-{2,}|\.{3,}")
# A group of alternatives or a placeholder attached to a word (`test_{a,b}.py`), and a `?` inside one.
_WILD_RE = re.compile(r"(?<=[\w./*{(,|-])%s|%s(?=[\w./*}),|-])|(?<=[\w./*-])\?(?=[\w.])"
                      % ((r"(?:\{[^\n/{}]*\}|<[^\n/<>]*>|\[[^\n/\[\]]*\]|\([^\n/()]*\))",) * 2))
# A shell variable stands for any text, as a placeholder does: `$TESTS/test_a.py`, `test_$X.py`.
_VARIABLE_RE = re.compile(r"\$(?:env:)?\w+")
# The end of a file name with more behind it: `test_a.py/test_b.py`, `test_a.py/CaseTests`.
_FILE_SLASH_RE = re.compile(r"(\w\.\w+)/")


def _as_read(text):
    """``text`` as Markdown and a shell read it: its escapes dropped, then again with its character references decoded, then
    with each backslash a path separator, as Windows writes one; and each of the three again with a link's percent-encoding
    decoded."""
    plain = _ESCAPE_RE.sub("", text)
    readings = [plain, html.unescape(plain), text.replace("\\", "/")]
    return "\n".join(readings + [urllib.parse.unquote(reading) for reading in readings])


def _test_names(text):
    """Every word of a test plan that could name a file: prose, commands and links as well as backticks. Each clean-up adds
    a reading and replaces none, so none can lose a name. A placeholder and a shell variable stand for any text, and a ``..``
    takes back the folder before it."""
    text = _as_read(text)
    wild, count = text, 1
    while count:  # a group can hold another
        wild, count = _WILD_RE.subn("*", wild)
    readings = [reading for each in (text, wild, _VARIABLE_RE.sub("*", wild))
                for reading in (each, _FILE_SLASH_RE.sub(r"\1 ", each))]
    names = set()
    words = {word for reading in readings for split in (_SEPARATOR_RE, _PLAIN_RE) for word in split.split(reading)}
    while words:
        word = words.pop()
        if word in names or not any(char.isalnum() for char in word):
            continue
        names.add(word)
        if word[-1] in ".!*_@-":
            # Full stops all at once: `tests/unit/...` must not pass through `tests/unit/..`, which is another folder.
            words.add(word.rstrip(".") if word[-1] == "." else word[:-1])
        if word[0] in "*_@-":
            words.add(word[1:])
        if word.startswith("./"):
            words.add(word[2:])
        if ".." in word.split("/"):  # one with no folder before it leaves a path from a folder the plan does not name
            words.add("/" + re.sub(r"^(?:\.\./)+", "", posixpath.normpath(word)))
    return names


def _bounded(path):
    """``path`` with each segment between slashes of its own, so that one path's text is in another's only as a run of whole
    segments. A ``**`` segment is a bare ``*``: any number of segments, none included."""
    return "".join("*" if segment == "**" else "/%s/" % segment for segment in path.split("/") if segment not in ("", "."))


def _names_file(name, path):
    """Whether ``name``, one of :func:`_test_names`, names the file at ``path``: by a run of its path's segments, by its path
    or a folder of it (two segments or more) with more in front, by its file name, a pattern for that name with an
    extension, or its top folder, or by a dotted id: a run of its module path's segments, or the end of that path with more
    behind it (``test_a.CaseTests``). A path counts without the file's extension too. A ``*`` matches any text, a ``/``
    included.

    These name nothing: a file's name without its extension and with no folder (``test_a``), a pattern for a name with no
    extension (``test_a*``), a deeper folder's name with no slash (``unit``), the top folder alone with more in front
    (``/repo/tests``), and a test class or function by itself."""
    top, base = path.split("/", 1)[0], path.rsplit("/", 1)[-1]
    stem = path[:-len(base)] + base.rsplit(".", 1)[0]
    if "/" in name:
        word, whole, root = _bounded(name), _bounded(path), _bounded(top)
        bare = _bounded(stem)
        if "/" in stem and stem[-1] != "/" and (bare in word or bare.endswith(word)):
            return True
        if whole in word or fnmatch.fnmatchcase(whole, "*%s*" % word):
            return True
        tails = (word[match.start():] for match in re.finditer(re.escape(root), word))
        return any(tail != root and fnmatch.fnmatchcase(whole, tail + "*") for tail in tails)
    if "*" in name:
        return re.search(r"\.(?:\w+|\*)$", name) is not None and fnmatch.fnmatchcase(base, name)
    if name in (base, top):
        return True
    module = "." + stem.replace("/", ".") + "."
    ends = (module[match.end():] for match in re.finditer(r"\.(?=[^.])", module))
    return "." in name[1:-1] and name[-1] != "." and (".%s." % name in module or any(name.startswith(end) for end in ends))


def _planned_tests(facts, files):
    """The PR's own tests: the sorted members of ``files``, the PR's own, that the plan of any of :func:`_judged_issues`
    names under ``## Test plan``, by a path or folder there or by any word of it (:func:`_names_file`). A test the plan
    names and the PR did not change is not in the answer. A source file the test plan names is, and prose can name one: the
    word ``scripts`` names each of the PR's files under a top folder of that name. An empty list says the plans were read
    whole and name none of them.

    ``None`` when any of that may be missing: none has a plan, or one that has cannot be read, or its test plan is absent or
    empty, or holds a pointer instead of its entries: the stub of a part comment that is missing or duplicated, or an old
    plan's bullet for a shipped-phase record, or has a backtick span that names a test by anything but its path: one that is,
    whole but for a ``:line``, a pattern or the bare name of one of ``files``, or one that starts with a ``path::id``.
    ``files`` tell these from a symbol or a field. Inside a longer command the same forms are read as names instead."""
    plans = [facts["plans"].get(str(number)) or {} for number in _judged_issues(facts)]
    plans = [plan for plan in plans if plan.get("present")]
    own = set(files) | {path.rsplit("/", 1)[-1] for path in files}
    extensions = {name.rsplit(".", 1)[-1] for name in own if "." in name}
    named = set()
    for plan in plans:
        if plan.get("ambiguous") or not plan.get("body_path"):
            return None
        # `plan_parts`' own reading of the sections: a heading inside a fence ends none, and the footer is in none.
        sections = plan_parts._parse(Path(plan["body_path"]).read_text(encoding="utf-8"))[1]
        bodies = [body for name, _heading, body in sections
                  if plan_parts._ANNOTATION_RE.sub("", name).lower() == "test plan"]
        if not bodies:
            return None
        for body in bodies:
            lines = [line for line in body if line.strip()]
            if not lines or any(plan_parts._is_stub([line]) or _SHIPPED_POINTER_RE.search(line) for line in lines):
                return None
            # Indented, so that no line of the body reads as the next section's heading.
            text = "## Test plan\n" + "\n".join(" " + line for line in lines)
            if (parse.plan_path_findings(text, files)["unreadable"]
                    or extensions.intersection(_PATTERN_NAME_RE.findall(text))
                    or own.intersection(_NODE_ID_RE.findall(text))):
                return None
            body, spans = "\n".join(lines), parse.planned_paths(text, ("Test plan",))
            names, body = _test_names(body), _as_read(body)
            named.update(path for path in files if any(sensitive_paths.pattern_matches(span, path) for span in spans)
                         or any(_names_file(name, path) for name in names)
                         # Whole too: a split breaks a path with a space, and leaves `test_a.py-based` in one piece.
                         or re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(path), body))
    return sorted(named) if plans else None


def narrow_recheck(facts, record, ledger=(), accepted=frozenset()):
    """``{"passed", "touched", "moved", "tests", "plan", "unmeasured", "resolutions"}``: whether the approval ``record`` holds
    at this head though the target changed files of the PR's own (#288), or conflicted with it (#289).

    It passes when the PR's own change is the one approved in every file (``moved`` empty, ``carry_forward.compare_change``)
    and the target changed none of the PR's own tests (``tests``: the ``touched`` files among :func:`_planned_tests`), so a
    green run still means what it meant at the approval. A test the plan names and the PR did not change does not count.
    ``plan`` false fails it: the plans do not say which files are the tests. Two edits to one file that clash in behaviour
    pass it: only combined CI, or the declared checks where there is none, can catch those.

    **A resolved conflict.** ``ledger`` (:func:`_read_ledger`) holds the resolutions this tool made and measured. A merge since
    the approval that is not git's own and is not in it is ``unmeasured``, which fails the re-check. The others cut the
    history into stretches: across a stretch every file must be unmoved, and across a resolved merge every file but the ones
    that resolution wrote. One comparison that skipped those files throughout would miss a later clean merge absorbing part
    of the PR's change to one. ``resolutions`` says what each measured one still asks the operator, and whether its merge
    commit is among ``accepted``."""
    root, base = facts["workspace"]["path"], facts["pr"]["baseRefName"]
    measured = {entry["merge"]: entry for entry in ledger}
    resolved = carry_forward.resolved_merges(root, facts["carry_forward"]["chain"])
    files, touched, moved = set(), set(), set()

    def compare(old, new, written=()):
        change = carry_forward.compare_change(root, base, old, new)
        files.update(change["files"])
        touched.update(change["touched"])
        moved.update(path for path in change["moved"] if path not in written)

    start = record["head"]
    for merge in resolved:
        before = carry_forward._parents(root, merge)[0]
        compare(start, before)
        compare(before, merge, measured.get(merge, {}).get("files", ()))
        start = merge
    compare(start, facts["merge_guard"]["gated_head"])
    planned = _planned_tests(facts, sorted(files))
    tests = sorted(touched.intersection(planned or []))
    unmeasured = [merge for merge in resolved if merge not in measured]
    return {
        "passed": planned is not None and not moved and not tests and not unmeasured, "touched": sorted(touched),
        "moved": sorted(moved), "tests": tests, "plan": planned is not None, "unmeasured": unmeasured,
        "resolutions": [dict({key: measured[merge][key] for key in ("merge", "files", "ask", "diff_path")},
                             accepted=merge in accepted) for merge in resolved if merge in measured],
    }


# ---------------------------------------------------------------------------
# A conflict with the target (#289)
# ---------------------------------------------------------------------------


def _sensitive_only(thread):
    """Whether ``thread`` is a pipeline thread about nothing but a sensitive file, or a group of them."""
    return (thread["origin"] == "pipeline" and bool(thread["flags"])
            and all(key.startswith("sensitive:") for key in thread["flags"]))


def resolution_refusal(facts, head, tip, files):
    """Why resolving the conflict of ``tip`` with ``head`` in ``files`` would be for nothing, or ``None``: the PR could not
    merge on it. Each is a gate the head after the push would fail, tested here so that no code an agent wrote is pushed
    first. A failed read raises."""
    root = facts["workspace"]["path"]
    ours, theirs = carry_forward._merge_sides(root, head, tip)
    planned = _planned_tests(facts, sorted(ours))
    if planned is None:
        return "no plan that could be read in full says which files are this PR's tests"
    tests = [path for path in planned if path in theirs]
    if tests:
        return "the target changed files of this PR that its test plan names: %s" % ", ".join(tests)
    binding = carry_forward.binding_paths_from(facts["grounding_docs"], doc_catalogue.catalogue_hosts(root))
    if carry_forward._touches(theirs, binding):
        return "the target changed a document this PR was judged against"
    if (facts["design"] or {}).get("check") == "run":
        return "a design check is owed on any new head"
    held = [_thread_ref(thread) for thread in facts["review_threads"].get("threads") or []
            if thread["subject"] == "file" and not thread["replaced"] and not thread["retired"] and not thread["summary"]
            and not _sensitive_only(thread)
            and set(files).intersection(review_threads.file_check_paths(thread["path"], thread["flags"]))]
    if held:
        return "a review thread covers the whole of a conflicted file, and any change to it reopens it: %s" % ", ".join(held)
    return None


def read_conflict(facts, tip):
    """``{"files", "refusal"}``: where bringing ``tip`` in conflicts with this head, and why that conflict is not resolved
    here (:func:`resolution_refusal`). No files is a clean merge."""
    head = facts["pr"]["headRefOid"]
    files = carry_forward.conflict_files(facts["workspace"]["path"], head, tip)
    return {"files": files, "refusal": resolution_refusal(facts, head, tip, files) if files else None}


_LEDGER_SHAPE = {"merge": str, "before": str, "tip": str, "files": list, "sensitive": list, "ask": dict, "diff_path": str}


def _read_ledger(folder):
    """``resolutions.json``: every resolution this tool made and measured for this PR, or ``[]`` when it is absent or not of
    that shape. An entry belongs to its merge commit and not to the run that made it, so a run that died after its push is
    finished by the next. Losing one only sends the PR back."""
    try:
        ledger = json.loads((folder / "resolutions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    sound = isinstance(ledger, list) and all(
        isinstance(entry, dict) and set(entry) == set(_LEDGER_SHAPE)
        and all(isinstance(entry[key], kind) for key, kind in _LEDGER_SHAPE.items())
        and all(isinstance(path, str) for path in entry["files"] + entry["sensitive"])
        and set(entry["ask"]) <= set(ASK_REASONS) and all(isinstance(said, str) for said in entry["ask"].values())
        for entry in ledger)
    return ledger if sound else []


def asked_about(facts, record, ledger):
    """``{"threads", "keys"}``: the review threads (by URL) and the flag keys that a resolution of a sensitive file reopened,
    which the operator answers on that resolution's own card instead (the one exception to the hunk-unchanged rule,
    ``skills/_shared/review-threads.md`` §4). Nothing merges on it unasked: a covered path is always under
    ``resolution-sensitive``.

    A path is covered when the newest measured resolution since the approval that holds it lists it as sensitive, and the
    file is byte for byte the same from that merge to this head: a later change by the target ends it. A thread is excused
    when a resolution is all that reopened it: it is about sensitive files alone, and each file it checks is covered or
    unchanged since the approved head."""
    root, head = facts["workspace"]["path"], facts["merge_guard"]["gated_head"]
    measured = {entry["merge"]: entry for entry in ledger}

    def same(commit, path):
        one, other = (carry_forward._git(root, ["--literal-pathspecs", "ls-tree", "-z", sha, "--", path])
                      for sha in (commit, head))
        return one == other

    newest = {}
    for merge in carry_forward.resolved_merges(root, facts["carry_forward"]["chain"]):
        newest.update({path: measured[merge] for path in (measured[merge]["files"] if merge in measured else ())})
    covered = {path for path, entry in newest.items() if path in entry["sensitive"] and same(entry["merge"], path)}
    excused = [thread for thread in facts["review_threads"].get("threads") or []
               if _sensitive_only(thread) and thread["subject"] == "file" and thread["state"] == "superseded"
               and not thread["replaced"] and not thread["retired"]
               and all(path in covered or same(record["head"], path)
                       for path in review_threads.file_check_paths(thread["path"], thread["flags"]))]
    keys = {key for thread in excused for key in thread["flags"]} | {"sensitive:%s" % path for path in covered}
    return {"threads": [thread["url"] for thread in excused], "keys": sorted(keys)}


def _dispatch_fact(facts, conflict, tip, folder):
    """What the ``resolve`` step's sub-agents are given, beside the answer's own ``worktree`` and ``base``: the plan of the
    first judged issue and its legacy records, its last phase's number, and the repo's declared documents, one
    ``<<catalogue_entries>>`` line each, in a file."""
    plans = [facts["plans"].get(str(number)) or {} for number in _judged_issues(facts)]
    plan = next(plan for plan in plans if plan.get("present"))  # `resolution_refusal` refuses without one it could read
    try:
        phases = parse.parse_phases(Path(plan["body_path"]).read_text(encoding="utf-8"))
    except parse._PhasesMalformed:
        phases = []
    lines = []
    for entry in facts["grounding_docs"]:
        if entry["present"]:
            lines.append("%s — %s — %s — %s" % tuple(entry[key] for key in ("path", "role", "authority", "summary")))
            lines += ["  - %s" % member for member in entry["members"] or []]
    path = folder / "catalogue-entries.txt"
    atomic.write_text(path, "".join(line + "\n" for line in lines), ".catalogue-")
    return {"files": conflict["files"], "tip": tip, "plan_path": plan["body_path"],
            "plan_shipped_path": (plan.get("shipped") or {}).get("body_path"),
            "phase": phases[-1]["number"] if phases else 1, "catalogue_path": str(path)}


def _move_sites(text, line_re, group, move):
    """``text`` with the site (``line_re``'s ``group``) of every line that matches replaced by ``move(site)``."""
    lines = []
    for line in text.splitlines():
        match = line_re.match(line.strip())
        if match:
            line = match.string[:match.start(group)] + move(match.group(group)) + match.string[match.end(group):]
        lines.append(line + "\n")
    return "".join(lines)


def _carried_files(root, record, head, folder):
    """The judgment, triage and plan-threads files of the approval ``record``, staged under ``folder``: name -> path, or
    ``None`` for one it does not hold.

    The judgment and the plan-threads list name ``path:line`` sites at the record's head, so each is moved to where that
    code sits at ``head``. Left as written it would point at other code, outside the thread that already answers it, and
    read as a new flag. A site that cannot be moved is left as it is, which can only add a flag. The triage names paths
    alone."""
    def move(site):
        parsed = review_threads._site(site)
        rng = parsed and review_threads.map_range_between(root, record["head"], head, *parsed)
        return "%s:%d-%d" % (parsed[0], *rng) if rng else site

    blocks = dict(record["blocks"])
    for name, line_re, group in (("blast-radius-judgment", parse._BLAST_JUDGMENT_SIGNAL_RE, 2),
                                 ("plan-threads", review_threads._PLAN_THREAD_RE, "site")):
        if name in blocks:
            blocks[name] = _move_sites(blocks[name], line_re, group, move)
    return carry_forward._stage_blocks(blocks, folder)


def rerun_flags(facts, folder, record):
    """``{"new", "untriaged"}`` at a moved head the approval ``record`` may still cover: the keys of every review thread the
    evaluator would now post, and the out-of-plan files no carried triage covers. It runs the evaluator's own steps over
    the files the record carried (:func:`_carried_files`; ``facts.carry_forward.carried`` holds them only when the fact
    does), and posts nothing. An unread diff raises :class:`_Unread`."""
    root, head = facts["workspace"]["path"], facts["merge_guard"]["gated_head"]
    level = "full" if facts["rigor"]["full_rules"] else facts["rigor"]["level"]
    carried = _carried_files(root, record, head, folder)
    plan_text, records = _plan_texts(facts)
    judgment = None
    if plan_text is not None and carried["blast-radius-judgment"]:
        judgment = Path(carried["blast-radius-judgment"]).read_text(encoding="utf-8")
    try:
        phases = parse.parse_phases(plan_text) if plan_text is not None else []
    except parse._PhasesMalformed:
        phases = []  # `build_assess` counts every phase of such a plan as undeclared
    assess, _notices, _decision = blast_radius.build_assess(
        root, plan_text, phases[-1]["number"] if phases else 1, True, base_ref=facts["pr"]["baseRefName"],
        records=records, judgment=judgment, rigor_level=level,
    )
    folder.mkdir(parents=True, exist_ok=True)
    assess_path = folder / "assess.json"
    _write_json(assess_path, assess)
    body_path = facts["design_departures"]["body_path"]
    trusted = facts["out_of_plan"]["reasons_trusted"]
    triage = carried["out-of-plan-triage"]
    untriaged = []
    if assess["steps"]["out_of_plan_triage"] and not triage:
        narrowed, _notices = review_threads.run_narrow(root, str(assess_path), head, body_path, trusted, str(folder))
        untriaged = narrowed["remaining"]
    result, _notices = review_threads.run_flags(
        root, body_path, str(assess_path), facts["review_threads"]["threads_path"], facts["pr"]["baseRefName"], head,
        str(folder), plan_threads=carried["plan-threads"], triage=triage, reasons_trusted=trusted, rigor_level=level,
    )
    if not result.get("diff_available"):
        raise _Unread("the gated diff")
    return {"new": [key for thread in result["new"] for key in thread["flags"]], "untriaged": untriaged}


def _cache_green(facts):
    """Whether the health cache says every check passed at this head. "local-green over red CI" does not count."""
    if not facts["health_cache"]["hit"]:
        return False
    lines = (read_section(facts["sections"], "marker_comment") or "").splitlines()
    return len(lines) > 1 and _ALL_GREEN in lines[1]


def _association(repo, number, root):
    """The PR author's association, read twice before it counts as unread (``None``)."""
    return (prep_evaluator._fetch_pr_author_association(repo, number, root)
            or prep_evaluator._fetch_pr_author_association(repo, number, root))


def _author_trusted(facts, repo, number, root):
    """Whether the PR's author is this account or a trusted one, for the forced-ask gate alone.

    The evaluator's assembly skips the association once a sensitive match has set ``full_rules``, which is when that
    gate needs it. So a missing one is read here, only on a forced ask and once more on a failure; still unread is not
    trusted."""
    if facts["self_review"]:
        return True
    association = facts["pr"]["author_association"]
    # No declaration is read on a PR that merged or closed since this check began.
    if association is None and (facts["config"]["sensitive_paths"] or {}).get("forced_ask"):
        association = _association(repo, number, root)
    return trust.is_trusted(association)


def _read_twice(read, errors_path):
    """``(read(), None)``, or ``(None, why)`` when it failed twice, with both failures' stderr at ``errors_path``. A
    :class:`_Decision` passes through."""
    log = io.StringIO()
    why = None
    for _ in range(2):
        try:
            with contextlib.redirect_stderr(log):
                return read(), None
        except _Unread as exc:
            why = str(exc)
        except _READ_FAILURES as exc:
            why = "a read failed (%s)" % type(exc).__name__
            log.write("%s: %s\n" % (type(exc).__name__, exc))
    atomic.write_text(errors_path, log.getvalue(), ".errors-")
    return None, "%s; see %s" % (why, errors_path)


# The notices by which the evaluator's assembly says a GitHub read failed and a strict value stands in for it.
_DROPPED_READS = (review_threads.REVIEW_THREADS_UNAVAILABLE, review_threads.THREAD_PERMISSION_UNAVAILABLE,
                  rigor.RIGOR_LABELS_UNREAD, prep_evaluator.PR_AUTHOR_ASSOCIATION_UNAVAILABLE)
# How `sensitive_paths.changed_paths` words a failed fetch, in its own error and in the rigor block's notice. Its other
# errors (a declaration no pattern can be read from, no merge base) read the same every time.
_FETCH_FAILED = "git fetch origin "


def _dropped_read(facts, notices):
    """Whether ``facts`` hold a strict value only because a read failed that another try can clear. Pure."""
    sensitive = facts["config"]["sensitive_paths"] or {}
    return (facts["pr_type"] == STORY and facts["epic"]["waits_on"] is None
            or any(notice.startswith(_DROPPED_READS) for notice in notices)
            or any(notice.startswith(rigor.RIGOR_BLOCK_CHANGED) and _FETCH_FAILED in notice for notice in notices)
            or (sensitive.get("error") or "").startswith(_FETCH_FAILED)
            or "history-unreadable" in (facts["carry_forward"] or {}).get("reasons", ()))


def _assemble(repo, number, root, worktree, folder, after_push, expect_ci):
    """``(facts, notices, decision)`` from the evaluator's assembly, run once more, whole, for each of two failures that
    come back as values: a ``WORKSPACE_MISMATCH`` naming the head this run just pushed (GitHub lagged past the bounded
    wait), and facts holding a dropped read (:func:`_dropped_read`). A second drop is returned as it is, so its own gate
    names it. Each has its own try, since a mismatch comes back before the other reads are made."""
    retried = set()
    while True:
        facts, notices, decision = prep_evaluator.assemble_facts(
            str(number), repo, root=root, scratch_dir=str(folder), cwd=worktree, after_push=after_push,
            expect_ci=expect_ci,
        )
        again = None
        if decision is None:
            if _dropped_read(facts, notices):
                again = "dropped"
        elif decision["code"] == AUTH_REQUIRED:
            raise _Decision(decision)
        elif (after_push is not None and decision["code"] == WORKSPACE_MISMATCH
              and decision["context"].get("head_sha") == after_push):
            again = "lagged"
        if again is None or again in retried:
            return facts, notices, decision
        retried.add(again)


def _record_fact(record):
    """What rewriting the record as a COMMENT needs, or ``None`` with no counted APPROVE to void."""
    if record is None or record["verdict"] != "APPROVE":
        return None
    return {key: record[key] for key in ("comment_id", "url", "head", "rigor", "full_rules")}


def _merge_fact(record, merge_config, folder, pr_body=None):
    """How to merge: the recorded strategy, with the squash subject and body as files, so neither reaches a shell
    line. ``pr_body``, given on an ``ask``, is staged at ``pr_body_path``: the operator may squash a PR whose record says
    otherwise, and that squash body is written from it."""
    fact = {"strategy": record["merge"]["strategy"], "subject_path": None, "body_path": None, "pr_body_path": None,
            "delete_branch": merge_config.get("delete_branch_on_merge") is False}
    if fact["strategy"] == "squash":
        for key, name, text in (("subject_path", "squash-subject.txt", record["merge"]["subject"] + "\n"),
                                ("body_path", "squash-body.md", record["merge"]["body"])):
            atomic.write_text(folder / name, text, ".squash-")
            fact[key] = str(folder / name)
    if pr_body is not None:
        atomic.write_text(folder / "pr-body.md", pr_body, ".pr-body-")
        fact["pr_body_path"] = str(folder / "pr-body.md")
    return fact


def _gate_fact(facts):
    """What the ``local-gate`` step runs: the declared static checks in order, and what test selection takes.
    ``test_target`` is ``None`` with no such block, and beside the legacy block, whose flat list is the whole gate."""
    config = facts["config"]
    labels = facts["target"]["labels"]
    return {
        "static_checks": config["static_checks"],
        # Checks with no static-checks block are the legacy block's.
        "test_target": config["test_target_raw"] if config["static_checks_present"] else None,
        "escalation_label": next((label for label in labels if label in config["escalation_labels"]), None),
        "pr_type": facts["pr_type"],
    }


def _answer(number, step, outcome=None, reasons=(), **extra):
    """The one answer shape. ``reasons`` are the closed-set names; ``details`` says what each one found. ``record`` is
    the approval a ``leave`` or ``eject`` rewrites; with ``record_read`` false this call did not read it, and the PR's
    own queue entry holds the one to rewrite, so only ``record_read`` true makes a null ``record`` mean there is none.
    ``issues`` are the PR's issues in this repo (:func:`_pr_issues`); ``gate`` is :func:`_gate_fact`'s, at ``local-gate`` alone;
    ``recheck`` is :func:`narrow_recheck`'s, ``None`` unless it was read: a PR that merges with one was compared, not
    evaluated again. ``conflict`` is :func:`_dispatch_fact`'s, at ``resolve`` alone; ``asked`` is :func:`asked_about`'s, at
    an ``ask`` alone."""
    answer = {
        "pr": number, "step": step, "outcome": outcome, "reasons": [reason for reason, _detail in reasons],
        "details": {reason: detail for reason, detail in reasons if detail}, "state": None, "head": None, "base": None,
        "issues": [], "ci": None, "gate": None, "worktree": None, "record": None, "record_read": False, "merge": None,
        "evidence_path": None, "recheck": None, "conflict": None, "asked": None,
    }
    answer.update(extra)
    return answer


def _gone(pr, target):
    """Whether ``pr`` has left this queue: merged, closed, or pointed at a branch whose lock this run does not hold."""
    return pr["state"] != "OPEN" or pr["baseRefName"] != target


def _pr_issues(pr, default_branch, notices):
    """The PR's issues in this repo: its closing issues, or, with none recorded on a base other than ``default_branch``, the
    one its branch is named for. With ``default_branch`` ``None`` (it could not be read), the closing issues alone."""
    # The PR's own URL, not the `repo` argument, whose spelling can differ from GitHub's.
    home = pr["url"].rsplit("/pull/", 1)[0]
    nodes = pr["closingIssuesReferences"] or []
    if not nodes and default_branch is not None and pr["baseRefName"] != default_branch:
        number = branching.issue_for_branch(pr["headRefName"])
        nodes = [] if number is None else [{"number": number, "url": "%s/issues/%d" % (home, number)}]
    return _in_this_repo(nodes, home, notices)


def _pr_extra(pr, default_branch, **extra):
    return dict({"state": pr["state"], "head": pr["headRefOid"], "base": pr["baseRefName"],
                 "issues": [issue["number"] for issue in _pr_issues(pr, default_branch, [])]}, **extra)


def _open(repo, number, target, root, errors, expected_head=None):
    """``(stop, pr, default_branch, extra)``: what ``check`` and ``update`` read first. ``stop`` is the ``(step, outcome,
    reasons)`` to answer with, or ``None`` to go on; ``extra`` is :func:`_pr_extra`'s, for either answer.

    ``gone`` and every local pass reason need the PR's own read alone, so a default branch that could not be read stops
    the call only after them: it would otherwise cost an approval that stands."""
    pr, why = _read_twice(lambda: read_pr(repo, number, cwd=root), errors)
    if pr is None:
        return ("route", "leave", [("gate-unread", why)]), None, None, {}
    default_branch, unread = _read_twice(lambda: read_default_branch(repo, root), errors)
    extra = _pr_extra(pr, default_branch)
    if _gone(pr, target):
        return ("gone", None, []), pr, default_branch, extra
    # The worktree first: without a usable one there is nowhere to assemble the facts.
    local, why = _read_twice(lambda: read_pass_reason(root, pr, expected_head), errors)
    if local is None:
        return ("route", "leave", [("gate-unread", why)]), pr, default_branch, extra
    extra["worktree"], reason = local
    if reason is not None:
        return ("pass-over", None, [(reason, None)]), pr, default_branch, extra
    if default_branch is None:
        return ("route", "leave", [("gate-unread", unread)]), pr, default_branch, extra
    return None, pr, default_branch, extra


def build_check(repo, number, target, token, root, folder, after_push=None, expect_ci=False, local_gate=None,
                accepted_waits=frozenset(), accepted_resolutions=frozenset()):
    """The ``check`` payload and notices for one PR. Raises :class:`_Decision` on ``AUTH_REQUIRED``."""
    errors = folder / "unread.txt"
    stop, pr, _default_branch, extra = _open(repo, number, target, root, errors, after_push)
    if stop is not None:
        return _answer(number, *stop, **extra), []
    worktree = extra["worktree"]

    def gather():
        facts, notices, decision = _assemble(repo, number, root, worktree, folder, after_push, expect_ci)
        if decision is not None:
            return {"decision": decision, "notices": notices}
        conversation = load_thread(facts["sections"])
        fresh = {"isCrossRepository": pr["isCrossRepository"], "headRefName": facts["pr"]["headRefName"],
                 "headRefOid": facts["pr"]["headRefOid"], "reviewDecision": facts["pr"]["reviewDecision"]}
        record = carry_forward.approved_record(conversation, facts["current_user"], facts["pr"]["baseRefName"])
        expected = _expected_checks(folder, worktree, facts["pr"]["headRefOid"])
        if expected and record is not None and record["head"] == facts["pr"]["headRefOid"]:
            # The evaluator judged this head's CI whole, so the list it inherited is spent. Removed and not just
            # skipped: the next update would pass it on, and a check the base dropped would be owed for good.
            (folder / "checks.json").unlink(missing_ok=True)
            expected = set()
        _fetch(worktree, target)
        tip = workspace._git_stdout(["rev-parse", "refs/remotes/origin/%s" % target], worktree)
        late, missing = _late_checks(repo, number, root, expected, pr, facts)
        return {
            "decision": None, "facts": facts, "notices": notices, "conversation": conversation,
            "counted": carry_forward.find_record(conversation, facts["current_user"])[0],
            "record": record,
            "pass_reason": read_pass_reason(root, fresh)[1],
            "tip": tip,
            "tip_missing": workspace.contains_commit(worktree, tip) is not True,
            "late": bool(late), "missing": bool(missing) or any(
                notice.startswith(ci_rollup.CI_NOT_REGISTERED) for notice in notices),
            "cache_green": _cache_green(facts),
        }

    read, why = _read_twice(gather, errors)
    if read is None:
        return _answer(number, "route", "leave", [("gate-unread", why)], **extra), []
    if read["decision"] is not None:
        code = read["decision"]["code"]
        if code == WORKSPACE_MISMATCH:
            return _answer(number, "pass-over", None, [("stale-worktree", None)], **extra), read["notices"]
        detail = "%s: %s" % (code, read["decision"]["summary"])
        return _answer(number, "route", "leave", [("gate-unread", detail)], **extra), read["notices"]

    facts, record = read["facts"], read["record"]
    head = facts["pr"]["headRefOid"]
    # Read apart from the facts: a failure here is one failed gate, and an earlier rule may still decide.
    # The rule that decides first is read last, since the log a double failure leaves is then the one its reason names.
    conflict = flags = recheck = asked = None
    reasons = (facts["carry_forward"] or {}).get("reasons")
    ledger = _read_ledger(folder)
    if record is not None and read["tip_missing"] and facts["pr_type"] != EPIC_INTEGRATION:
        conflict, why = _read_twice(lambda: read_conflict(facts, read["tip"]), errors)
        conflict = conflict or {"unread": why}
    if record is not None and (reasons == [] or needs_recheck(reasons)) and facts["review_threads"].get("threads_path"):
        flags, why = _read_twice(lambda: rerun_flags(facts, folder / "flags", record), errors)
        flags = flags or {"unread": why}
    if record is not None and needs_recheck(reasons):
        if ledger:
            asked, _why = _read_twice(lambda: asked_about(facts, record, ledger), errors)
        recheck, why = _read_twice(lambda: narrow_recheck(facts, record, ledger, accepted_resolutions), errors)
        recheck = recheck or {"unread": why}
    evidence = folder / "check.json"
    _write_json(evidence, {"facts": facts, "notices": read["notices"], "flags": flags, "recheck": recheck,
                           "conflict": conflict, "asked": asked})
    extra.update(state=facts["target"]["state"], head=head, base=facts["pr"]["baseRefName"],
                 ci=facts["ci"]["class"], record=_record_fact(read["counted"]), record_read=True,
                 evidence_path=str(evidence), recheck=recheck)
    if facts["target"]["state"] == "OPEN" and facts["pr"]["baseRefName"] != target:
        return _answer(number, "gone", **extra), read["notices"]
    _accept(folder, token, accepted_resolutions.intersection(entry["merge"] for entry in ledger))
    state = _count_unregistered(folder, token, head, read["missing"])
    inputs = dict(
        pass_reason=read["pass_reason"], record=record, conversation=read["conversation"], flags=flags,
        updates=state["updates"], unregistered=state["unregistered"], cache_green=read["cache_green"],
        tip_missing=read["tip_missing"], author_trusted=_author_trusted(facts, repo, number, root),
        late_checks=read["late"], local_gate=local_gate, recheck=recheck, accepted_waits=accepted_waits,
        conflict=conflict, asked=asked,
    )
    step, outcome, reasons = derive_route(facts, **inputs)
    if reasons == [("conflict", None)]:  # rule 7: only GitHub says so, of a head that holds the target's tip
        facts["pr"]["mergeStateStatus"] = _read_twice(lambda: _settled_merge_state(repo, number, root, head), errors)[0]
        step, outcome, reasons = derive_route(facts, **inputs)
    if outcome in ("merge", "ask"):
        # The facts above were read before the worktree's setup commands and every gate, which can take minutes, and the
        # merge call pins the head and never the base (SEC-3 on PR #299). So the PR's branch is read once more, last.
        now, why = _read_twice(lambda: read_pr(repo, number, cwd=root), errors)
        if now is None:
            return _answer(number, "route", "leave", [("gate-unread", why)], **extra), read["notices"]
        if _gone(now, target):
            extra.update(state=now["state"], base=now["baseRefName"])
            return _answer(number, "gone", **extra), read["notices"]
        extra["merge"] = _merge_fact(record, facts["merge_config"], folder,
                                     (pr["body"] or "") if facts["pr_type"] == EPIC_INTEGRATION else None)
        extra["asked"] = asked if outcome == "ask" else None
    if step == "local-gate":
        extra["gate"] = _gate_fact(facts)
    if step == "resolve":
        extra["conflict"] = _dispatch_fact(facts, conflict, read["tip"], folder)
    return _answer(number, step, outcome, reasons, **extra), read["notices"]


# ---------------------------------------------------------------------------
# update
# ---------------------------------------------------------------------------


def _start_update(repo, number, target, token, root, folder):
    """``(stop, pr, extra, expected)``: every test ``update`` and ``resolve-start`` make before they touch the PR's worktree.
    ``stop`` is the ``(step, outcome, reasons)`` to answer with, or ``None`` once this run is counted towards
    :data:`BASE_UPDATE_BOUND`; ``expected`` is :func:`_expected_checks` at the head as it is."""
    errors = folder / "unread.txt"
    stop, pr, default_branch, extra = _open(repo, number, target, root, errors)
    if stop is not None:
        return stop, pr, extra, None
    if prep_evaluator._detect_pr_type(pr["baseRefName"], pr["headRefName"], default_branch) == EPIC_INTEGRATION:
        sys.stderr.write("merge_route.py: error: #%d is an epic-integration PR; its base is never brought in\n"
                         % number)
        sys.exit(2)
    worktree = extra["worktree"]
    state = _read_state(folder, token)
    if state["updates"] >= BASE_UPDATE_BOUND:
        return ("route", "leave", [("update-bound", None)]), pr, extra, None

    def before():
        # Fetched here first: a target that cannot be reached costs no count.
        _fetch(worktree, pr["headRefName"], target)
        return _expected_checks(folder, worktree, pr["headRefOid"], pushing=True)

    expected, why = _read_twice(before, errors)
    if expected is None:
        return ("route", "leave", [("update-refused", why)]), pr, extra, None
    state["updates"] += 1
    _write_json(folder / "state.json", state)
    return None, pr, extra, expected


@contextlib.contextmanager
def _owed_checks(folder, pr, expected):
    """Record the checks the head about to be pushed must show again, and yield a one-item list: set it to true once the head
    moved. Written before the push, so that a run that dies after it leaves the list behind. A head that did not move owes
    what the update that made it recorded, so the earlier list then comes back."""
    checks = folder / "checks.json"
    earlier = checks.read_text(encoding="utf-8") if checks.exists() else None
    moved = [False]
    try:
        names = _check_names(pr["statusCheckRollup"]) | expected
        _write_json(checks, {"head": pr["headRefOid"], "names": sorted(names, key=str)})
        yield moved
    finally:
        if not moved[0]:
            if earlier is None:
                checks.unlink(missing_ok=True)
            else:
                atomic.write_text(checks, earlier, ".checks-")


def _tried_twice(call):
    """``(result | None, what the last failure said | None)`` of a git step whose every hard exit is safe to repeat."""
    failed = None
    for _ in range(2):
        log = io.StringIO()
        try:
            with contextlib.redirect_stderr(log):
                return call(), failed
        except _READ_FAILURES as exc:
            failed = log.getvalue().strip() or str(exc)
    return None, failed


def build_update(repo, number, target, token, root, folder):
    """The ``update`` payload: :func:`_answer`'s shape plus ``result`` and ``after``.

    ``result`` is ``pushed`` (``after`` is the new head, which the next ``check`` takes as ``--after-push``),
    ``already-current``, or ``conflict`` (the target moved into one since the last ``check``; nothing was kept), each with a
    ``None`` ``step``: run ``check`` again. Anything ``sync-base`` refused, or failed at twice, is ``refused`` and leaves the
    queue. Every run that reaches ``sync-base`` counts towards :data:`BASE_UPDATE_BOUND`, whatever came of it."""
    def answer(step, outcome=None, reasons=(), result=None, after=None, **extra):
        return dict(_answer(number, step, outcome, reasons, **extra), result=result, after=after)

    stop, pr, extra, expected = _start_update(repo, number, target, token, root, folder)
    if stop is not None:
        return answer(*stop, result="refused" if stop[2] and stop[2][0][0] == "update-refused" else None, **extra)
    with _owed_checks(folder, pr, expected) as moved:
        # A repeat is safe: `sync-base` tests the worktree against the PR's fetched head before it merges.
        synced, failed = _tried_twice(lambda: workspace._build_sync_base(root, pr["headRefName"], target))
        if synced is None:
            return answer("route", "leave", [("update-refused", failed)], "refused", **extra)
        payload, _notices, decision = synced
        if decision is not None:
            said = "; ".join(filter(None, [decision["summary"], failed]))
            return answer("route", "leave", [("update-refused", said)], "refused", **extra)
        sync = payload["sync_base"]
        if sync["conflict"]:
            return answer(None, result="conflict", **extra)
        # The head and not `pushed`: a push that landed under a failed first try reads as current.
        moved[0] = sync["after"] != pr["headRefOid"]
        if moved[0]:
            return answer(None, result="pushed", after=sync["after"], **extra)
        if sync["already_current"]:
            return answer(None, result="already-current", **extra)
        return answer("route", "leave", [("update-refused", sync["push_error"])], "refused", **extra)


# ---------------------------------------------------------------------------
# resolve-start, resolve-commit, resolve-push (#289)
# ---------------------------------------------------------------------------

# The three replies `resolve-push` reads, each a flag of its own: what judged the resolution, never what made it.
REPLIES = ("class", "judgment", "security")

# Where the session keeps each sub-agent's reply, in the PR's folder. `resolve-start` removes an earlier resolution's: one
# that a dead sub-agent never replaced would otherwise be read as the judgment of code it never saw.
REPLY_FILES = tuple("%s-reply.md" % name for name in ("resolution",) + REPLIES)


def _resolve_answer(number, step, outcome=None, reasons=(), result=None, after=None, resolution=None, **extra):
    """A resolve call's answer: :func:`_answer`'s shape plus ``result`` (:data:`RESOLVE_RESULTS`, ``None`` beside a step),
    ``after`` (the pushed head) and ``resolution``, each of its fields ``None`` until it is known."""
    known = {"merge": None, "files": None, "files_path": None, "diff_path": None, "sides": None, "sensitive": None,
             "unread": None}
    known.update(resolution or {})
    return dict(_answer(number, step, outcome, reasons, **extra), result=result, after=after, resolution=known)


def _undone(path, before, why):
    """Undo the resolution at ``path`` and return ``why``, with the untracked files the undo left named. Only with HEAD shown
    to be ``before`` or this run's own merge commit (``workspace.undo_conflict_merge``). A failed undo is added to ``why`` and
    never replaces it."""
    try:
        left = workspace.undo_conflict_merge(path, before)
    except (RuntimeError, OSError) as exc:
        return "%s; %s" % (why, exc)
    return why + ("; untracked files left in the worktree: %s" % ", ".join(left) if left else "")


def _failed_resolution(folder, kept, why):
    """The ``(step, outcome, reasons)`` of a resolution that came to nothing. Its worktree is already back at its head,
    or ``why`` says that it could not be put back."""
    (folder / "resolving.json").unlink(missing_ok=True)
    return "route", "eject", [("resolution-failed", "%s: %s" % (", ".join(kept["files"]), why))]


def build_resolve_start(repo, number, target, token, root, folder):
    """The ``resolve-start`` payload (:func:`_resolve_answer`): begin the conflicted merge in the PR's worktree and stage what
    the resolving sub-agent reads. ``started`` leaves the merge in progress, with ``resolving.json`` saying whose it is;
    ``clean`` is a conflict that is gone. It makes ``update``'s tests and counts as one."""
    stop, pr, extra, _expected = _start_update(repo, number, target, token, root, folder)
    if stop is not None:
        return _resolve_answer(number, *stop, **extra)
    begun, failed = _tried_twice(lambda: workspace.begin_conflict_merge(root, pr["headRefName"], target))
    if begun is None or begun[1] is not None:
        said = "; ".join(filter(None, [begun and begun[1]["summary"], failed]))
        return _resolve_answer(number, "route", "leave", [("update-refused", said)], **extra)
    merge = begun[0]
    if merge["state"] != "conflict":
        (folder / "resolving.json").unlink(missing_ok=True)
        return _resolve_answer(number, None, result="clean", **extra)
    path, before, tip, files = (merge[key] for key in ("path", "before", "tip", "files"))
    kept = {"token": token, "before": before, "tip": tip, "files": files, "merge": None}
    _write_json(folder / "resolving.json", kept)
    for name in REPLY_FILES:
        (folder / name).unlink(missing_ok=True)

    def stage():
        links = workspace.unmerged_links(path)
        if links:
            return links
        sides = dict(zip(("pr", "target"), carry_forward.conflict_sides(path, before, tip, files)))
        for side, text in sides.items():
            sides[side] = str(folder / ("conflict-%s.diff" % side))
            atomic.write_text(sides[side], text, ".conflict-")
        atomic.write_text(folder / "conflict-files.txt", "".join(name + "\n" for name in files), ".conflict-")
        return sides

    sides, why = _read_twice(stage, folder / "unread.txt")
    if isinstance(sides, list):
        # An edit to a link's path writes to whatever the link points at, which the PR's author chose.
        sides, why = None, "a symbolic link or a submodule is not edited as a file: %s" % ", ".join(sides)
    if sides is None:
        return _resolve_answer(number, *_failed_resolution(folder, kept, _undone(path, before, why)), **extra)
    return _resolve_answer(number, None, result="started", resolution={
        "files": files, "files_path": str(folder / "conflict-files.txt"), "sides": sides}, **extra)


def _resume(repo, number, target, token, root, folder, pushing):
    """``(answer | None, kept, pr, path, extra)``: what ``resolve-commit`` and ``resolve-push`` test before they touch
    anything, against ``resolving.json`` and never against what the worktree says of itself. Only commits are protected: with
    HEAD still where the merge began and that merge gone, the worktree is reset, and edits nobody committed are lost.

    They never go through :func:`_open`, whose worktree test reads a merge in progress as ``dirty-worktree``. Whatever does
    not show that the worktree holds this run's own resolution is passed over with nothing touched: a commit there may be a
    person's (or this run's own, from a call stopped before it recorded it), made while the sub-agents ran, and the undo would take it off their branch."""
    try:
        kept = json.loads((folder / "resolving.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = None
    errors, extra = folder / "unread.txt", {}
    pr, why = _read_twice(lambda: read_pr(repo, number, cwd=root), errors)
    if pr is not None:  # the default branch says which issue a story PR is for; unread, the closing issues alone are named
        extra = _pr_extra(pr, _read_twice(lambda: read_default_branch(repo, root), errors)[0])

    def passed(said):
        return _resolve_answer(number, "pass-over", None, [("dirty-worktree", said)], **extra), kept, pr, None, extra

    if not isinstance(kept, dict) or kept.get("token") != token:
        return passed("this run has no resolution in progress for the PR, so the worktree was left as it is")
    if pr is None:
        return passed("the PR could not be read, so its resolution was left where it is: %s" % why)
    path = workspace._work_path(root, pr["headRefName"])
    entry = workspace._find_worktree_at_path(workspace._list_worktrees(root), path)
    if entry is None or entry["branch"] != pr["headRefName"]:
        return passed("the PR's worktree is gone or on another branch")
    path = extra["worktree"] = str(path)
    head, merge = workspace._current_sha(path), kept["merge"]
    if merge is not None and pr["headRefOid"] == merge:
        # Its push landed under a call the host stopped.
        (folder / "resolving.json").unlink(missing_ok=True)
        return _resolve_answer(number, None, result="pushed", after=merge, **extra), kept, pr, path, extra
    if head not in (kept["before"], merge):
        return passed("the worktree is at %s, a commit this run did not record: a person's, or its own merge from a call that was "
                      "stopped" % head[:7])
    if head == merge and workspace._is_dirty(path):
        return passed("the worktree changed after the resolution was committed")
    if _gone(pr, target) or pr["headRefOid"] != kept["before"]:
        _undone(path, kept["before"], "")
        (folder / "resolving.json").unlink(missing_ok=True)
        return _resolve_answer(number, None, result="clean", **extra), kept, pr, path, extra
    if head == kept["before"] and (pushing or workspace._merge_head(path) != kept["tip"]):
        why = "no resolution is committed there" if pushing else "the merge is no longer in progress"
        return (_resolve_answer(number, *_failed_resolution(folder, kept, _undone(path, kept["before"], why)), **extra),
                kept, pr, path, extra)
    return None, kept, pr, path, extra


def _reply(path):
    """A sub-agent's reply, as it was staged; one that is missing or is not text reads as empty, which no reader takes for an
    answer."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""


def _verdict_failure(text, files):
    """Why the resolving sub-agent's reply does not say that every one of ``files`` is resolved, or ``None``. Pure."""
    said = parse.scan_resolution(text)
    if said["verdict"] is None or said["unparsed"]:
        return "the sub-agent's reply could not be read"
    notes = "; ".join("%s — %s" % item for item in sorted(said["files"].items()))
    if said["verdict"] == "failed":
        return "the sub-agent could not resolve it%s" % (": " + notes if notes else "")
    if set(said["files"]) != set(files):
        return "the sub-agent's reply does not account for exactly the conflicted files"
    return None


def _measure(path, target, kept, folder):
    """``(resolution, why)``: the evidence of the committed resolution, staged under its merge commit's name so that a second
    one never overwrites it; or why it may not be judged at all. An empty remerge diff leaves nothing to judge, and every
    reader would take that for nothing to ask about."""
    merge = kept["merge"]
    text, changed = carry_forward.remerge_diff(path, merge)
    if not text.strip():
        return None, "the resolution is exactly what git's own merge left, so there is nothing to judge"
    moved = set(carry_forward.compare_change(path, target, kept["before"], merge)["moved"]) - set(kept["files"])
    if moved:
        return None, "bringing the target in changes this PR's own change outside the conflicted files: %s" % ", ".join(sorted(moved))
    files = sorted(set(kept["files"]).union(changed))
    diff_path, files_path = (folder / ("resolution-%s%s" % (merge, end)) for end in (".diff", "-files.txt"))
    atomic.write_text(diff_path, text, ".resolution-")
    atomic.write_text(files_path, "".join(name + "\n" for name in files), ".resolution-")
    return {"merge": merge, "files": files, "files_path": str(files_path), "diff_path": str(diff_path)}, None


def build_resolve_commit(repo, number, target, token, root, folder, verdict):
    """The ``resolve-commit`` payload (:func:`_resolve_answer`): commit the resolution locally and stage what the three judges
    read. ``committed`` leaves the merge commit in the worktree, unpushed. ``verdict`` is the file with the resolving
    sub-agent's reply. Run again at its own commit it only stages the evidence once more."""
    stop, kept, pr, path, extra = _resume(repo, number, target, token, root, folder, False)
    if stop is not None:
        return stop

    def failed(why):
        return _resolve_answer(number, *_failed_resolution(folder, kept, why), **extra)

    if kept["merge"] is None:
        why = _verdict_failure(_reply(verdict), kept["files"])
        if why is not None:
            return failed(_undone(path, kept["before"], why))
        message = "Merge remote-tracking branch 'origin/%s' into %s\n\nConflicts resolved by the merge queue in %s." % (
            target, pr["headRefName"], ", ".join(kept["files"]))
        made = workspace.commit_conflict_merge(path, kept["before"], kept["tip"], kept["files"], message)
        if made["error"] is not None:
            if workspace._current_sha(path) != kept["before"]:
                return _resolve_answer(number, "pass-over", None, [("dirty-worktree", made["error"])], **extra)
            return failed(made["error"])
        kept["merge"] = made["merge"]
        _write_json(folder / "resolving.json", kept)
    measured, why = _read_twice(lambda: _measure(path, target, kept, folder), folder / "unread.txt")
    resolution, why = measured if measured is not None else (None, why)
    if resolution is None:
        return failed(_undone(path, kept["before"], why))
    return _resolve_answer(number, None, result="committed", resolution=resolution, **extra)


def _resolved_sensitive(path, files, revs):
    """``{path: why}`` for each of ``files`` the sensitive-path declaration names, or whose edit dropped or changed one of the
    blocks that set a gate. It is judged against both parents (``revs``), so a block either side had is missed by neither. A
    declaration that could not be read counts every file."""
    judged = [sensitive_paths.assess_paths(path, files, rev) for rev in revs]
    error = next((read["error"] for read in judged if read["error"] is not None), None)
    if error is not None:
        return dict.fromkeys(files, "the sensitive-path declaration could not be read: %s" % error)
    named = {}
    for read in judged:
        for pair in read["matches"]:
            if pair["path"] in files:  # a block the PR itself changed is paired with its host file
                named.setdefault(pair["path"], pair["pattern"])
    return named


_UNMARKED_DETAIL = ("its diff holds no conflict markers, so what the other side had and the result leaves out does not show "
                    "in it")


def _judged(replies, files, unmarked=()):
    """``(findings, unread, asks)`` of the three judges' replies over the resolution's ``files``. ``findings`` is what the
    security pass found; ``unread`` the replies, by name, that do not plainly answer; ``asks`` the :data:`ASK_REASONS` the
    other two give, an unread one counting as the stricter answer. Every reader reports the lines it could not place, and one
    of those may be the finding, so a reply holding any is unread.

    ``unmarked`` (``workspace.unmarked_files``) took judgment whatever its class: the class judge saw a diff that cannot show
    what was left out of it. Pure."""
    security = parse.scan_security_findings(replies["security"])
    cover = parse.security_coverage("".join(name + "\n" for name in files), replies["security"])
    classes = parse.scan_resolution_class(replies["class"])
    judgment = parse.scan_blast_judgment(replies["judgment"])
    # That reader takes the first `## Judgment` alone and drops prose, so a hold counts only when it is the whole reply.
    said, outside = parse._reply_section(replies["judgment"], parse._BLAST_JUDGMENT_HEADING_RE)
    unread = []
    if set(classes["verdicts"]) != set(files) or classes["ambiguous"] or classes["unparsed"]:
        unread.append("class")
    if judgment["verdict"] != "raise" and not (judgment["verdict"] == "hold" and len(said) == 1 and not outside):
        unread.append("judgment")
    if (not security["present"] or security["ambiguous"] or security["unparsed"] or cover["uncovered"] or cover["extra"]):
        unread.append("security")
    asks = {}
    if judgment["verdict"] == "raise":
        asks["resolution-raised"] = "; ".join(
            "%s at %s: %s" % (signal["dimension"], signal["site"], signal["evidence"]) for signal in judgment["signals"]
        ) or "the judgment gave no site"
    elif "judgment" in unread:
        asks["resolution-raised"] = "the judgment of what the resolution reaches could not be read"
    if "class" in unread:
        asks["resolution-not-mechanical"] = "whether the resolution is mechanical could not be read"
    else:
        judged = ["%s: %s" % (name, entry["evidence"] if entry["class"] != "mechanical" else _UNMARKED_DETAIL)
                  for name, entry in sorted(classes["verdicts"].items())
                  if entry["class"] != "mechanical" or name in unmarked]
        if judged:
            asks["resolution-not-mechanical"] = "; ".join(judged)
    return security["findings"], unread, asks


def build_resolve_push(repo, number, target, token, root, folder, replies, final=False):
    """The ``resolve-push`` payload (:func:`_resolve_answer`): read what the three judges said of the committed resolution
    (``replies``, a file per :data:`REPLIES`), record it in the ledger, and push. ``pushed`` gives ``after``, which the next
    ``check`` takes as ``--after-push``.

    A reply that cannot be read answers ``unread`` once, with the commit kept, so that it can be asked for again; ``final``
    says it was, and takes one still unread strictly. A security finding, or a pass that did not read every file, undoes the
    resolution: nothing but a review thread can record a dismissal, so there is nothing to ask."""
    stop, kept, pr, path, extra = _resume(repo, number, target, token, root, folder, True)
    if stop is not None:
        return stop
    merge, before, tip = kept["merge"], kept["before"], kept["tip"]

    def failed(why):
        return _resolve_answer(number, *_failed_resolution(folder, kept, _undone(path, before, why)), **extra)

    measured, why = _read_twice(
        lambda: _measure(path, target, kept, folder) + (
            _expected_checks(folder, path, before, pushing=True),
            workspace.unmarked_files(path, merge, (before, tip), kept["files"])), folder / "unread.txt")
    resolution, why, expected, unmarked = measured if measured is not None else (None, why, None, None)
    if resolution is None:
        return failed(why)
    findings, unread, asks = _judged({name: _reply(file) for name, file in replies.items()}, resolution["files"],
                                     unmarked)
    if findings:
        return failed("the security review found: %s" % " | ".join(findings))
    if unread and not final:
        return _resolve_answer(number, None, result="unread", resolution=dict(resolution, unread=unread), **extra)
    if "security" in unread:
        return failed("the security review did not finish, or did not read every resolved file")
    sensitive = _resolved_sensitive(path, resolution["files"], (before, tip))
    if sensitive:
        asks["resolution-sensitive"] = "; ".join("%s (%s)" % item for item in sorted(sensitive.items()))
    entry = {"merge": merge, "before": before, "tip": tip, "files": resolution["files"], "sensitive": sorted(sensitive),
             "ask": asks, "diff_path": resolution["diff_path"]}
    _write_json(folder / "resolutions.json", [e for e in _read_ledger(folder) if e["merge"] != merge] + [entry])
    with _owed_checks(folder, pr, expected) as moved:
        log = io.StringIO()
        try:
            with contextlib.redirect_stderr(log):
                pushed = workspace.push_or_undo(path, pr["headRefName"], before, merge)
        except SystemExit:  # the push was refused and the worktree could not be put back either
            return _resolve_answer(number, "route", "leave", [("update-refused", log.getvalue().strip())], **extra)
        except _READ_FAILURES:
            moved[0] = True  # it may have landed, so its checks may be owed
            raise
        moved[0] = pushed["pushed"]
    (folder / "resolving.json").unlink(missing_ok=True)
    if not pushed["pushed"]:
        return _resolve_answer(number, "route", "leave", [("update-refused", pushed["push_error"])], **extra)
    return _resolve_answer(number, None, result="pushed", after=merge,
                           resolution=dict(resolution, sensitive=sorted(sensitive)), **extra)


def _for_one_pr(build, repo, number, *args, **kwargs):
    """``build``'s payload, or, when git or a read fails where no answer was foreseen, ``pass-over`` with what it said: the
    failure costs this PR its turn and not the run. Nothing more is touched, and ``resolving.json`` stays. A usage error
    (exit 2) still exits."""
    log = io.StringIO()
    try:
        with contextlib.redirect_stderr(log):
            payload = build(repo, number, *args, **kwargs)
    except _READ_FAILURES as exc:
        if isinstance(exc, SystemExit) and exc.code == 2:
            sys.stderr.write(log.getvalue())
            raise
        said = "; ".join(filter(None, [log.getvalue().strip(), "" if isinstance(exc, SystemExit) else str(exc)]))
        return _resolve_answer(number, "pass-over", None, [("dirty-worktree", said or type(exc).__name__)])
    sys.stderr.write(log.getvalue())
    return payload


# ---------------------------------------------------------------------------
# post-merge
# ---------------------------------------------------------------------------


def _in_this_repo(nodes, home, notices):
    """The ``nodes`` (closing references or sub-issues) that are issues of the repository at ``home``, its web URL.
    Either can name an issue elsewhere, whose number is a different issue here: each of those is a notice."""
    local = []
    for node in nodes:
        if node.get("url") == "%s/issues/%s" % (home, node["number"]):
            local.append(node)
        else:
            notices.append("SLICES_ELSEWHERE: %s is in another repository, where this run closes nothing"
                           % (node.get("url") or "#%s" % node["number"]))
    return local


def _open_slices(repo, home, issues, folder, errors, notices):
    """``(slices, envelopes)``: the open sub-issues of each non-epic issue, its deliverable slices, which GitHub's
    auto-close misses, and the gather of every issue that could be read, by number."""
    slices, envelopes = [], {}
    for number in [issue["number"] for issue in issues]:
        envelope, why = _read_twice(lambda: read_issue(number, repo, folder), errors)
        if envelope is None:
            notices.append("SLICES_UNREAD: #%s: %s; close its open sub-issues by hand" % (number, why))
            continue
        envelopes[number] = envelope
        if not envelope["subissues_available"]:
            notices.append("SLICES_UNREAD: this host serves no sub-issues, so none of #%s's was closed" % number)
        if branching.detect_type([label["name"] for label in envelope["labels"]], envelope["title"]) == "epic":
            continue
        still_open = [s for s in envelope["sub_issues"] if (s.get("state") or "").upper() == "OPEN"]
        slices += [{"number": s["number"], "title": s.get("title"), "parent": number}
                   for s in _in_this_repo(still_open, home, notices)]
    return slices, envelopes


def _unfiled_polish(body, covers):
    """The ledger's ``file`` entries no ``Filed:`` line covers, one group per recorded ``group:``. An entry with none
    is a group of its own, since nothing says which others it belongs with."""
    filed = {ledger_id for ids in covers.values() for ledger_id in ids}
    groups = {}
    for entry in parse.scan_polish(body)["entries"]:
        if entry["disposition"] != "file" or entry["id"] in filed:
            continue
        named = _GROUP_RE.search(entry["note"] or "")
        name = named.group(1) if named else None
        group = groups.setdefault(name or entry["id"], {"group": name, "entries": []})
        group["entries"].append({key: entry[key] for key in ("id", "item", "anchor", "note")})
    return list(groups.values())


def _read_epic(repo, pr, folder, errors, notices):
    """The epic whose branch ``pr`` merged into, read as its story's writer needs it, or ``None`` with an ``EPIC_UNREAD``
    notice. ``story`` is the one ``pr`` delivers (``None``: it names none of the epic's). ``record`` is that story's
    record, as ``delivery_log.record_for_story`` finds it, with its comment's ``body``; ``pr`` the PR it names; ``newer``
    whether that PR merged after this one, so its record stands (``DELIVERY_NEWER``); ``counted`` whether the log counts the
    story as merged, whichever PR its record names, which is what releases the stories that wait for it; and ``ambiguous`` whether the story
    has two records, or a line in one of two legacy logs, neither of which counts (``DELIVERY_LOG_AMBIGUOUS``, which an
    epic with two legacy logs gets whatever its story)."""
    number = int(prep_evaluator._EPIC_BRANCH_NUMBER_RE.match(pr["baseRefName"]).group(1))
    envelope, why = _read_twice(lambda: read_issue(number, repo, folder), errors)
    if envelope is None:
        notices.append("EPIC_UNREAD: epic #%d: %s" % (number, why))
        return None
    stories = prep_evaluator._story_set_facts(number, envelope)["stories"]
    story = branching.story_for_pr(pr, {entry["number"] for entry in stories})
    thread = load_thread(envelope)
    log, _decision = delivery_log.collect(thread)
    trusted = [comment for comment in thread if trust.is_trusted_comment(comment)]
    untrusted = trust.untrusted_notice(log["untrusted"], delivery_log.MARKER_FAMILY, "epic #%d" % number)
    if untrusted:
        notices.append(untrusted)
    tier, record = delivery_log.record_for_story(log, story)
    if tier == delivery_log.SOURCE_ENTRIES:
        record = dict(record, body=next(c["body"] for c in thread
                                        if delivery_log.comment_rest_id(c) == record["comment_id"]))
    ambiguous = story in log["duplicated_stories"]
    if ambiguous:
        urls = [c["url"] for c in trusted if delivery_log.story_number_for(c) == story]
        notices.append("DELIVERY_LOG_AMBIGUOUS: epic #%d records story #%d %d times, so nothing was recorded: delete the "
                       "stale one first (%s)" % (number, story, len(urls), ", ".join(urls)))
    legacy = [c for c in trusted if c["body"].startswith(delivery_log.MARKER_V1)]
    if len(legacy) > 1:
        notices.append("DELIVERY_LOG_AMBIGUOUS: epic #%d carries %d legacy delivery logs, so no story recorded only there "
                       "counts as merged: delete the stale one first (%s)"
                       % (number, len(legacy), ", ".join(c["url"] for c in legacy)))
        ambiguous = ambiguous or record is None and any(delivery_log.entry_line(c["body"], story) for c in legacy)
    recorded = delivery_log.recorded_pr(record["body"], story) if record else None
    newer = False
    if recorded not in (None, pr["number"]):
        other, why = _read_twice(lambda: read_pr(repo, recorded), errors)
        if other is None:
            notices.append("EPIC_UNREAD: epic #%d: its record of story #%d names #%d, which could not be read: %s"
                           % (number, story, recorded, why))
            return None
        # GitHub's own UTC timestamps, so their text sorts as the times do.
        newer = (other["mergedAt"] or "") > pr["mergedAt"]
        if newer:
            notices.append("DELIVERY_NEWER: epic #%d's record of story #%d names #%d, which merged after #%d, so it stands"
                           % (number, story, recorded, pr["number"]))
    return {"number": number, "body": prep_evaluator._issue_body(envelope), "stories": stories, "story": story,
            "tier": tier, "record": record, "ambiguous": ambiguous, "pr": recorded, "newer": newer,
            "counted": story in {entry["story"] for entry in log["entries"]}}


def _merged_diff(pr, root, path):
    """Write what merging ``pr`` added to its target to ``path``. The three-dot form starts at the last target commit the
    PR's head contains, so a squash, a merge commit and a rebase read the same. A branch pushed straight onto the target
    made no commit of its own: GitHub names one of the PR's, and the PR's recorded base is where it starts."""
    commit, head = _need(pr, "mergeCommit", "oid"), pr["headRefOid"]
    _fetch(root, pr["baseRefName"], "refs/pull/%d/head" % pr["number"])
    pushed = workspace._git(["merge-base", "--is-ancestor", commit, head], root)
    start = pr["baseRefOid"] if pushed.returncode == 0 else commit + "^1"
    result = workspace._git(["diff", "--no-color", "--no-ext-diff", "--no-textconv", "--output=%s" % path,
                             "%s...%s" % (start, head)], root)
    if pushed.returncode not in (0, 1) or result.returncode != 0:
        sys.stderr.write(pushed.stderr + result.stderr)
        raise _Unread("the merged diff could not be read")
    if not path.stat().st_size:
        raise _Unread("the merged diff is empty")
    return str(path)


def _delivery(pr, epic, envelope, root, folder, errors, notices):
    """What the delivered shape is written from, each a path or ``None``: the merged diff, the story's plan and its earlier
    record. ``None``, with a ``DELIVERY_DIFF_UNREAD`` notice, when there is no diff to read. A plan that could not be read
    whole is a ``DELIVERY_PLAN_UNREAD`` notice, so a ``None`` ``plan_path`` without one means the story has none."""
    diff, why = _read_twice(lambda: _merged_diff(pr, root, folder / "merged.diff"), errors)
    if diff is None:
        notices.append("DELIVERY_DIFF_UNREAD: #%d: %s" % (pr["number"], why))
        return None
    plan, previous, missing = {}, None, None
    if envelope is None:
        missing = "it could not be read"
    else:
        plan, found = prep_evaluator._build_plan_facts(envelope, str(folder), epic["story"], pr["number"])
        untrusted = trust.untrusted_notices(found)
        notices += [note.replace("closing issue #", "issue #") for note in untrusted]
        if plan.get("ambiguous"):
            missing = "it carries %d plan comments (%s)" % (len(plan["comment_urls"]), ", ".join(plan["comment_urls"]))
        elif len(found) > len(untrusted):
            missing = "a part of its plan could not be read"
    if missing:
        notices.append("DELIVERY_PLAN_UNREAD: #%d: story #%d: %s, so its record may not say where what merged differs from "
                       "the plan: check it by hand" % (pr["number"], epic["story"], missing))
    if epic["record"] is not None:
        previous = folder / "previous-entry.md"
        text = epic["record"]["body"]
        if epic["tier"] == delivery_log.SOURCE_LEGACY:
            text = delivery_log.entry_line(text, epic["story"])  # the legacy comment holds every other story's too
        atomic.write_text(previous, text, ".previous-")
    return {"diff_path": diff, "plan_path": plan.get("body_path"), "previous_path": previous and str(previous)}


def build_post_merge(repo, number, target, root, folder):
    """What PR ``number`` still owes once merged into ``target``: ``(payload, notices)``, every payload with the same keys.
    ``merged`` false, with nothing owed, on a PR that is not, and ``None``, with a ``POST_MERGE_UNREAD`` notice, when it
    could not be read: the merge may already have happened, so the caller asks again rather than stopping. ``trusted`` is
    whether its slices may be closed and its findings filed, both being the author's own text: this account's PR, or a trusted author's. ``worktree`` is ``None`` when
    there is none, or with a ``WORKTREE_UNREAD`` notice.

    Into an epic branch (``pr_type`` ``story``), ``story`` is the one to record and close, ``recorded`` when its record
    already names this PR, ``None`` when the PR names none of the epic's (one naming a PR that merged later stands too, and
    is a ``DELIVERY_NEWER`` notice), ``counted`` when the log counts it as merged whichever PR its record names; ``epic`` counts the stories that stay open beside
    it, with a legacy ``## Stories`` checklist's body to write at ``tick_path``; and ``delivery`` is what its record is
    written from (:func:`_delivery`), ``None`` when none is to be written. An epic that could not be read leaves all three
    ``None``. Raises :class:`_Decision` on ``AUTH_REQUIRED``."""
    payload = {"pr": number, "url": None, "state": None, "base": None, "merged": None, "merge_commit": None, "issues": [],
               "slices": [], "to_file": [], "polish_groups": [], "trusted": False, "branch": None, "worktree": None,
               "body_path": None, "pr_type": None, "story": None, "epic": None, "delivery": None}
    errors = folder / "unread.txt"

    def read():
        return read_pr(repo, number, cwd=root), prep_evaluator._fetch_current_user(root)

    owed, why = _read_twice(read, errors)
    if owed is None:
        return payload, ["POST_MERGE_UNREAD: #%d: %s" % (number, why)]
    pr, (viewer, decision) = owed
    if decision is not None:
        raise _Decision(decision)
    merged = pr["state"] == "MERGED" and pr["baseRefName"] == target
    payload.update(url=pr["url"], state=pr["state"], base=pr["baseRefName"], merged=merged,
                   merge_commit=(pr["mergeCommit"] or {}).get("oid"), branch=pr["headRefName"])
    notices = []
    if not merged:
        return payload, notices
    # Apart from the PR's own read: a repo that could not be read never hides that the PR merged.
    default_branch, why = _read_twice(lambda: read_default_branch(repo, root), errors)
    pr_type = prep_evaluator._detect_pr_type(pr["baseRefName"], pr["headRefName"], default_branch)
    if default_branch is not None or pr_type == STORY:  # an epic's branch says so by its name alone
        payload["pr_type"] = pr_type
    elif not pr["closingIssuesReferences"]:
        notices.append("SLICES_UNREAD: the default branch could not be read, so whether #%d's issue is the one its branch "
                       "names is unknown, and no open sub-issue was looked for: %s" % (number, why))
    trusted = (pr["author"] or {}).get("login") == viewer
    if not trusted:
        association = _association(repo, number, root)
        trusted = trust.is_trusted(association)
        if association is None:
            notices.append(prep_evaluator.PR_AUTHOR_ASSOCIATION_UNAVAILABLE)
    body = pr["body"] or ""
    body_path = folder / "pr-body.md"
    atomic.write_text(body_path, body, ".pr-body-")
    follow_ups = parse.scan_follow_ups(body, repo)
    if not pr["isCrossRepository"]:
        branches, why = _read_twice(lambda: workspace.list_work_branches(root), errors)
        if branches is None:
            notices.append("WORKTREE_UNREAD: #%d: %s" % (number, why))
        elif pr["headRefName"] in branches:
            payload["worktree"] = str(workspace._work_path(root, pr["headRefName"]))
    # The PR's own URL, not the `repo` argument, whose spelling can differ from GitHub's.
    home = pr["url"].rsplit("/pull/", 1)[0]
    issues = owners = _pr_issues(pr, default_branch, notices)
    epic = None
    if payload["pr_type"] == STORY:
        epic = _read_epic(repo, pr, folder, errors, notices)
        # An epic's branch takes only its stories: with none identified, nothing says whose slices these are.
        owners = [{"number": epic["story"]}] if epic is not None and epic["story"] is not None else []
        issues = owners or issues
    slices, envelopes = _open_slices(repo, home, owners, folder, errors, notices)
    if epic is not None:
        story, ticked = epic["story"], None
        recorded = epic["pr"] == number
        if story is not None:
            payload["story"] = {"number": story, "recorded": recorded, "counted": epic["counted"]}
            ticked = story_set.tick(epic["body"], story) if trusted else None
            if trusted and not (recorded or epic["newer"] or epic["ambiguous"]):
                payload["delivery"] = _delivery(pr, epic, envelopes.get(story), root, folder, errors, notices)
        if ticked is not None:
            atomic.write_text(folder / "epic-body-ticked.md", ticked, ".epic-body-")
        payload["epic"] = {
            "number": epic["number"], "total": len(epic["stories"]),
            "open_stories": sum(not entry["closed"] and entry["number"] != story for entry in epic["stories"]),
            "tick_path": str(folder / "epic-body-ticked.md") if ticked is not None else None,
        }
    payload.update(
        issues=[issue["number"] for issue in issues], slices=slices,
        to_file=follow_ups["to_file"], polish_groups=_unfiled_polish(body, follow_ups["covers"]), trusted=trusted,
        body_path=str(body_path),
    )
    return payload, notices


def build_delivery_entry(repo, number, target, root, folder, shape):
    """The record of the story PR ``number`` merged, ``(payload, notices)``: ``write`` is a :data:`WRITES` member, ``path``
    the body to write and ``comment_id`` the comment it rewrites or replaces. The epic is read again here, so a record made
    since ``post-merge`` is never doubled. ``write`` is ``None``, with a notice, when what is recorded cannot be told:
    nothing may be written then, and the story is not recorded. Exits 2 on a PR that merged no story of an epic into
    ``target``, which ``post-merge`` never sends here."""
    payload = {"pr": number, "write": None, "path": None, "comment_id": None, "epic": None, "story": None}
    errors, notices = folder / "unread.txt", []

    def read():
        pr = read_pr(repo, number, cwd=root)
        return pr, _need(pr, "mergeCommit", "oid") if pr["state"] == "MERGED" else None

    found, why = _read_twice(read, errors)
    if found is None:
        return payload, ["POST_MERGE_UNREAD: #%d: %s" % (number, why)]
    pr, commit = found
    merged = commit is not None and pr["baseRefName"] == target and prep_evaluator._EPIC_BRANCH_NUMBER_RE.match(target)
    epic = _read_epic(repo, pr, folder, errors, notices) if merged else {"story": None}
    if epic is None:
        return payload, notices
    story = epic["story"]
    if story is None:
        sys.stderr.write("merge_route.py: error: #%d merged no story of an epic into %s\n" % (number, target))
        sys.exit(2)
    payload.update(epic=epic["number"], story=story)
    if epic["ambiguous"]:
        return payload, notices
    if epic["pr"] == number or epic["newer"]:
        return dict(payload, write="none"), notices
    body = delivery_log.render_entry(story, shape, commit, number, pr["mergedAt"][:10])
    write = {None: "comment", delivery_log.SOURCE_ENTRIES: "edit-comment",
             delivery_log.SOURCE_LEGACY: "replace-legacy"}[epic["tier"]]
    if write == "replace-legacy":
        body = delivery_log.replace_line(epic["record"]["body"], story, body.split("\n", 1)[1])
    path = folder / "delivery-entry.md"
    atomic.write_text(path, body, ".delivery-entry-")
    return dict(payload, write=write, path=str(path), comment_id=(epic["record"] or {}).get("comment_id")), notices


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def repo_arg(text):
    if not _REPO_RE.match(text):
        raise argparse.ArgumentTypeError("expected <owner>/<name>, got %r" % text)
    return text


def pr_arg(text):
    if not re.fullmatch(r"[1-9][0-9]*", text):
        raise argparse.ArgumentTypeError("expected a PR number, got %r" % text)
    return int(text)


def target_arg(text):
    if not safe_target(text):
        raise argparse.ArgumentTypeError("not a branch name a merge target may have")
    return text


def _stories_arg(text):
    if not re.fullmatch(r"[1-9][0-9]*(,[1-9][0-9]*)*", text):
        raise argparse.ArgumentTypeError("expected story numbers separated by commas, got %r" % text)
    return frozenset(int(number) for number in text.split(","))


def _sha_arg(text):
    if not _SHA_RE.match(text):
        raise argparse.ArgumentTypeError("expected a full 40-character lowercase hex SHA, got %r" % text)
    return text


def _local_gate_arg(text):
    match = _LOCAL_GATE_RE.match(text)
    if not match:
        raise argparse.ArgumentTypeError("expected pass@<40-hex head> or fail@<40-hex head>, got %r" % text)
    return match.group(1), match.group(2)


def _shape_arg(path):
    """The delivered shape in the file at ``path``, without the heading or the refusal its writer may have answered with."""
    try:
        shape = Path(path).read_text(encoding="utf-8").strip()
    except (OSError, ValueError) as exc:
        raise argparse.ArgumentTypeError("the shape file could not be read (%s)" % type(exc).__name__)
    if not shape or re.match(r"#+\s|code: AMBIGUOUS", shape):
        raise argparse.ArgumentTypeError("the shape file must hold the delivered paragraph alone")
    return shape


def _parser():
    parser = argparse.ArgumentParser(prog="merge_route.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="subcommand", required=True)
    for name in ("check", "update", "resolve-start", "resolve-commit", "resolve-push", "post-merge", "delivery-entry",
                 "release"):
        command = sub.add_parser(name)
        command.add_argument("repo", type=repo_arg, help="owner/repo")
        if name != "release":
            command.add_argument("pr", type=pr_arg, help="PR number")
            command.add_argument("--scratch-dir", required=True, help="the prep's scratch dir")
            command.add_argument("--root", default=".", help="any checkout of the repo (default: this one)")
        command.add_argument("--target", required=True, type=target_arg, help="the target branch the run holds")
        command.add_argument("--token", required=True, help="the prep's lock.token")
        command.add_argument("--lock-dir", default=None, help="the lock directory (default: a per-user /tmp one)")
        if name == "delivery-entry":
            command.add_argument("--shape-file", required=True, type=_shape_arg, dest="shape",
                                 help="a file holding what the story delivered, one paragraph")
        if name == "resolve-commit":
            command.add_argument("--verdict", required=True, help="a file holding the resolving sub-agent's reply")
        if name == "resolve-push":
            for reply in REPLIES:
                command.add_argument("--" + reply, required=True, help="a file holding the %s sub-agent's reply" % reply)
            command.add_argument("--final", action="store_true",
                                 help="each unread reply was asked for once more: take one still unread strictly")
        if name == "check":
            command.add_argument("--after-push", type=_sha_arg, default=None, help="the head `update` just pushed")
            command.add_argument("--expect-ci", action="store_true",
                                 help="checks should register on this head: its CI was not `none` before the update")
            command.add_argument("--local-gate", type=_local_gate_arg, default=None, metavar="pass|fail@HEAD",
                                 help="the local gate's result, and the head it ran at")
            command.add_argument("--accept-waits-on", type=_stories_arg, default=frozenset(), metavar="STORY[,STORY…]",
                                 help="the stories the epic's delivery log does not record that the operator let this PR merge "
                                      "ahead of, on the up-front card")
            command.add_argument("--accept-resolution", type=_sha_arg, action="append", default=[], metavar="MERGE",
                                 help="a resolution's merge commit the operator accepted; once per resolution")
    return parser


def _refused(args, held):
    """Whether ``held`` says this run does not hold the target, once the ``TARGET_LOCKED`` decision is emitted."""
    if held["reason"] == "unreadable":
        lock_unreadable(args.repo, args.target, args.lock_dir)
    if not held["ok"]:
        emit_needs_decision(locked_decision(args.target, held["holder"]))
    return not held["ok"]


def main(argv):
    args = _parser().parse_args(argv)
    if args.subcommand == "release":
        held = merger_lock.release(args.repo, args.target, args.token, args.lock_dir)
    else:
        held = merger_lock.note_pr(args.repo, args.target, args.token, args.pr, args.lock_dir)
    if _refused(args, held):
        return EXIT_OK
    if args.subcommand == "release":
        emit_ok(payload={"target": args.target, "released": True})
        return EXIT_OK
    root = str(workspace._resolve_main_root(args.root))
    trusted_dir(args.scratch_dir)
    folder = trusted_dir(Path(args.scratch_dir) / ("pr-%d" % args.pr))
    notices = []
    try:
        if args.subcommand == "check":
            payload, notices = build_check(args.repo, args.pr, args.target, args.token, root, folder,
                                           after_push=args.after_push, expect_ci=args.expect_ci,
                                           local_gate=args.local_gate, accepted_waits=args.accept_waits_on,
                                           accepted_resolutions=frozenset(args.accept_resolution))
        elif args.subcommand == "update":
            payload = build_update(args.repo, args.pr, args.target, args.token, root, folder)
        elif args.subcommand == "resolve-start":
            payload = _for_one_pr(build_resolve_start, args.repo, args.pr, args.target, args.token, root, folder)
        elif args.subcommand == "resolve-commit":
            payload = _for_one_pr(build_resolve_commit, args.repo, args.pr, args.target, args.token, root, folder, args.verdict)
        elif args.subcommand == "resolve-push":
            payload = _for_one_pr(build_resolve_push, args.repo, args.pr, args.target, args.token, root, folder,
                                         {reply: getattr(args, reply) for reply in REPLIES}, final=args.final)
        elif args.subcommand == "post-merge":
            payload, notices = build_post_merge(args.repo, args.pr, args.target, root, folder)
        else:
            payload, notices = build_delivery_entry(args.repo, args.pr, args.target, root, folder, args.shape)
    except _Decision as exc:
        emit_needs_decision(exc.decision)
        return EXIT_OK
    if _refused(args, merger_lock.holds(args.repo, args.target, args.token, args.lock_dir)):
        return EXIT_OK
    emit_ok(payload=payload, notices=notices)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
