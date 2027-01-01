"""merge_forecast.py — what a merger's queue is predicted to do before anything merges (#291).

:func:`build_forecast` replays the queue on commit objects alone. It merges each queued PR into the target's tip with
``git merge-tree --write-tree``, makes of a clean result the commit the target would then hold, and tries the next PR
against that. ``prep_merger.py`` reports the result as its ``forecast`` fact, for the up-front card.

**It is advice.** ``merge_route.py check`` decides every merge from what it reads at that moment and never reads this. A
read that fails is an ``unread`` state and a ``CONFLICT_FORECAST_UNREAD`` notice, never an exception or a decision.

**A conflict counts as not merging**, though the merger may resolve it at the PR's turn (#289): no script can tell
beforehand whether a conflict will be resolved, so an order is suggested for the PRs it merges with no conflict at all.

**What moves the simulated target** is only a PR predicted to merge. One that goes back or waits leaves the real target as it
was too; one whose conflict the merger resolves does move it, so a row behind a ``conflict`` can be too hopeful. The simulated commit has the parents the recorded strategy gives it: after a squash or a
rebase the PR's own history is not in the target, so a PR stacked on it can conflict where a merge commit would not.

**Nothing is touched but objects and one ref.** The new objects are unreferenced, and git prunes them. The fetches move
``refs/remotes/origin/<target>`` and ``FETCH_HEAD``; no local branch, index or worktree is written. ``git`` 2.38 is
the floor, so no ``merge-tree`` option added later is used.

Import-only: no subcommand, no envelope, no decision code.
"""

import os
import re

from pipelib import process

# What a PR's row predicts. `against_target` rows hold only `clean`, `conflict` and `unread`.
FORECAST_STATES = ("clean", "conflict", "target-moved", "waiting", "unread")

# Why no other order is suggested. `build_forecast` tests `named`, then `unread`, then `too-many`, whose queue it tries no
# other order for; `no-better-order` is what is left, and says only that none of the orders it tried merges more.
NO_SUGGESTION = ("named", "unread", "no-better-order", "too-many")

FILES_SHOWN = 5  # conflicting paths listed per row; `file_count` has them all
PAIR_LIMIT = 20  # runnable PRs up to which every pair is tried

_SHA_RE = re.compile(r"[0-9a-f]{40}\Z")
_IDENTITY = {"GIT_%s_%s" % (who, what): value for who in ("AUTHOR", "COMMITTER")
             for what, value in (("NAME", "merge forecast"), ("EMAIL", "forecast@localhost"),
                                 ("DATE", "2000-01-01T00:00:00 +0000"))}


def _keep_edges(order, edges):
    """``order`` with every PR after the ones ``edges`` puts before it, and otherwise as it was. Pure."""
    left, placed = list(order), []
    while left:
        following = next((n for n in left if not any(later == n and earlier in left for earlier, later in edges)),
                         left[0])  # the edges run forward in the queue, so the fallback only keeps the loop finite
        left.remove(following)
        placed.append(following)
    return placed


def candidate_orders(numbers, pairs, tip_bound, edges):
    """The one or two orders worth replaying, each a list of the PR ``numbers`` (given in queue order). Pure.

    ``pairs`` are the ``(earlier, later)`` PRs in queue order that conflict with each other, ``tip_bound`` the PRs that
    merge only while the target has not moved, and ``edges`` the ``(earlier, later)`` PRs whose order must hold. The
    first order puts last a PR that conflicts with the most others, until none left conflict. The second is that one
    with its first tip-bound PR in front."""
    left = list(numbers)
    while True:
        counts = {n: sum(n in pair and set(pair) <= set(left) for pair in pairs) for n in left}
        most = max(counts.values(), default=0)
        if not most:
            break
        left.remove([n for n in left if counts[n] == most][-1])
    last = left + [n for n in numbers if n not in left]
    orders = [_keep_edges(last, edges)]
    first = next((n for n in last if n in tip_bound), None)
    if first is not None:
        orders.append(_keep_edges([first] + [n for n in last if n != first], edges))
    return orders


def _is_tip_bound(entry):
    """Whether the PR merges only while its own head contains the target's tip: an epic's own PR, whose base is never
    brought in, and one whose approval recorded no issue or plan (``merge_route.uncovered_reasons``)."""
    return entry["pr_type"] == "epic-integration" or not entry["inputs_recorded"]


def _row(number, state, files=()):
    return {"number": number, "state": state, "files": list(files[:FILES_SHOWN]), "file_count": len(files)}


