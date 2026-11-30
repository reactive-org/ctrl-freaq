#!/usr/bin/env python3
"""carry_forward.py — the evaluator's verdict record and the base-only-update fact (#255).

A ready PR whose base moved is brought up to date by a merge the evaluator makes itself
(``workspace.py sync-base``). When the PR's own changes did not move, the verdict reached at the
earlier head can be carried to the new one instead of evaluating the PR again. Whether they moved is
a script fact, never the model's: the evaluator would otherwise be judging a merge commit it made.

Two things live here:

- **The verdict record** — one PR comment marked :data:`VERDICT_MARKER`, written by the evaluator at
  every APPROVE (and rewritten in place to ``COMMENT`` when a later verdict voids it). Its bytes are
  this module's alone: :func:`render_record`, reached through the ``render`` CLI, writes it and
  :func:`parse_record` reads it back. It names the head it was reached at, the verdict, the rigor it
  ran at, a digest of the issues and plans it was judged against, and up to three of the judgment
  files the next evaluation needs again (:data:`CARRIED_BLOCKS`), each verbatim in a fence.
- **The fact** — :func:`build_carry_forward`, composed by ``prep_evaluator.py`` into
  ``facts.carry_forward``. It ``holds`` only when every commit between the recorded head and the
  current head is a clean merge of base commits that touch none of the PR's files (at the recorded head
  or the current one), no binding grounding doc and none of the doc catalogue's host files, and the record's inputs and rigor still match. Otherwise
  ``reason`` names the first failing member of :data:`CARRY_REASONS`, in that order.

**Whose record counts.** Only one this account wrote (``author.login == viewer``) whose author
association is also trusted (``pipelib.trust``, #179): the association is a further check, never the
only one, as for a decision reply (``review_threads.annotate_decisions``). Any GitHub user can comment
on a PR, and a record decides whether a whole evaluation and the security pass are skipped.

**Refs.** Every ref is used by its full name (``refs/remotes/origin/<base>``, never ``origin/<base>``,
which a local branch of that name would shadow) and resolved to a SHA once; later git calls take the
SHA. Every worktree shares ``refs/remotes/origin/<base>``, and another session's fetch can move it
between two reads.

Every function is a pure, non-emitting core apart from :func:`main`; nothing here fetches or writes
to GitHub. ``build_carry_forward`` runs ``git`` in the checkout it is given (no fetch) and writes the
carried blocks under ``<scratch>/carried/``.

Usage::

    carry_forward.py render --head <sha> --verdict <APPROVE|COMMENT> --rigor <level> [--full-rules]
                            --inputs <hex|none> [--carried-from <sha>] [--judgment <path>]
                            [--triage <path>] [--plan-threads <path>] --out <path>

``render`` is always ``ok``; a malformed argument or an unreadable block file is a usage error
(exit 2, no envelope), and a failed write of ``--out`` a hard failure (exit 1, stderr, no envelope).
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import doc_catalogue  # noqa: E402
import sensitive_paths  # noqa: E402
from parse import RIGOR_LEVELS  # noqa: E402
from pipelib import atomic, process, trust  # noqa: E402
from pipelib.envelope import EXIT_OK, EXIT_USAGE_ERROR, emit_ok  # noqa: E402
from pipelib.hashing import sha256_hex  # noqa: E402

VERDICT_MARKER = "<!-- evaluator-verdict:v1 -->"

VERDICTS = ("APPROVE", "COMMENT")

# The judgment files a carried verdict needs again at the new head: `blast_radius.py assess --judgment`
# and `review_threads.py flags --triage` / `--plan-threads` take them, and a fresh session's scratch dir
# is not guaranteed to hold them. A closed set, in render order.
CARRIED_BLOCKS = ("blast-radius-judgment", "out-of-plan-triage", "plan-threads")

# Why the fact does not hold — a closed set, checked in this order; `reason` is the first that fails.
CARRY_REASONS = (
    "epic-integration",
    "no-record",
    "not-approve",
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
_FENCE_RE = re.compile(r"^(`{3,})$")
_BLOCK_HEADING_RE = re.compile(r"^### (.+)$")

# Field label -> record key, in render order.
_FIELDS = (
    ("Head", "head"),
    ("Verdict", "verdict"),
    ("Rigor", "rigor"),
    ("Full rules", "full_rules"),
    ("Inputs", "inputs"),
    ("Carried from", "carried_from"),
)
_REQUIRED = ("head", "verdict", "rigor", "full_rules", "inputs")


# ---------------------------------------------------------------------------
# The record: render and parse.
# ---------------------------------------------------------------------------


def _fence_for(text):
    """A backtick fence one longer than the longest backtick run in ``text``, at least three."""
    runs = [len(run) for run in re.findall(r"`+", text)]
    return "`" * max(3, (max(runs) + 1) if runs else 3)


def render_record(head, verdict, rigor, full_rules, inputs, carried_from=None, blocks=None):
    """The record body (str). ``blocks`` maps a :data:`CARRIED_BLOCKS` name to its file's text; each is
    written verbatim inside its own fence, in :data:`CARRIED_BLOCKS` order. A block that does not end in
    a newline gains one; that, and :func:`parse_record` reading CRLF line endings as LF, are the only changes
    the round trip makes to it. Raises ``ValueError`` on a value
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
    lines = [
        VERDICT_MARKER,
        _SENTENCE,
        "",
        "- Head: %s" % head,
        "- Verdict: %s" % verdict,
        "- Rigor: %s" % rigor,
        "- Full rules: %s" % ("yes" if full_rules else "no"),
        "- Inputs: %s" % inputs,
    ]
    if carried_from is not None:
        lines.append("- Carried from: %s" % carried_from)
    for name in CARRIED_BLOCKS:
        if name not in blocks:
            continue
        text = blocks[name]
        if not text.endswith("\n"):
            text += "\n"
        fence = _fence_for(text)
        lines += ["", "### %s" % name, fence]
        lines.append(text + fence)
    return "\n".join(lines) + "\n"


