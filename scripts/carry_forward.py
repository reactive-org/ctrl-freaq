#!/usr/bin/env python3
"""carry_forward.py — the evaluator's verdict record and the base-only-update fact (#255).

A ready PR whose base moved is brought up to date by a merge the evaluator makes itself
(``workspace.py sync-base``). When the PR's own changes did not move, the verdict reached at the
earlier head can be carried to the new one instead of evaluating the PR again. Whether they moved is
a script fact, never the model's: the evaluator would otherwise be judging a merge commit it made.

Two things live here:

- **The verdict record** — one PR comment marked :data:`VERDICT_MARKER`, written by the evaluator at
  every APPROVE (save one too long for any comment, ``skills/_shared/verdict-record.md``) (and rewritten in place to ``COMMENT`` when a later verdict voids it). Its bytes are
  this module's alone: :func:`render_record`, reached through the ``render`` CLI, writes it and
  :func:`parse_record` reads it back. It names the head it was reached at, the branch the PR was into (``Base``, #290),
  the verdict, the rigor it
  ran at, a digest of the issues and plans it was judged against, up to three of the judgment
  files the next evaluation needs again (:data:`CARRIED_BLOCKS`), each verbatim in a fence, and (#286) the
  approval time and the merge the evaluator's S6 decided: ``Approved at`` (ISO-8601 UTC, ``Z``-suffixed, whole
  seconds), ``Merge`` (one of :data:`MERGE_STRATEGIES`) and, on ``squash`` only, ``Squash subject`` plus the
  ``squash-body`` block (:data:`MERGE_BLOCKS`). A record written before #286 has none of them and still parses,
  with ``approved_at`` and ``merge`` ``None``; one written before #290 names no ``Base``, and approves nothing. The contract — when the record is written, replaced, counted and
  voided — is ``skills/_shared/verdict-record.md``.
- **The fact** — :func:`build_carry_forward`, composed by ``prep_evaluator.py`` into
  ``facts.carry_forward``. It ``holds`` only when every commit between the recorded head and the
  current head is a clean merge of base commits that touch none of the PR's files (at the recorded head
  or the current one), no binding grounding doc and none of the doc catalogue's host files, and the record's inputs and rigor still match. Otherwise
  ``reasons`` lists every failing member of :data:`CARRY_REASONS`, in that order (#286), and ``reason`` is its first
  entry — the member the checks named before ``reasons`` existed. ``approved_at`` is the counted APPROVE record's
  approval time, which a later APPROVE that replaces it carries.

**Whose record counts.** Only one this account wrote (``author.login == viewer``) whose author
association is also trusted (``pipelib.trust``, #179): the association is a further check, never the
only one, as for a decision reply (``review_threads.annotate_decisions``). Any GitHub user can comment
on a PR, and a record decides whether a whole evaluation and the security pass are skipped.

**Refs.** Every ref is used by its full name (``refs/remotes/origin/<base>``, never ``origin/<base>``,
which a local branch of that name would shadow) and resolved to a SHA once; later git calls take the
SHA. Every worktree shares ``refs/remotes/origin/<base>``, and another session's fetch can move it
between two reads.

**The change comparison** (:func:`compare_change`, #288) is the merger's, not part of the fact: ``merge_route.py`` calls
it for a PR whose only failing reasons are ``base-touches-pr-file`` and ``resolved-conflict``, across each stretch between
resolved merges and across each of those, and for every conflict's resolution before it is pushed (#289). The fact's ``holds`` stays false there, so an evaluator
still evaluates such a head in full.

**The conflict reads** (#289) are the merger's too: :func:`conflict_files` says which paths a merge would conflict in
before it is made, :func:`remerge_diff` what a merge commit changed beyond git's own merge of its parents, and
:func:`resolved_merges` which merges since an approval were not git's own. Each raises on a read that fails, so none can
read as "no conflict" or "nothing was resolved".

Every function is a pure, non-emitting core apart from :func:`main`; nothing here fetches or writes
to GitHub. ``build_carry_forward`` runs ``git`` in the checkout it is given (no fetch) and writes the
carried blocks under ``<scratch>/carried/``.

Usage::

    carry_forward.py render --head <sha> --verdict <APPROVE|COMMENT> --rigor <level> [--full-rules]
                            --inputs <hex|none> [--carried-from <sha>] [--judgment <path>]
                            [--triage <path>] [--plan-threads <path>]
                            [--approved-at <YYYY-MM-DDTHH:MM:SSZ>] [--merge <squash|merge|rebase>]
                            [--squash-subject-file <path> --squash-body-file <path>]
                            [--base-file <path>] --out <path>

``render`` is always ``ok``; a malformed argument or an unreadable block file is a usage error
(exit 2, no envelope), and a failed write of ``--out`` a hard failure (exit 1, stderr, no envelope). With
``--verdict APPROVE``, ``--merge`` and ``--base-file`` are required and ``--approved-at``, when absent, is stamped with
the current UTC time; with ``--verdict COMMENT``, all of them and the squash files are refused. The base file is the one
the evaluator's prep staged (``facts.carry_forward.base_path``): a branch name can hold ``$(...)``, so it is never an
argument. The two squash
files are required exactly when ``--merge squash``; the subject file may end in one line feed (``\n``) and holds no
other line break, a carriage return included. Each refusal is a usage error.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import doc_catalogue  # noqa: E402
import sensitive_paths  # noqa: E402
from parse import RIGOR_LEVELS, VERDICT_RECORD_MARKER  # noqa: E402
from pipelib import atomic, process, trust  # noqa: E402
from pipelib.envelope import EXIT_OK, EXIT_USAGE_ERROR, emit_ok  # noqa: E402
from pipelib.hashing import sha256_hex  # noqa: E402
from pipelib.spill import spill_bytes  # noqa: E402

VERDICT_MARKER = VERDICT_RECORD_MARKER

VERDICTS = ("APPROVE", "COMMENT")

# The judgment files a carried verdict needs again at the new head: `blast_radius.py assess --judgment`
# and `review_threads.py flags --triage` / `--plan-threads` take them, and a fresh session's scratch dir
# is not guaranteed to hold them. A closed set, in render order.
CARRIED_BLOCKS = ("blast-radius-judgment", "out-of-plan-triage", "plan-threads")

# The merge the evaluator's S6 decided (#286), recorded for the merger: `rebase` only on S6's clamp.
MERGE_STRATEGIES = ("squash", "merge", "rebase")

# The record's blocks that are not carried judgment files: written after the carried blocks, never staged.
MERGE_BLOCKS = ("squash-body",)

# Why the fact does not hold — a closed set, in this order; `reasons` lists every one that fails, in this order,
# and `reason` is the first.
CARRY_REASONS = (
    "epic-integration",
    "no-record",
    "not-approve",
    "other-base",
    "same-head",
    "no-inputs",
    "not-on-chain",
    "not-a-merge",
    "parent-not-on-base",
    "resolved-conflict",
    "base-touches-pr-file",
    "base-touches-grounding-doc",
    "history-unreadable",
    "inputs-changed",
    "rigor-raised",
)

# The longest first-parent walk from the current head back to the recorded head. Each base update adds
# one merge, and a session makes at most three, so 50 only bounds a walk that left the PR's line.
MAX_CHAIN = 50

# The `Inputs:` value of a record that can never be carried: no digest equals it.
NO_INPUTS = "none"

# What an issue with no plan (absent, or ambiguous) contributes to the inputs digest in place of a plan
# body. JSON `null`, so no plan body, the empty string included, can collide with it.
NO_PLAN = None

_SENTENCE = (
    "The evaluator's verdict on this PR at the head below. A later evaluation reads it to carry this "
    "verdict over a base-only update; edit nothing here."
)

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_COMMENT_ID_RE = re.compile(r"#issuecomment-(\d+)$")
_FIELD_RE = re.compile(r"^- ([A-Za-z][A-Za-z ]*): (.*)$")
# One line with no ASCII space or control character, which git refuses in a branch name too.
_BASE_RE = re.compile(r"^[^\x00-\x20\x7f]+\Z")
_FENCE_RE = re.compile(r"^(`{3,})$")
_BLOCK_HEADING_RE = re.compile(r"^### (.+)$")
# ASCII digits only: `\d` matches every Unicode digit, and `strptime` accepts them, so a fullwidth time would pass.
_APPROVED_AT_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
_APPROVED_AT_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# Field label -> record key, in render order.
_FIELDS = (
    ("Head", "head"),
    ("Base", "base"),
    ("Verdict", "verdict"),
    ("Rigor", "rigor"),
    ("Full rules", "full_rules"),
    ("Inputs", "inputs"),
    ("Carried from", "carried_from"),
    ("Approved at", "approved_at"),
    ("Merge", "merge"),
    ("Squash subject", "squash_subject"),
)
_REQUIRED = ("head", "verdict", "rigor", "full_rules", "inputs")


# ---------------------------------------------------------------------------
# The record: render and parse.
# ---------------------------------------------------------------------------


def _fence_for(text):
    """A backtick fence one longer than the longest backtick run in ``text``, at least three."""
    runs = [len(run) for run in re.findall(r"`+", text)]
    return "`" * max(3, (max(runs) + 1) if runs else 3)


def valid_approved_at(value):
    """Whether ``value`` is an approval time in the record's grammar: exactly ``YYYY-MM-DDTHH:MM:SSZ`` (UTC,
    whole seconds) and a real date and time."""
    if not isinstance(value, str) or not _APPROVED_AT_RE.match(value):
        return False
    try:
        datetime.strptime(value, _APPROVED_AT_FORMAT)
    except ValueError:
        return False
    return True


def utc_now():
    """The current UTC time in the record's ``Approved at`` grammar."""
    return datetime.now(timezone.utc).strftime(_APPROVED_AT_FORMAT)


