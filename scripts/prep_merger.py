#!/usr/bin/env python3
"""prep_merger.py — a merger run's starting facts: the target's lock and its queue of approved PRs (#287; the
``merger`` standalone tool's prep).

The lock is taken before the queue is read and stays held when this prep returns: the run holds it until
``merge_route.py release``. A decision or a hard failure after this call took it gives it back first, so only a queue
the caller received leaves a target locked. ``--token`` re-reads the queue under a lock the run already holds (the
operator named another set or order); ``--take-over`` replaces a holder the operator confirmed is gone.

**The queue** is every open PR into the target whose counted verdict record approves it
(``carry_forward.approved_record``, the one reading of "approved"), earliest approval first, then by PR number. With
PRs named it is those, in the order named. Each PR's comments are read through ``gh_pr_gather``, never from
``gh pr list``, which truncates them. An entry the run cannot act on stays in the queue with ``runnable`` false and
its ``pass_reason``, since its approval stands.

**The target** (#290) is ``--target``; else the one branch every named PR is into; else the default branch. A run holds
one lock, so it merges into one branch.

**An epic branch's order.** A story waits for every story its epic plan puts before it that has not merged
(``facts.epic.waits_on``, the evaluator prep's). By default that outranks the approval time: a story goes after the
queued stories it waits for, and one that waits for a story this run will not merge is not runnable (``waits-on``). Named
PRs keep the operator's order and stay runnable, each wait saying whether its story is ``ahead``: the up-front card names
the ones that are not, and the operator's answer to it accepts them. An epic that cannot be read, or carries two plans,
is a hard failure: read as "nothing waits" it would merge a story early.

``left_out`` names the PRs that are not queued, each with a reason from :data:`LEFT_OUT_REASONS`: every named one, and
by default only an approval that does not count: one recorded with no approval time, merge or branch (written by an older
release), or given for another branch than the PR is into now (``other-base``). Either would otherwise be missing with
nothing to say why.

``forecast`` (#291, ``merge_forecast.build_forecast``) is what the queue is predicted to do: each PR's conflicts with the
target, then with the PRs merged ahead of it, and another order when one of the few it tries is predicted to merge
more. The queue itself keeps its own order. It is advice for the up-front card, and a prediction that could not be made is a notice.

Usage::

    prep_merger.py <owner/repo> [<PR>…] [--target <branch>] [--token <t> | --take-over <t>]
                   [--root <path>] [--scratch-dir <dir>] [--lock-dir <dir>]

Exit codes (architecture.md §3): 0 with the envelope present (``ok``, or ``needs_decision``: ``TARGET_LOCKED``,
``AUTH_REQUIRED``, or ``AMBIGUOUS`` when the named PRs are into different branches); 2 on a usage error, before any
lock; any other non-zero is a hard failure with its stderr, an untrusted lock path or scratch dir included, and a named
PR into a branch whose name is not safe on a command line (``MERGER_TARGET_UNSAFE: <PR>``).
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import carry_forward  # noqa: E402
import gh_pr_gather  # noqa: E402
import merge_forecast  # noqa: E402
import merge_route  # noqa: E402
import merger_lock  # noqa: E402
import prep_evaluator  # noqa: E402
import workspace  # noqa: E402
from pipelib import process, trust  # noqa: E402
from pipelib.decisions import AMBIGUOUS, needs_decision  # noqa: E402
from pipelib.envelope import EXIT_OK, emit_needs_decision, emit_ok  # noqa: E402
from pipelib.thread import load_thread  # noqa: E402

# Why a PR is not queued.
LEFT_OUT_REASONS = ("draft", "no-record", "no-approval-fields", "other-base", "wrong-base", "not-open", "merged")

LIST_LIMIT = 500
_LIST_FIELDS = "number,title,url,headRefName,headRefOid,isDraft,isCrossRepository,baseRefName"


def default_scratch(repo, target):
    return "/tmp/gh-merger-%s-%s" % (repo.replace("/", "-"), re.sub(r"[^A-Za-z0-9._-]", "-", target))


def _list_open(repo, target, cwd):
    """``(prs, decision)``: the open PRs into ``target``."""
    result = process.run(
        ["gh", "pr", "list", "--repo", repo, "--base", target, "--state", "open", "--limit", str(LIST_LIMIT),
         "--json", _LIST_FIELDS], cwd=cwd,
    )
    if result.auth_required:
        return None, prep_evaluator._auth_decision(result)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        sys.exit(1)
    return json.loads(result.stdout), None


def _unqueueable(pr, target):
    """The :data:`LEFT_OUT_REASONS` member ``pr``'s own state gives, or ``None``. A PR into another branch is
    ``wrong-base`` even when merged: only one merged into this target has post-merge work here."""
    if pr["baseRefName"] != target:
        return "wrong-base"
    state = pr.get("state", "OPEN")
    if state != "OPEN":
        return "merged" if state == "MERGED" else "not-open"
    return "draft" if pr["isDraft"] else None


def _entry(pr, record, root, default_branch):
    """One queue entry. ``merge`` leaves the squash body out: ``merge_route.py check`` writes it to a file.
    ``inputs_recorded`` is false on an approval that recorded no issue or plan (``Inputs: none``): a later edit to one
    cannot be noticed, and a PR with it that is not an epic-integration one merges only at the approved head. ``story``
    and ``waits_on`` are filled in by :func:`_read_waits`."""
    worktree, reason = merge_route.read_pass_reason(root, pr)
    return {
        "number": pr["number"], "title": pr["title"], "url": pr["url"], "head": pr["headRefOid"],
        "branch": pr["headRefName"],
        "pr_type": prep_evaluator._detect_pr_type(pr["baseRefName"], pr["headRefName"], default_branch),
        "approved_at": record["approved_at"],
        "merge": {"strategy": record["merge"]["strategy"], "subject": record["merge"]["subject"]},
        "record": merge_route._record_fact(record), "inputs_recorded": record["inputs"] != carry_forward.NO_INPUTS,
        "worktree": worktree, "runnable": reason is None, "pass_reason": reason, "story": None, "waits_on": [],
    }


def _read_waits(repo, target, queue, prs, root, scratch, notices):
    """Fill each entry's ``story`` and ``waits_on`` from the epic whose branch ``target`` is, and return the attention lines.
    A plan or a record no trusted author wrote is added to ``notices``.
    The epic is gathered once. Raises ``merge_route._Decision`` on ``AUTH_REQUIRED``, and exits 1 when the epic, or its one
    plan, cannot be read."""
    match = prep_evaluator._EPIC_BRANCH_NUMBER_RE.match(target)
    if match is None or not queue:
        return []
    epic = int(match.group(1))
    path = merge_route.trusted_dir(Path(scratch) / ("epic-%d" % epic))
    folder = str(path)
    envelope, why = merge_route._read_twice(lambda: merge_route.read_issue(epic, repo, folder), path / "unread.txt")
    if envelope is None:
        sys.stderr.write("prep_merger: epic #%d could not be read, so the order of its stories is unknown: %s\n"
                         % (epic, why))
        sys.exit(1)
    attention, untrusted = [], []
    for entry in queue:
        facts, found = prep_evaluator._build_epic_facts(prs[entry["number"]], repo, folder, envelope)
        if facts["waits_on"] is None:
            sys.stderr.write("prep_merger: %s\n" % merge_route.waits_unread(facts))
            sys.exit(1)
        untrusted += trust.untrusted_notices(found)
        entry.update(story=facts["story"], waits_on=facts["waits_on"])
        if entry["story"] is None:
            attention.append("#%d names none of epic #%d's stories, so no order could be applied to it, and after its "
                             "merge no story is closed or recorded: if it delivers one, make its issue a sub-issue of the "
                             "epic first" % (entry["number"], epic))
        elif facts["plan_listed"] is False:
            attention.append("#%d delivers story #%d, which epic #%d's plan does not list, so no order could be applied "
                             "to it" % (entry["number"], entry["story"], epic))
    if facts["plan_listed"] is None:
        attention.append("epic #%d has no plan that counts, so no order was applied to its stories" % epic)
    notices += dict.fromkeys(untrusted)
    return attention


def _epic_order(queue):
    """``queue`` with every entry after the queued stories it waits for, and otherwise in the order given: always the
    earliest entry whose waited-on stories are all placed or not queued. Pure."""
    left, placed = list(queue), []
    while left:
        pending = {entry["story"] for entry in left}
        # `concurrency.read` refuses a graph with a cycle, so the fallback only keeps this loop finite.
        following = next((entry for entry in left
                          if not pending.intersection(wait["story"] for wait in entry["waits_on"])), left[0])
        left.remove(following)
        placed.append(following)
    return placed


def _mark_waits(queue, named):
    """Say of each wait whether a runnable entry for its story is ``ahead``. Unless the operator named the PRs, an entry
    with one that is not cannot run."""
    ahead = set()
    for entry in queue:
        entry["waits_on"] = [dict(wait, ahead=wait["story"] in ahead) for wait in entry["waits_on"]]
        if entry["runnable"] and not named and not all(wait["ahead"] for wait in entry["waits_on"]):
            entry.update(runnable=False, pass_reason="waits-on")
        if entry["runnable"] and entry["story"] is not None:
            ahead.add(entry["story"])


def _read_queue(repo, target, named, root, scratch, viewer, default_branch, notices):
    """``(queue, left_out, attention, decision)``, adding to ``notices``."""
    listed, decision = _list_open(repo, target, root)
    if decision is not None:
        return None, None, None, decision
    attention = []
    if len(listed) >= LIST_LIMIT:
        attention.append("%d open PRs into %s listed, the limit; an older approved one may be missing — name it to "
                         "merge it" % (len(listed), target))
    if not listed and not named and target != default_branch:
        # Any branch is a target, and GitHub answers a name it does not know with an empty list.
        attention.append("no open PR is into %s: check the branch's name if you expected some" % target)
    by_number = {pr["number"]: pr for pr in listed}
    if named:
        candidates = [by_number.get(number) or merge_route.read_pr(repo, number, cwd=root) for number in named]
    else:
        candidates = listed
    queue, left_out, queued = [], [], {}

    def leave_out(pr, reason):
        if named or reason in ("no-approval-fields", "other-base"):
            left_out.append({"number": pr["number"], "title": pr["title"], "url": pr["url"], "reason": reason})

    for pr in candidates:
        reason = _unqueueable(pr, target)
        if reason is not None:
            leave_out(pr, reason)
            continue
        folder = merge_route.trusted_dir(Path(scratch) / ("pr-%d" % pr["number"]))
        facts, _notices, decision = gh_pr_gather.build_pr_facts(pr["number"], repo, scratch_dir=str(folder), cwd=root)
        if decision is not None:
            return None, None, None, decision
        # The PR as this later read has it: it may have moved, merged or gone back to draft since the list.
        pr = dict(pr, **{key: facts[key] for key in ("title", "state", "isDraft", "baseRefName", "headRefName",
                                                     "headRefOid", "reviewDecision", "closingIssuesReferences")})
        reason = _unqueueable(pr, target)
        if reason is not None:
            leave_out(pr, reason)
            continue
        comments = load_thread(facts)
        record = carry_forward.approved_record(comments, viewer, pr["baseRefName"])
        if record is None:
            counted = carry_forward.find_record(comments, viewer)[0]
            if counted is None or counted["verdict"] != "APPROVE":
                reason = "no-record"
            elif counted["base"] not in (None, pr["baseRefName"]):
                reason = "other-base"
            else:
                reason = "no-approval-fields"
            leave_out(pr, reason)
            continue
        queue.append(_entry(pr, record, root, default_branch))
        queued[pr["number"]] = pr
    attention += _read_waits(repo, target, queue, queued, root, scratch, notices)
    if not named:
        queue.sort(key=lambda entry: (entry["approved_at"], entry["number"]))
        queue = _epic_order(queue)
    _mark_waits(queue, named)
    return queue, left_out, attention, None


def _named_target(repo, named, root):
    """``(target | None, decision)``: the branch every PR in ``named`` is into. Exits 1 on one whose name is not safe."""
    numbers = {}
    for number in named:
        try:
            base = merge_route.read_pr(repo, number, cwd=root)["baseRefName"]
        except merge_route._Decision as exc:
            return None, exc.decision
        if not merge_route.safe_target(base):
            sys.stderr.write("MERGER_TARGET_UNSAFE: %d\n" % number)
            sys.exit(1)
        numbers.setdefault(base, []).append(number)
    if len(numbers) < 2:
        return next(iter(numbers), None), None
    return None, needs_decision(
        AMBIGUOUS, summary="the named PRs are into %d different branches, and one run merges into one" % len(numbers),
        context={"targets": numbers},
        options=["re-run with %s alone, into %s" % (", ".join("#%d" % n for n in prs), base)
                 for base, prs in numbers.items()],
    )


def _take_lock(repo, target, token, take_over, lock_dir):
    """``(lock result, taken)``; ``taken`` is whether this call took the lock, and so gives it back when it fails."""
    if token is not None:
        return merger_lock.holds(repo, target, token, lock_dir), False
    if take_over is not None:
        return merger_lock.take_over(repo, target, take_over, lock_dir), True
    return merger_lock.acquire(repo, target, lock_dir), True


def build(repo, named, target=None, token=None, take_over=None, root=".", scratch_dir=None, lock_dir=None):
    """The pure core: ``(facts, notices, decision)``, never emitting. A hard failure exits, the lock given back."""
    root = str(workspace._resolve_main_root(root))
    merge_config, default_branch, decision = prep_evaluator._fetch_repo_merge_config(repo, root)
    if decision is not None:
        return None, [], decision
    if not default_branch:
        sys.stderr.write("prep_merger: GitHub reported no default branch for %s\n" % repo)
        sys.exit(1)
    if target is None:
        target, decision = _named_target(repo, named, root)
        if decision is not None:
            return None, [], decision
        target = target or default_branch
        if not merge_route.safe_target(target):
            sys.stderr.write("MERGER_TARGET_UNSAFE: the default branch\n")
            sys.exit(1)
    viewer, decision = prep_evaluator._fetch_current_user(root)
    if decision is not None:
        return None, [], decision
    scratch = str(merge_route.trusted_dir(scratch_dir or default_scratch(repo, target)))

    lock, taken = _take_lock(repo, target, token, take_over, lock_dir)
    if lock["reason"] == "unreadable":
        merge_route.lock_unreadable(repo, target, lock_dir)
    if not lock["ok"]:
        return None, [], merge_route.locked_decision(target, lock["holder"])
    complete, notices = False, []
    try:
        try:
            queue, left_out, attention, decision = _read_queue(repo, target, named, root, scratch, viewer,
                                                                default_branch, notices)
        except merge_route._Decision as exc:
            decision = exc.decision
        if decision is not None:
            return None, [], decision
        forecast, unread = merge_forecast.build_forecast(root, target, queue, named)
        notices += unread
        complete = True
    finally:
        if taken and not complete:
            merger_lock.release(repo, target, lock["token"], lock_dir)
    return {
        "repo": repo, "scratch": scratch, "root": root, "target": target,
        "lock": {"token": lock["token"], "started_at": lock["holder"]["started_at"]},
        "named": named, "queue": queue, "left_out": left_out, "merge_config": merge_config, "current_user": viewer,
        "attention": attention, "forecast": forecast,
    }, notices, None


def main(argv):
    parser = argparse.ArgumentParser(prog="prep_merger.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("repo", type=merge_route.repo_arg, help="owner/repo")
    parser.add_argument("prs", nargs="*", type=merge_route.pr_arg, metavar="PR",
                        help="merge exactly these, in this order (default: every approved PR, earliest approval first)")
    parser.add_argument("--target", type=merge_route.target_arg, default=None,
                        help="the branch to merge into (default: the named PRs' own, else the default branch)")
    hold = parser.add_mutually_exclusive_group()
    hold.add_argument("--token", default=None, help="the lock.token this run already holds")
    hold.add_argument("--take-over", default=None, help="the token of a holder the operator confirmed is gone")
    parser.add_argument("--root", default=".", help="any checkout of the repo (default: this one)")
    parser.add_argument("--scratch-dir", default=None, help="default: /tmp/gh-merger-<owner>-<repo>-<target>")
    parser.add_argument("--lock-dir", default=None, help="the lock directory (default: a per-user /tmp one)")
    args = parser.parse_args(argv)
    facts, notices, decision = build(
        args.repo, list(dict.fromkeys(args.prs)), target=args.target, token=args.token, take_over=args.take_over,
        root=args.root, scratch_dir=args.scratch_dir, lock_dir=args.lock_dir,
    )
    if decision is not None:
        emit_needs_decision(decision, notices=notices)
        return EXIT_OK
    emit_ok(payload=facts, notices=notices)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