def parse_record(body):
    """The record's fields, or ``None`` when its marker line, a field or a block's fences do not parse: an
    unknown, duplicated or malformed field, a missing required field, or an unknown, duplicated or unclosed block.
    Never raises. ``None`` reads as ``no-record``. It checks grammar, not provenance: prose lines between the fields
    are ignored, and an edit that keeps the grammar (another valid SHA, a block removed) still parses — only this
    account's own comment counts as a record (:func:`find_record`), which is what keeps a stranger's edit out.

    Returns ``{head, verdict, rigor, full_rules, inputs, carried_from, blocks}``: ``full_rules`` a bool,
    ``carried_from`` ``None`` when absent, ``blocks`` a dict of the blocks present (name -> text)."""
    if not isinstance(body, str):
        return None
    lines = body.replace("\r\n", "\n").split("\n")
    if not lines or lines[0] != VERDICT_MARKER:
        return None
    labels = dict(_FIELDS)
    fields = {}
    blocks = {}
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
        if not heading or heading.group(1) not in CARRIED_BLOCKS or heading.group(1) in blocks:
            return None
        if i + 1 >= len(lines) or not _FENCE_RE.match(lines[i + 1]):
            return None
        fence = lines[i + 1]
        j = i + 2
        while j < len(lines) and lines[j] != fence:
            j += 1
        if j >= len(lines):
            return None
        blocks[heading.group(1)] = "".join(text + "\n" for text in lines[i + 2:j])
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
    return {
        "head": fields["head"],
        "verdict": fields["verdict"],
        "rigor": fields["rigor"],
        "full_rules": fields["full_rules"] == "yes",
        "inputs": fields["inputs"],
        "carried_from": carried_from,
        "blocks": blocks,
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
    newer is the later verdict either way. ``record`` is the parsed record plus ``comment_id`` and ``url``, or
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
    record = dict(parsed, comment_id=comment_id_from_url(newest.get("url")), url=newest.get("url"))
    return record, untrusted, other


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


class _GitFailure(Exception):
    """A git call failed: the fact reads ``history-unreadable``."""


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


def _clean_merge_tree(git_dir, p1, p2):
    """The tree ``git merge-tree --write-tree`` makes of ``p1`` and ``p2``, or ``None`` on a conflict
    (exit 1). Any other exit is a git failure."""
    result = process.run(["git", "merge-tree", "--write-tree", p1, p2], cwd=str(git_dir))
    if result.returncode == 1:
        return None
    if result.returncode != 0:
        raise _GitFailure("merge-tree failed")
    lines = result.stdout.split()
    if not lines:
        raise _GitFailure("merge-tree printed no tree")
    return lines[0]


def _tree(git_dir, sha):
    return _git(git_dir, ["rev-parse", "--verify", "%s^{tree}" % sha]).strip()


def _merge_sides(git_dir, p1, p2):
    """``(pr_side, base_side)`` of the merge ``p1`` + ``p2``: the paths each parent changed against their one
    merge base — ``p1``'s the PR's at that step's head, ``p2``'s the base commits the merge brought in."""
    merge_base = _git(git_dir, ["merge-base", p1, p2]).strip()

    def changed(tip):
        out = _git(git_dir, ["diff", "--name-only", "--no-renames", "-z", merge_base, tip])
        return {path for path in out.split("\0") if path}

    return changed(p1), changed(p2)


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
    """``(reason | None, chain)`` for the commits between ``recorded_head`` and ``head_sha``: walk first,
    then validate, each check over the whole chain before the next. Raises ``_GitFailure``."""
    walk = _walk(git_dir, head_sha, recorded_head)
    if walk is None:
        return "not-on-chain", []
    walk.reverse()  # oldest first
    if any(len(parents) != 2 for _, parents in walk):
        return "not-a-merge", []
    chain = [{"merge": commit, "base_parent": parents[1]} for commit, parents in walk]
    base_tip = _git(
        git_dir, ["rev-parse", "--verify", "--quiet", "refs/remotes/origin/%s^{commit}" % base_ref]
    ).strip()
    if not _SHA_RE.match(base_tip):
        raise _GitFailure("the base's remote tip did not resolve")
    for _commit, parents in walk:
        if not _is_ancestor(git_dir, parents[1], base_tip):
            return "parent-not-on-base", chain
    for commit, parents in walk:
        expected = _clean_merge_tree(git_dir, parents[0], parents[1])
        if expected is None or expected != _tree(git_dir, commit):
            return "resolved-conflict", chain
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
        return "base-touches-pr-file", chain
    if any(_touches(paths, binding_paths) for paths in base_sides):
        return "base-touches-grounding-doc", chain
    return None, chain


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
    ``security`` its ``facts.security`` (``reviewed_sha``, ``record.basis``). Git runs in ``git_dir``,
    whose ``HEAD`` the caller asserted is ``head_sha``; it never fetches.

    The record is looked up on every PR type before any other check, so an epic-integration PR's record
    is still reported (and replaced or voided by the evaluator) though it is never carried. ``reason``
    is ``None`` exactly when ``holds``. Any git failure reads ``history-unreadable``."""
    record, untrusted, other = find_record(comments, viewer)
    notices = []
    note = trust.untrusted_notice(untrusted, VERDICT_MARKER, "PR #%s" % pr_number)
    if note:
        notices.append(note)
    inputs, inputs_issues = inputs_digest(issues)
    fact = {
        "holds": False,
        "reason": None,
        "record": (
            {key: record[key] for key in
             ("comment_id", "url", "head", "verdict", "rigor", "full_rules", "inputs", "carried_from")}
            if record is not None else None
        ),
        "recorded_head": record["head"] if record is not None else None,
        "chain": [],
        "inputs": inputs,
        "inputs_issues": inputs_issues,
        "security_skip": False,
        "carried": _stage_blocks(None, scratch_dir),
        "untrusted": untrusted,
        "other_account": other,
    }

    def fail(reason, chain=None):
        fact["reason"] = reason
        if chain:
            fact["chain"] = chain
        return fact, notices

    if pr_type == "epic-integration":
        return fail("epic-integration")
    if record is None:
        return fail("no-record")
    if record["verdict"] != "APPROVE":
        return fail("not-approve")
    if record["head"] == head_sha:
        return fail("same-head")
    if not inputs_issues:
        return fail("no-inputs")
    try:
        reason, chain = _chain_reason(git_dir, base_ref, head_sha, record["head"], binding_paths)
    except (_GitFailure, UnicodeDecodeError, OSError):
        return fail("history-unreadable")
    if reason is not None:
        return fail(reason, chain)
    if record["inputs"] == NO_INPUTS or record["inputs"] != inputs:
        return fail("inputs-changed", chain)
    level = (rigor_fact or {}).get("level")
    if level not in RIGOR_LEVELS or _stricter(level, record["rigor"]):
        return fail("rigor-raised", chain)
    if (rigor_fact or {}).get("full_rules") and not record["full_rules"]:
        return fail("rigor-raised", chain)

    security = security or {}
    security_record = security.get("record") or {}
    fact["holds"] = True
    fact["chain"] = chain
    fact["security_skip"] = bool(
        security.get("reviewed_sha") == record["head"]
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
    render.add_argument("--out", required=True)
    if not argv:
        parser.print_usage(sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    args = parser.parse_args(argv)
    if args.subcommand != "render":
        parser.print_usage(sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    blocks = {}
    for name, path in (("blast-radius-judgment", args.judgment), ("out-of-plan-triage", args.triage),
                       ("plan-threads", args.plan_threads)):
        if path is None:
            continue
        try:
            blocks[name] = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            parser.error("cannot read %s: %s" % (path, exc))
    body = render_record(args.head, args.verdict, args.rigor, args.full_rules, args.inputs,
                         carried_from=args.carried_from, blocks=blocks)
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
    })
    sys.exit(EXIT_OK)


if __name__ == "__main__":
    main(sys.argv[1:])