def _subject_error(subject):
    """Why ``subject`` is not a squash subject in the record's grammar, or ``None``: one line, not blank."""
    if not isinstance(subject, str):
        return "the squash subject must be a string, got %r" % (subject,)
    if "\n" in subject or "\r" in subject:
        return "the squash subject must be one line"
    if not subject.strip():
        return "the squash subject must not be blank"
    return None


def _merge_error(merge):
    """Why ``merge`` (``{strategy, subject, body}``) is not a recorded merge in the record's grammar, or ``None``:
    a strategy from :data:`MERGE_STRATEGIES`, a one-line subject and a body exactly when it is ``squash``."""
    if not isinstance(merge, dict):
        return "merge must be a dict with strategy, subject and body, got %r" % (merge,)
    strategy, subject, body = merge.get("strategy"), merge.get("subject"), merge.get("body")
    if strategy not in MERGE_STRATEGIES:
        return "merge strategy must be one of %s, got %r" % ("/".join(MERGE_STRATEGIES), strategy)
    if strategy != "squash":
        if subject is not None or body is not None:
            return "only a squash merge carries a subject and a body"
        return None
    if subject is None or body is None:
        return "a squash merge needs both a subject and a body"
    if not isinstance(body, str):
        return "the squash body must be a string, got %r" % (body,)
    return _subject_error(subject)


def _fenced(name, text):
    """The record lines of one block: blank line, ``### <name>``, a fence, the text, the same fence."""
    if not text.endswith("\n"):
        text += "\n"
    fence = _fence_for(text)
    return ["", "### %s" % name, fence, text + fence]


