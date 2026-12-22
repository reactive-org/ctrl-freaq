#!/usr/bin/env python3
"""prep_review.py — the `review` tool's prep (#171): the PR's review threads still waiting on a person,
in the order the operator reviews them, each with its thread link, a Files-view link to its change and a
script-cut code excerpt the walk prints with every item, before its card (#245, #264).

    prep_review.py <issue> <owner/repo> [--phase <P>] [--refresh --head <40-hex>] [--scratch-dir PATH] [--cwd PATH]

The target is the issue; the PR is the open PR whose head is the checkout's branch. One envelope
(architecture.md §3) whose payload is:

    issue      {number, title, url}
    pr         {number, url, files_url, head_ref, base_ref, head} | null   — null: the branch carries no open PR
    workspace  the attach envelope (workspace.py's)
    plan       {present, body_path}  — trusted authors' plan comments only (SEC-1, `_plan_fact`)
    review     {head, available, truncated, viewer, counts, untrusted, next_f, threads_path} | null (no PR)
    items      [{key, seq, of, id, f, o, origin, url, path, subject, rank, flags, phase, claim,
                 reply_reason, advisory, group, security, root_text_path, link, excerpt, members,
                 title, change, why_flagged, what_to_decide, impact, checked, not_checked, design, summary, explanations, captures, on_page}]  — `design`
               {target, summary} on a design thread or a design summary (#206, #241); `summary` a design
               summary's hash and `explanations` the explanation ids it approves (#241, else null and []); `captures` on
               a design item whose counted root carries a captures line (#237): `{state, caption, record, build}`, the
               two captures staged (`item_captures` gives the shape), else null; `on_page` true exactly when the item's
               `id` is in `design_page.ids` (#270); `excerpt` `{path, kind: "code", lines, truncated}` — `path` the
               rendered `<scratch>/excerpt-<seq>-<key>.md`, `lines` its code lines (#277) — or
               `{path: null, kind: "none", reason}`, null on a multi-file item, a design summary and a thread with no
               path (a comment on the PR's conversation); each of `members`
               `{path, kind, link, excerpt, elided}`, a member's file `excerpt-<seq>-<key>-m<n>.md`
    design_page  {path, ids, approve_reply_path} | null — the one design findings page (#270): `path`
               `<scratch>/compare/index.html`, `ids` the thread ids it shows in `items` order (every design item: each
               design difference, design group and design summary), `approve_reply_path`
               `<scratch>/reply-design-approved.md`, holding exactly `Build approved in a chat review at <head[:7]>.`;
               null on --refresh, with no design item, and when the page could not be written
    left_out   {replaced, retired, changes-requested, superseded, accepted, operator_awaiting_resolver}
    phase      the `--phase` value, or null
    pause      {phase, reviews: [{url, created_at, head, body_path}]} | null — null without `--phase`, or when
               the threads were not read (no open PR, or `review.available` false)
    outside_phase  the count of listed threads not in phase `<P>` | null (the same three cases)
    design     `design_record.design_fact` for the issue (#206), whose
               `check_phase` says which `--phase` walk is the build-check phase's (#257, convention capture)
    ui_design  [{path, authority, summary, present, kind, members}] — the `role: ui-design` doc-catalogue entries at
               the asserted checkout, in declaration order: a `Convention` card's target doc (#257,
               `skills/_shared/follow-up-filing.md` "UX conventions"); `[]` with no catalogue (its
               `DOC_CATALOGUE_ABSENT` notice is not forwarded — "none declared" says it) and on --refresh
    scratch

**Facts by script, meaning by model** (CLAUDE.md). Which threads wait on a person, their order and the
code each one shows are derived here, from `review_threads.read_threads` — the reader the evaluator gates
on, so the tool sees exactly the states that gate approval (`skills/_shared/review-threads.md` §4). The
brief, the discussion and the operator's answer are the model's and the operator's.

**The judged head.** The checkout must sit at the PR head or ahead of it (`workspace._build_attach` with
`expected_remote_sha`, the resolver's rule, #257): a review session shares the issue's worktree with a resolver that
keeps building, so local commits not yet pushed pass, and a checkout behind or diverged from the PR head is still
`WORKSPACE_MISMATCH`. `review.head` is the PR head (`headRefOid`) whatever the checkout holds beyond it: the commit
the threads are judged at, the commit every excerpt is cut at, and the `--head` of every decision reply, so a decision
holds for the code the operator was shown and no later code (§6, §10). Excerpts, links and the thread read are git
reads of commits, so the resolver's unpushed work changes nothing they show. Two reads take the working tree: the
`<!-- ui-prototype -->` block (`design_record.read_block`, as every marker block is read) and a design item's record
capture named by a repo path (`design_record.copy_capture`). Both are design-stage inputs the build does not edit, so
an unpushed edit to one would reach the design fact or the design findings page, never a thread's code. A later push that
moves an accepted hunk supersedes the decision through the reader's hunk-unchanged-since-reply rule. `--refresh --head <sha>` (the
playbook's closing re-read) keeps the branch check, skips the at-or-ahead-of-head check, and judges at `--head`, which
must be a commit in the checkout: a missing one would read every pipeline thread as moved (`superseded`) and
report that nothing waits, so it is a hard failure instead.
No setup hooks run: the tool builds and tests nothing.

**Selection** (`is_waiting`): a thread is an item when it is not `replaced` or `retired` and is `unreviewed`, or an
`operator-thread` with `pending_reply` (the resolver answered; a person is still to look). Every other
thread is counted once in `left_out`. **Order** (`rank`, `order_items`): the lowest rank among a thread's
keys — security 1; design, design-departure (#241), highlight (#257), sensitive, judgment 2; plan 3; out-of-plan 4; a thread with no known key 5 (an operator thread, or the flagless successor of a human-rooted one); routine 6 — then
an advisory batch after every other thread of its rank (#181), then `F<n>`, then `O<n>`.

**The template parts** (#181, `template_parts`): `title` is the root heading's, and `change` / `why_flagged` /
`what_to_decide` / `impact` / `checked` / `not_checked` the text after the thread template's `**The change:**` /
`**Why it's flagged:**` / `**Decide:**` / `**Impact:**` / `**Checked:**` / `**Not checked:**` labels
(`skills/_shared/review-threads.md` §2) on a pipeline root the reader counted, else `null` — never taken from a root
anyone else wrote. `what_to_decide` and `impact` are one line; the others run to the next label, so a list stays
whole. A root posted before the shared layout carries `**What to decide:**` for `**Decide:**` and none of the new
parts, and one before #245 `**For users:**` for `**Impact:**`; both are read with no expiry, since those roots live
on open PRs. `advisory` and `group` are
`read_threads`' stamp fields.

**Phase mode** (`--phase <P>`, #172): the review of one resolver phase review (#257; a review pause before it).
`in_phase` filters the threads before selection, so `items`, their `seq` / `of` and `left_out` count phase `<P>`'s
threads only: a thread is in phase `<P>` when its root stamp's `phase` is `<P>` — a changes-required re-raise's
successors carry the same phase, a later phase review's successor its own, and an operator thread or an evaluator
thread none, so neither is selected. A `highlight:<N>` thread is the exception (#257): it is stamped with the phase
`<N>` it highlights whoever posted it, the evaluator's backstop and a successor a later phase review re-cut included,
so the walk of phase `<N>` selects it. `outside_phase` counts the rest. `pause_reviews` stages that phase review's
bodies, which hold its anchorless triggers, as context: every marked review in the trusted conversation stamped with phase `<P>`, in posting order,
after its marker and stamp lines. A body that is unmarked or untrusted never appears, since `read_threads` lists
only trusted entries and sets `phase` only on marked ones (SEC-3). No match is a `PAUSE_REVIEW_NOT_FOUND`
notice. Without `--phase` the run is the full-PR review, the three facts `null`.

**Links** (#245, `change_link`): an item's `url` is its root comment's, the thread link. Its `link` is the change in
the PR's Files view (`review_threads.diff_link`, the one formula): line-anchored (`R<start>[-R<end>]`) when the thread's
range mapped to the judged head (`_mapped_range`) sits inside one `-U0` new-side hunk of the PR's diff, merge base to
judged head (`review_threads._diff_files` + `_contained_hunk`, the spans a thread anchors on, read once per run), else
the file's diff. Every link names its file at the judged head, each path projected through the PR's renames once. A
member's `link` is line-anchored only when the member is the thread's anchor path and that range qualifies; a design
summary keeps its file-level link. `issue.url` and `pr.files_url` serve the walk's orientation.

**Excerpts** (`cut_blocks`, `render_blocks`, #277), cut and staged for the walk, which prints each item's excerpt
before its card (#264): the PR's diff of the thread's file, merge base to judged head at `-U3` (literal pathspec, no
textconv — the lines GitHub numbers), its anchor mapped from the root's commit with
`review_threads.map_range_between`. A line anchor keeps the hunks its range intersects; a file anchor, a base-side
human comment, an unmappable range or one outside every hunk takes the hunks from the top. Each hunk becomes one
block: a hunk that only adds lines, its added lines (no leading or trailing context, no `+`; unchanged lines between
two additions stay in the block, unmarked); one that only removes lines, a **Removed** block, likewise; one that removes and adds beyond a small edit (`SMALL_EDIT_LINES`, two of each), a
**Before** and **After** pair, each keeping the hunk's context; a small edit, the hunk as a diff. Blocks are taken in
hunk order within at most `EXCERPT_LINES` code lines, both sides of a pair counted and labels, fences, links and
notes not: a pair that does not fit falls back to its diff form, a block that still does not fit is cut to the
lines left (centred on the anchor's new-side lines under a line anchor) with a note, and hunks left over are noted
as not shown. The excerpt is a Markdown file the walk prints as it stands: per block a label naming the file at the
judged head and its line range (old-file numbers for Before and Removed, new-file for the rest; no `@@` header),
the code fenced in the file's language (`FENCE_LANGUAGES`, `text` when its suffix has no entry; a small edit in
`diff`) with its shared indentation stripped, and a `[View the change](…)` link (`change_link` on the block's added
lines, the After block's for a pair; a Removed block's links the file's diff). The file name and every code line
are neutralised so no PR-chosen text leaves its code span or fence. A multi-file thread (`member_paths`: a batch, a
sensitive group, a subject with its riders, #181) gives each member up to `MEMBER_LINES` code lines within the
item's budget, and lists the rest `elided`.

**Captures** (#237, `item_captures`): a design item's two captures are staged under `<scratch>/captures/<seq>-<key>/`,
on the opening run only (`--refresh` fetches and stages nothing). A capture it cannot stage is a
`REVIEW_CAPTURE_UNSTAGED` notice; it never stops the run.

**The design findings page** (#270, `design_page`): on the opening run, every design item
(`review_threads.is_design_flags`) becomes one section of one page, `compare_page.write_page` rendering it from the
repo's templates into `<scratch>/compare/`: a design difference or group with its captures (a group's first member's),
its difference and its Decide / Impact lines, a design summary with one row per explanation id its keys name, each with
its thread and change links. A summary's rows come from `review_threads.build_explanations` over the PR body at the
PR head, the staged plan and the record's state ids, its departures and decided deviations counted only when the PR
author is `review.viewer` or the author's association is trusted (`pipelib.trust`; one REST read, `_pr_author_association`,
made only when a summary is on the page and the author is not the viewer, a failed read untrusted). A capture the page
cannot show (not an image) leaves its finding on the page with a line saying why. Only a page it cannot write (an
`OSError` on the page, its images or the approval reply, or a template it cannot read or fill) is the one
`REVIEW_COMPARE_PAGE_UNWRITTEN` notice, `design_page` null and every `on_page` false: the walk then takes each design
item on its own `Thread` card.

It writes nothing to GitHub and changes no file, branch or commit in the repo. For a design item it reads the root's
rendered body (one `gh api` call) and fetches its allowlisted captures. Its one repo write is
`sensitive_paths.changed_paths`' `git fetch origin <base>`, which updates the remote-tracking ref (as the
evaluator's and resolver's preps do); otherwise it writes only its scratch dir (`/tmp/gh-review-<N>/` by
default).

Exit codes: 0 with an envelope (`ok`, or `needs_decision`: `AUTH_REQUIRED`, `TARGET_IS_PR`,
`WORKSPACE_MISMATCH`, forwarded from their producers, or `MARKER_AMBIGUOUS` on two trusted plan comments or two
trusted copies of one plan part); 2 on a usage error; 1 with
no envelope on a hard failure — a failed issue gather, a failed open-PR lookup (`OPEN_PR_LOOKUP_UNAVAILABLE`
on stderr: unknown, never read as "no PR"), a `--refresh --head` that is not a commit in the checkout, or a
checkout that is missing or not in git, each with a `prep_review:` line on stderr; or a composed producer's own
hard failure (a failed `gh pr view`, a failed `git ls-remote`, a path inside a repo but outside any work tree —
a bare repo, a `.git` directory), with that producer's stderr.
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import branching  # noqa: E402
import compare_page  # noqa: E402  (the design findings page, #237, #270)
import design_record  # noqa: E402  (the issue's design record and block, and a design item's captures, #206, #237)
import doc_catalogue  # noqa: E402  (the `Convention` card's target doc, #257)
import gh_gather  # noqa: E402
import gh_pr_gather  # noqa: E402
import plan_parts  # noqa: E402
import review_threads  # noqa: E402
import sensitive_paths  # noqa: E402
import workspace  # noqa: E402
from pipelib import atomic, process, trust  # noqa: E402
from pipelib.decisions import MARKER_AMBIGUOUS, needs_decision  # noqa: E402
from pipelib.envelope import emit_needs_decision, emit_ok  # noqa: E402
from pipelib.thread import load_thread  # noqa: E402

EXCERPT_LINES = 40
MEMBER_LINES = 12

# The issue body's review order (#171 "Prep (a script)"): security findings, review-level raises, plan
# deviations, out-of-plan files, the routine batch last. A thread with no known key (an operator thread, or the
# flagless successor of a human-rooted one) carries no pipeline risk signal, so it goes just before the batch.
# Not §7's cap order, which is the evaluator's posting priority.
# A design summary's `design-departure:` keys (#241) rank with the design threads whose differences it explains.
# A highlight (#257) ranks with them too: a phase's own request that a person look at its code.
KEY_RANKS = {"security": 1, "design": 2, "design-departure": 2, "highlight": 2, "sensitive": 2, "judgment": 2,
             "plan": 3, "out-of-plan": 4, "routine": 6}
OPERATOR_RANK = 5

LEFT_OUT_KEYS = ("replaced", "retired", "changes-requested", "superseded", "accepted", "operator_awaiting_resolver")

REVIEW_EXCERPTS_UNAVAILABLE = "REVIEW_EXCERPTS_UNAVAILABLE"
MARKER_UNTRUSTED = trust.MARKER_UNTRUSTED
PAUSE_REVIEW_NOT_FOUND = "PAUSE_REVIEW_NOT_FOUND"
# #237: a design item's capture prep could not stage (a `local` path, an off-allowlist URL, a failed fetch or copy),
# and (#270) the design findings page it could not write. Notices, never a stop: the walk prints the links or paths it
# has, and takes each design item on its own `Thread` card when the page is missing.
REVIEW_CAPTURE_UNSTAGED = "REVIEW_CAPTURE_UNSTAGED"
REVIEW_COMPARE_PAGE_UNWRITTEN = "REVIEW_COMPARE_PAGE_UNWRITTEN"
CAPTURES_DIR = "captures"
COMPARE_DIR = "compare"
# #270: the `Design page` card's **Build approved** reply, staged beside the page (`design_page.approve_reply_path`).
APPROVE_REPLY_NAME = "reply-design-approved.md"
APPROVE_REPLY_TEXT = "Build approved in a chat review at %s."
# The one option a duplicated plan comment offers: the review tool writes nothing to clear it.
_DUPLICATE_OPTION = "delete the stale duplicate plan comment(s) in GitHub, then re-run the review"

_HEX40_RE = re.compile(r"[0-9a-f]{40}")
_DISCUSSION_ID_RE = re.compile(r"#discussion_r([1-9][0-9]*)$")
# ASCII digits only: `str.isdigit` also accepts `²`, which `int` refuses, so a usage error would crash instead.
_DIGITS_RE = re.compile(r"[0-9]+")
_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


class _DiscardStream:
    """A write-sink for ``gh_gather.run(stream=...)``: prep consumes only the returned envelope."""

    def write(self, _data):
        return None

    def flush(self):
        return None


def default_scratch(issue):
    return "/tmp/gh-review-%s" % issue


# ---------------------------------------------------------------------------
# Selection and order — pure
# ---------------------------------------------------------------------------


is_waiting = review_threads.is_waiting


def left_out_key(thread):
    """The one `left_out` key a thread that is not an item counts under: `replaced` first, then `retired` (a
    trusted review stamp retired it, #206), then its state."""
    if thread.get("replaced"):
        return "replaced"
    if thread.get("retired"):
        return "retired"
    if thread.get("state") == "operator-thread":
        return "operator_awaiting_resolver"
    return thread.get("state")


def rank(thread):
    """The lowest rank among the thread's flag keys; `OPERATOR_RANK` for a thread with none it knows."""
    ranks = [KEY_RANKS[kind] for kind in (review_threads.flag_key_parts(k)[0] for k in thread.get("flags") or [])
             if kind in KEY_RANKS]
    return min(ranks) if ranks else OPERATOR_RANK


in_phase = review_threads.in_phase


def pause_reviews(conversation, phase):
    """The marked review entries of `read_threads`' conversation stamped with ``phase``, in posting order."""
    reviews = [c for c in conversation or []
               if c.get("kind") == "review" and c.get("marked") and c.get("phase") == phase]
    return sorted(reviews, key=lambda c: c.get("createdAt") or "")


def order_items(threads):
    """The waiting threads in review order: by `rank`, an advisory batch after every other thread of its rank
    (#181: it holds no approval while it waits, so every gating item comes first), then `F<n>` ascending, then
    `O<n>` ascending."""
    def key(thread):
        f, o = thread.get("f"), thread.get("o")
        return (rank(thread), bool(thread.get("advisory")), 0 if f is not None else 1,
                f if f is not None else (o or 0))
    return sorted((t for t in threads if is_waiting(t)), key=key)


# ---------------------------------------------------------------------------
# The excerpt — pure
# ---------------------------------------------------------------------------

# The fence language per file suffix (#277): lowercased `Path(path).suffix` → the fence's info string. A suffix it
# does not hold, or none, fences as `text`; a small edit kept as a diff always fences as `diff`. It holds Swift and
# Rails entries side by side, the stack-neutral example (CLAUDE.md "Editing conventions"): no review prompt names a
# language of its own.
FENCE_LANGUAGES = {
    ".py": "python",
    ".rb": "ruby", ".rake": "ruby", ".gemspec": "ruby",
    ".erb": "erb",
    ".swift": "swift",
    ".m": "objectivec",
    ".kt": "kotlin",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".c": "c", ".h": "c",
    ".cpp": "cpp", ".hpp": "cpp",
    ".cs": "csharp",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".json": "json",
    ".yml": "yaml", ".yaml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
    ".sql": "sql",
    ".sh": "bash", ".bash": "bash",
    ".md": "markdown",
}
FENCE_FALLBACK = "text"
# A small edit (#277): at most this many lines removed and this many added keeps the diff form.
SMALL_EDIT_LINES = 2

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_LEADING_WS_RE = re.compile(r"[ \t]*")


def fence_language(path):
    """The fence info string for ``path``'s code (:data:`FENCE_LANGUAGES`, ``text`` when its suffix has no
    entry). Pure."""
    return FENCE_LANGUAGES.get(Path(path or "").suffix.lower(), FENCE_FALLBACK)


def _parse_diff(diff_text):
    """The hunks of one file's unified diff: ``[{suffix, old, new, lines: [(text, old_pos, new_pos)]}]``.
    ``old_pos`` / ``new_pos`` are the old- and new-side line numbers each body line sits at (a `+` line's
    old position is the old line it precedes, and the other way round), which is what a recomputed header
    and the window's centre read."""
    hunks = []
    current = None
    # Split on newlines only: `str.splitlines` also breaks on a form feed, `\x1c`–`\x1e` or a lone `\r` inside
    # a content line, which would shift every later line's number.
    for line in (diff_text or "").rstrip("\n").split("\n"):
        match = _HUNK_HEADER_RE.match(line)
        if match:
            old_start, _, new_start, _, suffix = match.groups()
            old, new = int(old_start), int(new_start)
            # A side with count 0 numbers the line before the change; its next line is one on.
            if match.group(2) == "0":
                old += 1
            if match.group(4) == "0":
                new += 1
            current = {"suffix": suffix, "old": old, "new": new, "lines": []}
            hunks.append(current)
            continue
        if current is None:
            continue  # the file header
        old, new = current["old"], current["new"]
        tag = line[:1]
        if tag == "\\":
            current["lines"].append((line, None, None))
            continue
        current["lines"].append((line, old, new))
        if tag in (" ", ""):
            current["old"], current["new"] = old + 1, new + 1
        elif tag == "-":
            current["old"] = old + 1
        elif tag == "+":
            current["new"] = new + 1
    return hunks


def _new_span(hunk):
    """The new-side lines a hunk covers, ``(first, last)``; a pure deletion covers the line it sits before."""
    news = [new for text, _, new in hunk["lines"] if new is not None and text[:1] in (" ", "", "+")]
    if news:
        return min(news), max(news)
    positions = [new for _, _, new in hunk["lines"] if new is not None]
    first = positions[0] if positions else 1
    return first - 1, first


def _body(hunk):
    """One hunk's body rows ``(tag, code, old, new)``: ``tag`` `+`, `-` or ` ` (an empty diff line is context, as
    :func:`_parse_diff` numbers it), ``code`` the line without its marker or the one `\\r` a CRLF file's line ends
    with (its line ending, not its code: kept, it would print as `␍` on every line and stop a blank line reading as
    blank). The `\\ No newline at end of file` marker line is dropped."""
    rows = []
    for text, old, new in hunk["lines"]:
        if old is None and new is None:
            continue
        tag = text[:1]
        code = text[1:]
        if code.endswith("\r"):
            code = code[:-1]
        rows.append((tag if tag in ("+", "-") else " ", code, old, new))
    return rows


def _classify(rows):
    """``{form, rows}`` for one hunk's body (#277), or ``None`` for a hunk with no `+` or `-` line: only `+` →
    `added`, from the first `+` to the last; only `-` → `removed`, likewise; both, with at most
    :data:`SMALL_EDIT_LINES` of each → `diff`, the whole body; both, beyond that → `pair`, the whole body (its
    Before is the context and `-` rows, its After the context and `+` rows)."""
    plus = [i for i, row in enumerate(rows) if row[0] == "+"]
    minus = [i for i, row in enumerate(rows) if row[0] == "-"]
    if plus and not minus:
        return {"form": "added", "rows": rows[plus[0]:plus[-1] + 1]}
    if minus and not plus:
        return {"form": "removed", "rows": rows[minus[0]:minus[-1] + 1]}
    if not plus:
        return None
    if len(plus) <= SMALL_EDIT_LINES and len(minus) <= SMALL_EDIT_LINES:
        return {"form": "diff", "rows": rows}
    return {"form": "pair", "rows": rows}


def _size(block):
    """The code lines ``block`` shows: a pair counts both of its sides."""
    rows = block["rows"]
    if block["form"] == "pair":
        return sum(1 for row in rows if row[0] != "+") + sum(1 for row in rows if row[0] != "-")
    return len(rows)


def _span(values):
    values = [value for value in values if value is not None]
    return (min(values), max(values)) if values else None


def _public(block, cut=None):
    """The block fact ``{form, lines, old, new, added, cut}`` from ``block``'s rows: ``old`` / ``new`` the first and
    last line numbers it shows on each side (``None`` where it shows none), ``added`` the new-side span of its `+`
    rows (``None`` with none), ``lines`` its code without markers (a `diff` block's with them; a pair's
    ``{"before", "after"}``)."""
    form, rows = block["form"], block["rows"]
    old_rows = [row for row in rows if row[0] != "+"]
    new_rows = [row for row in rows if row[0] != "-"]
    if form == "pair":
        lines = {"before": [row[1] for row in old_rows], "after": [row[1] for row in new_rows]}
    elif form == "diff":
        lines = [row[0] + row[1] for row in rows]
    else:
        lines = [row[1] for row in rows]
    return {
        "form": form,
        "lines": lines,
        "old": None if form == "added" else _span(row[2] for row in old_rows),
        "new": None if form == "removed" else _span(row[3] for row in new_rows),
        "added": _span(row[3] for row in rows if row[0] == "+"),
        "cut": cut,
    }


def _window(rows, width, rng):
    """At most ``width`` of ``rows``: centred on the new-side rows inside ``rng`` when it is given and any lies in
    it, else from the top."""
    if len(rows) <= width:
        return rows
    begin = 0
    if rng is not None:
        start, end = rng
        inside = [i for i, row in enumerate(rows) if row[0] != "-" and row[3] is not None and start <= row[3] <= end]
        if inside:
            centre = (inside[0] + inside[-1]) // 2
            begin = max(0, min(centre - width // 2, len(rows) - width))
    return rows[begin:begin + width]


def cut_blocks(diff_text, rng, subject, cap):
    """``(blocks, truncated, omitted)``: one file's diff as code blocks (#277), at most ``cap`` code lines.

    ``rng`` is the anchor mapped to the judged head (``[start, end]``, or ``None``); ``subject`` is ``"line"`` or
    ``"file"``. A line anchor whose range intersects a hunk keeps only those hunks; anything else keeps every hunk
    from the top. Each hunk is one block (:func:`_classify`), taken greedily in hunk order: whole when its code lines
    fit the lines left; else a pair as its `diff` form when that fits; else cut to the lines left (a pair in its
    `diff` form), its window centred on the anchor's new-side lines under a line anchor (never a `removed` block's),
    else from its top, with ``cut`` ``(shown, total)`` and its numbers those of the lines kept. Once no line is left,
    each remaining hunk is ``omitted`` whole. ``truncated`` says a block was cut or a hunk omitted. Pure."""
    hunks = _parse_diff(diff_text)
    anchored = subject == "line" and rng is not None
    if anchored:
        start, end = rng
        hit = [h for h in hunks if _new_span(h)[0] <= end and _new_span(h)[1] >= start]
        if hit:
            hunks = hit
        else:
            anchored = False
    blocks, left, omitted, cut_any = [], cap, 0, False
    for hunk in hunks:
        rows = _body(hunk)
        block = _classify(rows)
        if block is None:
            continue
        if left <= 0:
            omitted += 1
            continue
        if _size(block) <= left:
            blocks.append(_public(block))
            left -= _size(block)
            continue
        if block["form"] == "pair":
            block = {"form": "diff", "rows": rows}
            if _size(block) <= left:
                blocks.append(_public(block))
                left -= _size(block)
                continue
        kept = _window(block["rows"], left, rng if anchored and block["form"] != "removed" else None)
        blocks.append(_public({"form": block["form"], "rows": kept}, cut=(len(kept), len(block["rows"]))))
        left, cut_any = 0, True
    return blocks, cut_any or omitted > 0, omitted


def block_lines(block):
    """The code lines ``block`` shows, both sides of a pair counted: what the excerpt's budget and ``lines`` count."""
    if block["form"] == "pair":
        return len(block["lines"]["before"]) + len(block["lines"]["after"])
    return len(block["lines"])


def _shared_indent(lines):
    """The longest leading-whitespace prefix (spaces and tabs, character-exact) every non-blank line shares."""
    prefixes = [_LEADING_WS_RE.match(line).group(0) for line in lines if line.strip(" \t")]
    if not prefixes:
        return ""
    shared = prefixes[0]
    for prefix in prefixes[1:]:
        while not prefix.startswith(shared):
            shared = shared[:-1]
    return shared


def _dedent(lines, prefix):
    return [line[len(prefix):] if line.startswith(prefix) else line.lstrip(" \t") for line in lines]


def _code_line(line):
    """A code line as the rendered file holds it: a lone `\\r` becomes `␍` (U+240D), since CommonMark reads it as a
    line ending and the next "line" could close the fence."""
    return line.replace("\r", "\u240d")


def _fence(lines):
    """A backtick fence one longer than the longest backtick run in ``lines``, at least three (the rule
    `carry_forward._fence_for` applies to a verbatim block)."""
    runs = [len(run) for line in lines for run in re.findall(r"`+", line)]
    return "`" * max(3, (max(runs) + 1) if runs else 3)


def _fenced(lines, language):
    lines = [_code_line(line) for line in lines]
    fence = _fence(lines)
    return [fence + language] + lines + [fence]


def _path_span(path):
    """``path`` as a code span it cannot leave (SEC-1 on PR #247: a diff path is PR-author-chosen): every C0
    control character and DEL replaced by U+FFFD, inside a backtick run one longer than the longest in it, padded
    with a space when it starts or ends with a backtick."""
    text = _CONTROL_RE.sub("\ufffd", path or "")
    runs = [len(run) for run in re.findall(r"`+", text)]
    ticks = "`" * ((max(runs) + 1) if runs else 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return ticks + pad + text + pad + ticks


def _numbers(span, old):
    first, last = span
    word = "old line" if old else "line"
    if first == last:
        return "%s %d" % (word, first)
    return "%ss %d\u2013%d" % (word, first, last)


def _label(word, path, span, old):
    head = "**%s** · " % word if word else ""
    return "%s%s · %s" % (head, _path_span(path), _numbers(span, old))


def render_blocks(blocks, omitted, path, pr_url, files):
    """The excerpt file's Markdown (#277): per block a label naming ``path`` (the file at the judged head) and the
    lines it shows, its code fenced in ``path``'s language (:func:`fence_language`; a `diff` block's in `diff`) with
    its shared indentation stripped, a `[View the change](<url>)` line (:func:`change_link` on the block's ``added``
    span, the After block's for a pair; a `removed` block's names no span, so it links the file's diff), and a cut
    note, in a paragraph of its own, when the block was cut; after the last block, a note when hunks were ``omitted``. A pair's Before and After
    strip the indentation both sides share, so a re-indent between them stays visible; a `diff` block strips after
    its marker column. No `@@` header prints. Blocks are separated by a blank line. Pure."""
    language = fence_language(path)
    parts = []
    for block in blocks:
        form = block["form"]
        link = "[View the change](%s)" % change_link(pr_url, path, block["added"], files)
        if form == "pair":
            before, after = block["lines"]["before"], block["lines"]["after"]
            shared = _shared_indent(before + after)
            out = ([_label("Before", path, block["old"], True)] + _fenced(_dedent(before, shared), language) + [""]
                   + [_label("After", path, block["new"], False)] + _fenced(_dedent(after, shared), language))
        elif form == "diff":
            markers = [line[:1] for line in block["lines"]]
            codes = [line[1:] for line in block["lines"]]
            code = [marker + line for marker, line in zip(markers, _dedent(codes, _shared_indent(codes)))]
            # A cut that kept only removed lines shows no new-side line, so it numbers the old side.
            span, old = (block["new"], False) if block["new"] is not None else (block["old"], True)
            out = [_label(None, path, span, old)] + _fenced(code, "diff")
        else:
            lines = block["lines"]
            removed = form == "removed"
            span = block["old"] if removed else block["new"]
            out = ([_label("Removed" if removed else "Added", path, span, removed)]
                   + _fenced(_dedent(lines, _shared_indent(lines)), language))
        out.append(link)
        if block["cut"] is not None:
            # A paragraph of its own: on the link's next line CommonMark would join the two into one.
            out.extend(["", "*Cut to fit: %d of %d lines shown.*" % block["cut"]])
        parts.append("\n".join(out))
    if omitted:
        parts.append("*%d more change(s) in this file not shown.*" % omitted)
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# The git reads
# ---------------------------------------------------------------------------


def _file_diff(root, merge_base, head, path):
    """``(text, reason)``: the PR's `-U3` diff of ``path``; ``reason`` is ``"binary"`` or ``"no-hunk"`` when it
    has no text hunk to show, ``"unread"`` when `git` failed or its output is not UTF-8 (a file in another
    encoding: the runner decodes strictly, and one such file must not cost the whole review)."""
    try:
        result = process.run(
            ["git", "--literal-pathspecs", "diff", "--no-color", "--no-ext-diff", "--no-textconv", "-U3",
             merge_base, head, "--", path],
            cwd=root,
        )
    except UnicodeDecodeError:
        return None, "unread"
    if result.returncode != 0:
        return None, "unread"
    text = result.stdout or ""
    lines = text.split("\n")
    if any(_HUNK_HEADER_RE.match(line) for line in lines):
        return text, None
    binary = any(line.startswith("Binary files ") or line == "GIT binary patch" for line in lines)
    return None, "binary" if binary else "no-hunk"


def _excerpt(root, pr_range, head, path, rng, subject, cap, out_path, diffs, pr_url=None, files=None,
             head_path=None):
    """One file's excerpt fact (#277), its rendered blocks (:func:`cut_blocks`, :func:`render_blocks`) written to
    ``out_path``; with ``out_path`` ``None`` only its kind is read (an elided batch member), and nothing is written.
    ``path`` is the name the diff is read under; ``head_path`` (default ``path``) the file's name at the judged head,
    which every label and link names. ``files`` is `review_threads._diff_files`' map, or ``None``, which links each
    block to the file's diff. ``lines`` counts the code lines shown, both sides of a pair included. ``diffs`` caches
    each path's diff for the run, since several threads often sit on one file."""
    merge_base, error = pr_range
    if error is not None:
        return {"path": None, "kind": "none", "reason": "unread"}
    if path not in diffs:
        diffs[path] = _file_diff(root, merge_base, head, path)
    text, reason = diffs[path]
    if text is None:
        return {"path": None, "kind": "none", "reason": reason}
    if out_path is None:
        return {"path": None, "kind": "code"}
    blocks, truncated, omitted = cut_blocks(text, rng, subject, cap)
    rendered = render_blocks(blocks, omitted, head_path or path, pr_url, files)
    out_path.write_text(rendered + "\n", encoding="utf-8")
    return {"path": str(out_path), "lines": sum(block_lines(b) for b in blocks), "truncated": truncated,
            "kind": "code"}


def _mapped_range(root, extra, thread, head):
    """The thread's line range at ``head``, or ``None`` (a file anchor, a base-side human comment, or a
    range that cannot be mapped — each takes the file's hunks from the top)."""
    if thread.get("subject") != "line" or thread.get("range") is None:
        return None
    if extra.get("side") == "LEFT" and thread.get("origin") == "operator":
        return None
    root_commit = extra.get("root_commit")
    if not root_commit:
        return None
    try:
        return review_threads.map_range_between(root, root_commit, head, thread["path"], thread["range"])
    except UnicodeDecodeError:
        # A file whose diff is not UTF-8 (the runner decodes strictly): unmappable, as `_file_diff` reads it `unread`.
        return None


def _root_text(comment):
    """A stored root comment's text after the marker and stamp lines when the reader counted it as the
    pipeline's (`marked`, after its position and SEC-3 demotions); anyone else's is their text, all of it."""
    body = (comment or {}).get("body") or ""
    lines = body.split("\n")
    if comment and comment.get("marked"):
        lines = body.lstrip().split("\n")[2:]
    return "\n".join(lines).strip("\n") + "\n"


# The thread template's one-line parts (#181, contract §2 "Thread template"), read from a pipeline root's text: each
# key's labels in the order they are tried. The second label is the legacy one, read with no expiry: `**What to
# decide:**` before the layout the walk and the thread share, `**For users:**` before #245.
_TEMPLATE_LINE_LABELS = {
    "what_to_decide": ("Decide", "What to decide"),
    "impact": ("Impact", "For users"),
}
# The parts that may run over several lines (a list of members, of places to look): each ends at the next label.
_TEMPLATE_SECTION_LABELS = {
    "change": "The change",
    "why_flagged": "Why it's flagged",
    "checked": "Checked",
    "not_checked": "Not checked",
}
# A curly apostrophe in a label reads as the straight one.
_LABEL_RE = re.compile(r"^[ \t]*\*\*(%s):\*\*[ \t]*" % "|".join(
    re.escape(label).replace("'", "['\u2019]") for label in sorted(
        [label for labels in _TEMPLATE_LINE_LABELS.values() for label in labels]
        + list(_TEMPLATE_SECTION_LABELS.values()))), re.MULTILINE)
_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")


def _fenced_spans(text):
    """The ``(start, end)`` offsets of each closed fenced code block in ``text``, so a label quoted in one is never
    read as a part. An unclosed fence is no span: every part after it would otherwise be lost. Pure."""
    spans, opened, offset = [], None, 0
    for line in text.split("\n"):
        match = _FENCE_RE.match(line)
        if match:
            run, rest = match.groups()
            if opened is None:
                if run[0] == "~" or "`" not in rest:  # a backtick in the info string makes it inline code
                    opened = (run, offset)
            elif run[0] == opened[0][0] and len(run) >= len(opened[0]) and not rest.strip():
                spans.append((opened[1], offset + len(line)))
                opened = None
        offset += len(line) + 1
    return spans


TEMPLATE_KEYS = ("title", "change", "why_flagged", "what_to_decide", "impact", "checked", "not_checked")


def template_parts(thread, comment):
    """The thread template's parts (:data:`TEMPLATE_KEYS`): the heading's title and the text after each label's first
    use in a pipeline root the reader counted (`origin: pipeline`, its root `marked`), else ``None`` — absent, empty,
    or a root anyone else wrote, whose text is never taken as the pipeline's (the plan's trusted-roots watchpoint).
    A section part ends at the next label or the script's closing line; a line part at its line's end. A label inside
    a fenced code block is quoted text, not a part. Pure."""
    out = {key: None for key in TEMPLATE_KEYS}
    if thread.get("origin") != "pipeline" or not (comment or {}).get("marked"):
        return out
    text = _root_text(comment).replace("\r\n", "\n").rstrip()
    out["title"] = review_threads.root_title(text)
    for closing in review_threads.CLOSINGS.values():
        if text.endswith("\n" + closing):
            text = text[:-len(closing)]
            break
    found = {}
    fences = _fenced_spans(text)
    matches = [m for m in _LABEL_RE.finditer(text) if not any(start <= m.start() < end for start, end in fences)]
    for match, following in zip(matches, matches[1:] + [None]):
        body = text[match.end():following.start() if following else len(text)]
        found.setdefault(match.group(1).replace("\u2019", "'"), body)
    for key, label in _TEMPLATE_SECTION_LABELS.items():
        out[key] = found.get(label, "").strip() or None
    for key, labels in _TEMPLATE_LINE_LABELS.items():
        out[key] = next((line for line in (found.get(label, "").split("\n")[0].strip() for label in labels) if line),
                        None)
    return out


def member_paths(thread, aliases=None):
    """The paths a multi-file thread covers (#181), in key order: a `file` thread's anchor, then every other
    non-security key's path — a batch's members, a sensitive group's, a subject and its riders. ``[]`` for a
    thread that names one file or none, which keeps its one excerpt. The hunk check's own set
    (`review_threads.file_check_paths`), at head names (``aliases``, `review_threads.rename_aliases`), so the
    review shows what acceptance covers and never a pre-rename path. Pure."""
    if thread.get("subject") != "file":
        return []
    paths = review_threads.head_paths(
        review_threads.file_check_paths(thread.get("path"), thread.get("flags") or []), aliases)
    return paths if len(paths) > 1 else []


def _clear_dir(path):
    """Remove ``path`` (a directory this prep owns under its scratch dir) so a re-run never serves another run's
    capture or page; a symlink there is unlinked, never followed."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _capture_link(kind, ref, pr_url, head):
    """A capture's GitHub link: the attachment URL for ``url``, the file at the judged head for ``path`` (the link the
    root's table shows, `review_threads.capture_blob_link`), else ``None`` (a ``local`` path only its own checkout can
    open, a ``none`` capture)."""
    if kind == "url":
        return ref
    if kind == "path":
        return review_threads.capture_blob_link(pr_url, head, ref)
    return None


def item_captures(thread, comment, repo, root, head, pr_url, key, stem, scratch, stage=True, runner=None,
                  opener=None):
    """``(captures, notices)`` for one item (#237): ``None`` unless the item is a design thread (a `design:` key)
    whose root the reader counted — `origin: pipeline`, the trusted ``comment`` the thread's own root, its marker
    counted — and that root carries the script's captures line (`review_threads.parse_captures_line`); a root
    posted before #237, a successor posted with no comparison or one at an older target carries none, and reads
    ``None`` with no notice. Never the table, and never text anyone else wrote.

    Otherwise ``{state, caption, record, build}``, each side ``{kind, ref, link, staged_path, error}``.
    With ``stage`` (the opening run; the closing re-read passes ``False`` and fetches nothing) each side is staged
    under ``<scratch>/captures/<stem>/``:

    - ``url`` — from the signed ``src`` of the ``<img>`` whose alt is ``<side> <state>`` in the root's rendered body
      (one ``gh api`` read of ``pulls/comments/<id>``, the id from the root URL's ``#discussion_r<id>``, made only when
      a side is ``url``, its sources used only while that body still carries the same captures line), else the
      line's URL (a failed fallback naming why the signed ``src`` was not used) — either way through
      `design_record.stage_fetched` and its `fetch_capture`: ``https`` to the allowlist only, every redirect
      hop and the final URL re-checked, at most `design_record.CAPTURE_MAX_BYTES`, no credential sent;
    - ``path`` — copied from inside the checkout ``root`` (`design_record.copy_capture`);
    - ``local`` — never read: an absolute path a comment names is never opened;
    - ``none`` — nothing to stage.

    Each capture it cannot stage (every ``local``, a failed fetch or copy, a capture directory it cannot prepare) is one `REVIEW_CAPTURE_UNSTAGED` notice, and
    its ``error`` says why (a ``none`` side's too, with no notice). It writes no page: the one design findings page
    is :func:`build_items`' (#270)."""
    flags = thread.get("flags") or []
    state = next((review_threads.design_key_state(k) for k in flags if review_threads.design_key_state(k)), None)
    if (state is None or thread.get("origin") != "pipeline" or not comment or not comment.get("marked")
            or comment.get("url") != thread.get("url")):
        return None, []
    body = comment.get("body") or ""
    parsed = review_threads.parse_captures_line(body)
    if parsed is None:
        return None, []
    captures = {"state": state, "caption": review_threads.parse_captures_caption(body)}
    for side in review_threads.CAPTURE_SIDES:
        kind, ref = parsed[side]["kind"], parsed[side]["ref"]
        captures[side] = {"kind": kind, "ref": ref, "link": _capture_link(kind, ref, pr_url, head),
                          "staged_path": None, "error": None}
    if not stage:
        return captures, []
    notices = []
    out = scratch / CAPTURES_DIR / stem
    try:
        _clear_dir(out)
        out.mkdir(parents=True, exist_ok=True)
        dir_error = None
    except OSError as exc:
        # Every side still takes its own reason below: a directory failure is the reason only for a side that would
        # have been staged (`url`, `path`).
        dir_error = "the capture directory could not be prepared (%s)" % exc
    sources, sources_error = {}, None
    if dir_error is None and any(captures[side]["kind"] == "url" for side in review_threads.CAPTURE_SIDES):
        match = _DISCUSSION_ID_RE.search(comment.get("url") or "")
        if not match:
            sources_error = "the root's URL names no review comment id, so its rendered images were not read"
        else:
            read_body, body_html, sources_error = design_record.comment_read(
                repo, "pulls/comments/%s" % match.group(1), runner)
            # The rendered images stand for the line read above only while the comment still carries it.
            if sources_error is None:
                if review_threads.parse_captures_line(read_body or "") == parsed:
                    sources = design_record.image_sources(body_html)
                else:
                    sources_error = "the root no longer carries this captures line, so its rendered images were not used"
    for side in review_threads.CAPTURE_SIDES:
        entry = captures[side]
        kind, ref = entry["kind"], entry["ref"]
        if kind == "none":
            entry["error"] = ("the thread shows no capture of the approved design for this state (the record holds "
                              "none, or its upload did not land)" if side == "record"
                              else "the build does not reach this state")
            continue
        if kind == "local":
            entry["error"] = "a local path only the checkout that captured it can open; it is never read"
        elif dir_error is not None:
            entry["error"] = dir_error
        elif kind == "url":
            # The suffix comes from the URL fetched (a signed `src` ends in it; the line's attachment URL often has
            # none), and a failed fallback to the line's URL also names why the signed `src` was not used.
            url = sources.get("%s %s" % (side, state)) or ref
            entry["staged_path"], entry["error"] = design_record.stage_fetched(url, ref, sources_error, out, side,
                                                                               opener)
        else:  # path
            entry["staged_path"], entry["error"] = design_record.copy_capture(root, ref, out / side)
        if entry["staged_path"] is None:
            notices.append("%s: %s (`%s`) %s capture: %s; the walk %s"
                           % (REVIEW_CAPTURE_UNSTAGED, key, state, side, entry["error"],
                              "prints its link" if entry["link"] else "names it by its path"))
    return captures, notices


def change_link(pr_url, path, rng=None, files=None):
    """The Files-view link to ``path``'s change (#245): `review_threads.diff_link` at ``rng``'s lines when ``rng``
    (the thread's range at the judged head) sits inside one new-side hunk of ``path``'s entry in ``files``
    (`review_threads._diff_files`' map, keyed by head names), else the file-level link. ``path`` is already the
    file's name at the judged head, as the Files view names it: the caller projects a thread's raw path through the
    PR's renames once (`anchor_path`), and member paths arrive projected (`head_paths` / `member_paths`), so a second
    projection would flip two files that swapped names. Pure."""
    if rng is not None and files:
        info = files.get(path)
        if info is not None and review_threads._contained_hunk(info.get("hunks") or [], tuple(rng)) is not None:
            return review_threads.diff_link(pr_url, path, rng[0], rng[1])
    return review_threads.diff_link(pr_url, path)


def design_states(flags):
    """The state ids a design item's `design:` keys name (`review_threads.design_key_state`), in key order, each
    once. Pure."""
    states = []
    for key in flags or []:
        state = review_threads.design_key_state(key)
        if state and state not in states:
            states.append(state)
    return states


def design_finding(item, explanations=None):
    """One section of the design findings page (#270), from the item's facts only: its ``id``, ``seq``, ``key``, the
    states its `design:` keys name, its ``captures``, template lines and links, and — for a design summary (every key
    `design-departure:`) — one row per explanation id its keys name, from ``explanations`` (``{id: row}``,
    `review_threads.build_explanations`' rows), ``{id}`` alone for an id with no current entry. ``explanations`` is
    ``None`` on a difference or group. Pure; ``item`` is not mutated."""
    ids = review_threads.summary_keys(item.get("flags") or [])
    rows = None
    if ids:
        rows = [dict((explanations or {}).get(i) or {"id": i}) for i in ids]
    return {"id": item.get("id"), "seq": item["seq"], "key": item["key"],
            "states": design_states(item.get("flags")), "captures": item.get("captures"),
            "what_to_decide": item.get("what_to_decide"), "impact": item.get("impact"), "url": item.get("url"),
            "link": item.get("link"), "explanations": rows}


def write_design_page(design_items, scratch, head, pr_number, explanations=None):
    """``(design_page, notices)`` (#270): one page for ``design_items`` (in `items` order) at
    ``<scratch>/compare/index.html`` (`compare_page.write_page`) and the `Design page` card's approval reply at
    ``<scratch>/reply-design-approved.md``, holding exactly ``Build approved in a chat review at <head[:7]>.``.
    ``explanations`` is a zero-argument callable returning `review_threads.build_explanations`' rows, called only
    when a design summary is on the page. A page, image or reply that cannot be written (``OSError``), or a template
    that cannot be read or filled (``ValueError``), is ``(None, [REVIEW_COMPARE_PAGE_UNWRITTEN notice])``."""
    try:
        rows = {}
        if explanations is not None and any(review_threads.summary_keys(i.get("flags") or []) for i in design_items):
            rows = {row["id"]: row for row in explanations() or [] if row.get("id")}
        findings = [design_finding(item, rows) for item in design_items]
        path, ids = compare_page.write_page(scratch / COMPARE_DIR, pr_number, findings)
        approve = scratch / APPROVE_REPLY_NAME
        # Atomic: a symlink planted at the name is replaced, never written through.
        atomic.write_text(approve, APPROVE_REPLY_TEXT % head[:7], prefix=".reply-design-approved-")
    except (OSError, ValueError) as exc:
        return None, ["%s: the design findings page could not be written (%s); the walk takes each design item on "
                      "its own `Thread` card" % (REVIEW_COMPARE_PAGE_UNWRITTEN, exc)]
    return {"path": path, "ids": ids, "approve_reply_path": str(approve)}, []


def build_items(threads, stored, root, head, pr_range, pr_url, scratch, repo=None, stage_captures=True, runner=None,
                opener=None, pr_number=None, explanations=None):
    """``(items, left_out, notices, design_page)`` from `read_threads`' threads and the entries of its
    ``threads_path`` (same order). Writes each item's root text and excerpts under ``scratch``, and a design item's
    captures (#237, :func:`item_captures`: staged only with ``stage_captures``, ``runner`` / ``opener``
    injectable). With ``stage_captures`` and a design item, writes the one design findings page
    (:func:`write_design_page`, ``pr_number`` its title's, ``explanations`` its summary rows' callable) and sets each
    item's ``on_page``; ``design_page`` is ``None``, and every ``on_page`` false, otherwise."""
    left_out = {key: 0 for key in LEFT_OUT_KEYS}
    notices = []
    if stage_captures:
        # A best-effort sweep of an earlier run's captures and page; each item's capture directory is cleared again
        # before it is written (`item_captures`), and `compare_page.write_page` removes an earlier page and images
        # itself, so a failed sweep never serves a stale file.
        for name in (CAPTURES_DIR, COMPARE_DIR):
            try:
                _clear_dir(scratch / name)
            except OSError:
                pass
    extras = {}
    for thread, entry in zip(threads, stored):
        extras[id(thread)] = entry
        if not is_waiting(thread):
            left_out[left_out_key(thread)] += 1
    ordered = order_items(threads)
    items = []
    diffs = {}
    # Head names for a thread's raw key paths (#181): one rename listing, merge base to judged head.
    aliases = review_threads.rename_aliases(root, pr_range[0], head) if pr_range and pr_range[0] else {}
    # The PR's `-U0` new-side hunks (#245): read once per run, and only when an item cuts code (each block's link,
    # #277) or a line thread needs them for its change link.
    hunk_cache = {}

    def pushed_files():
        if "files" not in hunk_cache:
            ok = pr_range and pr_range[0] and pr_range[1] is None
            try:
                hunk_cache["files"] = review_threads._diff_files(root, pr_range[0], head) if ok else None
            except UnicodeDecodeError:
                # A file whose diff is not UTF-8 (the runner decodes strictly) must not cost the whole review:
                # every link then names its file's diff, as with no map (`_file_diff` reads that file `unread`).
                hunk_cache["files"] = None
        return hunk_cache["files"]
    for seq, thread in enumerate(ordered, start=1):
        entry = extras.get(id(thread), {})
        key = "F%d" % thread["f"] if thread.get("f") is not None else "O%d" % (thread.get("o") or 0)
        # Staged files carry the item's `seq` as well as its key: one F id can name two threads (a review
        # re-posted after a lost response, `read_threads`), and each must keep its own text and excerpt.
        stem = "%d-%s" % (seq, key)
        root_text_path = scratch / ("root-%s.md" % stem)
        comments = entry.get("comments") or []
        root_text_path.write_text(_root_text(comments[0] if comments else None), encoding="utf-8")
        path = thread.get("path")
        members = []
        excerpt = None
        flags = thread.get("flags") or []
        batch = review_threads.batch_members(flags)
        multi = (sorted(review_threads.head_paths(batch, aliases)) if batch
                 else member_paths(thread, aliases))
        # The thread's range at the judged head: its excerpt's centre and its change link's lines (#245). A design
        # summary's subject is its explanations, not code, so it keeps its file-level link.
        rng = _mapped_range(root, entry, thread, head) if path and not thread.get("summary") else None
        # Every item that cuts code needs the hunk map, for each block's link (#277); the item's own link uses it
        # only with a mapped range.
        files = pushed_files() if multi or (path and not thread.get("summary")) else None
        anchor_path = aliases.get(path, path) if path else None
        if multi:
            budget = EXCERPT_LINES
            for n, member in enumerate(multi, start=1):
                link = change_link(pr_url, member, rng if member == anchor_path else None, files)
                out_path = scratch / ("excerpt-%s-m%d.md" % (stem, n)) if budget >= MEMBER_LINES else None
                fact = _excerpt(root, pr_range, head, member, None, "file", MEMBER_LINES, out_path, diffs,
                                pr_url=pr_url, files=files)
                if fact["kind"] == "code" and out_path is None:
                    members.append({"path": member, "kind": "code", "link": link, "excerpt": None, "elided": True})
                    continue
                if fact["kind"] == "code":
                    budget -= fact["lines"]
                members.append({"path": member, "kind": fact["kind"], "link": link, "excerpt": fact,
                                "elided": False})
        elif path and not thread.get("summary"):
            # #241: a design summary's subject is its explanations, not code: it shows no excerpt, and its item lists
            # the explanation ids its keys name (`explanations`), whose text its root carries.
            excerpt = _excerpt(root, pr_range, head, path, rng, "line" if rng is not None else "file",
                               EXCERPT_LINES, scratch / ("excerpt-%s.md" % stem), diffs, pr_url=pr_url, files=files,
                               head_path=anchor_path)
        captures, capture_notices = item_captures(thread, comments[0] if comments else None, repo, root, head, pr_url,
                                                  key, stem, scratch, stage=stage_captures, runner=runner,
                                                  opener=opener)
        notices.extend(capture_notices)
        items.append(dict({
            "key": key,
            "seq": seq,
            "of": len(ordered),
            "id": thread.get("id"),
            "f": thread.get("f"),
            "o": thread.get("o"),
            "origin": thread.get("origin"),
            "url": thread.get("url"),
            "path": path,
            "subject": thread.get("subject"),
            "rank": rank(thread),
            "flags": list(flags),
            "phase": thread.get("phase"),
            "claim": thread.get("claim"),
            "reply_reason": thread.get("reply_reason"),
            "advisory": bool(thread.get("advisory")),
            "group": thread.get("group"),
            "security": any(review_threads.flag_key_parts(k)[0] == "security" for k in flags),
            # #206: `{target, summary}` on a design thread or summary (#241) (`review_threads.design_clearance`), `None`
            # on any other.
            "design": thread.get("design"),
            # #241: a design summary's hash and the explanation ids it approves (`D<n>` / `U<n>` / `X<n>`); `None` and
            # `[]` on any other item.
            "summary": thread.get("summary"),
            "explanations": review_threads.summary_keys(flags) if thread.get("summary") else [],
            # #237: a design root's two captures, staged (`item_captures`); `None` on any other item, and on a design
            # root with no captures line.
            "captures": captures,
            # #270: whether the design findings page shows this item (set below, once the page is written).
            "on_page": False,
            "root_text_path": str(root_text_path),
            # The change in the Files view (#245, `change_link`); `url` above is the thread's root comment.
            "link": change_link(pr_url, anchor_path, rng, files) if path else None,
            "excerpt": excerpt,
            "members": members,
        }, **template_parts(thread, comments[0] if comments else None)))
    design_page = None
    design_items = [item for item in items if review_threads.is_design_flags(item["flags"])]
    if stage_captures and design_items:
        design_page, page_notices = write_design_page(design_items, scratch, head, pr_number, explanations)
        notices.extend(page_notices)
        if design_page is not None:
            on_page, shown = set(design_page["ids"]), {id(item) for item in design_items}
            for item in items:
                item["on_page"] = id(item) in shown and item["id"] in on_page
    return items, left_out, notices, design_page


def _pr_author_association(repo, pr, cwd, env=None):
    """The PR author's ``author_association`` (REST — ``gh pr view --json`` has no PR-level field), or ``None`` on a
    failed, empty or ``null`` read, which the caller reads as untrusted (fail closed). Modelled on
    ``prep_evaluator._fetch_pr_author_association``."""
    result = process.run(["gh", "api", "repos/%s/pulls/%s" % (repo, pr), "--jq", ".author_association"], cwd=cwd,
                         env=env)
    if result.returncode != 0:
        return None
    value = (result.stdout or "").strip()
    return value if value and value != "null" else None


def summary_explanations(pr_facts, plan_body, record, viewer, repo, cwd=None, env=None):
    """A zero-argument callable returning a design summary's explanation rows (#270):
    `review_threads.build_explanations` over the PR body at the PR head (``pr_facts``' ``body``, or the file at its
    ``body_path`` when spilled; an unreadable one reads as empty), the staged plan and the record's state ids, with the
    evaluator's ``trusted`` rule — the PR author is ``viewer``, else the author's association is trusted
    (`pipelib.trust.is_trusted`, :func:`_pr_author_association`, read only on this path; a failed read is untrusted).
    Its notice is not forwarded: the page shows an untrusted body's departures as ids to read on the thread."""
    def read():
        body = pr_facts.get("body")
        if body is None and pr_facts.get("body_path"):
            try:
                body = Path(pr_facts["body_path"]).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                body = ""
        author = (pr_facts.get("author") or {}).get("login")
        trusted = bool(author and viewer and author == viewer)
        if not trusted:
            trusted = trust.is_trusted(_pr_author_association(repo, pr_facts["number"], cwd, env))
        recorded = [st.get("id") for st in (record or {}).get("states") or [] if isinstance(st, dict) and st.get("id")]
        rows, _notices, _dropped = review_threads.build_explanations(body or "", plan_body or "", recorded, trusted)
        return rows
    return read


# ---------------------------------------------------------------------------
# The core
# ---------------------------------------------------------------------------


class LookupFailed(Exception):
    """A hard failure with no envelope: stderr carries the message, exit 1."""


def _plan_fact(envelope, issue, scratch):
    """``(plan, notices, decision)`` — the plan the brief quotes as "what the plan said", read from the
    trusted comments only (SEC-1).

    Any GitHub user can comment on a public issue, so a marker or part comment is read only when its author's
    association passes `pipelib.trust` — the rule every marked-comment reader applies (#179), through the same
    `partition_trusted` / `untrusted_notice` helpers `gh_gather`'s marker lookup and `plan_parts.find_parts`
    use. The scan runs over the gathered thread rather than that lookup only so a duplicate offers this tool's
    one option (`_DUPLICATE_OPTION`): an untrusted plan-marker or part comment is skipped, counted in a
    `MARKER_UNTRUSTED` notice, and can neither stand in for the plan nor raise `MARKER_AMBIGUOUS`. Two trusted
    main comments, or two trusted copies of one part beside a trusted main comment, still do. With no trusted
    main comment the plan is absent (orphaned parts included: the review tool never rewrites them, so it does
    not read them)."""
    comments = load_thread(envelope)
    where = "issue #%s" % issue
    mains, untrusted_mains = trust.partition_trusted(
        [c for c in comments if (c.get("body") or "").startswith(plan_parts.MAIN_MARKER)])
    untrusted_parts = plan_parts.find_parts(comments)[2]
    notices = [n for n in (trust.untrusted_notice(untrusted_mains, plan_parts.MAIN_MARKER, where),
                           trust.untrusted_notice(untrusted_parts, plan_parts.PART_PREFIX, where)) if n]
    if len(mains) > 1:
        return None, notices, needs_decision(
            MARKER_AMBIGUOUS,
            summary="%d marker comments match prefix %r on issue #%s — expected at most one"
            % (len(mains), plan_parts.MAIN_MARKER, issue),
            context={"issue": issue, "marker_prefix": plan_parts.MAIN_MARKER,
                     "marker_comment_ids": [plan_parts.comment_rest_id(c) for c in mains],
                     "marker_comment_urls": [c.get("url") for c in mains]},
            options=[_DUPLICATE_OPTION])
    if not mains:
        return {"present": False, "body_path": None}, notices, None
    # `assemble_from_thread` applies the part author check itself; its skipped count is the one noticed above.
    text, _parts, parts_notes, decision, _untrusted = plan_parts.assemble_from_thread(
        mains[0].get("body") or "", comments)
    if decision is not None:
        # A pick is not something this tool can take: clearing the duplicate is the operator's, in GitHub.
        return None, notices, dict(decision, options=[_DUPLICATE_OPTION])
    notices.extend(parts_notes)
    staged = scratch / ("issue-%s-plan.md" % issue)
    staged.write_text(text, encoding="utf-8")
    return {"present": True, "body_path": str(staged)}, notices, None


UI_DESIGN_ROLE = "ui-design"


def ui_design_fact(checkout):
    """The ``role: ui-design`` doc-catalogue entries at ``checkout``, in declaration order (#257): the target doc a
    `Convention` card names. The catalogue read's only notice, `DOC_CATALOGUE_ABSENT`, is dropped: an empty list
    already says the repo declares none."""
    entries, _notices = doc_catalogue.read_catalogue(checkout)
    keys = ("path", "authority", "summary", "present", "kind", "members")
    return [{key: entry.get(key) for key in keys} for entry in entries if entry.get("role") == UI_DESIGN_ROLE]


def _pause_fact(conversation_path, phase, scratch, threads=(), truncated=False):
    """``(pause, notices)``: phase ``phase``'s phase reviews (pause reviews before #257), each body staged after its
    marker and stamp. ``threads`` are the phase's threads, ``truncated`` the thread read's flag: with no review found,
    the `PAUSE_REVIEW_NOT_FOUND` notice names why when the threads say — a phase whose only thread is its
    `highlight:<P>` thread posted outside a phase review (the evaluator's backstop, or a successor a later phase review
    re-cut) has no phase review to find, which is no truncated read (#257)."""
    conversation = json.loads(Path(conversation_path).read_text(encoding="utf-8")) if conversation_path else []
    reviews = []
    for k, entry in enumerate(pause_reviews(conversation, phase), start=1):
        body = entry.get("body") or ""
        staged = scratch / ("pause-%d-%d.md" % (phase, k))
        staged.write_text(_root_text(entry), encoding="utf-8")
        reviews.append({"url": entry.get("url"), "created_at": entry.get("createdAt"),
                        "head": (review_threads.parse_stamp(body) or {}).get("head"), "body_path": str(staged)})
    notices = []
    if not reviews:
        highlighted = any(review_threads.highlight_key_phase(t.get("flags")) == phase for t in threads or ()
                          if isinstance(t, dict))
        if highlighted and not truncated:
            notices.append("%s: no review in this read of the PR carries phase %d's stamp; its highlight thread was "
                           "posted outside a phase review (the evaluator's backstop, or a later phase review's "
                           "re-post), so there is no phase-review context to show" % (PAUSE_REVIEW_NOT_FOUND, phase))
        else:
            notices.append("%s: no review in this read of the PR carries phase %d's stamp (a truncated read or "
                           "an author who can no longer mark drops one); the review shows no phase-review context"
                           % (PAUSE_REVIEW_NOT_FOUND, phase))
    return {"phase": phase, "reviews": reviews}, notices


def build_review(issue, repo, scratch_dir, cwd=None, refresh=False, head=None, env=None, phase=None, runner=None,
                 opener=None):
    """``(payload, notices, decision)`` — the testable core. ``decision`` is a forwarded producer's
    (payload ``None``). Raises `LookupFailed` on a hard failure. ``phase`` is `--phase` (phase mode). ``runner`` /
    ``opener`` stage a design item's captures (#237, `design_record`'s defaults when ``None``)."""
    scratch = Path(scratch_dir)
    scratch.mkdir(parents=True, exist_ok=True)
    checkout = cwd if cwd is not None else "."

    # 1) The issue and its plan. A PR number is `TARGET_IS_PR` here, before any checkout read.
    exit_code, envelope = gh_gather.run(str(issue), repo, scratch_dir=str(scratch), env=env,
                                        stream=_DiscardStream())
    if envelope is not None and envelope.get("status") == "needs_decision":
        return None, list(envelope.get("notices") or []), envelope["decision"]
    if exit_code != 0 or envelope is None:
        raise LookupFailed("the issue gather for #%s failed (exit %s)" % (issue, exit_code))
    notices = list(envelope.get("notices") or [])
    title = envelope.get("title") or ""
    plan, plan_notices, decision = _plan_fact(envelope, issue, scratch)
    notices.extend(plan_notices)
    if decision is not None:
        return None, notices, decision
    # The design check's facts (#206), from the same thread and the whole plan. Two trusted records degrade to a notice
    # and no record, as in the evaluator's prep: this tool cannot pick one, and a missing record only means the review
    # reads no design record.
    record, decision = design_record.read_and_stage(load_thread(envelope), scratch, issue, notices)
    if decision is not None:
        notices.append("%s — the review reads no design record" % decision["summary"])
        record, _notes, _decision = design_record.read_record([], issue)
        record = dict(record, body_path=None)
    plan_body = Path(plan["body_path"]).read_text(encoding="utf-8") if plan.get("body_path") else None

    # 2) The branch: the issue's own (`<N>-…` or `epic/<N>-…`, the two forms branching reads). The computed
    #    name only words the mismatch card; a pushed branch is never re-named.
    #    A checkout that is not git is a hard failure with one stderr line, never a traceback (#213); only this
    #    resolution is caught, so any other `RuntimeError` keeps its traceback. A path that is not a directory
    #    (a closed worktree, or a file) would fail in `subprocess` before git runs, so it is checked first.
    if not Path(checkout).is_dir():
        raise LookupFailed("%s is not a git checkout: not a directory" % checkout)
    try:
        root = str(workspace._resolve_main_root(checkout))
    except RuntimeError as exc:
        raise LookupFailed("%s is not a git checkout: %s" % (checkout, " ".join(str(exc).split())))
    worded, _ = branching.compute_branch_name(root, issue, branching.compute_fresh_slug(title))
    ws, _ws_notices, decision = workspace._build_attach(
        checkout, worded, run_hooks=False, accept_branch_pattern=r"^(?:epic/)?%s-" % issue)
    if decision is not None:
        return None, notices, decision

    # 3) The PR this worktree pushes to: the exact-head lookup, never a body-mention search.
    found, lookup_notice = branching.find_open_pr_for_head(repo, ws["branch"], cwd=cwd)
    if lookup_notice is not None:
        raise LookupFailed("%s: the open PR for branch %s could not be looked up" % (lookup_notice, ws["branch"]))
    payload = {
        "issue": {"number": int(issue), "title": title, "url": envelope.get("url")},
        "pr": None,
        "workspace": ws,
        "plan": plan,
        "review": None,
        "items": [],
        "design_page": None,
        "left_out": {key: 0 for key in LEFT_OUT_KEYS},
        "phase": phase,
        # `block` is read at the asserted worktree, and is `null` on --refresh (which reads no checkout).
        "design": design_record.design_fact(
            record, design_record.read_block(ws["path"]) if not refresh else None, plan_body),
        "pause": None,
        "outside_phase": None,
        "ui_design": ui_design_fact(ws["path"]) if not refresh else [],
        "scratch": str(scratch),
    }
    if found is None:
        return payload, notices, None
    pr_facts, _pr_notices, decision = gh_pr_gather.build_pr_facts(found["number"], repo, scratch_dir=str(scratch),
                                                                  cwd=cwd)
    if decision is not None:
        return None, notices, decision

    # 4) The judged head: the PR head, the checkout at it or ahead of it (#257: the resolver's unpushed commits), or
    #    `--head` on the closing re-read. Behind or diverged is still `WORKSPACE_MISMATCH`.
    if not refresh:
        ws, _ws_notices, decision = workspace._build_attach(
            checkout, pr_facts["headRefName"], run_hooks=False, expected_remote_sha=pr_facts["headRefOid"])
        if decision is not None:
            return None, notices, decision
        payload["workspace"] = ws
        head = pr_facts["headRefOid"]
    # Every consumer below degrades quietly on a missing commit (a moved hunk, an unmappable range), which is
    # right for a thread's own commits and wrong for the judged head: it must exist before anything reads it.
    if not review_threads._commit_exists(ws["path"], head):
        raise LookupFailed("--head %s is not a commit in the checkout %s" % (head, ws["path"]))
    payload["pr"] = {"number": pr_facts["number"], "url": pr_facts["url"],
                     "files_url": review_threads.files_url(pr_facts["url"]), "head_ref": pr_facts["headRefName"],
                     "base_ref": pr_facts["baseRefName"], "head": pr_facts["headRefOid"]}

    # 5) The threads, judged at that head, and the PR's whole range from its merge base (§7 "Anchoring").
    git_root = ws["path"]
    threads_fact, thread_notices = review_threads.read_threads(repo, pr_facts["number"], git_root, head,
                                                               str(scratch), cwd=cwd, env=env)
    # `threads[].design` from the threads alone (#206, #270).
    threads_fact = review_threads.design_clearance(threads_fact)
    notices.extend(thread_notices)
    payload["review"] = {key: threads_fact.get(key) for key in
                         ("head", "available", "truncated", "viewer", "counts", "untrusted", "next_f",
                          "threads_path")}
    if not threads_fact.get("available"):
        return payload, notices, None
    stored = json.loads(Path(threads_fact["threads_path"]).read_text(encoding="utf-8"))
    threads = threads_fact["threads"]
    if phase is not None:
        pairs = list(zip(threads, stored))
        kept = [(t, s) for t, s in pairs if in_phase(t, phase)]
        payload["outside_phase"] = len(pairs) - len(kept)
        threads, stored = [t for t, _ in kept], [s for _, s in kept]
        payload["pause"], pause_notices = _pause_fact(threads_fact.get("conversation_path"), phase, scratch,
                                                      threads, bool(threads_fact.get("truncated")))
        notices.extend(pause_notices)
    _paths, merge_base, error = sensitive_paths.changed_paths(git_root, pr_facts["baseRefName"], head)
    if error is not None:
        notices.append("%s: the PR's diff could not be read (%s); every excerpt reads `unread`"
                       % (REVIEW_EXCERPTS_UNAVAILABLE, error))
    payload["items"], payload["left_out"], item_notices, payload["design_page"] = build_items(
        threads, stored, git_root, head, (merge_base, error), pr_facts["url"], scratch, repo=repo,
        stage_captures=not refresh, runner=runner, opener=opener, pr_number=pr_facts["number"],
        explanations=summary_explanations(pr_facts, plan_body, record, threads_fact.get("viewer"), repo, cwd=cwd,
                                          env=env))
    notices.extend(item_notices)
    return payload, notices, None


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("issue", help="the issue whose PR's review threads to review")
    parser.add_argument("repo", help="owner/repo")
    parser.add_argument("--refresh", action="store_true",
                        help="the closing re-read: keep the branch check, skip the exact-head check, judge at --head")
    parser.add_argument("--head", default=None,
                        help="with --refresh: the opening run's full 40-character review.head, a commit in the checkout")
    parser.add_argument("--phase", default=None,
                        help="phase mode: only the threads stamped with phase <P> (its phase review's, and a "
                             "highlight of phase <P>), with that phase review's body")
    parser.add_argument("--scratch-dir", default=None, help="scratch dir (default: /tmp/gh-review-<issue>)")
    parser.add_argument("--cwd", default=None, help="the checkout to assert, and the gh calls' working directory")
    args = parser.parse_args(argv)
    if not _DIGITS_RE.fullmatch(args.issue) or "/" not in args.repo:
        parser.error("issue must be a number and repo owner/repo")
    if args.refresh != (args.head is not None):
        parser.error("--refresh and --head go together")
    if args.head is not None and not _HEX40_RE.fullmatch(args.head):
        parser.error("--head takes the opening run's full 40-character review.head, got %r" % args.head)
    phase = None
    if args.phase is not None:
        if not _DIGITS_RE.fullmatch(args.phase) or int(args.phase) < 1:
            parser.error("--phase takes a phase number of 1 or more, got %r" % args.phase)
        phase = int(args.phase)

    try:
        payload, notices, decision = build_review(
            args.issue, args.repo, args.scratch_dir or default_scratch(args.issue), cwd=args.cwd,
            refresh=args.refresh, head=args.head, phase=phase)
    except LookupFailed as exc:
        sys.stderr.write("prep_review: %s\n" % exc)
        return 1
    if decision is not None:
        emit_needs_decision(decision, notices=notices)
    else:
        emit_ok(payload=payload, notices=notices)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