class _Repo:
    """The git reads of one forecast: each answered once, and every failure kept as a notice, once per subject."""

    def __init__(self, root):
        self.root = root
        self.notices = {}
        self._answers = {}

    def _git(self, args, env=None):
        """The call's result, or ``None`` when it could not run or its output is not UTF-8 (a path in it may not be)."""
        try:
            return process.run(["git"] + args, cwd=self.root, env=env)
        except (OSError, UnicodeDecodeError):
            return None

    def _once(self, key, read):
        if key not in self._answers:
            self._answers[key] = read()
        return self._answers[key]

    def unread(self, subject, what):
        self.notices.setdefault(subject, "CONFLICT_FORECAST_UNREAD: " + what)

    def tip(self, target):
        """The target's tip as just fetched, or ``None``."""
        fetched = self._git(["fetch", "--no-tags", "origin", target])
        if fetched is not None and fetched.returncode == 0:
            read = self._git(["rev-parse", "--verify", "--quiet", "refs/remotes/origin/%s^{commit}" % target])
            if read is not None and read.returncode == 0 and _SHA_RE.match(read.stdout.strip()):
                return read.stdout.strip()
        self.unread("target", "the tip of %s" % target)
        return None

    def has_head(self, entry):
        """Whether the PR's head commit is here, fetched from the PR's own ref when it was not."""
        def present():
            found = self._git(["cat-file", "-e", entry["head"] + "^{commit}"])
            return found is not None and found.returncode == 0

        def read():
            if present():
                return True
            self._git(["fetch", "--no-tags", "origin", "refs/pull/%d/head" % entry["number"]])
            return present()

        return self._once(("head", entry["head"]), read)

    def merge(self, tip, head):
        """``(tree, conflicts, conflicting paths)`` of ``head`` merged into ``tip``, or ``None`` when it could not be read.

        git exits 1 on a conflict and also for a commit it does not have. Only the first prints a tree."""
        def read():
            result = self._git(["merge-tree", "--write-tree", "--name-only", "-z", "--no-messages", tip, head])
            if result is None or result.returncode not in (0, 1):
                return None
            tree, *files = result.stdout.split("\0")
            if not _SHA_RE.match(tree):
                return None
            return tree, result.returncode == 1, [path for path in files if path]

        return self._once(("merge", tip, head), read)

    def merged(self, tip, entry):
        """``(state, conflicting paths, the target's next tip)`` of merging the PR into ``tip``, in the way its approval
        recorded. The next tip is ``None`` unless the state is ``clean``."""
        answer = self.merge(tip, entry["head"]) if self.has_head(entry) else None
        if answer is None:
            return "unread", [], None
        tree, conflicts, files = answer
        if conflicts:
            return "conflict", files, None
        parents = [tip, entry["head"]] if entry["merge"]["strategy"] == "merge" else [tip]

        def commit():
            args = ["commit-tree", tree, "-m", "forecast"]
            for parent in parents:
                args += ["-p", parent]
            made = self._git(args, env=dict(os.environ, **_IDENTITY))
            sha = made.stdout.strip() if made is not None and made.returncode == 0 else ""
            return sha if _SHA_RE.match(sha) else None

        following = self._once(("commit", tree, *parents), commit)
        return ("unread", [], None) if following is None else ("clean", [], following)

    def contains(self, head, tip):
        """Whether ``head`` contains ``tip``, or ``None`` when git could not say."""
        def read():
            result = self._git(["merge-base", "--is-ancestor", tip, head])
            return {0: True, 1: False}.get(result.returncode) if result is not None else None

        return self._once(("contains", head, tip), read)


def _replay(repo, tip, entries, order, pairs):
    """One row per PR of ``order`` (numbers of ``entries``, the runnable ones in queue order), as the target would meet
    them, and how many of them merge."""
    by_number = {entry["number"]: entry for entry in entries}
    now, landed, stories, rows = tip, [], set(), []
    for number in order:
        entry = by_number[number]
        state, files, following = repo.merged(now, entry) if tip is not None else ("unread", [], None)
        waits = {wait["story"] for wait in entry["waits_on"] if wait["ahead"]} - stories
        blockers = []
        if state != "unread" and waits:
            state, blockers = "waiting", [other["number"] for other in entries if other["story"] in waits]
        elif state != "unread" and _is_tip_bound(entry):
            contained = not landed and repo.contains(entry["head"], tip)
            if not contained:
                state = "unread" if contained is None else "target-moved"
        if state == "conflict":
            blockers = [other for other in landed if (other, number) in pairs or (number, other) in pairs]
        if state == "unread" and tip is not None:
            repo.unread(number, "PR #%d" % number)
        if state == "clean":
            now = following
            landed.append(number)
            if entry["story"] is not None:
                stories.add(entry["story"])
        rows.append(dict(_row(number, state, files if state == "conflict" else ()), **{"with": blockers}))
    return rows, len(landed)