def render_record(head, verdict, rigor, full_rules, inputs, carried_from=None, blocks=None,
                  approved_at=None, merge=None, base=None):
    """The record body (str). ``blocks`` maps a :data:`CARRIED_BLOCKS` name to its file's text; each is
    written verbatim inside its own fence, in :data:`CARRIED_BLOCKS` order. A block that does not end in
    a newline gains one; that, and :func:`parse_record` reading CRLF line endings as LF, are the only changes
    the round trip makes to it. ``approved_at`` (#286) is the approval time (:func:`valid_approved_at`);
    ``merge`` the merge S6 decided, ``{strategy, subject, body}`` as :func:`parse_record` returns it — on
    ``squash`` the subject is a field line and the body a ``squash-body`` block written after the carried
    blocks, under the same fence rule. ``base`` (#290) is the branch the PR was into when it was judged. Each ``None``
    writes no line, which is how a record written before #286, or #290, reads. Raises ``ValueError`` on a value
    outside its grammar, so a record that would not parse is never rendered."""
    if not _SHA_RE.match(head or ""):
        raise ValueError("head must be a 40-character lowercase hex SHA, got %r" % head)
    if verdict not in VERDICTS:
        raise ValueError("verdict must be one of %s, got %r" % ("/".join(VERDICTS), verdict))
    if rigor not in RIGOR_LEVELS:
        raise ValueError("rigor must be one of %s, got %r" % ("/".join(RIGOR_LEVELS), rigor))
    if inputs != NO_INPUTS and not _DIGEST_RE.match(inputs or ""):
        raise ValueError("inputs must be a 64-character hex digest or %r, got %r" % (NO_INPUTS, inputs))
    if carried_from is not None and not _SHA_RE.match(carried_from):
        raise ValueError("carried_from must be a 40-character lowercase hex SHA, got %r" % carried_from)
    blocks = dict(blocks or {})
    unknown = sorted(set(blocks) - set(CARRIED_BLOCKS))
    if unknown:
        raise ValueError("unknown block(s): %s" % ", ".join(unknown))
    if approved_at is not None and not valid_approved_at(approved_at):
        raise ValueError("approved_at must be YYYY-MM-DDTHH:MM:SSZ and a real UTC time, got %r" % (approved_at,))
    if merge is not None:
        error = _merge_error(merge)
        if error:
            raise ValueError(error)
    if base is not None and not _BASE_RE.match(base):
        raise ValueError("base must be one branch name, got %r" % (base,))
    lines = [
        VERDICT_MARKER,
        _SENTENCE,
        "",
        "- Head: %s" % head,
    ]
    if base is not None:
        lines.append("- Base: %s" % base)
    lines += [
        "- Verdict: %s" % verdict,
        "- Rigor: %s" % rigor,
        "- Full rules: %s" % ("yes" if full_rules else "no"),
        "- Inputs: %s" % inputs,
    ]
    if carried_from is not None:
        lines.append("- Carried from: %s" % carried_from)
    if approved_at is not None:
        lines.append("- Approved at: %s" % approved_at)
    if merge is not None:
        lines.append("- Merge: %s" % merge["strategy"])
        if merge["strategy"] == "squash":
            lines.append("- Squash subject: %s" % merge["subject"])
    for name in CARRIED_BLOCKS:
        if name in blocks:
            lines += _fenced(name, blocks[name])
    if merge is not None and merge["strategy"] == "squash":
        lines += _fenced("squash-body", merge["body"])
    return "\n".join(lines) + "\n"


def parse_record(body):
    """The record's fields, or ``None`` when its marker line, a field or a block's fences do not parse: an
    unknown, duplicated or malformed field, a missing required field, or an unknown, duplicated or unclosed block.
    Never raises. ``None`` reads as ``no-record``. It checks grammar, not provenance: prose lines between the fields
    are ignored, and an edit that keeps the grammar (another valid SHA, a block removed) still parses — only this
    account's own comment counts as a record (:func:`find_record`), which is what keeps a stranger's edit out.

    The #286 lines fail closed the same way: an ``Approved at`` value that is not :func:`valid_approved_at`, a
    ``Merge`` value outside :data:`MERGE_STRATEGIES`, ``squash`` missing its subject (or a blank one) or its
    ``squash-body`` block, ``merge`` or ``rebase`` carrying either, or a subject or body with no ``Merge`` line.

    Returns ``{head, base, verdict, rigor, full_rules, inputs, carried_from, blocks, approved_at, merge}``: ``base``
    ``None`` on a record written before #290, ``full_rules`` a bool, ``carried_from`` ``None`` when absent, ``blocks`` a dict of the :data:`CARRIED_BLOCKS`
    present (name -> text), ``approved_at`` a str or ``None``, ``merge`` ``{strategy, subject, body}`` or ``None``
    (``subject`` and ``body`` ``None`` unless the strategy is ``squash``). A record written before #286 has
    ``approved_at`` and ``merge`` ``None``."""
    if not isinstance(body, str):
        return None
    lines = body.replace("\r\n", "\n").split("\n")
    if not lines or lines[0] != VERDICT_MARKER:
        return None
    labels = dict(_FIELDS)
    fields = {}
    blocks = {}
    merge_blocks = {}
    i = 1
    # The fields, with the one prose sentence and blank lines around them.
    while i < len(lines) and not lines[i].startswith("### "):
        line = lines[i]
        i += 1
        if line.startswith("- "):
            match = _FIELD_RE.match(line)
            if not match or match.group(1) not in labels:
                return None
            key = labels[match.group(1)]
            if key in fields:
                return None
            fields[key] = match.group(2)
    # The blocks: `### <name>`, a fence line, the text, the same fence; blank lines between blocks.
    while i < len(lines):
        line = lines[i]
        if line == "":
            i += 1
            continue
        heading = _BLOCK_HEADING_RE.match(line)
        name = heading.group(1) if heading else None
        if name in CARRIED_BLOCKS:
            target = blocks
        elif name in MERGE_BLOCKS:
            target = merge_blocks
        else:
            return None
        if name in target:
            return None
        if i + 1 >= len(lines) or not _FENCE_RE.match(lines[i + 1]):
            return None
        fence = lines[i + 1]
        j = i + 2
        while j < len(lines) and lines[j] != fence:
            j += 1
        if j >= len(lines):
            return None
        target[name] = "".join(text + "\n" for text in lines[i + 2:j])
        i = j + 1
    if any(key not in fields for key in _REQUIRED):
        return None
    if not _SHA_RE.match(fields["head"]) or fields["verdict"] not in VERDICTS:
        return None
    if fields["rigor"] not in RIGOR_LEVELS or fields["full_rules"] not in ("yes", "no"):
        return None
    if fields["inputs"] != NO_INPUTS and not _DIGEST_RE.match(fields["inputs"]):
        return None
    carried_from = fields.get("carried_from")
    if carried_from is not None and not _SHA_RE.match(carried_from):
        return None
    base = fields.get("base")
    if base is not None and not _BASE_RE.match(base):
        return None
    approved_at = fields.get("approved_at")
    if approved_at is not None and not valid_approved_at(approved_at):
        return None
    strategy = fields.get("merge")
    subject = fields.get("squash_subject")
    body = merge_blocks.get("squash-body")
    if strategy is None:
        if subject is not None or body is not None:
            return None
        merge = None
    else:
        merge = {"strategy": strategy, "subject": subject, "body": body}
        if _merge_error(merge):
            return None
    return {
        "head": fields["head"],
        "base": base,
        "verdict": fields["verdict"],
        "rigor": fields["rigor"],
        "full_rules": fields["full_rules"] == "yes",
        "inputs": fields["inputs"],
        "carried_from": carried_from,
        "blocks": blocks,
        "approved_at": approved_at,
        "merge": merge,
    }


def comment_id_from_url(url):
    """The numeric REST comment id from a comment URL's ``#issuecomment-<n>`` fragment, or ``None``.
    Never a thread comment's ``id``, a GraphQL node id the REST delete and edit endpoints reject."""
    match = _COMMENT_ID_RE.search(url or "")
    return int(match.group(1)) if match else None


