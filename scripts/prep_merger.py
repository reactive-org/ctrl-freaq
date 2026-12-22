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

``left_out`` names the PRs that are not queued, each with a reason from :data:`LEFT_OUT_REASONS`: every named one, and
by default only an approval recorded with no approval time or merge (written before #286), which would otherwise be
missing with nothing to say why.

Usage::

    prep_merger.py <owner/repo> [<PR>…] [--target <branch>] [--token <t> | --take-over <t>]
                   [--root <path>] [--scratch-dir <dir>] [--lock-dir <dir>]

Exit codes (architecture.md §3): 0 with the envelope present (``ok``, or ``needs_decision``: ``TARGET_LOCKED``,
``AUTH_REQUIRED``, or ``AMBIGUOUS`` on a target other than the default branch); 2 on a usage error, before any lock;
any other non-zero is a hard failure with its stderr, an untrusted lock path or scratch dir included.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import carry_forward  # noqa: E402
import gh_pr_gather  # noqa: E402
import merge_route  # noqa: E402
import merger_lock  # noqa: E402
import prep_evaluator  # noqa: E402
import workspace  # noqa: E402
from pipelib import process  # noqa: E402
from pipelib.decisions import AMBIGUOUS, needs_decision  # noqa: E402
from pipelib.envelope import EXIT_OK, emit_needs_decision, emit_ok  # noqa: E402
from pipelib.thread import load_thread  # noqa: E402

# Why a PR is not queued.
LEFT_OUT_REASONS = ("draft", "no-record", "no-approval-fields", "wrong-base", "not-open", "merged")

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


def _entry(pr, record, root):
    """One queue entry. ``merge`` leaves the squash body out: ``merge_route.py check`` writes it to a file.
    ``inputs_recorded`` is false on an approval that recorded no issue or plan (``Inputs: none``): a later edit to one
    cannot be noticed, and a standard PR with it merges only at the approved head."""
    worktree, reason = merge_route.read_pass_reason(root, pr)
    return {
        "number": pr["number"], "title": pr["title"], "url": pr["url"], "head": pr["headRefOid"],
        "branch": pr["headRefName"],
        "pr_type": prep_evaluator._detect_pr_type(pr["baseRefName"], pr["headRefName"], pr["baseRefName"]),
        "approved_at": record["approved_at"],
        "merge": {"strategy": record["merge"]["strategy"], "subject": record["merge"]["subject"]},
        "record": merge_route._record_fact(record), "inputs_recorded": record["inputs"] != carry_forward.NO_INPUTS,
        "worktree": worktree, "runnable": reason is None, "pass_reason": reason,
    }


def _read_queue(repo, target, named, root, scratch, viewer):
    """``(queue, left_out, attention, decision)``."""
    listed, decision = _list_open(repo, target, root)
    if decision is not None:
        return None, None, None, decision
    attention = []
    if len(listed) >= LIST_LIMIT:
        attention.append("%d open PRs into %s listed, the limit; an older approved one may be missing — name it to "
                         "merge it" % (len(listed), target))
    by_number = {pr["number"]: pr for pr in listed}
    if named:
        candidates = [by_number.get(number) or merge_route.read_pr(repo, number, cwd=root) for number in named]
    else:
        candidates = listed
    queue, left_out = [], []

    def leave_out(pr, reason):
        if named or reason == "no-approval-fields":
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
                                                     "headRefOid", "reviewDecision")})
        reason = _unqueueable(pr, target)
        if reason is not None:
            leave_out(pr, reason)
            continue
        comments = load_thread(facts)
        record = carry_forward.approved_record(comments, viewer)
        if record is None:
            counted = carry_forward.find_record(comments, viewer)[0]
            leave_out(pr, "no-approval-fields" if counted is not None and counted["verdict"] == "APPROVE"
                      else "no-record")
            continue
        queue.append(_entry(pr, record, root))
    if not named:
        queue.sort(key=lambda entry: (entry["approved_at"], entry["number"]))
    return queue, left_out, attention, None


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
    target = target or default_branch
    if target != default_branch:
        return None, [], needs_decision(
            AMBIGUOUS, summary="the merger merges into the default branch only, and %r is not it" % target,
            context={"target": target, "default_branch": default_branch},
            options=["re-run with no --target to merge into %s" % default_branch],
        )
    viewer, decision = prep_evaluator._fetch_current_user(root)
    if decision is not None:
        return None, [], decision
    scratch = str(merge_route.trusted_dir(scratch_dir or default_scratch(repo, target)))

    lock, taken = _take_lock(repo, target, token, take_over, lock_dir)
    if lock["reason"] == "unreadable":
        merge_route.lock_unreadable(repo, target, lock_dir)
    if not lock["ok"]:
        return None, [], merge_route.locked_decision(target, lock["holder"])
    complete = False
    try:
        try:
            queue, left_out, attention, decision = _read_queue(repo, target, named, root, scratch, viewer)
        except merge_route._Decision as exc:
            decision = exc.decision
        if decision is not None:
            return None, [], decision
        complete = True
    finally:
        if taken and not complete:
            merger_lock.release(repo, target, lock["token"], lock_dir)
    return {
        "repo": repo, "scratch": scratch, "root": root, "target": target,
        "lock": {"token": lock["token"], "started_at": lock["holder"]["started_at"]},
        "named": named, "queue": queue, "left_out": left_out, "merge_config": merge_config, "current_user": viewer,
        "attention": attention,
    }, [], None


def main(argv):
    parser = argparse.ArgumentParser(prog="prep_merger.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("repo", type=merge_route.repo_arg, help="owner/repo")
    parser.add_argument("prs", nargs="*", type=merge_route.pr_arg, metavar="PR",
                        help="merge exactly these, in this order (default: every approved PR, earliest approval first)")
    parser.add_argument("--target", default=None, help="the branch to merge into (default: the default branch)")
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