def _pairs(repo, tip, entries):
    """``(pairs, complete)``: the ``(earlier, later)`` PRs that each merge cleanly into the target and conflict with each
    other, and whether every pair could be read."""
    alone = [(entry, repo.merged(tip, entry)) for entry in entries]
    alone = [(entry, following) for entry, (state, _files, following) in alone if state == "clean"]
    pairs, complete = set(), True
    for index, (later, _following) in enumerate(alone):
        for earlier, following in alone[:index]:
            answer = repo.merge(following, later["head"])
            both = (earlier["number"], later["number"])
            if answer is None:
                complete = False
                repo.unread(both, "PR #%d merged after PR #%d" % (both[1], both[0]))
            elif answer[1]:
                pairs.add(both)
    return pairs, complete


def build_forecast(root, target, queue, named):
    """``(forecast, notices)`` for ``prep_merger``'s ``queue`` of PRs into ``target``, read in the checkout ``root``.
    ``named`` is prep's list of the PRs the operator named: their order stands, so nothing is suggested for them.

    ``forecast`` is ``{target_tip, against_target, in_order, merges, suggested}``. ``against_target`` has a row per entry,
    ``{number, state, files, file_count}``. ``in_order`` has one per runnable entry, with ``with`` too: on ``conflict``
    the PRs merged before it that it conflicts with, on ``waiting`` the queued ones of the stories it still waits for.
    ``merges`` counts its ``clean`` rows. ``suggested`` is ``{order, changed, reason, in_order, merges}``: another order
    only when more PRs are predicted to merge in it, else the queue's own with a :data:`NO_SUGGESTION` reason."""
    repo = _Repo(root)
    tip = repo.tip(target) if queue else None
    against = []
    for entry in queue:
        state, files, _following = repo.merged(tip, entry) if tip is not None else ("unread", [], None)
        if state == "unread" and tip is not None:
            repo.unread(entry["number"], "PR #%d" % entry["number"])
        against.append(_row(entry["number"], state, files))

    entries = [entry for entry in queue if entry["runnable"]]
    order = [entry["number"] for entry in entries]
    rows, merges = _replay(repo, tip, entries, order, ())
    loses, paired = merges < len(order), len(order) <= PAIR_LIMIT
    pairs, complete = set(), True
    if loses and paired and tip is not None:
        pairs, complete = _pairs(repo, tip, entries)
        rows, merges = _replay(repo, tip, entries, order, pairs)  # the same rows, each conflict now naming its PRs

    bound = {}  # the tip-bound PRs, and whether each could merge in first place
    if loses and paired and not named and tip is not None:
        bound = {entry["number"]: repo.contains(entry["head"], tip) for entry in entries
                 if _is_tip_bound(entry) and repo.has_head(entry)}
    better = None
    if named:
        reason = "named"
    elif not complete or None in bound.values() or any(row["state"] == "unread" for row in rows):
        reason = "unread"
        for number in (number for number, contained in bound.items() if contained is None):
            repo.unread(number, "PR #%d" % number)
    elif loses and not paired:
        reason = "too-many"
    else:
        reason = "no-better-order"
        if loses:
            edges = {(earlier["number"], later["number"]) for index, later in enumerate(entries)
                     for earlier in entries[:index]
                     if earlier["story"] in {wait["story"] for wait in later["waits_on"]}}
            tip_bound = {number for number, contained in bound.items() if contained}
            for candidate in candidate_orders(order, pairs, tip_bound, edges):
                replayed, count = _replay(repo, tip, entries, candidate, pairs)
                if count > (better["merges"] if better else merges):
                    better = {"order": candidate, "changed": True, "reason": None, "in_order": replayed,
                              "merges": count}
    return {
        "target_tip": tip, "against_target": against, "in_order": rows, "merges": merges,
        "suggested": better or {"order": order, "changed": False, "reason": reason, "in_order": None,
                                "merges": merges},
    }, list(repo.notices.values())