def _login(comment):
    author = comment.get("author")
    if isinstance(author, dict):
        return author.get("login")
    return author if isinstance(author, str) else None


def find_record(comments, viewer):
    """``(record | None, untrusted_count, other_account_count)`` over a PR's conversation comments
    (``gh pr view`` shape: ``author.login``, ``authorAssociation``, ``body``, ``createdAt``, ``url``).

    Only comments whose body starts with :data:`VERDICT_MARKER` are considered. One by an untrusted
    association is counted in ``untrusted_count``; a trusted one by another login in
    ``other_account_count``; neither is ever parsed. Of the rest (this account's, trusted), the newest
    by ``createdAt`` is the record — a second survives when this account's own delete failed, or when a later APPROVE
    posted without deleting one it could not read or address (unparseable, or no ``#issuecomment-`` id), and the
    newer is the later verdict either way. ``record`` is the parsed record plus ``comment_id``, ``url`` and
    ``created_at`` (the comment's ``createdAt``), or
    ``None`` when there is no such comment, the newest one does not parse, or the newest one has been edited
    (``includesCreatedEdit``). An edit keeps the comment's author and ``createdAt``, and anyone with write access can
    edit another account's comment, so an edited body is no proof this account wrote it (SEC-1 on PR #256); the
    evaluator's own in-place COMMENT void is an edit too, and reads the same way: nothing carries. Never raises."""
    counted = []
    untrusted = 0
    other = 0
    for comment in comments or []:
        if not isinstance(comment, dict) or not (comment.get("body") or "").startswith(VERDICT_MARKER):
            continue
        if not trust.is_trusted_comment(comment):
            untrusted += 1
        elif not viewer or _login(comment) != viewer:
            other += 1
        else:
            counted.append(comment)
    if not counted:
        return None, untrusted, other
    newest = counted[0]
    for comment in counted[1:]:
        if (comment.get("createdAt") or "") >= (newest.get("createdAt") or ""):
            newest = comment
    if newest.get("includesCreatedEdit"):
        return None, untrusted, other
    parsed = parse_record(newest.get("body"))
    if parsed is None:
        return None, untrusted, other
    record = dict(parsed, comment_id=comment_id_from_url(newest.get("url")), url=newest.get("url"),
                  created_at=newest.get("createdAt"))
    return record, untrusted, other


def approved_record(comments, viewer, base):
    """The record that says a PR into ``base`` is approved and how to merge it, or ``None``: :func:`find_record`'s counted
    record, only when its verdict is ``APPROVE``, it holds both an approval time and a merge (one written before #286 holds
    neither), and ``base`` is the branch it was judged for. The one reading of "approved": the merger's queue, its check
    and the coordinator all call it (#287).

    Changing a PR's base on GitHub moves no commit, yet it changes what a merge brings in: into its new base the PR
    carries everything on its old one, which nobody judged (SEC-2 on PR #299). GitHub does that by itself when a merged
    base branch is deleted. A record that names no branch cannot show which one it was judged for, so it approves nothing.

    It approves ``record["head"]``, and this function is not given the PR's current head. A caller must compare the two
    before it merges: at another head the approval stands only as :func:`build_carry_forward` says, and on an
    epic-integration PR not at all."""
    record = find_record(comments, viewer)[0]
    if record is None or record["verdict"] != "APPROVE" or record["approved_at"] is None or record["merge"] is None:
        return None
    if record["base"] is None or record["base"] != base:
        return None
    return record


def inputs_digest(issues):
    """``(digest, numbers)``: sha256 over the issues a verdict was judged against, in number order —
    each issue's number, body and assembled plan body (:data:`NO_PLAN` when it has none). ``issues`` is
    ``[{number, body, plan_body}]``; a number listed twice counts once. An empty list is
    ``(NO_INPUTS, [])``."""
    by_number = {}
    for issue in issues or []:
        number = issue.get("number")
        if isinstance(number, int) and number not in by_number:
            by_number[number] = issue
    numbers = sorted(by_number)
    if not numbers:
        return NO_INPUTS, []
    entries = [
        [n, by_number[n].get("body") or "",
         by_number[n].get("plan_body") if by_number[n].get("plan_body") is not None else NO_PLAN]
        for n in numbers
    ]
    canonical = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
    return sha256_hex(canonical.encode("utf-8")), numbers


# ---------------------------------------------------------------------------
# The fact.
# ---------------------------------------------------------------------------


class _GitFailure(RuntimeError):
    """A git call failed: the fact reads ``history-unreadable``, and :func:`compare_change` raises it."""


def _git(git_dir, args):
    result = process.run(["git"] + args, cwd=str(git_dir))
    if result.returncode != 0:
        raise _GitFailure("git %s failed" % " ".join(args[:2]))
    return result.stdout


def _parents(git_dir, sha):
    """``[p1, p2, …]`` of ``sha``, read from its own commit object (no parent object is read)."""
    fields = _git(git_dir, ["rev-list", "--parents", "-n", "1", sha, "--"]).split()
    if not fields or fields[0] != sha:
        raise _GitFailure("rev-list returned no commit for %s" % sha)
    return fields[1:]


def _is_ancestor(git_dir, ancestor, descendant):
    result = process.run(["git", "merge-base", "--is-ancestor", ancestor, descendant], cwd=str(git_dir))
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    raise _GitFailure("merge-base --is-ancestor failed")


def _merge_tree(git_dir, p1, p2):
    """``(tree, clean, files)`` of ``git merge-tree --write-tree``, which merges ``p2`` into ``p1`` without touching the
    checkout: the tree it makes, whether that took no conflict, and the conflicting paths, sorted.

    git exits 1 on a conflict and also for a commit it does not have, and only the first prints a tree, so anything
    without one raises :class:`_GitFailure` instead of reading as a conflict."""
    try:
        result = process.run(["git", "merge-tree", "--write-tree", "--name-only", "-z", "--no-messages", p1, p2],
                             cwd=str(git_dir))
    except UnicodeDecodeError as exc:
        raise _GitFailure("a conflicting path is not UTF-8: %s" % exc) from exc
    tree, *files = result.stdout.split("\0")
    if result.returncode not in (0, 1) or not _SHA_RE.match(tree):
        raise _GitFailure("merge-tree failed")
    return tree, result.returncode == 0, sorted({path for path in files if path})


def _clean_merge_tree(git_dir, p1, p2):
    """The tree of ``p1`` and ``p2`` merged, or ``None`` on a conflict (:func:`_merge_tree`)."""
    tree, clean, _files = _merge_tree(git_dir, p1, p2)
    return tree if clean else None


def conflict_files(git_dir, head, tip):
    """The paths that conflict when ``tip`` is merged into ``head``, sorted; ``[]`` for a clean merge
    (:func:`_merge_tree`)."""
    _tree_sha, clean, files = _merge_tree(git_dir, head, tip)
    if clean:
        return []
    if not files:
        raise _GitFailure("merge-tree reported a conflict and named no path")
    return files


# What a merge commit changed beyond git's own merge of its parents. The options keep the reader's git config from
# hiding or replacing any of it (how a hunk is cut and prefixed stays the reader's); `--no-renames` lists both ends of a move, so a file emptied into a conflicted one is named, and `--text` shows the
# content of a file an attribute marks `-diff` or `binary`, which git would otherwise replace with one sentence: whoever
# judges this diff would then judge nothing.
_REMERGE_DIFF = ["-c", "merge.conflictStyle=diff3", "show", "--remerge-diff", "--format=", "--no-color", "--no-ext-diff",
                 "--no-textconv", "--text", "--no-renames", "--no-show-signature", "--ignore-submodules=none"]


def remerge_diff(git_dir, merge, name=None):
    """``(text, paths)``: the merge commit's remerge diff and the sorted paths it names, both empty when the commit is
    exactly git's own merge. With ``name``, that one file's part alone.

    ``paths`` leaves out a file whose edit/delete conflict was settled by keeping the file as git left it: the remerge has
    that content too. A caller that wants every resolved file adds the conflict's own list. Raises :class:`_GitFailure` on
    a failed read, on a diff that is not UTF-8 (a real binary file's) and on a commit that is not a two-parent merge, whose
    ordinary diff git would otherwise print here."""
    try:
        if len(_parents(git_dir, merge)) != 2:
            raise _GitFailure("%s is not a two-parent merge" % merge)
        only = [] if name is None else [name]
        text = _git(git_dir, ["--literal-pathspecs"] + _REMERGE_DIFF + [merge, "--"] + only)
        names = _git(git_dir, ["--literal-pathspecs"] + _REMERGE_DIFF + ["--name-only", "-z", merge, "--"] + only)
    except UnicodeDecodeError as exc:
        raise _GitFailure("the remerge diff is not UTF-8: %s" % exc) from exc
    return text, sorted({path for path in names.split("\0") if path})


def conflict_sides(git_dir, head, tip, files):
    """``(text, text)``: what ``head`` and what ``tip`` changed in ``files`` since their merge base, each a diff. A diff that is
    not UTF-8 raises :class:`_GitFailure`."""
    try:
        merge_base = _git(git_dir, ["merge-base", head, tip]).strip()
        return tuple(_git(git_dir, ["--literal-pathspecs", "diff", "--no-color", "--no-ext-diff", "--no-textconv",
                                    "--text", "--no-renames", "--ignore-submodules=none", merge_base, side, "--", *files])
                     for side in (head, tip))
    except UnicodeDecodeError as exc:
        raise _GitFailure("a conflicted file's diff is not UTF-8: %s" % exc) from exc


def _tree(git_dir, sha):
    return _git(git_dir, ["rev-parse", "--verify", "%s^{tree}" % sha]).strip()


def _was_resolved(git_dir, commit, parents):
    """Whether the two-parent merge ``commit`` is anything but git's own clean merge of ``parents``."""
    expected = _clean_merge_tree(git_dir, parents[0], parents[1])
    return expected is None or expected != _tree(git_dir, commit)


def resolved_merges(git_dir, chain):
    """The merges of ``chain`` (``facts.carry_forward.chain``) that are not git's own clean merge of their parents, oldest
    first, as the chain is. An edit slipped into a merge that had no conflict counts. Raises :class:`_GitFailure`."""
    return [step["merge"] for step in chain
            if _was_resolved(git_dir, step["merge"], _parents(git_dir, step["merge"]))]


def _merge_sides(git_dir, p1, p2):
    """``(pr_side, base_side)`` of the merge ``p1`` + ``p2``: the paths each parent changed against their one
    merge base — ``p1``'s the PR's at that step's head, ``p2``'s the base commits the merge brought in."""
    merge_base = _git(git_dir, ["merge-base", p1, p2]).strip()

    def changed(tip):
        out = _git(git_dir, ["diff", "--name-only", "--no-renames", "--ignore-submodules=none", "-z", merge_base, tip])
        return {path for path in out.split("\0") if path}

    return changed(p1), changed(p2)


def _base_tip(git_dir, base_ref):
    """The base's remote-tracking tip as a full SHA."""
    tip = _git(git_dir, ["rev-parse", "--verify", "--quiet", "refs/remotes/origin/%s^{commit}" % base_ref]).strip()
    if not _SHA_RE.match(tip):
        raise _GitFailure("the base's remote tip did not resolve")
    return tip


# What `compare_change` drops from a file's patch: where each hunk sits, with the enclosing line git prints beside it, and
# the blob ids. No line git prints inside a hunk or a binary patch starts like either. The runner reads line endings as `\n`,
# so a change to those alone is not seen. A clean merge never makes one, and a resolved one cannot outside its conflicted files:
# `workspace.commit_conflict_merge` refuses any other path by name.
_HUNK_POSITION_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@.*$", re.MULTILINE)
_INDEX_LINE_RE = re.compile(r"^index [0-9a-f]+\.\.[0-9a-f]+(?: \d+)?\n", re.MULTILINE)


def _change_to(git_dir, merge_base, head, path):
    """What ``head`` changes in ``path`` since ``merge_base``, without its position: the ``-U0`` patch, read raw and with
    the path matched literally. ``--binary`` makes a file git will not show in lines comparable: without it every change
    to one prints the same sentence."""
    patch = _git(git_dir, ["--literal-pathspecs", "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames",
                           "--ignore-submodules=none", "--binary", "--full-index", "-U0", merge_base, head, "--", path])
    return _HUNK_POSITION_RE.sub("@@", _INDEX_LINE_RE.sub("", patch))


def compare_change(git_dir, base_ref, recorded_head, head_sha):
    """``{"files", "moved", "touched"}``, each a sorted path list: whether a PR's own change is the same at two heads.

    Each head is read against its own merge base with ``refs/remotes/origin/<base_ref>``. ``files`` is every path the PR
    changes at either head; ``moved`` those whose change differs between the two (:func:`_change_to`: a shifted line does
    not count, an added, removed or absorbed hunk does); ``touched`` those whose content differs between the two merge
    bases, so the base changed them. Never fetches. Any read that fails raises :class:`_GitFailure`, a diff that is not
    UTF-8 included, so an empty ``moved`` always means the changes were compared."""
    def changed(old, new):
        out = _git(git_dir, ["diff", "--name-only", "--no-renames", "--ignore-submodules=none", "-z", old, new])
        return {path for path in out.split("\0") if path}

    try:
        tip = _base_tip(git_dir, base_ref)
        old_base, new_base = (_git(git_dir, ["merge-base", tip, head]).strip() for head in (recorded_head, head_sha))
        files = changed(old_base, recorded_head) | changed(new_base, head_sha)
        moved = [path for path in files if _change_to(git_dir, old_base, recorded_head, path)
                 != _change_to(git_dir, new_base, head_sha, path)]
        touched = files & changed(old_base, new_base)
    except UnicodeDecodeError as exc:
        raise _GitFailure("a diff is not UTF-8: %s" % exc) from exc
    return {"files": sorted(files), "moved": sorted(moved), "touched": sorted(touched)}


def _touches(paths, targets):
    """Whether any of ``paths`` equals one of ``targets`` or sits under it (``targets`` are repo-relative, a
    trailing ``/`` ignored; ``.`` is the whole repo). A directory target therefore covers its files whether or
    not it is still a directory at the new head."""
    for target in targets:
        target = target.rstrip("/")
        for path in paths:
            if target in ("", ".") or path == target or path.startswith(target + "/"):
                return True
    return False


def _stricter(level, than):
    """Whether rigor ``level`` is stricter than ``than`` (``full`` > ``medium`` > ``light``)."""
    return RIGOR_LEVELS.index(level) < RIGOR_LEVELS.index(than)


def _stage_blocks(blocks, scratch_dir):
    """Stage each carried block under ``<scratch_dir>/carried/<name>.md`` and return the name -> path
    map, ``None`` for a block the record lacks. ``blocks`` ``None`` stages nothing and removes any
    block an earlier run in this scratch dir staged, so no stale file outlives the fact."""
    folder = Path(scratch_dir) / "carried"
    staged = {}
    for name in CARRIED_BLOCKS:
        path = folder / ("%s.md" % name)
        if blocks is not None and name in blocks:
            folder.mkdir(parents=True, exist_ok=True)
            atomic.write_text(path, blocks[name], prefix=".carried-")
            staged[name] = str(path)
        else:
            if path.exists():
                path.unlink()
            staged[name] = None
    return staged


# The file a squash body too long to carry inline spills to: never `squash-body.md`, which S6 writes in the same dir.
RECORDED_SQUASH_BODY = "recorded-squash-body.md"


def _stage_base(scratch_dir, base_ref):
    """Write ``base_ref`` to a file named for it, and return the path. The scratch dir is one folder per PR, shared by every
    session on it: under one fixed name, a second run on the PR's new base would change the branch the first one records. Only this file is
    kept apart so: a run's judgment files and squash texts still have one name each."""
    path = Path(scratch_dir) / ("record-base-%s.txt" % sha256_hex(base_ref.encode("utf-8")))
    atomic.write_text(path, base_ref + "\n", prefix=".record-base-")
    return str(path)


def _merge_fact(merge, scratch_dir):
    """The fact's copy of a record's ``merge``: ``None`` and a non-squash merge as they are; a squash merge's body
    through the spill rule (architecture.md §3) as ``body`` inline, or ``body_path`` under ``scratch_dir``
    (:data:`RECORDED_SQUASH_BODY`), with ``body_bytes`` / ``body_mode`` — read it back with
    ``pipelib.spill.read_section(merge, "body")``. The body is the PR author's ``## Summary``, so it never reaches the
    envelope above the threshold. A stale spilled file is removed when this fact spills none."""
    stale = Path(scratch_dir) / RECORDED_SQUASH_BODY
    if merge is None or merge["strategy"] != "squash":
        if stale.exists():
            stale.unlink()
        return dict(merge) if merge is not None else None
    fact = {"strategy": "squash", "subject": merge["subject"]}
    fact.update(spill_bytes(merge["body"].encode("utf-8"), "body", scratch_dir, filename=RECORDED_SQUASH_BODY))
    if fact["body_mode"] != "path" and stale.exists():
        stale.unlink()
    return fact


def _walk(git_dir, head_sha, recorded_head):
    """``[(commit, parents)]`` from ``head_sha`` back along first parents until the next one is
    ``recorded_head``, newest first; ``None`` when it is not reached within :data:`MAX_CHAIN` steps
    or the line ends first."""
    walk = []
    current = head_sha
    for _ in range(MAX_CHAIN):
        parents = _parents(git_dir, current)
        walk.append((current, parents))
        if not parents:
            return None
        if parents[0] == recorded_head:
            return walk
        current = parents[0]
    return None


def _chain_reason(git_dir, base_ref, head_sha, recorded_head, binding_paths):
    """``(reasons, chain)`` for the commits between ``recorded_head`` and ``head_sha``: walk first, then validate.
    ``not-on-chain`` and ``not-a-merge`` end the walk's later checks; ``parent-not-on-base``, ``resolved-conflict``,
    ``base-touches-pr-file`` and ``base-touches-grounding-doc`` are each evaluated over the whole chain, whatever
    the others found. A git failure adds ``history-unreadable`` and skips the checks not yet run. ``chain`` is
    ``[]`` unless the walk completed and neither ``not-on-chain``, ``not-a-merge`` nor ``history-unreadable`` is
    listed. Never raises a git failure."""
    reasons = []
    chain = []
    try:
        walk = _walk(git_dir, head_sha, recorded_head)
        if walk is None:
            return ["not-on-chain"], []
        walk.reverse()  # oldest first
        if any(len(parents) != 2 for _, parents in walk):
            return ["not-a-merge"], []
        chain = [{"merge": commit, "base_parent": parents[1]} for commit, parents in walk]
        base_tip = _base_tip(git_dir, base_ref)
        if any(not _is_ancestor(git_dir, parents[1], base_tip) for _commit, parents in walk):
            reasons.append("parent-not-on-base")
        if any(_was_resolved(git_dir, commit, parents) for commit, parents in walk):
            reasons.append("resolved-conflict")
        pr_paths, _merge_base, error = sensitive_paths.changed_paths_since(git_dir, base_tip, head=head_sha)
        if error is not None:
            raise _GitFailure(error)
        sides = [_merge_sides(git_dir, parents[0], parents[1]) for _commit, parents in walk]
        # The PR's files at the new head, and at the recorded head and every head between: a base commit that
        # repeats the PR's change to a file (a cherry-pick) merges clean and drops that file out of the new head's
        # set, so the new head alone would let the base's further edits to it through.
        pr_files = set(pr_paths)
        for pr_side, _base_side in sides:
            pr_files |= pr_side
        base_sides = [base_side for _pr_side, base_side in sides]
        if any(_touches(paths, pr_files) for paths in base_sides):
            reasons.append("base-touches-pr-file")
        if any(_touches(paths, binding_paths) for paths in base_sides):
            reasons.append("base-touches-grounding-doc")
    except (_GitFailure, UnicodeDecodeError, OSError):
        return reasons + ["history-unreadable"], []
    return reasons, chain


def binding_paths_from(grounding_docs, hosts=(doc_catalogue.CATALOGUE_FILE,)):
    """The paths a base update must not touch for a verdict to carry, in git's repo-relative form: every
    ``binding`` catalogue entry's path, normalized — matched as the path and everything under it, so a
    ``kind: dir`` entry's members are covered, and so is a directory the base removed (``kind`` is read at the
    new head) — plus the catalogue's host files (``doc_catalogue.catalogue_hosts``), whose edit can make a
    document binding. ``grounding_docs`` is ``doc_catalogue``'s entry list (``None`` reads as no entries);
    ``hosts`` defaults to ``CATALOGUE_FILE`` alone."""
    paths = {path for path in map(doc_catalogue.normal_repo_path, hosts or ()) if path}
    for entry in grounding_docs or []:
        if entry.get("authority") != doc_catalogue.AUTHORITY_BINDING:
            continue
        path = doc_catalogue.normal_repo_path(entry.get("path"))
        if path:
            paths.add(path)
    return paths


def build_carry_forward(git_dir, base_ref, head_sha, pr_type, pr_number, comments, viewer, issues,
                        binding_paths, rigor_fact, security, self_review, scratch_dir):
    """``(fact, notices)`` — ``facts.carry_forward`` for one PR at ``head_sha``.

    ``comments`` is the PR's conversation (:func:`find_record`), ``viewer`` this account's login,
    ``issues`` the judged issues as ``[{number, body, plan_body}]`` (:func:`inputs_digest`),
    ``binding_paths`` from :func:`binding_paths_from`, ``rigor_fact`` the prep's ``facts.rigor``,
    ``security`` its ``facts.security`` (``reviewed_sha``, ``reviewed_base``, ``record.basis``). Git runs in ``git_dir``,
    whose ``HEAD`` the caller asserted is ``head_sha``; it never fetches.

    The record is looked up on every PR type before any other check, so an epic-integration PR's record
    is still reported (and replaced or voided by the evaluator) though it is never carried, and so is
    ``approved_at``: the counted record's approval time when its verdict is ``APPROVE``, else ``None``.

    ``other-base`` (#290) is an ``APPROVE`` for another branch than ``base_ref``, or one that names none; its approval time
    is not reported, since a new approval into this branch is not the same one. ``base_path`` is the file ``base_ref`` was
    staged in for ``render --base-file``.

    ``reasons`` (#286) lists every failing :data:`CARRY_REASONS` member, in that order. The record checks
    (``epic-integration``, ``no-record``, ``not-approve``, ``other-base``, ``same-head``, ``no-inputs``) are each evaluated on
    their own. The chain walk (:func:`_chain_reason`) runs only on a non-epic-integration PR with a counted
    ``APPROVE`` record whose head is not ``head_sha``, so ``epic-integration`` and ``same-head`` stop only the
    walk; any git failure there reads ``history-unreadable``. ``inputs-changed`` and ``rigor-raised`` run whenever
    there is a counted ``APPROVE`` record, whatever the chain found. The ``record``'s squash body follows the spill
    rule (:func:`_merge_fact`). ``reason`` is the list's first entry — the
    member the checks named before the list existed — or ``None``, and ``holds`` is true exactly when the list is
    empty: only then is ``security_skip`` set or a carried block staged."""
    record, untrusted, other = find_record(comments, viewer)
    notices = []
    note = trust.untrusted_notice(untrusted, VERDICT_MARKER, "PR #%s" % pr_number)
    if note:
        notices.append(note)
    inputs, inputs_issues = inputs_digest(issues)
    approve = record is not None and record["verdict"] == "APPROVE"
    other_base = approve and record["base"] != base_ref
    base_path = _stage_base(scratch_dir, base_ref)
    merge_fact = _merge_fact(record["merge"] if record is not None else None, scratch_dir)
    fact = {
        "holds": False,
        "reason": None,
        "reasons": [],
        "record": (
            dict({key: record[key] for key in
                  ("comment_id", "url", "head", "base", "verdict", "rigor", "full_rules", "inputs", "carried_from",
                   "approved_at")},
                 merge=merge_fact)
            if record is not None else None
        ),
        "recorded_head": record["head"] if record is not None else None,
        "approved_at": record["approved_at"] if approve and not other_base else None,
        "base_path": base_path,
        "chain": [],
        "inputs": inputs,
        "inputs_issues": inputs_issues,
        "security_skip": False,
        "carried": _stage_blocks(None, scratch_dir),
        "untrusted": untrusted,
        "other_account": other,
    }

    reasons = []
    if pr_type == "epic-integration":
        reasons.append("epic-integration")
    if record is None:
        reasons.append("no-record")
    elif record["verdict"] != "APPROVE":
        reasons.append("not-approve")
    if other_base:
        reasons.append("other-base")
    if record is not None and record["head"] == head_sha:
        reasons.append("same-head")
    if not inputs_issues:
        reasons.append("no-inputs")
    chain = []
    if approve and pr_type != "epic-integration" and record["head"] != head_sha:
        chain_reasons, chain = _chain_reason(git_dir, base_ref, head_sha, record["head"], binding_paths)
        reasons += chain_reasons
    if approve:
        if record["inputs"] == NO_INPUTS or record["inputs"] != inputs:
            reasons.append("inputs-changed")
        level = (rigor_fact or {}).get("level")
        if (level not in RIGOR_LEVELS or _stricter(level, record["rigor"])
                or ((rigor_fact or {}).get("full_rules") and not record["full_rules"])):
            reasons.append("rigor-raised")

    reasons = sorted(set(reasons), key=CARRY_REASONS.index)
    fact["reasons"] = reasons
    fact["reason"] = reasons[0] if reasons else None
    fact["chain"] = chain
    if reasons:
        return fact, notices

    security = security or {}
    security_record = security.get("record") or {}
    fact["holds"] = True
    fact["security_skip"] = bool(
        security.get("reviewed_sha") == record["head"]
        and security.get("reviewed_base") == base_ref
        and self_review
        and security_record.get("basis") == "marker"
    )
    fact["carried"] = _stage_blocks(record["blocks"], scratch_dir)
    return fact, notices


# ---------------------------------------------------------------------------
# CLI.
# ---------------------------------------------------------------------------


def _sha_arg(value):
    if not _SHA_RE.match(value):
        raise argparse.ArgumentTypeError("expected a full 40-character lowercase hex SHA, got %r" % value)
    return value


def _inputs_arg(value):
    if value != NO_INPUTS and not _DIGEST_RE.match(value):
        raise argparse.ArgumentTypeError("expected a 64-character hex digest or %r, got %r" % (NO_INPUTS, value))
    return value


def _approved_at_arg(value):
    if not valid_approved_at(value):
        raise argparse.ArgumentTypeError("expected YYYY-MM-DDTHH:MM:SSZ, a real UTC time, got %r" % value)
    return value


def _read_text(parser, path, raw=False):
    """``path``'s text, or a usage error. ``raw`` turns off newline translation, so a ``\r`` reaches the caller as the
    shell's ``$(cat …)`` would read it."""
    try:
        with open(path, encoding="utf-8", newline="" if raw else None) as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        parser.error("cannot read %s: %s" % (path, exc))


def _merge_from_args(parser, args):
    """The recorded merge the arguments name (``None`` when none), after the CLI's pairing checks: APPROVE needs
    ``--merge`` and ``--base-file``; COMMENT takes neither, and no ``--approved-at`` or squash file; the squash files come exactly with
    ``--merge squash``. The subject file may end in one line feed and holds no other line break, a carriage
    return included. Each refusal is a
    ``parser.error`` (exit 2), so no ``ValueError`` from :func:`render_record` reaches here as a traceback."""
    squash_files = args.squash_subject_file is not None or args.squash_body_file is not None
    if args.verdict == "COMMENT":
        if args.merge is not None or args.approved_at is not None or squash_files or args.base_file is not None:
            parser.error("--verdict COMMENT takes no --merge, --approved-at, --base-file, --squash-subject-file or "
                         "--squash-body-file")
        return None
    if args.merge is None:
        parser.error("--verdict APPROVE requires --merge")
    if args.base_file is None:
        parser.error("--verdict APPROVE requires --base-file")
    if args.merge != "squash":
        if squash_files:
            parser.error("--squash-subject-file and --squash-body-file come only with --merge squash")
        return {"strategy": args.merge, "subject": None, "body": None}
    if args.squash_subject_file is None or args.squash_body_file is None:
        parser.error("--merge squash requires --squash-subject-file and --squash-body-file")
    subject = _read_text(parser, args.squash_subject_file, raw=True)
    # One trailing line feed only, what the merge line's `$(cat …)` strips: a CRLF leaves a `\r`, refused below.
    if subject.endswith("\n"):
        subject = subject[:-1]
    error = _subject_error(subject)
    if error:
        parser.error("%s: %s" % (args.squash_subject_file, error))
    body = _read_text(parser, args.squash_body_file)
    return {"strategy": "squash", "subject": subject, "body": body}


def main(argv):
    parser = argparse.ArgumentParser(prog="carry_forward.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="subcommand")
    render = sub.add_parser("render", help="write the verdict record body to --out")
    render.add_argument("--head", required=True, type=_sha_arg)
    render.add_argument("--verdict", required=True, choices=VERDICTS)
    render.add_argument("--rigor", required=True, choices=RIGOR_LEVELS)
    render.add_argument("--full-rules", action="store_true")
    render.add_argument("--inputs", required=True, type=_inputs_arg)
    render.add_argument("--carried-from", type=_sha_arg, default=None)
    render.add_argument("--judgment", default=None, help="the blast-radius judgment file")
    render.add_argument("--triage", default=None, help="the out-of-plan triage file")
    render.add_argument("--plan-threads", default=None, help="the plan-threads file")
    render.add_argument("--approved-at", type=_approved_at_arg, default=None,
                        help="the approval time to carry; absent on an APPROVE, the current UTC time")
    render.add_argument("--merge", choices=MERGE_STRATEGIES, default=None, help="the merge S6 decided")
    render.add_argument("--squash-subject-file", default=None, help="the squash subject, one line")
    render.add_argument("--squash-body-file", default=None, help="the squash body")
    render.add_argument("--base-file", default=None, help="the branch the PR is into, as the prep staged it")
    render.add_argument("--out", required=True)
    if not argv:
        parser.print_usage(sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    args = parser.parse_args(argv)
    if args.subcommand != "render":
        parser.print_usage(sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    merge = _merge_from_args(parser, args)
    approved_at = None
    if args.verdict == "APPROVE":
        approved_at = args.approved_at if args.approved_at is not None else utc_now()
    base = None
    if args.base_file is not None:
        base = _read_text(parser, args.base_file, raw=True)
        base = base[:-1] if base.endswith("\n") else base
        if not _BASE_RE.match(base):
            parser.error("%s: expected one branch name" % args.base_file)
    blocks = {}
    for name, path in (("blast-radius-judgment", args.judgment), ("out-of-plan-triage", args.triage),
                       ("plan-threads", args.plan_threads)):
        if path is None:
            continue
        blocks[name] = _read_text(parser, path)
    body = render_record(args.head, args.verdict, args.rigor, args.full_rules, args.inputs,
                         carried_from=args.carried_from, blocks=blocks, approved_at=approved_at, merge=merge,
                         base=base)
    try:
        atomic.write_text(args.out, body, prefix=".verdict-record-")
    except OSError as exc:
        # A failed write is a hard failure (architecture.md §3), not a malformed invocation: exit 1, no envelope.
        sys.stderr.write("carry_forward.py render: cannot write %s: %s\n" % (args.out, exc))
        sys.exit(1)
    data = body.encode("utf-8")
    emit_ok(payload={
        "op": "render",
        "out": str(args.out),
        "body_bytes": len(data),
        "body_sha256": sha256_hex(data),
        "blocks": [name for name in CARRIED_BLOCKS if name in blocks],
        "approved_at": approved_at,
        "merge": merge["strategy"] if merge is not None else None,
    })
    sys.exit(EXIT_OK)


if __name__ == "__main__":
    main(sys.argv[1:])
