#!/usr/bin/env python3
"""parse.py — the single parser for the shared GitHub body grammars (architecture.md §2, §3;
docs/implementation.md S5), ending the per-skill prompt-side parsing v1 did inline in each
`SKILL.md`. This is a from-scratch v2 script: there is no v1 `parse.py` to port from — v1 skills
parsed these grammars as an implicit reading step inside the prompt itself, which is exactly what
this script exists to replace with a deterministic, testable implementation.

File I/O only. No `gh`, no `git`, no network, no subprocess of any kind — every subcommand reads
one already-materialized file path from local disk and emits one architecture.md §3 envelope on
stdout. Callers (prep scripts, playbooks) are responsible for getting the body onto disk first
(a `gh_gather.py` result's `*_path`, or any other already-staged file); this module never fetches
anything itself.

Subcommands, each `<subcommand> <body-file>` except `security-coverage`:

    parse.py dod <body-file> [--render]
        Parses the `## Definition of done` section's top-level checkbox bullets per
        `skills/_shared/dod-annotations.md`'s closed set of five annotation forms (plus the
        "no annotation" bare bullet). `ok` payload: `{"dod": [{"index", "text", "checked",
        "annotation"}, ...]}`, 1-based `index`, `annotation` either `null` (bare bullet) or an
        object with a `form` key naming the closed-set form
        (`closed-by-phase-commit` | `closed-by-phase-operator` | `closed-by-commit` |
        `resolver-claimed-evaluator-rejected` | `previously-claimed-on-closed-pr`) plus that
        form's own fields (`phase`, `sha`, `date`, `reason`, `pr` as applicable — see
        `_ANNOTATION_FORMS` below for the exact field set per form). No `## Definition of done`
        section in the body is not an error — `ok` with `dod: []` (dod-annotations.md's "Edge
        cases"). The payload also carries `present` (whether the section exists, which `dod: []`
        alone cannot say) and `other_checklists` (`[{"heading", "count"}]` — checkbox lists under
        any other `##` heading, `## Stories` excepted; see `dod_summary`): the drafter's
        post-staging check that its checklist landed under the one heading every reader parses.

        An **unknown annotation** (the trailing `(...)` doesn't start with one of the three
        recognized prefix words) or **two annotations stacked** on one bullet (a second
        annotation-shaped parenthetical immediately precedes the one already peeled off the tail)
        returns `DOD_MALFORMED` (`needs_decision`), never a crash, never a best-effort guess at
        what the author meant.

        `--render`: instead of the `dod` payload, re-emits the **exact parsed bullets** as
        Markdown text under `{"rendered": "...bullet lines, joined by \\n, with a single trailing
        newline..."}` — see the docstring of `render_dod_bullets` for the byte-identical
        round-trip guarantee this mode exists to prove. `--render` still parses first: a malformed
        body still returns `DOD_MALFORMED` under `--render`, it does not silently render a
        best-effort guess.

    parse.py oq-links <body-file>
        Parses the `## Open questions` section (marked by the `<!-- open-question-links:v1 -->`
        first line) per `skills/_shared/open-question-links.md`. `ok` payload: `{"open_questions":
        [{"oq_id", "source", "gates", "disposition", "question", "audience", "default",
        "retires_when"}, ...]}`. `disposition` is one of the closed set of exactly three values
        (`scoped-out` | `in-scope (blocked)` | `provisional-default`); `default`/`retires_when`
        are `null` except on `provisional-default` entries (the only disposition that carries
        them). No `## Open questions` section (or a section without the marker) is not an error
        — `ok` with `open_questions: []` (open-question-links.md's Format section: "Omit the
        whole section when no OQ gates the issue").

    parse.py phases <body-file> [--issue-body <issue-body-file>] [--files <tracked-files>]
        Parses a plan's `## Phases` section per
        `skills/planner/references/plan-schema.md`'s numbered-list-with-structured-
        keys grammar. `ok` payload: `{"phases": [{"number", "title", "kind", "ships",
        "closes_dod", "deliverable", "depends_on", "sub_issue", "checkpoint", "checkpoint_category"},
        ...]}`. `kind` is one of the
        closed set of exactly three values (`code-shipping` | `operator` | `decision-only`);
        `closes_dod` is either the literal string `"(none)"` or a list of 1-based ints;
        `depends_on` is either the literal string `"(none)"` or a list of ints (phase numbers);
        `sub_issue` is tri-state — `None` when the optional `sub-issue:` line is absent
        (**unmapped**), the literal string `"(none)"` for an explicit **substrate** claim, or an
        int (the one sub-issue this phase serves). `checkpoint` is `None` when the optional
        `checkpoint:` line is absent (every reader treats that as `highlight`), else `"highlight"` or
        `"continue"` — whether the resolver highlights this phase for review once it ships (#257: it
        posts a merge-gating highlight thread and keeps building) or just continues. The legacy
        `pause` and `pause · <category>` forms parse and report `"highlight"`, so every plan posted
        before #257 keeps working. `checkpoint_category` is the category a `highlight · <category>`
        (or legacy `pause · <category>`) line names (`PHASE_CHECKPOINT_CATEGORIES`, #219), else
        `None` — a bare `highlight` or `pause` still parses, as every plan authored before the
        category did. No `## Phases` section is
        `ok` with `phases: []` — a plan legitimately omits `## Phases` for single-phase issues and
        epics (plan-schema.md: "multi-phase issues only — omit for single-phase; epics use the
        dedicated `## Story breakdown` / `## Integration strategy` sections"), so an absent
        section is not itself malformed; only a **present-but-broken** section is.

        The `ok` payload also carries `size` — `pipelib.limits.body_size` of the whole body
        (`chars`, `limit_chars`, `headroom_chars`, `over_limit`). It is the one non-grammar fact
        here, carried because this is the call the planner already runs after every staging, fresh
        draft included: a separate size call is one the session forgets, and then hand-counts.
        Size is never a decision — an over-cap body is still `ok`, and fixing it is the planner's.

        `--issue-body`: the issue the plan is for. The payload then also carries `dod_coverage` —
        `dod_coverage(phases, dod_summary(issue body))`, `null` under the single-phase fallback —
        so a `closes-dod` index pointing past the DoD, or at a DoD that does not exist, is caught
        by the same call that proves the grammar, before the plan reviewer runs. Findings, never a
        decision, exactly like `size`.

        It always carries `plan_paths` (#181) — `plan_path_findings`: every `## Changes
        (file-level)` / `## Test plan` span `planned_paths` cannot read as a literal path (a brace
        path, a placeholder, a glob, a bare basename), so the planner rewrites it before the plan
        posts. `--files`: the grounding checkout's tracked paths, one per line (the planner prep's
        `facts.grounding.files_path`); the `basename` finding needs it, and without it, or with an
        unreadable listing, `plan_paths.read` is false and only the grammar findings appear.
        Findings, never a decision.

        A malformed `## Phases` section (a numbered entry missing a required structured key, an
        entry whose `kind:` value is outside the closed set, non-sequential/duplicate phase
        numbers, a `closes-dod`/`depends-on` value that isn't `(none)` and doesn't parse as the
        documented reference-list shape, a `sub-issue:` value that is neither `(none)` nor
        exactly one `#<N>`, or a `checkpoint:` value that is not `highlight · <category>`,
        `highlight`, `pause · <category>`, `pause` or `continue` — an unknown or empty category, or
        a category on `continue`) returns
        `PHASES_MALFORMED`.

    parse.py rigor-line <pr-body-file> --phase <N> --pass <full|medium|light>[!] [--ticked <N>...] --out <path>
        Not a contract parser: the resolver's S5.2 writer for the PR body's `Rigor:` line (#198,
        `skills/resolver/references/review-level.md` §4), so the model never renders it. Appends the pass
        (`!` when it ran on `full` rules) to phase `<N>`, recomputes the head, writes the body with the line as
        its second line to `<path>`, and reports `{"line", "out", "rigor"}` (`rigor` the new line read back by
        `scan_rigor`). `--ticked` names the phases the PR's `## Phase tracker` ticks, which a body with no line
        yet counts as `full` passes. Always `ok`; a bad `--pass`/`--phase` or an unreadable/unwritable file is
        a usage error (exit 2).

    parse.py test-gate-line <pr-body-file> --outcome <outcome> --head <40-hex sha> --out <path>
        Not a contract parser: the resolver's S5.2 writer for the PR body's `Test gate:` line (#301,
        `skills/resolver/references/test-overlap.md` §7), run after `rigor-line`. Sets the line to
        `<outcome>` (`TEST_GATE_OUTCOMES`) at `<sha>`, directly under a second-line `Rigor:`, writes the body to
        `<path>`, and reports `{"line", "out", "test_gate"}` (`test_gate` the new line read back by
        `scan_test_gate`). Always `ok`; a bad outcome or SHA, or an unreadable/unwritable file, is a usage
        error (exit 2).

    parse.py security-coverage <changed-files> <findings>
        Not a contract parser: an always-`ok` post-staging check with no decision code
        (`skills/_shared/security-review.md` "The procedure" step 1). `<changed-files>` is the staged
        `git diff --name-only` list, one repo-relative path per line; `<findings>` is the security
        pass's whole reply, whose `## Findings` ends with a `Covered:` block of `- <path>` lines. `ok`
        payload: `{"covered", "uncovered", "extra"}` — the block's paths, the listed paths absent from
        it, and the covered paths absent from the list, each in source order, compared as exact strings.
        A reply with no `Covered:` block covers nothing.

Envelope conformance (architecture.md §3) on every output: exactly one JSON object on stdout,
`status` is `ok` or `needs_decision`, `notices: []` always present. Exit 0 on both `ok` and
`needs_decision` (a decision is a valid outcome, not a process failure); exit 2 is reserved for a
genuine usage error (missing/unreadable file, unknown subcommand) — no envelope in that case, per
the exit-code contract every other v2 script also honors.
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipelib.decisions import DOD_MALFORMED, PHASES_MALFORMED, needs_decision  # noqa: E402
from pipelib.envelope import (  # noqa: E402
    EXIT_OK,
    EXIT_USAGE_ERROR,
    emit_needs_decision,
    emit_ok,
)
from pipelib.limits import body_size  # noqa: E402

# ============================================================================================
# Shared file-reading helper
# ============================================================================================


def _read_text_or_die(path_str):
    """Read `path_str` as UTF-8 text (architecture.md §1's encoding pin). Exits 2 with a faithful
    stderr message on a missing/unreadable file or a decode failure — a usage error, not a
    `needs_decision` (the caller gave a bad path; there is no operator decision to surface for
    "the file isn't there").
    """
    path = Path(path_str)
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return fh.read()
    except OSError as exc:
        sys.stderr.write("PARSE_FILE_UNREADABLE: %s: %s\n" % (path_str, exc))
        sys.exit(EXIT_USAGE_ERROR)
    except UnicodeDecodeError as exc:
        sys.stderr.write("PARSE_FILE_NOT_UTF8: %s: %s\n" % (path_str, exc))
        sys.exit(EXIT_USAGE_ERROR)


def _find_section(lines, heading_pattern):
    """Locate a `## <heading>` section (case-insensitive on the heading text, matching
    dod-annotations.md's "Section finder": "case-insensitive on the section title"). Returns
    `(start_index, end_index)` — a 0-based half-open slice `lines[start_index:end_index]` of the
    section's body lines (the heading line itself excluded) — or `None` if no heading matches.
    Reads "subsequent lines until the next `##` heading or EOF", exactly as dod-annotations.md
    specifies (used identically for oq-links' `## Open questions` and phases' `## Phases`, since
    all three shared contracts describe the same section-finder shape).
    """
    heading_re = re.compile(r"^##\s+" + heading_pattern + r"\s*(?:\(.*\))?\s*$", re.IGNORECASE)
    next_heading_re = re.compile(r"^##(?!#)")
    start = None
    for i, line in enumerate(lines):
        if heading_re.match(line):
            start = i + 1
            break
    if start is None:
        return None
    end = len(lines)
    for j in range(start, len(lines)):
        if next_heading_re.match(lines[j]):
            end = j
            break
    return start, end


# ============================================================================================
# `dod` subcommand — skills/_shared/dod-annotations.md
# ============================================================================================

# dod-annotations.md's own "Recognition regex (informal)", ported verbatim to Python syntax. Group
# 1: leading whitespace. Group 2: checkbox state char (` `/`x`/`X`). Group 3: bullet text (non-
# greedy up to an optional trailing annotation). Group 4: the annotation's prefix word. Group 5:
# everything after the prefix word, up to the closing paren.
_DOD_BULLET_RE = re.compile(
    r"^( *)-[ ]+\[([ xX])\][ ]+(.+?)(?:[ ]+\((closed by|resolver claimed phase|previously claimed by) (.+)\))?$"
)

# `_DOD_BULLET_RE`'s prefix alternation is intentionally narrow (the exact three closed-set prefix
# words) so a well-formed non-annotation trailing parenthetical in ordinary bullet prose — e.g.
# `- [ ] Support CSV export (stretch goal)` — is correctly left alone as plain text, never flagged.
# But that narrowness means a genuine **near-miss** annotation attempt (a prefix word typo, an
# attribution phrase using the wrong verb) fails to match the alternation at all and gets silently
# absorbed into the bullet's `text` group instead of being recognized as an attempted-but-broken
# annotation. This second regex is the "does this trailing parenthetical look like an annotation
# attempt regardless of its exact prefix wording" heuristic: it fires on the same attribution
# sub-vocabulary the three real forms are built from (`phase <N>`, a 7-char hex commit sha,
# `operator action <date>`, or `evaluator rejected`) — content ordinary free-text bullets don't
# happen to contain — so a plain stretch-goal/scope-note parenthetical never matches this pattern
# and only a genuine mis-worded attribution attempt does.
_ANNOTATION_LOOKALIKE_RE = re.compile(
    r"\((?:[^()]*\bphase \d+\b[^()]*|[^()]*\b[0-9a-f]{7}\b[^()]*|[^()]*\boperator action\b[^()]*"
    r"|[^()]*\bevaluator rejected\b[^()]*)\)\s*$"
)

# A top-level bullet only — dod-annotations.md's "Indexing and parsing rules": "Sub-bullets
# (indented with two or more leading spaces beneath a top-level bullet) are detail, not DoD
# items." A top-level bullet's own leading-whitespace group (captured group 1 above) must
# therefore be empty or a single space — never two or more — for the line to count at all.
_TOP_LEVEL_INDENT_RE = re.compile(r"^ {0,1}$")

# Per-form tail parsers. Each dispatches on the exact prefix word `_DOD_BULLET_RE` captured, then
# further parses that prefix's own tail shape (dod-annotations.md's "Then dispatch on the prefix
# word" list). Every regex is anchored full-match (`fullmatch`) so a tail that merely *starts with*
# the right shape but has trailing garbage is rejected, not silently truncated.
_TAIL_CLOSED_BY_PHASE_RE = re.compile(
    r"^phase (\d+), commit ([0-9a-f]{7})$"
)
_TAIL_CLOSED_BY_PHASE_OPERATOR_RE = re.compile(
    r"^phase (\d+), operator action (\d{4}-\d{2}-\d{2})$"
)
_TAIL_CLOSED_BY_COMMIT_RE = re.compile(r"^commit ([0-9a-f]{7})$")
_TAIL_RESOLVER_REJECTED_RE = re.compile(
    r"^(\d+), commit ([0-9a-f]{7}); evaluator rejected: (.+)$"
)
# The rejection reason itself must contain no literal parenthesis — dod-annotations.md's "Edge
# cases": "the evaluator-rejection reason should sanitize any `(` / `)` to `[` / `]` to keep the
# parser unambiguous." A reason containing a literal `(`/`)` is therefore never a well-formed
# free-text rationale; it is either an unsanitized author mistake or (the adversarial case this
# guards) a **second annotation stacked** inside what the outer bullet regex's greedy tail-capture
# folded into this one's free-text reason field (dod-annotations.md's "never carries two
# annotations stacked" invariant) — either way, `DOD_MALFORMED`, never silently accepted as
# reason text.
_REASON_CONTAINS_PAREN_RE = re.compile(r"[()]")
_TAIL_PREVIOUSLY_CLAIMED_RE = re.compile(
    r"^phase (\d+), commit ([0-9a-f]{7}) on closed PR #(\d+)$"
)

# Which prefix words pair with which tail regex + resulting form name + field extractor. Order
# matters only in that "closed by" fans out to three sub-shapes tried in this order (phase+commit,
# phase+operator-date, bare commit) — the first that fullmatches wins; if none do, it's an unknown
# annotation shape under a recognized prefix word, which is still `DOD_MALFORMED` (a prefix word
# alone does not certify the whole annotation parses).
def _parse_closed_by_tail(tail):
    m = _TAIL_CLOSED_BY_PHASE_RE.fullmatch(tail)
    if m:
        return {
            "form": "closed-by-phase-commit",
            "phase": int(m.group(1)),
            "sha": m.group(2),
        }
    m = _TAIL_CLOSED_BY_PHASE_OPERATOR_RE.fullmatch(tail)
    if m:
        return {
            "form": "closed-by-phase-operator",
            "phase": int(m.group(1)),
            "date": m.group(2),
        }
    m = _TAIL_CLOSED_BY_COMMIT_RE.fullmatch(tail)
    if m:
        return {"form": "closed-by-commit", "sha": m.group(1)}
    return None


def _parse_resolver_claimed_tail(tail):
    m = _TAIL_RESOLVER_REJECTED_RE.fullmatch(tail)
    if not m:
        return None
    reason = m.group(3)
    if _REASON_CONTAINS_PAREN_RE.search(reason):
        return None
    return {
        "form": "resolver-claimed-evaluator-rejected",
        "phase": int(m.group(1)),
        "sha": m.group(2),
        "reason": reason,
    }


def _parse_previously_claimed_tail(tail):
    m = _TAIL_PREVIOUSLY_CLAIMED_RE.fullmatch(tail)
    if not m:
        return None
    return {
        "form": "previously-claimed-on-closed-pr",
        "phase": int(m.group(1)),
        "sha": m.group(2),
        "pr": int(m.group(3)),
    }


_PREFIX_TAIL_PARSERS = {
    "closed by": _parse_closed_by_tail,
    "resolver claimed phase": _parse_resolver_claimed_tail,
    "previously claimed by": _parse_previously_claimed_tail,
}

# Every annotation form's own render template, keyed by `form` — the exact inverse of the tail
# parsers above, used by `--render` to reconstruct the trailing `(...)` byte-for-byte from the
# parsed fields (never from the original raw line, so a render bug can't hide behind an
# accidental pass-through of unparsed text).
_FORM_RENDERERS = {
    "closed-by-phase-commit": lambda a: "closed by phase %d, commit %s" % (a["phase"], a["sha"]),
    "closed-by-phase-operator": lambda a: "closed by phase %d, operator action %s"
    % (a["phase"], a["date"]),
    "closed-by-commit": lambda a: "closed by commit %s" % a["sha"],
    "resolver-claimed-evaluator-rejected": lambda a: (
        "resolver claimed phase %d, commit %s; evaluator rejected: %s"
        % (a["phase"], a["sha"], a["reason"])
    ),
    "previously-claimed-on-closed-pr": lambda a: (
        "previously claimed by phase %d, commit %s on closed PR #%d"
        % (a["phase"], a["sha"], a["pr"])
    ),
}

# Note on detecting two annotations stacked on one bullet (dod-annotations.md's "A bullet never
# carries two annotations stacked" invariant): `_DOD_BULLET_RE`'s `text` group is non-greedy but
# its `tail` group is greedy and anchored to the line's end, so the regex always prefers capturing
# *any* trailing `(closed by|resolver claimed phase|previously claimed by) ...)` suffix as the
# annotation rather than leaving it inside `text` — meaning `text` can never itself retain a
# second, later, closed-set-prefixed annotation to detect. A stacked second annotation instead
# always ends up folded into the *first* annotation's own `tail` capture. Detection therefore
# happens in two other places instead, each matching how that folding actually manifests: (1) the
# `_ANNOTATION_LOOKALIKE_RE` check below, when `prefix_word` came back `None` because the folded
# tail doesn't start with a recognized prefix at all; (2) each tail sub-shape regex is `fullmatch`-
# anchored, so a stacked annotation folded into a *recognized* prefix's tail simply fails to
# fullmatch that prefix's known field shapes (extra trailing content after the expected fields) —
# except `resolver claimed phase`'s free-text `reason` field, which would otherwise swallow a
# stacked annotation as ordinary reason text; `_REASON_CONTAINS_PAREN_RE` (below) closes that gap.


class _DodMalformed(Exception):
    """Internal signal: a DoD bullet's annotation is outside the closed set (unknown prefix word,
    a recognized prefix word whose tail doesn't match any of its sub-shapes, or two annotations
    stacked on one bullet). Carries a human-readable `reason` for the `needs_decision` summary.
    Never escapes this module.
    """

    def __init__(self, reason, line_number, raw_line):
        super().__init__(reason)
        self.reason = reason
        self.line_number = line_number
        self.raw_line = raw_line


# The one heading pattern both DoD entry points feed to `_find_section`. A single constant, not
# two spelled literals: `has_dod_section` (the create-vs-append fact) and `parse_dod_bullets`
# (the bullets) must never disagree on what counts as the section — a one-sided tolerance edit
# would let a caller append a SECOND `## Definition of done` onto a body that already has one.
_DOD_HEADING_PATTERN = r"Definition of done"


def has_dod_section(body_text):
    """Whether the body carries a `## Definition of done` section at all — distinct from
    `parse_dod_bullets` returning `[]`, which conflates "no section" with "a section holding no
    top-level checkbox bullets". A caller that must decide whether to *create* the section (the
    requirements-gatherer's DoD write) keys off this; a caller that only projects onto existing
    bullets never needs the distinction (dod-annotations.md's "Skip projection").
    """
    return _find_section(body_text.splitlines(), _DOD_HEADING_PATTERN) is not None


# Any `##` heading (never `###`), its text captured. The same `^##(?!#)` boundary `_find_section`
# ends a section on, read in the other direction: "which sections exist" instead of "where is this
# one" — so a section's extent here and there can never disagree.
_ANY_SECTION_HEADING_RE = re.compile(r"^##(?!#)\s*(.*?)\s*$")

# Checklists that are NOT a misplaced DoD, so `dod_summary` never reports them. `## Stories` is the
# legacy epic hierarchy checklist (`skills/_shared/epic-story-hierarchy.md`): an epic filed before
# the native sub-issue relation carries it, often with no DoD, and it has its own reader — flagging
# it would put a "rename your checklist" prompt on every legacy epic.
_NON_DOD_CHECKLIST_HEADING_RE = re.compile(r"^Stories\s*(?:\(.*\))?$", re.IGNORECASE)


def _count_top_level_checkboxes(lines, start, end):
    """Count `lines[start:end]`'s top-level checkbox bullets — the lines `parse_dod_bullets` would
    index — WITHOUT parsing annotations, so the count is known even when an annotation is malformed
    (`parse_dod_bullets` raises at the first one)."""
    count = 0
    for line in lines[start:end]:
        match = _DOD_BULLET_RE.match(line)
        if match and _TOP_LEVEL_INDENT_RE.match(match.group(1)):
            count += 1
    return count


# A CommonMark fence opener/closer: three or more backticks or tildes, up to three spaces of indent.
_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def _blank_fenced_lines(lines):
    """`lines` with every fenced-code line (fence markers included) replaced by `""`. A fence closes
    on a marker of the same character at least as long as its opener; an unclosed fence runs to EOF."""
    out = []
    opener = None
    for line in lines:
        match = _FENCE_RE.match(line)
        if opener is None:
            if match:
                opener = match.group(1)
                out.append("")
            else:
                out.append(line)
            continue
        out.append("")
        if match and match.group(1)[0] == opener[0] and len(match.group(1)) >= len(opener):
            opener = None
    return out


def dod_summary(body_text):
    """The DoD's SHAPE, as a fact: ``{"present", "count", "other_checklists"}``. Never raises.

    - ``present`` — `has_dod_section`.
    - ``count`` — the DoD's top-level checkbox bullets, i.e. the 1-based index space every
      ``closes-dod`` value refers to (0 when the section is absent).
    - ``other_checklists`` — ``[{"heading", "count"}]`` for every OTHER `##` section holding at least
      one top-level checkbox bullet (`## Stories` excepted — `_NON_DOD_CHECKLIST_HEADING_RE`), in body order.

    Why ``other_checklists`` exists: the DoD heading is the contract (`dod-annotations.md`'s
    "Section finder"), and a body whose criteria sit under `## Acceptance criteria` parses as "no
    DoD". Before this fact, the planner indexed those bullets by eye, the plan reviewer accepted it,
    and the resolver — handed `closes-dod` indexes and `dod: []` — ticked the other heading's
    bullets, which no parser downstream reads. Naming the heading is what lets each stage say so.
    """
    lines = body_text.splitlines()
    dod_section = _find_section(lines, _DOD_HEADING_PATTERN)
    # The DoD count keeps `parse_dod_bullets`' exact reading (no fence awareness), so it is always the
    # index space `closes-dod` refers to.
    count = _count_top_level_checkboxes(lines, *dod_section) if dod_section else 0

    # Other checklists are read OUTSIDE fenced code only: an issue that quotes a markdown sample
    # (```` ```markdown ```` holding `## Acceptance criteria` + `- [ ] x`) must not report a phantom
    # checklist — the drafter's check would fail on it and the planner would offer to rename example
    # text. Fenced lines are blanked, so they are neither headings nor checkboxes here.
    visible = _blank_fenced_lines(lines)
    headings = []
    for index, line in enumerate(visible):
        match = _ANY_SECTION_HEADING_RE.match(line)
        if match:
            headings.append((index, match.group(1)))
    other_checklists = []
    for position, (heading_index, heading_text) in enumerate(headings):
        start = heading_index + 1
        if dod_section is not None and start == dod_section[0]:
            continue
        if _NON_DOD_CHECKLIST_HEADING_RE.match(heading_text):
            continue
        end = headings[position + 1][0] if position + 1 < len(headings) else len(visible)
        section_count = _count_top_level_checkboxes(visible, start, end)
        if section_count:
            other_checklists.append({"heading": heading_text, "count": section_count})

    return {"present": dod_section is not None, "count": count, "other_checklists": other_checklists}


def misplaced_dod_note(summary):
    """The one wording every prep uses for "this body's checklist is not under the DoD heading" —
    `None` unless the DoD is absent AND another checklist exists (`summary` is `dod_summary`'s).
    Each prep appends its own consequence; the fact itself is stated identically everywhere."""
    if summary["present"] or not summary["other_checklists"]:
        return None
    where = ", ".join(
        "`## %s` (%d bullet%s)" % (c["heading"], c["count"], "" if c["count"] == 1 else "s")
        for c in summary["other_checklists"]
    )
    return "issue body has no `## Definition of done` — its checklist sits under %s" % where


def dod_coverage(phases, summary):
    """How a plan's ``closes-dod`` claims line up with the issue's DoD (``summary`` is
    `dod_summary`'s). Returns ``None`` when the resolver's single-phase fallback applies — no phases,
    or one phase claiming ``(none)`` (`skills/resolver/references/dod-projection-rule.md`,
    "Single-phase fallback") — because no index is claimed there at all.

    Otherwise ``{"present", "dod_count", "other_checklists", "max_claimed", "out_of_range",
    "unclaimed", "claimed_more_than_once", "drift"}``:

    - ``out_of_range`` — claimed indexes outside ``1..dod_count`` (every claim, when the DoD is
      absent);
    - ``unclaimed`` — DoD indexes no phase claims (the plan reviewer's exact-coverage BLOCKER);
    - ``claimed_more_than_once`` — indexes two or more phases claim (the reviewer judges these);
    - ``drift`` — `dod-annotations.md`'s index-stability invariant exactly as written: an index is
      out of range, or the DoD's bullet count differs from the plan's highest claimed index. A gap
      below the maximum is ``unclaimed`` but NOT drift — that is a planning defect the reviewer owns,
      and widening the resolver's block to it would change a contract the planner's revise relies on.
      A multi-phase plan claiming NOTHING (every phase ``(none)``) against a DoD that has bullets IS
      drift, deliberately: its highest claimed index is 0, so no tick would ever land, and the plan
      breaks the exact-coverage rule — only the planner can fix it. Against an absent DoD (the
      DoD-heading card's "plan without a DoD" arm) both sides are 0 and nothing drifts.

    Always data, never a decision: the planner fixes findings in its own staged plan, the resolver
    re-routes on ``drift``.
    """
    if not phases or (len(phases) == 1 and phases[0]["closes_dod"] == "(none)"):
        return None
    dod_count = summary["count"]
    claims = {}
    for phase in phases:
        if phase["closes_dod"] == "(none)":
            continue
        for index in phase["closes_dod"]:
            claims.setdefault(index, []).append(phase["number"])
    claimed = sorted(claims)
    max_claimed = claimed[-1] if claimed else 0
    out_of_range = [i for i in claimed if i < 1 or i > dod_count]
    return {
        "present": summary["present"],
        "dod_count": dod_count,
        "other_checklists": summary["other_checklists"],
        "max_claimed": max_claimed,
        "out_of_range": out_of_range,
        "unclaimed": [i for i in range(1, dod_count + 1) if i not in claims],
        "claimed_more_than_once": [i for i in claimed if len(claims[i]) > 1],
        "drift": bool(out_of_range) or dod_count != max_claimed,
    }


def dod_malformed_decision(exc, **context):
    """Build the `DOD_MALFORMED` needs_decision payload for a `_DodMalformed` raised by
    `parse_dod_bullets` — the single home for the operator-facing repair guidance and the
    decision's context schema, which were previously restated per caller (`run_dod` here, plus
    the DoD-composing preps). `context` carries any caller-specific keys (e.g. `issue=`,
    `body_file=`) merged alongside the exception's own `line_number`/`raw_line`."""
    return needs_decision(
        DOD_MALFORMED,
        summary=exc.reason,
        context={
            "line_number": exc.line_number,
            "raw_line": exc.raw_line,
            **context,
        },
        options=[
            "fix the bullet's annotation by hand to match one of the closed-set forms in "
            "skills/_shared/dod-annotations.md, then re-run"
        ],
    )


def parse_dod_bullets(body_text):
    """Parse the `## Definition of done` section's top-level checkbox bullets. Returns a list of
    `{"index", "text", "checked", "annotation"}` dicts (1-based `index`, `annotation` a dict or
    `None`). Raises `_DodMalformed` on the first unrecognized or stacked annotation found — the
    caller turns that into a `DOD_MALFORMED` needs_decision envelope.

    No `## Definition of done` section: returns `[]` (dod-annotations.md's "Edge cases"). A caller
    that must tell "absent" from "empty", or see a checklist under another heading, reads
    `dod_summary`.
    """
    lines = body_text.splitlines()
    section = _find_section(lines, _DOD_HEADING_PATTERN)
    if section is None:
        return []
    start, end = section

    bullets = []
    index = 0
    for line_number in range(start, end):
        raw_line = lines[line_number]
        match = _DOD_BULLET_RE.match(raw_line)
        if not match:
            continue  # not a checkbox-bullet line at all (blank line, prose, etc.) — not our concern
        indent, check_char, text, prefix_word, tail = match.groups()
        if not _TOP_LEVEL_INDENT_RE.match(indent):
            continue  # a sub-bullet (indent >= 2) — detail, not a DoD item (dod-annotations.md)

        index += 1
        checked = check_char in ("x", "X")

        annotation = None
        if prefix_word is None:
            # `_DOD_BULLET_RE`'s prefix alternation didn't match anything, so the whole trailing
            # parenthetical (if any) was absorbed into `text`. Before accepting this as a bare,
            # unannotated bullet, check whether `text` nonetheless ends with an annotation
            # *lookalike* — an attribution attempt using the wrong prefix word (a near-miss, not
            # ordinary bullet prose that happens to end in unrelated parentheses).
            lookalike_match = _ANNOTATION_LOOKALIKE_RE.search(text)
            if lookalike_match:
                raise _DodMalformed(
                    "bullet %d has a trailing parenthetical that looks like an attribution "
                    "annotation attempt but does not use one of the closed-set prefix words "
                    "(closed by / resolver claimed phase / previously claimed by): %r"
                    % (index, lookalike_match.group(0)),
                    line_number + 1,
                    raw_line,
                )
        else:
            # A recognized prefix word matched; parse its own tail sub-shape. A stacked second
            # annotation folded into this tail (see the note above `_ANNOTATION_LOOKALIKE_RE`)
            # surfaces as either a fullmatch failure against every known field shape for this
            # prefix, or — for `resolver claimed phase`'s free-text reason field specifically — a
            # literal paren inside the reason (`_REASON_CONTAINS_PAREN_RE`, checked inside
            # `_parse_resolver_claimed_tail`). Both return `None` here, handled identically below.
            tail_parser = _PREFIX_TAIL_PARSERS[prefix_word]
            annotation = tail_parser(tail)
            if annotation is None:
                raise _DodMalformed(
                    "bullet %d's %r annotation does not match any recognized tail shape: %r"
                    % (index, prefix_word, tail),
                    line_number + 1,
                    raw_line,
                )

        bullets.append(
            {"index": index, "text": text, "checked": checked, "annotation": annotation}
        )
    return bullets


def render_dod_bullets(bullets, indent=""):
    """Re-emit `bullets` (as returned by `parse_dod_bullets`) as Markdown checkbox-bullet lines,
    joined by `\\n` with one trailing `\\n` — the exact inverse of `parse_dod_bullets` given the
    same leading `indent` the bullets were parsed at (an empty string for the always-top-level
    case `parse_dod_bullets` restricts itself to).

    This is the round-trip fidelity guarantee the `dod --render` DoD box exercises: parsing a
    body's DoD section and rendering the result must reproduce the **section's bullet lines**
    byte-for-byte (the test compares this against the original bullet-line text extracted from
    the same fixture, not the whole file — headings/blank-lines/prose around the bullets are not
    part of what `parse_dod_bullets` captures, so they are correctly not part of what this
    reproduces). A lossy parse (a field silently dropped or reformatted) fails this by
    construction, since the render path only ever has the parsed fields to work from — it never
    holds onto or falls back to the original raw line.
    """
    out = []
    for bullet in bullets:
        check_char = "x" if bullet["checked"] else " "
        line = "%s- [%s] %s" % (indent, check_char, bullet["text"])
        annotation = bullet["annotation"]
        if annotation is not None:
            renderer = _FORM_RENDERERS[annotation["form"]]
            line += " (%s)" % renderer(annotation)
        out.append(line)
    return "\n".join(out) + ("\n" if out else "")


def run_dod(args):
    body_text = _read_text_or_die(args.body_file)
    try:
        bullets = parse_dod_bullets(body_text)
    except _DodMalformed as exc:
        emit_needs_decision(dod_malformed_decision(exc, body_file=args.body_file))
        sys.exit(EXIT_OK)

    if args.render:
        emit_ok(payload={"rendered": render_dod_bullets(bullets)})
    else:
        summary = dod_summary(body_text)
        emit_ok(
            payload={
                "dod": bullets,
                "present": summary["present"],
                "other_checklists": summary["other_checklists"],
            }
        )
    sys.exit(EXIT_OK)


# ============================================================================================
# `oq-links` subcommand — skills/_shared/open-question-links.md
# ============================================================================================

_OQ_LINKS_MARKER = "<!-- open-question-links:v1 -->"

# The closed disposition set (open-question-links.md §Dispositions) — exactly three values, never
# extended ad hoc.
_OQ_DISPOSITIONS = frozenset({"scoped-out", "in-scope (blocked)", "provisional-default"})

# One OQ entry starts with a `- OQ: ...` line and may continue on subsequent lines that begin
# (after their own leading whitespace) with an em dash `—` — open-question-links.md's worked
# example: continuation lines are `  — disposition: ... — question: ...` etc., soft-wrapped
# beneath the `- OQ:` line they belong to. `—` is the literal em dash (not a hyphen) the
# shared contract itself uses as its field separator throughout the schema block.
_OQ_ENTRY_START_RE = re.compile(r"^- OQ: `([^`]+)` \(([^)]+)\) — gates: (.+)$")
_OQ_CONTINUATION_RE = re.compile(r"^\s+— ")

# Field-extraction regexes, applied to the *joined* (single-line) form of one entry's continuation
# text (see `_join_entry_lines`). Each is independent of the others' presence/absence/order in the
# source, since the schema's own field order is fixed by the template
# (disposition, question, audience, [default, retires-when]) but this parser does not assume a
# reader relies on that fixed order surviving a hand-edit.
# `(?=\s|$)` rather than `\b` for the field terminator: `\b` requires a word/non-word transition,
# which never occurs after a value ending in `)` (a non-word char) followed by a space (also
# non-word) — exactly the shape of `in-scope (blocked)` and `(not filed)`, both real closed-set
# values. A lookahead for "whitespace or end of string" is what "the field's value ends here" is
# actually supposed to mean.
_OQ_DISPOSITION_FIELD_RE = re.compile(
    r"— disposition: (scoped-out|in-scope \(blocked\)|provisional-default)(?=\s|$)"
)
_OQ_QUESTION_FIELD_RE = re.compile(r"— question: (#\d+|\(not filed\))(?=\s|$)")
_OQ_AUDIENCE_FIELD_RE = re.compile(r"— audience: ([^—]+?)(?:\s*—|\s*$)")
_OQ_DEFAULT_FIELD_RE = re.compile(r"— default: ([^—]+?)(?:\s*—|\s*$)")
_OQ_RETIRES_WHEN_FIELD_RE = re.compile(r"— retires-when: ([^—]+?)\s*$")


class _OqLinksMalformed(Exception):
    """Internal signal: an `## Open questions` entry doesn't conform to the closed-set schema
    (unrecognized disposition, a `provisional-default` entry missing its required `default:`/
    `retires-when:` fields, or a `- OQ:` line whose required leading fields don't parse). Distinct
    from `DOD_MALFORMED`/`PHASES_MALFORMED` — the shared contract does not name a dedicated
    decision code for this grammar (open-question-links.md predates architecture.md §3's code
    registry finalization; only `dod`/`phases` are named there), so this raises `AMBIGUOUS` (the
    §3 closed set's residual-ambiguity code), never invents an unregistered new code.
    """

    def __init__(self, reason, line_number, raw_line):
        super().__init__(reason)
        self.reason = reason
        self.line_number = line_number
        self.raw_line = raw_line


def _split_oq_entries(section_lines):
    """Group `section_lines` (already past the `<!-- open-question-links:v1 -->` marker line)
    into one raw-line-list per `- OQ:`-started entry, folding each entry's continuation lines in.
    Non-bullet lines (blank lines between entries, stray prose) are skipped rather than treated as
    a parse error — the marker's presence is what makes this section machine-readable at all; the
    entries within it are the only structured content.
    """
    entries = []
    current = None
    for raw_line in section_lines:
        if _OQ_ENTRY_START_RE.match(raw_line):
            if current is not None:
                entries.append(current)
            current = [raw_line]
        elif current is not None and _OQ_CONTINUATION_RE.match(raw_line):
            current.append(raw_line)
        elif raw_line.strip() == "":
            continue
        else:
            # A non-blank line that is neither a new entry nor a continuation of the current one —
            # if an entry is open, treat it as the end of that entry's continuation run (stray
            # prose after the block); the entry itself is still parsed from what was accumulated.
            if current is not None:
                entries.append(current)
                current = None
    if current is not None:
        entries.append(current)
    return entries


def _parse_one_oq_entry(entry_lines, entry_line_number):
    """Parse one entry's raw lines (the `- OQ:` line plus its continuation lines) into the
    `{"oq_id", "source", "gates", "disposition", "question", "audience", "default",
    "retires_when"}` dict. Raises `_OqLinksMalformed` when a required field is absent or a value
    falls outside its closed set.
    """
    head_match = _OQ_ENTRY_START_RE.match(entry_lines[0])
    if not head_match:  # pragma: no cover — caller only invokes this on lines that already matched
        raise _OqLinksMalformed(
            "entry does not start with the required '- OQ: `<id>` (<source>) — gates: ...' shape",
            entry_line_number,
            entry_lines[0],
        )
    oq_id, source, gates = head_match.groups()

    # The continuation lines carry the rest of the fields, soft-wrapped; joining them with a
    # single space lets the field regexes above match regardless of exactly which physical line a
    # field landed on (open-question-links.md's schema does not pin field-to-line assignment,
    # only field order within the logical entry).
    joined_tail = " ".join(line.strip() for line in entry_lines[1:])
    full_entry_text = entry_lines[0] + (" " + joined_tail if joined_tail else "")

    disposition_match = _OQ_DISPOSITION_FIELD_RE.search(full_entry_text)
    if not disposition_match:
        raise _OqLinksMalformed(
            "OQ `%s` entry is missing a recognized 'disposition:' field (must be one of %s)"
            % (oq_id, sorted(_OQ_DISPOSITIONS)),
            entry_line_number,
            entry_lines[0],
        )
    disposition = disposition_match.group(1)

    question_match = _OQ_QUESTION_FIELD_RE.search(full_entry_text)
    if not question_match:
        raise _OqLinksMalformed(
            "OQ `%s` entry is missing a recognized 'question:' field (must be '#<N>' or "
            "'(not filed)')" % oq_id,
            entry_line_number,
            entry_lines[0],
        )
    question = question_match.group(1)

    audience_match = _OQ_AUDIENCE_FIELD_RE.search(full_entry_text)
    audience = audience_match.group(1).strip() if audience_match else None
    if audience is None:
        raise _OqLinksMalformed(
            "OQ `%s` entry is missing the required 'audience:' field" % oq_id,
            entry_line_number,
            entry_lines[0],
        )

    default_match = _OQ_DEFAULT_FIELD_RE.search(full_entry_text)
    retires_when_match = _OQ_RETIRES_WHEN_FIELD_RE.search(full_entry_text)
    default_value = default_match.group(1).strip() if default_match else None
    retires_when_value = retires_when_match.group(1).strip() if retires_when_match else None

    if disposition == "provisional-default":
        # open-question-links.md §Dispositions: provisional-default "entry MUST carry `default:`
        # ... and `retires-when:`" — required, not optional, for exactly this one disposition.
        if default_value is None or retires_when_value is None:
            raise _OqLinksMalformed(
                "OQ `%s` has disposition 'provisional-default' but is missing 'default:' and/or "
                "'retires-when:' (both are required for this disposition)" % oq_id,
                entry_line_number,
                entry_lines[0],
            )
    else:
        # Present on a non-provisional-default entry would be a hand-edit error the shared
        # contract doesn't sanction (those two fields are documented as "[provisional-default
        # only]") — refuse rather than silently accept a field that shouldn't be there.
        if default_value is not None or retires_when_value is not None:
            raise _OqLinksMalformed(
                "OQ `%s` has disposition '%s' but carries 'default:'/'retires-when:' fields, "
                "which are provisional-default-only" % (oq_id, disposition),
                entry_line_number,
                entry_lines[0],
            )

    return {
        "oq_id": oq_id,
        "source": source,
        "gates": gates,
        "disposition": disposition,
        "question": question,
        "audience": audience,
        "default": default_value,
        "retires_when": retires_when_value,
    }


def parse_oq_links(body_text):
    """Parse the `## Open questions` section's `<!-- open-question-links:v1 -->` entries. Returns
    a list of per-entry dicts (see `_parse_one_oq_entry`). Raises `_OqLinksMalformed` on the first
    entry that doesn't conform.

    No `## Open questions` section, or a section present without the `<!-- open-question-links:v1
    -->` marker as its first line: returns `[]` — open-question-links.md's Format section: "Omit
    the whole section when no OQ gates the issue," and readers "locate the registry with a
    `startswith` match on that line," so a section lacking the marker is not this registry at all
    (it's not this parser's job to guess at an unmarked section's meaning).
    """
    lines = body_text.splitlines()
    section = _find_section(lines, r"Open questions")
    if section is None:
        return []
    start, end = section
    section_lines = lines[start:end]

    # Skip leading blank lines before checking for the marker — a body author may leave one blank
    # line between the heading and the marker; the marker still must be the section's first
    # non-blank content to count as "present" (mirrors the marker-comment convention used
    # elsewhere in this repo, where the marker is the first line of *content*, not necessarily the
    # literal first line of a comment that might carry leading whitespace).
    first_content_index = None
    for i, line in enumerate(section_lines):
        if line.strip() != "":
            first_content_index = i
            break
    if first_content_index is None or section_lines[first_content_index].strip() != _OQ_LINKS_MARKER:
        return []

    entries_lines = _split_oq_entries(section_lines[first_content_index + 1 :])
    results = []
    for entry_lines in entries_lines:
        entry_line_number = start + first_content_index + 1  # approximate, refined below
        # Recompute the precise 1-based source line number of this entry's head line for the
        # decision context (best-effort line attribution for the operator, not load-bearing for
        # correctness — the parsed fields are what matters).
        try:
            entry_line_number = lines.index(entry_lines[0], start) + 1
        except ValueError:  # pragma: no cover — entry_lines[0] always came from `lines` itself
            pass
        results.append(_parse_one_oq_entry(entry_lines, entry_line_number))
    return results


def run_oq_links(args):
    body_text = _read_text_or_die(args.body_file)
    try:
        entries = parse_oq_links(body_text)
    except _OqLinksMalformed as exc:
        from pipelib.decisions import AMBIGUOUS  # local import: keep the module-level import list

        # focused on the two decision codes this file canonically emits (DOD_MALFORMED,
        # PHASES_MALFORMED per architecture.md §3); AMBIGUOUS is pipelib's general residual code,
        # used here only on this one non-canonical-emitter path.
        decision = needs_decision(
            AMBIGUOUS,
            summary=exc.reason,
            context={
                "body_file": args.body_file,
                "line_number": exc.line_number,
                "raw_line": exc.raw_line,
            },
            options=[
                "fix the entry by hand to match the schema in "
                "skills/_shared/open-question-links.md, then re-run"
            ],
        )
        emit_needs_decision(decision)
        sys.exit(EXIT_OK)

    emit_ok(payload={"open_questions": entries})
    sys.exit(EXIT_OK)


# ============================================================================================
# `phases` subcommand — skills/planner/references/plan-schema.md `## Phases`
# ============================================================================================

# The closed `kind:` set (plan-schema.md: "kind: code-shipping | operator | decision-only").
_PHASE_KINDS = frozenset({"code-shipping", "operator", "decision-only"})

# `N. **Phase N — <title>**` — plan-schema.md's worked template line 1 of each numbered entry. The
# two `N`s (the list ordinal and the "Phase N" label) are captured separately so a mismatch
# between them (a renumbering slip) is a detectable malformation rather than silently trusting
# whichever one happens to be read.
_PHASE_HEAD_RE = re.compile(r"^(\d+)\.\s+\*\*Phase (\d+)\s*—\s*(.+?)\*\*\s*$")

# Structured key lines beneath a phase head, each `   - key: value` (plan-schema.md's template
# indents these one level under the numbered head). `re.DOTALL` is not used — value is always the
# rest of the line.
_PHASE_KEY_RE = re.compile(
    r"^\s*-\s+(kind|ships|closes-dod|deliverable|depends-on|sub-issue|checkpoint):\s*(.*)$"
)

# `sub-issue` and `checkpoint` are deliberately absent: each is recognized-but-**not-required**,
# which is the whole backward-compatibility mechanism. This grammar is bidirectionally closed (an
# unrecognized line raises, and so does a missing required key), so making either key required
# would turn every plan authored before it existed into `PHASES_MALFORMED` — and the planner's revise mode, the one path
# that could repair such a plan, parses exactly those bodies.
_REQUIRED_PHASE_KEYS = frozenset({"kind", "ships", "closes-dod", "deliverable", "depends-on"})

# `closes-dod`/`depends-on` values: either the literal `(none)` or a comma-separated reference
# list. `closes-dod` references are bare 1-based ints (dod-annotations.md's indexing: "The first
# top-level bullet is index 1"); `depends-on` references are bare ints (earlier phase numbers,
# plan-schema.md: "depends-on: <earlier phase numbers, or `(none)` for the head phase>").
_REF_LIST_ITEM_RE = re.compile(r"^\d+$")

# `sub-issue:` values: either the literal `(none)` or exactly ONE `#<N>` issue reference. The `#`
# is required because everywhere else in plan-schema.md an *issue* is written `#<N>` while a bare
# int means a DoD index or a phase number — one spelling per meaning keeps `sub-issue: 3` from
# reading as "phase 3". Single-valued by contract: the phase→sub-issue map is N:1 (several phases
# may serve one sub-issue; a phase serves at most one), so a comma-separated list is malformed
# rather than a shorthand to be silently narrowed.
_PHASE_SUB_ISSUE_RE = re.compile(r"^#(\d+)$")

# `checkpoint:` values (plan-schema.md, "The `checkpoint:` phase key"): whether the resolver highlights
# the phase for the operator's review once it ships — a merge-gating highlight thread, the session
# building on (#257) — or just continues. `pause` is the legacy word for `highlight` (every plan posted
# before #257) and reports as `highlight`, so no script reading this value carries a `pause` branch. An absent line is
# `None`, which every reader treats as `highlight` — the stricter reading, as it was when it meant `pause`.
_PHASE_CHECKPOINT_HIGHLIGHT = "highlight"
_PHASE_CHECKPOINT_CONTINUE = "continue"
_PHASE_CHECKPOINT_LEGACY_HIGHLIGHT = "pause"
_PHASE_CHECKPOINT_VALUES = frozenset(
    {_PHASE_CHECKPOINT_HIGHLIGHT, _PHASE_CHECKPOINT_LEGACY_HIGHLIGHT, _PHASE_CHECKPOINT_CONTINUE}
)

# The closed highlight-category set a `checkpoint: highlight · <category>` names (#219; `pause ·
# <category>` before #257), so a highlight's reason can be audited. Its prose rendering is plan-schema.md's "The `checkpoint:` phase key" **Choosing** list and
# the plan reviewer's **Checkpoints** check, both test-pinned to this tuple. A seam only later phases of
# the same plan build on is deliberately not a category: the plan pins its shape, and the review loop,
# the final cumulative pass and the evaluator review it. `unsure` names the schema's "When unsure,
# `highlight`" so an audit can count those highlights, which is why it stays last. `experience` (#206) is the
# phase the plan's `- Build check: phase <N>` line names, where the approved design target's states
# first appear in the real build; it sits after `deviation` because the schema names "the first category
# that applies", so a build-check phase that is also a security or data phase names that reason, and the
# design check keys on the `Build check:` line, never on this category. A bare `highlight` or `pause`
# (no category) still parses — every plan authored before #219 — and still highlights.
PHASE_CHECKPOINT_CATEGORIES = (
    "security", "data", "contract", "money", "provisional-default", "deviation", "experience", "unsure",
)


class _PhasesMalformed(Exception):
    """Internal signal: the `## Phases` section is present but does not parse — a phase entry
    missing a required key, a `kind:` value outside the closed set, non-sequential/duplicate phase
    numbers, a `closes-dod`/`depends-on` value that is neither `(none)` nor a well-formed
    reference list, a `sub-issue:` value that is neither `(none)` nor a single `#<N>`, a
    `checkpoint:` value that is not `highlight · <category>`, `highlight`, `pause · <category>`,
    `pause` or `continue` (an unknown or empty
    category — `experience` is known since #206 — or a category on `continue`), or a numbered head whose ordinal and "Phase N" label
    disagree. Never escapes this module.
    """

    def __init__(self, reason, line_number, raw_line):
        super().__init__(reason)
        self.reason = reason
        self.line_number = line_number
        self.raw_line = raw_line


def _parse_ref_list_field(value, field_name, phase_number, line_number, raw_line):
    """Parse a `closes-dod`/`depends-on` field value: either the literal `(none)` (returned
    verbatim as the string, per this module's documented `"(none)"`-or-list-of-ints payload
    shape) or a comma-separated list of bare non-negative ints. Raises `_PhasesMalformed` on
    anything else (empty value, non-numeric item, stray punctuation).
    """
    value = value.strip()
    if value == "(none)":
        return "(none)"
    if value == "":
        raise _PhasesMalformed(
            "phase %d's '%s:' field is empty (must be '(none)' or a comma-separated list of "
            "numbers)" % (phase_number, field_name),
            line_number,
            raw_line,
        )
    items = [item.strip() for item in value.split(",")]
    parsed = []
    for item in items:
        if not _REF_LIST_ITEM_RE.match(item):
            raise _PhasesMalformed(
                "phase %d's '%s:' field has a non-numeric reference %r (must be '(none)' or a "
                "comma-separated list of numbers)" % (phase_number, field_name, item),
                line_number,
                raw_line,
            )
        parsed.append(int(item))
    return parsed


def _parse_sub_issue_field(value, phase_number, line_number, raw_line):
    """Parse a `sub-issue:` field value: either the literal `(none)` (returned verbatim as the
    string, matching `_parse_ref_list_field`'s payload convention — an explicit *substrate* claim,
    groundwork no single sub-issue can demonstrate) or a single `#<N>` reference returned as an
    int. Raises `_PhasesMalformed` on an empty value, a bare int, a comma-separated list, `#0`, or
    any other shape.
    """
    value = value.strip()
    if value == "(none)":
        return "(none)"
    match = _PHASE_SUB_ISSUE_RE.match(value)
    if match is None:
        raise _PhasesMalformed(
            "phase %d's 'sub-issue:' field is %r (must be '(none)' or exactly one '#<N>' "
            "sub-issue reference — the phase-to-sub-issue map is N:1, so a list is not legal)"
            % (phase_number, value),
            line_number,
            raw_line,
        )
    number = int(match.group(1))
    if number < 1:
        raise _PhasesMalformed(
            "phase %d's 'sub-issue:' field references '#%d' (issue numbers start at 1)"
            % (phase_number, number),
            line_number,
            raw_line,
        )
    return number


def _parse_checkpoint_field(value, phase_number, line_number, raw_line):
    """Parse a `checkpoint:` field value into `(checkpoint, category)`: `highlight · <category>` and the
    legacy `pause · <category>` give `("highlight", <category>)`, a bare `highlight` or `pause` gives
    `("highlight", None)`, and `continue` gives `("continue", None)` — so no reader sees the legacy word
    (#257). Each side of the `·` is stripped, so the spacing around it is free; the words themselves are
    case-sensitive. Raises `_PhasesMalformed` on an empty value or category, a value outside `highlight`
    / `pause` / `continue`, a category on `continue`, or a category outside `PHASE_CHECKPOINT_CATEGORIES`
    — a typo must not read as either answer, `continue` on a phase the operator meant to review is the
    costly misreading, and an unknown category read as "no category" would leave the audit vocabulary
    open with no signal.
    """
    raw = value.strip()
    head, sep, tail = raw.partition("·")
    word = head.strip()
    category = tail.strip() if sep else None
    legal = (
        "'highlight · <category>', 'highlight', 'pause · <category>', 'pause' or 'continue', "
        "<category> one of %s" % ", ".join(PHASE_CHECKPOINT_CATEGORIES)
    )
    if word not in _PHASE_CHECKPOINT_VALUES or (
        sep and (word == _PHASE_CHECKPOINT_CONTINUE or category not in PHASE_CHECKPOINT_CATEGORIES)
    ):
        raise _PhasesMalformed(
            "phase %d's 'checkpoint:' field is %r (must be %s)" % (phase_number, raw, legal),
            line_number,
            raw_line,
        )
    if word == _PHASE_CHECKPOINT_CONTINUE:
        return _PHASE_CHECKPOINT_CONTINUE, None
    return _PHASE_CHECKPOINT_HIGHLIGHT, category


def parse_phases(body_text):
    """Parse the `## Phases` section into a list of `{"number", "title", "kind", "ships",
    "closes_dod", "deliverable", "depends_on", "sub_issue", "checkpoint", "checkpoint_category"}` dicts, in the order they appear in
    the section (plan-schema.md's numbered list is itself the intended sequencing, mirrored here as
    list order — no independent sort is applied). Raises `_PhasesMalformed` on any parse failure.

    `sub_issue` is tri-state, and the three values are distinguishable on purpose — the planner's
    plan-versus-live diff and reviewer Dimension 7 both read them:

      * `None`     — the `sub-issue:` line is absent: **unmapped** (a plan authored before the key
                     existed, or a mapping never made). An absent key is NOT `(none)`.
      * `"(none)"` — `sub-issue: (none)`: **substrate**, explicitly claimed.
      * `int`      — `sub-issue: #214`: this phase serves that sub-issue.

    `checkpoint` is `None` when the `checkpoint:` line is absent (read as `highlight` by every reader),
    else `"highlight"` (a `highlight` or legacy `pause` line, #257) or `"continue"`. `checkpoint_category`
    is the category a `highlight · <category>` or `pause · <category>` names (one of
    `PHASE_CHECKPOINT_CATEGORIES`, #219, `experience` among them since #206), else `None`.

    No `## Phases` section: returns `[]` — this is a legitimate shape (single-phase issues and
    epics omit it entirely, plan-schema.md), never `PHASES_MALFORMED` on its own; only a
    **present-but-broken** section raises.
    """
    lines = body_text.splitlines()
    section = _find_section(lines, r"Phases")
    if section is None:
        return []
    start, end = section

    # Group each phase head line with the structured-key lines that follow it, up to the next
    # phase head or the section end.
    head_indices = [i for i in range(start, end) if _PHASE_HEAD_RE.match(lines[i])]
    if not head_indices:
        # A `## Phases` heading with no parseable numbered entry beneath it at all is itself
        # malformed — an empty section would have been omitted entirely per the schema's own
        # "omit for single-phase" rule, so a *present* heading implies at least one entry is
        # expected.
        raise _PhasesMalformed(
            "'## Phases' section is present but contains no parseable numbered phase entry",
            start + 1,
            lines[start] if start < len(lines) else "",
        )

    phases = []
    seen_numbers = []
    for idx, head_index in enumerate(head_indices):
        head_match = _PHASE_HEAD_RE.match(lines[head_index])
        ordinal, label_number, title = head_match.groups()
        if ordinal != label_number:
            raise _PhasesMalformed(
                "phase entry's list ordinal (%s) does not match its 'Phase %s' label"
                % (ordinal, label_number),
                head_index + 1,
                lines[head_index],
            )
        phase_number = int(ordinal)

        body_end = head_indices[idx + 1] if idx + 1 < len(head_indices) else end
        found_keys = {}
        for line_index in range(head_index + 1, body_end):
            raw_line = lines[line_index]
            if raw_line.strip() == "":
                continue
            key_match = _PHASE_KEY_RE.match(raw_line)
            if not key_match:
                raise _PhasesMalformed(
                    "phase %d has an unrecognized line where a structured '- key: value' entry "
                    "was expected: %r" % (phase_number, raw_line),
                    line_index + 1,
                    raw_line,
                )
            key, value = key_match.groups()
            if key in found_keys:
                raise _PhasesMalformed(
                    "phase %d's '%s:' key is given more than once" % (phase_number, key),
                    line_index + 1,
                    raw_line,
                )
            found_keys[key] = (value.strip(), line_index + 1, raw_line)

        missing = _REQUIRED_PHASE_KEYS - found_keys.keys()
        if missing:
            raise _PhasesMalformed(
                "phase %d is missing required key(s): %s" % (phase_number, ", ".join(sorted(missing))),
                head_index + 1,
                lines[head_index],
            )

        kind_value, kind_line, kind_raw = found_keys["kind"]
        if kind_value not in _PHASE_KINDS:
            raise _PhasesMalformed(
                "phase %d's 'kind:' value %r is not one of the closed set %s"
                % (phase_number, kind_value, sorted(_PHASE_KINDS)),
                kind_line,
                kind_raw,
            )

        ships_value, _, _ = found_keys["ships"]
        if ships_value == "":
            raise _PhasesMalformed(
                "phase %d's 'ships:' field is empty" % phase_number,
                found_keys["ships"][1],
                found_keys["ships"][2],
            )

        deliverable_value, _, _ = found_keys["deliverable"]
        if deliverable_value == "":
            raise _PhasesMalformed(
                "phase %d's 'deliverable:' field is empty" % phase_number,
                found_keys["deliverable"][1],
                found_keys["deliverable"][2],
            )

        closes_dod_raw, closes_dod_line, closes_dod_line_text = found_keys["closes-dod"]
        closes_dod = _parse_ref_list_field(
            closes_dod_raw, "closes-dod", phase_number, closes_dod_line, closes_dod_line_text
        )

        depends_on_raw, depends_on_line, depends_on_line_text = found_keys["depends-on"]
        depends_on = _parse_ref_list_field(
            depends_on_raw, "depends-on", phase_number, depends_on_line, depends_on_line_text
        )

        sub_issue = None
        if "sub-issue" in found_keys:
            sub_issue_raw, sub_issue_line, sub_issue_line_text = found_keys["sub-issue"]
            sub_issue = _parse_sub_issue_field(
                sub_issue_raw, phase_number, sub_issue_line, sub_issue_line_text
            )

        checkpoint, checkpoint_category = None, None
        if "checkpoint" in found_keys:
            checkpoint_raw, checkpoint_line, checkpoint_line_text = found_keys["checkpoint"]
            checkpoint, checkpoint_category = _parse_checkpoint_field(
                checkpoint_raw, phase_number, checkpoint_line, checkpoint_line_text
            )

        if phase_number in seen_numbers:
            raise _PhasesMalformed(
                "phase number %d is used more than once" % phase_number,
                head_index + 1,
                lines[head_index],
            )
        if seen_numbers and phase_number != seen_numbers[-1] + 1:
            raise _PhasesMalformed(
                "phase numbers are not sequential: phase %d follows phase %d"
                % (phase_number, seen_numbers[-1]),
                head_index + 1,
                lines[head_index],
            )
        seen_numbers.append(phase_number)

        phases.append(
            {
                "number": phase_number,
                "title": title.strip(),
                "kind": kind_value,
                "ships": ships_value,
                "closes_dod": closes_dod,
                "deliverable": deliverable_value,
                "depends_on": depends_on,
                # Always present, `None` when the line is absent, so the dict's key set stays
                # stable across the pre- and post-contract grammars.
                "sub_issue": sub_issue,
                # Same always-present convention: `None` (absent — read as a highlight) or the
                # literal `"highlight"` / `"continue"` — a legacy `pause` reports `"highlight"` (#257),
                # and never the category, which rides its own key so every reader of this value
                # (prep_coordinator's `next_checkpoint` and board_feed's `phase_after`, whose `PHASE_AFTERS`
                # the board mod repeats) was unchanged by #219.
                "checkpoint": checkpoint,
                # `None` (no category: absent, `continue`, or a bare `highlight` or pre-#219 `pause`) or one of
                # `PHASE_CHECKPOINT_CATEGORIES`.
                "checkpoint_category": checkpoint_category,
            }
        )

    return phases


# ============================================================================================
# `## Review level` + planned paths — import-only readers for scripts/blast_radius.py (#97)
# ============================================================================================
#
# The plan's `## Review level` section (skills/planner/references/plan-schema.md "The `## Review
# level` section") carries one line per phase: `- phase <N> · <medium|high|xhigh> — <why>`. Never a
# decision: a line that does not parse, or a phase named twice, is a finding the resolver reads as
# `high` (stricter) and the planner fixes like `dod_coverage` — the safe value is known, so a decision
# code would be a contract change for nothing.

REVIEW_LEVELS = ("medium", "high", "xhigh")
_REVIEW_LEVEL_LINE_RE = re.compile(r"^-\s+phase\s+(\d+)\s+·\s+(medium|high|xhigh)\s+—\s+(\S.*)$")
_REVIEW_LEVEL_ITEM_RE = re.compile(r"^([-*+]|\d+[.)])\s")
_REVIEW_LEVEL_PHASE_RE = re.compile(r"\bphase\s+(\d+)\b", re.IGNORECASE)
# A whitespace-free backticked span — a literal path or a `dir/` prefix in a plan's file lists.
_PLANNED_SPAN_RE = re.compile(r"`([^`\s]+)`")
# A span carrying a glob metacharacter names nothing (operator decision 2026-10-25, "Literal paths
# only"): `*.py` or `*` would cover whole extensions or the tree and empty the out-of-plan record, and with it
# the resolver's `## Out-of-plan changes` and the evaluator's out-of-plan threads.
_PLANNED_GLOB_CHARS = "*?["
# A trailing `:<line>` / `:<line>-<line>` — the plan's `path:NN` citation form names the file itself.
_PLANNED_LINE_SUFFIX_RE = re.compile(r":\d+(?:-\d+)?$")


def parse_review_levels(plan_text):
    """The plan's `## Review level` lines → `{"present", "levels": {<int>: {"level", "why"}},
    "unparsed": [line], "duplicated": [<int>]}`. A list item that fails the grammar (a `low` or `max`
    level included) is `unparsed`, and a phase it names gets no level even beside a valid line; both lines of a phase named twice are dropped from `levels` and the
    phase is `duplicated`. Never raises."""
    lines = (plan_text or "").splitlines()
    section = _find_section(lines, r"Review level")
    result = {"present": section is not None, "levels": {}, "unparsed": [], "duplicated": []}
    if section is None:
        return result
    seen, spoiled = {}, set()
    for raw in _blank_fenced_lines(lines[section[0]:section[1]]):
        line = raw.strip()
        found = _REVIEW_LEVEL_LINE_RE.match(line)
        if found:
            seen.setdefault(int(found.group(1)), []).append(
                {"level": found.group(2), "why": found.group(3).strip()}
            )
        elif _REVIEW_LEVEL_ITEM_RE.match(line):
            result["unparsed"].append(line)
            named = _REVIEW_LEVEL_PHASE_RE.search(line)
            if named:
                # An unreadable line naming a phase spoils that phase's valid line too: the stricter
                # default, never the laxer of two lines the planner disagreed between.
                spoiled.add(int(named.group(1)))
    for number in sorted(seen):
        if len(seen[number]) > 1:
            result["duplicated"].append(number)
        elif number not in spoiled:
            result["levels"][number] = seen[number][0]
    return result


def planned_paths(plan_text, headings=("Changes", "Test plan")):
    """The whitespace-free backticked spans under the ``headings`` sections (`## Changes (file-level)` and
    `## Test plan` when not given), in order, de-duplicated, a trailing `:<line>[-<line>]` citation suffix
    dropped — the paths the plan names, matched by blast_radius.py and merge_route.py with the
    sensitive-path declaration's grammar (exact, or a `dir/` subtree). A span containing `*`, `?` or `[` is not a planned path. Never raises."""
    lines = (plan_text or "").splitlines()
    spans = []
    for heading in headings:
        section = _find_section(lines, heading)
        if section is None:
            continue
        for line in lines[section[0]:section[1]]:
            for span in _PLANNED_SPAN_RE.findall(line):
                span = _PLANNED_LINE_SUFFIX_RE.sub("", span)
                if span and span not in spans and not any(c in span for c in _PLANNED_GLOB_CHARS):
                    spans.append(span)
    return spans


def review_level_phases(phases):
    """The phases a `## Review level` section must cover: the `## Phases` numbers (`parse_phases`
    output), or `[1]` for a plan with none — one line for a single-phase plan."""
    return [phase["number"] for phase in phases] or [1]


def review_level_coverage(phases, levels):
    """`{present, missing, extra, unparsed, duplicated, unnamed_dependents}` for `parse_review_levels`'
    result against the plan's phases (`parse_phases` output), over `review_level_phases`.
    `unnamed_dependents` (#219) is one `{"phase": P, "dependents": [M, …]}` per phase P with a valid
    line whose `<why>` does not name every later phase M whose `depends-on` lists P directly — ascending
    by `phase`, each `dependents` list ascending. The blast-radius judgment reads a dependent the reason
    names as accounted for, so an unnamed one can raise the level and, where the pass counts a raise as a
    highlight trigger (`rigor.STEPS[...]["pause_signals"]`), turn a `continue` phase into a highlight; a transitive dependent is not checked, which errs toward a raise. Informational,
    like `size` — never a decision."""
    expected = review_level_phases(phases)
    named = set(levels["levels"]) | set(levels["duplicated"])
    return {
        "present": levels["present"],
        "missing": [number for number in expected if number not in named],
        "extra": sorted(number for number in named if number not in expected),
        "unparsed": list(levels["unparsed"]),
        "duplicated": list(levels["duplicated"]),
        "unnamed_dependents": _unnamed_dependents(phases, levels),
    }


# The phase numbers a `## Review level` `<why>` names (#219): `phase <M>`, or `phases <list>` — integers
# joined by `,` or `and` (an Oxford `, and` included), each item an integer or a range `<a>–<b>` /
# `<a>-<b>`. Case-insensitive, as `_REVIEW_LEVEL_PHASE_RE` is.
_WHY_PHASE_ITEM = r"\d+(?:\s*[–-]\s*\d+)?"
_WHY_PHASE_SEP = r"(?:\s*,\s*(?:and\s+)?|\s+and\s+)"
_WHY_PHASE_RE = re.compile(
    r"\bphase\s+(\d+)\b|\bphases\s+(%s(?:%s%s)*)\b" % (_WHY_PHASE_ITEM, _WHY_PHASE_SEP, _WHY_PHASE_ITEM),
    re.IGNORECASE,
)
_WHY_PHASE_SEP_RE = re.compile(_WHY_PHASE_SEP, re.IGNORECASE)
_WHY_PHASE_RANGE_RE = re.compile(r"^(\d+)\s*[–-]\s*(\d+)$")


def _phases_named_in(why, candidates):
    """The members of `candidates` (phase numbers) that `why` names by a `phase <M>` / `phases <list>`
    run. A range is tested by its bounds, never expanded, so a large or typo'd range costs nothing."""
    named = set()
    for match in _WHY_PHASE_RE.finditer(why or ""):
        if match.group(1) is not None:
            named.add(int(match.group(1)))
            continue
        for item in _WHY_PHASE_SEP_RE.split(match.group(2)):
            item = item.strip()
            span = _WHY_PHASE_RANGE_RE.match(item)
            if span:
                low, high = sorted((int(span.group(1)), int(span.group(2))))
                named.update(number for number in candidates if low <= number <= high)
            elif item.isdigit():
                named.add(int(item))
    return named & set(candidates)


def _unnamed_dependents(phases, levels):
    """`review_level_coverage`'s `unnamed_dependents`: per phase with a valid `## Review level` line,
    the later phases whose `depends-on` lists it directly and its `<why>` does not name."""
    found = []
    for number in sorted(levels["levels"]):
        dependents = sorted(
            phase["number"]
            for phase in phases
            if phase["number"] > number
            and isinstance(phase.get("depends_on"), list)
            and number in phase["depends_on"]
        )
        named = _phases_named_in(levels["levels"][number]["why"], dependents)
        unnamed = [dependent for dependent in dependents if dependent not in named]
        if unnamed:
            found.append({"phase": number, "dependents": unnamed})
    return found


# The plan-path check (#181): the spans `planned_paths` cannot read, reported so the planner rewrites
# them before the plan posts — the matcher stays literal (a looser one would widen "planned" for every
# reader). Informational, like `review_levels`: never a decision.
PLAN_PATH_REASONS = ("brace", "placeholder", "glob", "basename")
# Checked in this order, so a span holding several gets the first: brace, placeholder, glob.
_PLAN_PATH_GRAMMAR = (("brace", "{}"), ("placeholder", "<>"), ("glob", _PLANNED_GLOB_CHARS))
# A list item whose text opens with a backticked span — that span is the bullet's leading span.
_PLAN_PATH_LEADING_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+`")
_PLAN_PATH_SECTIONS = ((r"Changes", "changes"), (r"Test plan", "test-plan"))


def read_tracked_files(path):
    """The tracked-path listing at `path` (one repo-relative path per line, `git ls-files` output) →
    a list, or `None` when `path` is `None` or the file cannot be read. Lenient by design: an unreadable
    listing degrades the check to its grammar findings, never a usage error."""
    if path is None:
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return [line for line in fh.read().splitlines() if line]
    except (OSError, UnicodeDecodeError):
        return None


def plan_path_findings(plan_text, tracked_paths):
    """`{read, unreadable: [{span, section, reason, candidates}]}` — every whitespace-free backticked
    span under `## Changes (file-level)` and `## Test plan` (`section` `changes` | `test-plan`) that
    names no path literally, read as `planned_paths` reads (a trailing `:<line>` suffix dropped).

    - `brace` / `placeholder` / `glob`: a path-like span (it holds a `/`, or it is its bullet's leading
      span) holding `{`/`}`, `<`/`>`, or `*`/`?`/`[` — first match in that order. Restricting these to
      path-like spans keeps grammar examples such as `F<m>` quiet.
    - `basename`: a span with no `/` that is the basename of at least one tracked file and not itself
      a tracked path (a root-level file); `candidates` lists the tracked paths it names. A symbol span
      is reported only when it coincides with a tracked file's basename, which a symbol rarely does.

    A span with a `/` that names nothing tracked is a file the plan creates and is never reported.
    `tracked_paths` `None` → `read: false` and only the grammar findings. One finding per span per
    section. Never raises."""
    read = tracked_paths is not None
    tracked = set(tracked_paths or ())
    by_basename = {}
    for tracked_path in sorted(tracked):
        by_basename.setdefault(tracked_path.rsplit("/", 1)[-1], []).append(tracked_path)
    lines = (plan_text or "").splitlines()
    unreadable, seen = [], set()
    for heading, section_name in _PLAN_PATH_SECTIONS:
        section = _find_section(lines, heading)
        if section is None:
            continue
        for line in lines[section[0]:section[1]]:
            leading = bool(_PLAN_PATH_LEADING_RE.match(line))
            for index, span in enumerate(_PLANNED_SPAN_RE.findall(line)):
                span = _PLANNED_LINE_SUFFIX_RE.sub("", span)
                if not span or (span, section_name) in seen:
                    continue
                reason, candidates = None, []
                if "/" in span or (leading and index == 0):
                    reason = next(
                        (name for name, chars in _PLAN_PATH_GRAMMAR if any(c in span for c in chars)),
                        None,
                    )
                if reason is None and "/" not in span and span not in tracked and span in by_basename:
                    reason, candidates = "basename", list(by_basename[span])
                if reason is None:
                    continue
                seen.add((span, section_name))
                unreadable.append(
                    {"span": span, "section": section_name, "reason": reason, "candidates": candidates}
                )
    return {"read": read, "unreadable": unreadable}


def run_phases(args):
    body_text = _read_text_or_die(args.body_file)
    try:
        phases = parse_phases(body_text)
    except _PhasesMalformed as exc:
        decision = needs_decision(
            PHASES_MALFORMED,
            summary=exc.reason,
            context={
                "body_file": args.body_file,
                "line_number": exc.line_number,
                "raw_line": exc.raw_line,
            },
            options=[
                "fix the '## Phases' section by hand to match the structured-key grammar in "
                "skills/planner/references/plan-schema.md, then re-run"
            ],
        )
        emit_needs_decision(decision)
        sys.exit(EXIT_OK)

    payload = {
        "phases": phases,
        "size": body_size(body_text),
        "review_levels": review_level_coverage(phases, parse_review_levels(body_text)),
        "plan_paths": plan_path_findings(body_text, read_tracked_files(args.files)),
    }
    if args.issue_body is not None:
        payload["dod_coverage"] = dod_coverage(
            phases, dod_summary(_read_text_or_die(args.issue_body))
        )
    emit_ok(payload=payload)
    sys.exit(EXIT_OK)


# ============================================================================================
# `## Phase tracker` parsing (PR body) — import-only, NO subcommand and NO decision code
# ============================================================================================
#
# The tracker is a *rendering the resolver rebuilds* on every push, not a contract another skill
# authors: the plan's `## Phases` owns which rows exist, the tracker owns which are ticked. So an
# unparseable row is a row to rewrite, never a run to fail — there is deliberately no
# `PHASES_MALFORMED` analogue here and no CLI subcommand (nothing in a prompt invokes it; both
# consumers are preps). Do not "unify" this with `parse_phases`: the asymmetry is the design.
#
# Two preps need it — `prep_planner` (revise mode: what shipped, for SOFT/HARD classification) and
# `prep_resolver` (continue mode: the row set to reconcile against the plan) — which is why it lives
# here rather than in either one.

# `## Phase tracker` bullet grammar (docs/specs/examples/phase-tracker.md, the frozen worked
# instance): `- [x] Phase N — <title> (commit <sha>)` / `- [ ] Phase N — <title>` (unshipped) /
# `- [x] Phase N — <title> (operator action <ISO-date>)` for an operator/decision-only tick. `\d+`
# only, matching `_PHASE_HEAD_RE`'s integer-only phase labels — a `Phase 5c` row does not parse, by
# construction.
#
# The trailing annotation is stripped from `title` and captured separately, and the alternation is
# restricted to the CLOSED set (`commit …` / `operator …`) on purpose: a greedy "any parenthetical"
# rule would eat a title that legitimately ends in one ("the flag (behind a feature gate)"), while
# not stripping at all leaves an operator row's date inside `title` — where it compares unequal to
# the plan's title on every single run and reads as drift that is not there.
# The separator is what distinguishes the two row kinds, so it is matched precisely: an em dash (with
# optional spaces) or a SPACED hyphen introduces a main row's title, while a bare hyphen bound tight to
# a word makes a sub-row label.
_PHASE_TRACKER_ANNOTATION = (
    r"(?:\s*\((?:commit\s+([0-9a-f]{7,40})|(operator[^()]*))\))?$"
)
_PHASE_TRACKER_ROW_RE = re.compile(
    r"^-\s*\[( |x|X)\]\s*Phase\s+(\d+)(?:\s*—\s*|\s+-\s+)(.+?)" + _PHASE_TRACKER_ANNOTATION
)

# `- [x] Phase <N>-<label> (…)` — a **sub-row**, bound to phase `<N>` rather than being a second row
# *of* it (`skills/resolver/references/dod-projection-rule.md` Example C:
# `- [x] Phase 2-measurement (operator phase 2, applied 2026-06-04)`, alonga `Phase 2 — harness` row of
# its own). `Phase 2-measurement` means "the measurement sub-phase attached to phase 2", NOT "phase 2,
# titled measurement" — reading it as the latter makes one plan phase look like two competing tracker
# rows, which is a tick state nothing can reconcile. The plan's `## Phases` has no counterpart for the
# label (integers only — `plan-schema.md`, "Phase numbering"), so a sub-row is carried through
# reconciliation untouched rather than matched against a phase title.
_PHASE_TRACKER_SUBROW_RE = re.compile(
    r"^-\s*\[( |x|X)\]\s*Phase\s+(\d+)-(\S[^(]*?)" + _PHASE_TRACKER_ANNOTATION
)

# A line that *presents* as a checklist row. Used to tell "this row did not parse" (evidence that the
# tracker's tick state is unknown) from "this line is prose inside the section" (harmless).
_PHASE_TRACKER_ROWLIKE_RE = re.compile(r"^-\s*\[")


def scan_phase_tracker(pr_body_text):
    """Scan a PR body's `## Phase tracker` section. Returns
    `{"present", "rows", "unparsed"}`:

      - `present` — the **section exists**, independent of whether any row parsed. A caller must not
        infer this from `rows`: a section whose rows are all malformed (a `Phase 5c` row from a
        pre-#47 plan, a hand-edit) yields rows `[]` while the section, and its unknown tick state,
        very much exist.
      - `rows` — `{"checked", "phase", "title", "sub_label", "commit_sha", "annotation"}` dicts in
        source order. `sub_label` is `None` on a main row and the label on a `Phase <N>-<label>`
        sub-row, which is bound to phase `<N>` rather than being a second row of it.
        `commit_sha` is set only for the `(commit <sha>)` form; `annotation` carries an
        `operator …` annotation verbatim so a rebuild can preserve it (it is the only record that an
        operator phase landed — `skills/resolver/references/dod-projection-rule.md`).
      - `unparsed` — row-LIKE lines that did not parse, verbatim. Non-empty means the tick state
        cannot be trusted; prose lines in the section are not collected.

    Never raises: the tracker is a rendering the resolver rebuilds, so a bad row is a row to rewrite.
    """
    lines = (pr_body_text or "").splitlines()
    found = _find_section(lines, r"Phase tracker")
    if found is None:
        return {"present": False, "rows": [], "unparsed": []}
    start, end = found

    rows, unparsed = [], []
    for raw_line in lines[start:end]:
        stripped = raw_line.strip()
        if not stripped:
            continue
        match = _PHASE_TRACKER_ROW_RE.match(stripped)
        sub_match = None if match else _PHASE_TRACKER_SUBROW_RE.match(stripped)
        if match or sub_match:
            hit = match or sub_match
            rows.append(
                {
                    "checked": hit.group(1) in ("x", "X"),
                    "phase": int(hit.group(2)),
                    "title": hit.group(3).strip(),
                    # None on a main row; the label on a sub-row bound to `phase`.
                    "sub_label": None if match else hit.group(3).strip(),
                    "commit_sha": hit.group(4),
                    "annotation": hit.group(5),
                }
            )
        elif _PHASE_TRACKER_ROWLIKE_RE.match(stripped):
            unparsed.append(stripped)
    return {"present": True, "rows": rows, "unparsed": unparsed}


def parse_phase_tracker(pr_body_text):
    """The rows alone — `prep_planner`'s revise-mode view, which needs what shipped and nothing
    about section presence. `scan_phase_tracker` is the full surface.
    """
    return scan_phase_tracker(pr_body_text)["rows"]


def normalize_tracker_title(title):
    """Fold a tracker row / plan phase title for comparison: whitespace-collapsed and case-folded.
    A retitle that is only a re-wrap or a capitalization change is not drift, so the tracker diff
    must not report it — see `prep_resolver.build_tracker_diff`.
    """
    return " ".join((title or "").split()).casefold()


# ============================================================================================
# `## Polish` ledger parsing (PR body) — import-only, NO subcommand and NO decision code
# ============================================================================================
#
# The ledger (skills/_shared/polish-ledger.md) is, like the phase tracker, a rendering the pipeline
# itself rebuilds: the resolver appends `open` / `applied` entries at each phase's push and the
# evaluator rewrites dispositions. An unparseable line is a line to rewrite, never a run to fail —
# so this follows `scan_phase_tracker`'s shape (never raises, `unparsed` collects row-like lines)
# rather than `parse_oq_links`'s decision-raising one. Three preps read it: `prep_resolver`
# (continue mode — evaluator-directed `apply` items and the revision-run reasons), `prep_evaluator`
# (the adjudication input) and `prep_planner` (revise mode — the `apply` items a re-plan absorbs).
# The resolver and evaluator preps also set `dispositions_trusted` beside the scan (#144): whether the
# recorded dispositions are the operator's answers, from who could have written the body.

# The closed disposition set (polish-ledger.md "Dispositions"). `applied` is the only form that
# carries a parenthetical, `(commit <sha>)`, the resolver's record of the fix.
# `unasked` (#198): recorded at a rigor level that asks no `Polish` card, never put to the operator.
POLISH_DISPOSITIONS = frozenset({"open", "apply", "file", "drop", "applied", "unasked"})

# `- P<phase>.<seq> · <disposition> — <item> — <anchor> [— <note>]`. The middle dot and the em
# dashes are the field separators; `<item>` must not itself contain ` — ` (the contract says so), so
# a split on that separator is exact. `<disposition>` is matched as a word and validated against
# the closed set afterwards, so an off-vocabulary word lands in `unparsed` rather than silently
# widening the set.
_POLISH_ROW_RE = re.compile(
    r"^-\s*P(\d+)\.(\d+)\s*·\s*([a-z]+)(?:\s*\(commit\s+([0-9a-f]{7,40})\))?\s*—\s*(.+)$"
)
_POLISH_ROWLIKE_RE = re.compile(r"^-\s*P\d")
_POLISH_FIELD_SEP = " — "


def scan_polish(pr_body_text):
    """Scan a PR body's `## Polish` ledger. Returns `{"present", "entries", "unparsed"}`:

      - `present` — the section exists (independent of whether any entry parsed).
      - `entries` — `{"id", "phase", "seq", "disposition", "commit_sha", "item", "anchor", "note"}`
        dicts in source order. `id` is `P<phase>.<seq>`, the stable handle both skills cite.
        `commit_sha` is set only on `applied (commit <sha>)`; `note` is `None` when absent.
      - `unparsed` — ledger-like lines (`- P<digit>…`) that did not parse, verbatim: a missing
        anchor field, an off-vocabulary disposition, a `(commit …)` on anything but `applied`.

    A ledger's text says nothing about who wrote it, so whether its dispositions count
    (`dispositions_trusted`, #144) is each prep's fact: a present ledger's scan carries no such key
    until the prep sets it, and the no-ledger return (`absent_polish()`) carries the fail-closed default
    `False`.

    Never raises.
    """
    lines = (pr_body_text or "").splitlines()
    found = _find_section(lines, r"Polish")
    if found is None:
        return absent_polish()
    start, end = found

    entries, unparsed = [], []
    for raw_line in lines[start:end]:
        stripped = raw_line.strip()
        if not stripped:
            continue
        match = _POLISH_ROW_RE.match(stripped)
        fields = match.group(5).split(_POLISH_FIELD_SEP) if match else []
        disposition = match.group(3) if match else None
        commit_sha = match.group(4) if match else None
        valid = (
            match is not None
            and disposition in POLISH_DISPOSITIONS
            and (commit_sha is None or disposition == "applied")
            and len(fields) >= 2
            and all(part.strip() for part in fields[:2])
        )
        if valid:
            note = _POLISH_FIELD_SEP.join(fields[2:]).strip() or None
            entries.append(
                {
                    "id": "P%s.%s" % (match.group(1), match.group(2)),
                    "phase": int(match.group(1)),
                    "seq": int(match.group(2)),
                    "disposition": disposition,
                    "commit_sha": commit_sha,
                    "item": fields[0].strip(),
                    "anchor": fields[1].strip(),
                    "note": note,
                }
            )
        elif _POLISH_ROWLIKE_RE.match(stripped):
            unparsed.append(stripped)
    return {"present": True, "entries": entries, "unparsed": unparsed}


def absent_polish():
    """The polish fact when there is no PR body to scan. A factory (fresh dicts per call) for the
    same aliasing reason as `prep_resolver._absent_tracker`."""
    return {
        "present": False,
        "entries": [],
        "unparsed": [],
        # Whether a recorded disposition is the operator's answer (#144). Set by the resolver and
        # evaluator preps from who could have written the body; `scan_polish` carries it only through
        # this default (its no-ledger return), never on a present ledger. Absent, it fails closed.
        "dispositions_trusted": False,
    }


# ============================================================================================
# `## Security review` record (PR body) — import-only scanner, NO decision code; plus the
# `security-coverage` subcommand (an always-`ok` post-staging check)
# ============================================================================================
#
# skills/_shared/security-review.md: the security pass's record, one `Reviewed:` line (the full HEAD
# SHA the latest pass was dispatched at) plus one line per finding. Like the polish ledger it is a
# rendering the resolver and evaluator rewrite, so it never raises: a `SEC-`-led line that does not
# parse lands in `unparsed`. Read by `prep_evaluator` (the S4.5 gate and its `covers_head` skip),
# `prep_resolver` (finalisation's security pass) and `review_report` (the per-repo tally).
#
# A consuming repo's own PR template can carry a section under the same heading (a checklist headed
# `## Security review (…)`, say), and its agents can draft that section from the pipeline's record (#151).
# So the record is identified by the pipeline's own marker: a heading exactly `## Security review`
# whose first non-blank body line is `SECURITY_RECORD_MARKER` (`_security_section_is_marked`). The first
# marked section is the record, wherever it sits. Only with no marked section does the legacy fallback run
# (records written before #151): the first exact-heading section holding a line in the pipeline's own
# grammar (`_security_section_is_record`). A parenthetical heading is never the record in either tier.
# Every other such heading is the repo's and is reported in `other_sections`, never read or rewritten.
# `_find_section` and `_security_sections` are deliberately not narrowed for this: their parenthetical
# tolerance is what `planned_paths` and the `other_sections` enumeration rely on.

# The closed disposition set (security-review.md "Dispositions"). `fixed` always carries
# `(commit <sha>)`; `dismissed` is the operator's answer, so its note must lead `operator:`.
SECURITY_DISPOSITIONS = ("open", "fixed", "dismissed")

# The record's identity (#151): the first non-blank line under a heading exactly `## Security review`.
# The writers (security-review.md step 6) put it on every record they write, and insert it when they
# rewrite an unmarked (legacy) one.
SECURITY_RECORD_MARKER = "<!-- security-review:v1 -->"
_SECURITY_EXACT_HEADING = "## Security review"

# `- SEC-<n> · <disposition> — <claim> — <anchor> [— <note>]`, split on ` — ` as `## Polish` is.
_SECURITY_ROW_RE = re.compile(
    r"^-\s*SEC-(\d+)\s*·\s*([a-z]+)(?:\s*\(commit\s+([0-9a-f]{7,40})\))?\s*—\s*(.+)$"
)
_SECURITY_ROWLIKE_RE = re.compile(r"^(?:[-*+]|\d+[.)])?\s*SEC-", re.IGNORECASE)
_SECURITY_REVIEWED_RE = re.compile(r"^-\s*Reviewed:(.*)$")
_SECURITY_FIELD_SEP = " — "
# A thread-cited dismissal (#145, skills/_shared/review-threads.md §9): the note ends ` · thread: <url>`.
# The reason may itself carry ` · ` (`review_threads.reason_line` keeps it), so the LAST such field is
# the citation.
_SECURITY_THREAD_SEP = " · thread: "
_SECURITY_THREAD_URL_RE = re.compile(r"https://\S+")
# A full 40-hex commit SHA, matched with `.fullmatch`; the one rule for parse and prep_resolver.
FULL_SHA_RE = re.compile(r"[0-9a-f]{40}")
# `<sha> · into <branch>` (#290): the branch is absent on a record written before it was recorded. No branch name holds an
# ASCII space or a control character.
_SECURITY_REVIEWED_VALUE_RE = re.compile(r"([0-9a-f]{40})(?: · into ([^\x00-\x20\x7f]+))?")


def _security_section_is_record(section_lines):
    """The legacy fallback's test (#151): whether an unmarked section holds a line in the pipeline's own
    grammar — a `- Reviewed:` line whose value is exactly 40 lowercase hex (and its branch), or a `SEC-` row
    `_SECURITY_ROW_RE` matches with a disposition in `SECURITY_DISPOSITIONS`. Every record step 6 ever
    wrote passes; a person's `- Reviewed: <name>` line or an off-grammar `SEC-` line does not. Used only
    through `scan_security`, whose choice `review_report`'s tally reads, so the two can never drift."""
    for line in section_lines:
        stripped = line.strip()
        reviewed = _SECURITY_REVIEWED_RE.match(stripped)
        if reviewed and _SECURITY_REVIEWED_VALUE_RE.fullmatch(reviewed.group(1).strip()):
            return True
        row = _SECURITY_ROW_RE.match(stripped)
        if row and row.group(2) in SECURITY_DISPOSITIONS:
            return True
    return False


def _security_heading_is_exact(line):
    """Whether a heading line is exactly `## Security review` once stripped: no parenthetical, no other
    case. Only such a heading can hold the record (#151)."""
    return line.strip() == _SECURITY_EXACT_HEADING


def _security_section_is_marked(heading_line, body_lines):
    """Whether a section is the pipeline's marked record (#151): its heading is exact and its first
    non-blank body line, stripped, is `SECURITY_RECORD_MARKER`. A marker anywhere else marks nothing."""
    if not _security_heading_is_exact(heading_line):
        return False
    first = next((line.strip() for line in body_lines if line.strip()), None)
    return first == SECURITY_RECORD_MARKER


def _security_sections(lines):
    """Every `## Security review` section, as `(heading_index, body_lines)` in source order: the same
    tolerant heading `_find_section` matches (case-insensitive, an optional trailing parenthetical),
    each section running to the next `##` heading or EOF. Fence-blind, as `_find_section` and every
    other section reader are."""
    heading_re = re.compile(r"^##\s+Security review\s*(?:\(.*\))?\s*$", re.IGNORECASE)
    next_heading_re = re.compile(r"^##(?!#)")
    sections = []
    for i, line in enumerate(lines):
        if not heading_re.match(line):
            continue
        end = len(lines)
        for j in range(i + 1, len(lines)):
            if next_heading_re.match(lines[j]):
                end = j
                break
        sections.append((i, lines[i + 1:end]))
    return sections


def scan_security(pr_body_text):
    """Scan a PR body's `## Security review` record. Returns
    `{"present", "reviewed_sha", "reviewed_base", "entries", "unparsed", "record", "other_sections"}` for a
    present record; with no record, `absent_security()`, which adds `dismissals_trusted: False`:

      - `present` — the record exists (#151): the first section headed exactly `## Security review`
        whose first non-blank body line is `SECURITY_RECORD_MARKER` (`_security_section_is_marked`),
        whatever else it holds; else, with no marked section, the first exact-heading section holding a
        line in the pipeline's grammar (`_security_section_is_record`, the legacy fallback). A section
        under a parenthetical heading is never the record.
      - `record` — `{"heading", "line", "basis"}` (the verbatim heading line, its 1-based line number,
        and which tier answered: `"marker"` or `"heading"`) for the record, `None` exactly when
        `present` is false. The writer rewrites only this section, inserting the marker when `basis` is
        `"heading"`.
      - `other_sections` — `[{"heading", "line"}]`, every other section under the tolerant heading, in
        source order: a consuming repo's own section (a template checklist, a drafted copy), or a second
        marked or record-shaped section, which only a hand edit or a verbatim copy makes. Never read and
        never rewritten.
      - `reviewed_sha` — the last `Reviewed:` value when it is exactly 40 lowercase hex characters,
        else `None` (a short or malformed SHA never claims a head was reviewed).
      - `reviewed_base` — the branch that line says the PR was into, so whose diff the pass read (#290), or `None`: no
        reader may take a pass over one branch's diff for a review of another's (SEC-2 on PR #299).
      - `entries` — `{"id", "seq", "disposition", "commit_sha", "claim", "anchor", "note", "reason",
        "thread_url"}` dicts in source order. `commit_sha` is set only on `fixed`; `note` is `None` when
        absent. On a `dismissed` entry, `reason` is the operator's reason (after `operator: `, before any
        citation) and `thread_url` the review thread a trailing ` · thread: <url>` cites (#145); both are
        `None` elsewhere, and `thread_url` is `None` on a dismissal that cites no thread.
      - `unparsed` — finding lines led by `SEC-` (any case, any or no bullet) that did not parse,
        verbatim: an off-vocabulary disposition, a missing anchor, a `fixed` without `(commit …)` or a
        `(commit …)` on anything else, a `dismissed` whose note does not lead `operator:` — and every
        line after the first that carries an already-used id, so a `dismissed` or `fixed` duplicate
        never shadows an `open` one for a reader that keys entries by id.

    A record's text says nothing about who wrote it, so whether its `dismissed` entries count
    (`dismissals_trusted`, #139) is each prep's fact: a present record's scan carries no such key until
    the prep sets it, and the no-record return (`absent_security()`) carries the fail-closed default
    `False`.

    Never raises.
    """
    lines = (pr_body_text or "").splitlines()
    sections = _security_sections(lines)
    # Tier 1: the first marked section, wherever it sits. Tier 2, only with none marked: the first
    # exact-heading section in the pipeline's grammar.
    chosen, basis = None, None
    for index, (heading_index, body_lines) in enumerate(sections):
        if _security_section_is_marked(lines[heading_index], body_lines):
            chosen, basis = index, "marker"
            break
    if chosen is None:
        for index, (heading_index, body_lines) in enumerate(sections):
            if _security_heading_is_exact(lines[heading_index]) and _security_section_is_record(body_lines):
                chosen, basis = index, "heading"
                break
    record, record_lines, other_sections = None, [], []
    for index, (heading_index, body_lines) in enumerate(sections):
        located = {"heading": lines[heading_index], "line": heading_index + 1}
        if index == chosen:
            record, record_lines = dict(located, basis=basis), body_lines
        else:
            other_sections.append(located)
    if record is None:
        absent = absent_security()
        absent["other_sections"] = other_sections
        return absent

    reviewed_sha, reviewed_base, entries, unparsed, seen_ids = None, None, [], [], set()
    for raw_line in record_lines:
        stripped = raw_line.strip()
        if not stripped:
            continue
        reviewed = _SECURITY_REVIEWED_RE.match(stripped)
        if reviewed:
            # The last `Reviewed:` line wins, and a malformed one resets it: a stale valid SHA left
            # above a hand-edited line must never claim the head was reviewed. It never goes to
            # `unparsed`, which holds findings (an unparsed line counts as an open one): a bad SHA
            # only costs the evaluator's skip, so the pass reruns and rewrites it.
            value = _SECURITY_REVIEWED_VALUE_RE.fullmatch(reviewed.group(1).strip())
            reviewed_sha, reviewed_base = value.groups() if value else (None, None)
            continue
        match = _SECURITY_ROW_RE.match(stripped)
        fields = match.group(4).split(_SECURITY_FIELD_SEP) if match else []
        disposition = match.group(2) if match else None
        commit_sha = match.group(3) if match else None
        note = _SECURITY_FIELD_SEP.join(fields[2:]).strip() or None
        valid = (
            match is not None
            and disposition in SECURITY_DISPOSITIONS
            and (commit_sha is not None) == (disposition == "fixed")
            and len(fields) >= 2
            and all(part.strip() for part in fields[:2])
            and (disposition != "dismissed" or (note or "").startswith("operator:"))
        )
        if valid and int(match.group(1)) in seen_ids:
            unparsed.append(stripped)
        elif valid:
            seen_ids.add(int(match.group(1)))
            reason, thread_url = _dismissal_reason(note) if disposition == "dismissed" else (None, None)
            entries.append(
                {
                    "id": "SEC-%s" % match.group(1),
                    "seq": int(match.group(1)),
                    "disposition": disposition,
                    "commit_sha": commit_sha,
                    "claim": fields[0].strip(),
                    "anchor": fields[1].strip(),
                    "note": note,
                    "reason": reason,
                    "thread_url": thread_url,
                }
            )
        elif _SECURITY_ROWLIKE_RE.match(stripped):
            unparsed.append(stripped)
    return {
        "present": True,
        "reviewed_sha": reviewed_sha,
        "reviewed_base": reviewed_base,
        "entries": entries,
        "unparsed": unparsed,
        "record": record,
        "other_sections": other_sections,
    }


def _dismissal_reason(note):
    """``(reason, thread_url)`` of a `dismissed` note (`operator: <reason>[ · thread: <url>]`): the last
    ` · thread: ` field is the citation when it is one URL, else the whole tail is the reason."""
    tail = (note or "")[len("operator:"):].strip()
    head, sep, cited = tail.rpartition(_SECURITY_THREAD_SEP)
    if sep and _SECURITY_THREAD_URL_RE.fullmatch(cited.strip()):
        return head.strip(), cited.strip()
    return tail, None


def absent_security():
    """The security fact when there is no PR body, or no record, to scan. A factory (fresh dicts per
    call), as `absent_polish` is."""
    return {
        "present": False,
        "reviewed_sha": None,
        "reviewed_base": None,
        "entries": [],
        "unparsed": [],
        "record": None,
        "other_sections": [],
        # Whether a `dismissed` entry is the operator's recorded answer (#139). Set by each prep from
        # who could have written the body; `scan_security` carries it only through this default (its
        # no-record return), never on a present record. Absent, it fails closed.
        "dismissals_trusted": False,
    }


# The `## Out-of-plan changes` section (#145, skills/_shared/review-threads.md §8): one
# `` - `<path>` — <reason> `` line per file `blast_radius.py` reported as out of plan, written by the
# resolver at S5.2 and kept across phases, keyed by path. The path sits inside one backtick span, so a
# path holding ` — ` still splits exactly; the reason is everything after the first separator past it.
_OUT_OF_PLAN_ROW_RE = re.compile(r"^-\s*`([^`]+)`\s+—\s+(\S.*)$")
# Any bullet in the section is a row: one that does not parse is reported, never silently skipped, since
# S5.2 rewrites the section from what this returns.
_OUT_OF_PLAN_ROWLIKE_RE = re.compile(r"^[-*+]\s")


def scan_out_of_plan(pr_body_text):
    """Scan a PR body's `## Out-of-plan changes` section. Returns `{"present", "entries", "unparsed"}`:

      - `present` — the section exists (independent of whether any line parsed).
      - `entries` — `{"path", "reason"}` dicts in source order, one per path: the section is keyed by
        path, so a second line for a path already read is not an entry.
      - `unparsed` — bullet lines that did not parse, verbatim: a path not in backticks, a missing
        reason or separator, an empty path, or a repeated path.

    The resolver keeps these lines across phases (spine S5.2); the evaluator quotes a file's reason in
    its thread when the PR's author is trusted. Never raises.
    """
    lines = (pr_body_text or "").splitlines()
    found = _find_section(lines, r"Out-of-plan\s+changes")
    if found is None:
        return absent_out_of_plan()
    start, end = found

    entries, unparsed, seen = [], [], set()
    for raw_line in lines[start:end]:
        stripped = raw_line.strip()
        if not stripped:
            continue
        match = _OUT_OF_PLAN_ROW_RE.match(stripped)
        path = match.group(1).strip() if match else ""
        if match and path and path not in seen:
            seen.add(path)
            entries.append({"path": path, "reason": match.group(2).strip()})
        elif _OUT_OF_PLAN_ROWLIKE_RE.match(stripped):
            unparsed.append(stripped)
    return {"present": True, "entries": entries, "unparsed": unparsed}


def absent_out_of_plan():
    """The out-of-plan fact when there is no PR body, or no section, to scan. A factory (fresh dicts
    per call), as `absent_polish` is."""
    return {"present": False, "entries": [], "unparsed": []}


# The resolver's `## Decided deviations` PR-body section (#181, skills/_shared/review-threads.md §12): one
# `` - `<path>` — <deviation> — operator: <the card answer> `` line per plan deviation the operator decided on
# a card, so the evaluator posts no plan-deviation thread asking a question already answered. The path is
# the backticked span before the first ` — `; the answer is the text after the LAST ` — operator: `, so a
# deviation that itself holds ` — ` still splits once.
# The same head as an `## Out-of-plan changes` row, so the two section grammars cannot drift apart.
_DECIDED_DEVIATION_HEAD_RE = _OUT_OF_PLAN_ROW_RE
_DECIDED_DEVIATION_ANSWER_SEP = " — operator: "


def scan_decided_deviations(pr_body_text):
    """Scan a PR body's `## Decided deviations` section. Returns `{"present", "entries", "unparsed"}`:

      - `present` — the section exists (independent of whether any line parsed).
      - `entries` — `{"path", "deviation", "answer"}` dicts in source order, keyed by path plus deviation
        text, as `## Out-of-plan changes` is keyed by path: a repeat of a key already read is not an entry.
      - `unparsed` — bullet lines that did not parse, verbatim: no backticked path, no ` — ` after it, no
        ` — operator: ` answer, an empty deviation or answer, or a repeated key.

    Whether an entry counts is the evaluator's trust read, not this scanner's. Never raises."""
    lines = (pr_body_text or "").splitlines()
    found = _find_section(lines, r"Decided\s+deviations")
    if found is None:
        return absent_decided_deviations()
    start, end = found
    entries, unparsed, seen = [], [], set()
    for raw_line in lines[start:end]:
        stripped = raw_line.strip()
        if not stripped:
            continue
        match = _DECIDED_DEVIATION_HEAD_RE.match(stripped)
        entry = None
        if match and match.group(1).strip():
            rest = match.group(2)
            deviation, sep, answer = rest.rpartition(_DECIDED_DEVIATION_ANSWER_SEP)
            if sep and deviation.strip() and answer.strip():
                entry = {"path": match.group(1).strip(), "deviation": deviation.strip(),
                         "answer": answer.strip()}
        if entry is not None and (entry["path"], entry["deviation"]) not in seen:
            seen.add((entry["path"], entry["deviation"]))
            entries.append(entry)
        elif _OUT_OF_PLAN_ROWLIKE_RE.match(stripped):
            unparsed.append(stripped)
    return {"present": True, "entries": entries, "unparsed": unparsed}


def absent_decided_deviations():
    """The decided-deviations fact when there is no PR body, or no section, to scan. A factory (fresh
    dicts per call), as `absent_out_of_plan` is."""
    return {"present": False, "entries": [], "unparsed": []}


# The blast-radius judgment's verdict (#128, skills/resolver/references/blast-radius-judgment-prompt.md):
# a `## Judgment` section holding one `verdict: raise|hold` line, then for `raise` one or more
# `- <dimension> · <path>:<line> — <evidence>` lines — or the single line `code: AMBIGUOUS`. The model
# judges; `blast_radius.build_assess` combines, so the model never decides how a verdict moves the level.
# Import-only, never raising, no decision code: a verdict this cannot read is `None`, which the combiner
# counts as a raise (the stricter outcome).
BLAST_JUDGMENT_VERDICTS = ("raise", "hold")
BLAST_JUDGMENT_DIMENSIONS = ("dependents", "contract", "seam", "security", "data", "money")

_BLAST_JUDGMENT_HEADING_RE = re.compile(r"^##\s+Judgment\s*$", re.IGNORECASE)
_BLAST_JUDGMENT_VERDICT_RE = re.compile(r"^verdict:\s*(.*?)\s*$", re.IGNORECASE)
_BLAST_JUDGMENT_CODE_RE = re.compile(r"^code:\s*AMBIGUOUS\b", re.IGNORECASE)
# The site is a workspace `path:line` (or `path:line-line`); a bare path names no site.
_BLAST_JUDGMENT_SIGNAL_RE = re.compile(r"^-\s*([A-Za-z]+)\s*·\s*([^\s:]+:\d+(?:-\d+)?)\s*—\s*(\S.*)$")
_BLAST_JUDGMENT_ITEM_RE = re.compile(r"^[-*+]\s")


def scan_blast_judgment(text):
    """Scan the blast-radius judgment's verdict. Returns `{"verdict", "signals", "unparsed"}`:

      - `verdict` — `"raise"` or `"hold"` when the `## Judgment` section carries exactly one valid
        `verdict:` value; `None` when the section is absent, carries a `code: AMBIGUOUS` line,
        has no verdict line, an off-vocabulary one, or two that disagree.
      - `signals` — `{"dimension", "site", "evidence"}` dicts in source order, one per
        `- <dimension> · <path>:<line> — <evidence>` line whose dimension, in any case, is in
        `BLAST_JUDGMENT_DIMENSIONS` (stored lowercase).
      - `unparsed` — verbatim lines that did not parse: a bullet that is not a valid signal (an unknown
        dimension, a site with no line, no evidence), an off-vocabulary or conflicting verdict line, and,
        for a `raise` with no valid signal, its verdict line (the verdict still reads as `raise`).

    Lines outside the section are ignored, as is prose inside it. Never raises.
    """
    lines = (text or "").splitlines()
    start = next((i for i, line in enumerate(lines) if _BLAST_JUDGMENT_HEADING_RE.match(line.strip())), None)
    if start is None:
        return {"verdict": None, "signals": [], "unparsed": []}
    end = next((j for j in range(start + 1, len(lines)) if re.match(r"^##(?!#)", lines[j])), len(lines))
    verdicts, verdict_lines, signals, unparsed, coded = [], [], [], [], False
    for raw_line in lines[start + 1:end]:
        stripped = raw_line.strip()
        if _BLAST_JUDGMENT_CODE_RE.match(stripped):
            coded = True
            continue
        verdict = _BLAST_JUDGMENT_VERDICT_RE.match(stripped)
        if verdict:
            value = verdict.group(1).lower()
            if value in BLAST_JUDGMENT_VERDICTS:
                verdicts.append(value)
                verdict_lines.append(stripped)
            else:
                unparsed.append(stripped)
            continue
        signal = _BLAST_JUDGMENT_SIGNAL_RE.match(stripped)
        if signal and signal.group(1).lower() in BLAST_JUDGMENT_DIMENSIONS:
            signals.append(
                {"dimension": signal.group(1).lower(), "site": signal.group(2), "evidence": signal.group(3).strip()}
            )
        elif _BLAST_JUDGMENT_ITEM_RE.match(stripped):
            unparsed.append(stripped)
    if coded or len(set(verdicts)) != 1:
        if len(set(verdicts)) > 1:
            unparsed.extend(verdict_lines)
        return {"verdict": None, "signals": signals, "unparsed": unparsed}
    verdict = verdicts[0]
    if verdict == "raise" and not signals:
        unparsed.append(verdict_lines[0])
    return {"verdict": verdict, "signals": signals, "unparsed": unparsed}


# The out-of-plan triage's verdict (#163, skills/evaluator/references/out-of-plan-triage-prompt.md): a
# `## Triage` section holding one `- routine · <path> — <kind>: <evidence>` or `- consequential · <path> —
# <evidence>` line per file (the leading `- ` optional), or the single line `code: AMBIGUOUS`. The model
# classifies; `review_threads.py flags` decides what a class does, so the model never builds the batch.
# Import-only, never raising, no decision code: a line it cannot read leaves its file `consequential` (the
# file keeps its own thread), and an ambiguous or absent verdict batches nothing.
OUT_OF_PLAN_TRIAGE_CLASSES = ("routine", "consequential")
OUT_OF_PLAN_ROUTINE_KINDS = ("test", "fixture", "fallout")

_TRIAGE_HEADING_RE = re.compile(r"^##\s+Triage\s*$", re.IGNORECASE)
_TRIAGE_CODE_RE = re.compile(r"^code:\s*AMBIGUOUS\b", re.IGNORECASE)
_TRIAGE_LINE_RE = re.compile(r"^(?:-\s*)?([A-Za-z]+)\s+·\s+(.+?)\s+—\s+(\S.*)$")
_TRIAGE_KIND_RE = re.compile(r"^([A-Za-z]+):\s*(.*)$")
# A consequential test or fixture names its subject first (#181): ``subject `<path>`; <evidence>``.
_TRIAGE_SUBJECT_RE = re.compile(r"^subject\s+`([^`]+)`\s*;\s*(\S.*)$")


def scan_out_of_plan_triage(text):
    """Scan the out-of-plan triage's verdict. Returns `{"present", "ambiguous", "verdicts", "unparsed"}`:

      - `present` — the `## Triage` section exists.
      - `ambiguous` — it carries a `code: AMBIGUOUS` line; the caller then batches nothing.
      - `verdicts` — `{path: {"class", "kind", "evidence", "subject"}}`, one per path. The path is the text between
        the first ` · ` and the first ` — `. A `routine` line's evidence opens with its kind, one of
        `OUT_OF_PLAN_ROUTINE_KINDS`, a colon and evidence (`test: covers the planned job`); a routine line with
        no valid kind, or nothing after it, reads as `consequential`. Surrounding backticks and a leading `./`
        on the path are dropped. `kind` is `None` on a consequential line. A path given two
        different classes (or two routine kinds) reads as `consequential`. `subject` (#181) is the path a
        `consequential` line's evidence opens with, ``subject `<path>`; <evidence>``, normalised like the path;
        `None` on a routine line, without the prefix, with nothing after the `;`, naming the line's own path or
        a path no verdict line lists, and on a path given two different subjects.
      - `unparsed` — verbatim lines inside the section that did not parse: a bullet with an unknown class,
        no path or no evidence. Their files are not in `verdicts`, so the caller counts them consequential.

    Lines outside the section are ignored, as is prose inside it. Never raises."""
    lines = (text or "").splitlines() if isinstance(text, str) else []
    start = next((i for i, line in enumerate(lines) if _TRIAGE_HEADING_RE.match(line.strip())), None)
    if start is None:
        return {"present": False, "ambiguous": False, "verdicts": {}, "unparsed": []}
    end = next((j for j in range(start + 1, len(lines)) if re.match(r"^##(?!#)", lines[j])), len(lines))
    verdicts, unparsed, ambiguous = {}, [], False
    for raw_line in lines[start + 1:end]:
        stripped = raw_line.strip()
        if not stripped:
            continue
        if _TRIAGE_CODE_RE.match(stripped):
            ambiguous = True
            continue
        match = _TRIAGE_LINE_RE.match(stripped)
        cls = match.group(1).lower() if match else None
        if not match or cls not in OUT_OF_PLAN_TRIAGE_CLASSES:
            if stripped.startswith(("-", "*", "+")) or " · " in stripped:
                unparsed.append(stripped)
            continue
        # Formatting slips are not a different path: surrounding backticks and a leading `./` are dropped, as
        # `_covered_paths` drops them, so a backticked path still matches its file.
        path, evidence = match.group(2).strip().strip("`"), match.group(3).strip()
        if path.startswith("./"):
            path = path[2:]
        kind, subject = None, None
        if cls == "consequential":
            subject_match = _TRIAGE_SUBJECT_RE.match(evidence)
            if subject_match:
                subject = subject_match.group(1).strip()
                if subject.startswith("./"):
                    subject = subject[2:]
                subject = subject or None
        if cls == "routine":
            kind_match = _TRIAGE_KIND_RE.match(evidence)
            kind = kind_match.group(1).lower() if kind_match else None
            # A routine line needs a valid kind and evidence after it; without either it reads consequential.
            if kind not in OUT_OF_PLAN_ROUTINE_KINDS or not kind_match.group(2).strip():
                cls, kind = "consequential", None
        verdict = {"class": cls, "kind": kind, "evidence": evidence, "subject": subject}
        prior = verdicts.get(path)
        if prior is not None and (prior["class"], prior["kind"], prior["subject"]) != (cls, kind, subject):
            verdict = {"class": "consequential", "kind": None, "evidence": prior["evidence"], "subject": None}
        verdicts[path] = verdict
    # A subject must be another listed file: one no verdict line names is dropped, and the file keeps its own thread.
    for path, verdict in verdicts.items():
        if verdict["subject"] is not None and (verdict["subject"] == path or verdict["subject"] not in verdicts):
            verdict["subject"] = None
    return {"present": True, "ambiguous": ambiguous, "verdicts": verdicts, "unparsed": unparsed}


# The design comparison's verdict (#206, `skills/_shared/design-check.md`): the context-blind comparison
# sub-agent compares the build's captures with the design record's, state by state, at the repo's declared fidelity
# (#241), and writes one line per recorded state under `## Comparison` — `` - `<state-id>` · match ``, or
# `` - `<state-id>` · differs `` followed by one indented `- <aspect> — <what the build shows differently>` line per
# difference (#241, the aspect one of `DESIGN_ASPECTS`) — or `code: AMBIGUOUS` when it cannot read the captures. The
# one-line `` - `<state-id>` · differs — <difference> `` form (#206) still reads, as one difference with no aspect; the
# prompt no longer writes it. `review_threads.py flags` / `pause` turn each difference into a `design` thread or a
# summary entry. Import-only, never raising, no decision code: a line it cannot read leaves its state uncovered
# (`review_threads`' `uncovered_design`, which holds the evaluator), never `match`.
DESIGN_VERDICTS = ("match", "differs")
# What a difference changes (#241): the departure classification and the `## Design departures` lines name the same
# closed set, so a departure covers a difference only on the aspect it names.
DESIGN_ASPECTS = ("flow", "state", "copy", "layout")

_COMPARISON_HEADING_RE = re.compile(r"^##\s+Comparison\s*$", re.IGNORECASE)
# The states an unreadable line names, read loosely on purpose (any case, anywhere in the line, the difference text
# included): every backticked token, and every bare token another line of the section gives a verdict for
# (`- a: differs — x`, ``- State `a` · differs``, ``- the header · differs — `loaded` is off``). A line naming
# neither leaves every state out. Over-poisoning only holds more: never tighten it to the record's grammar.
_COMPARISON_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")
_COMPARISON_TICKED_RE = re.compile(r"`([^`]*)`")
# The state id is the design record's grammar (`design_record._STATE_ID`), backticked.
_COMPARISON_LINE_RE = re.compile(r"^-\s+`([a-z0-9][a-z0-9-]*)`\s+·\s+([A-Za-z]+)(?:\s+—\s+(\S.*?))?\s*$")
# A difference line (#241), indented under its `differs` state line: `- <aspect> — <text>`.
_COMPARISON_DIFFERENCE_RE = re.compile(r"^[-*+]\s+([A-Za-z]+)\s+—\s+(\S.*?)\s*$")


def scan_design_comparison(text):
    """Scan the design comparison's verdict. Returns `{"present", "ambiguous", "states", "unparsed"}`:

      - `present` — the `## Comparison` section exists.
      - `ambiguous` — it carries a `code: AMBIGUOUS` line; the caller then reads no state's verdict.
      - `states` — `{<state-id>: {"verdict", "difference", "differences"}}`: `verdict` one of `DESIGN_VERDICTS`;
        `differences` (#241) `[{"id": "<state-id>#<n>", "aspect", "text"}]`, 1-based in verdict order — one per
        indented `- <aspect> — <text>` line under a `differs` line (`aspect` one of `DESIGN_ASPECTS`, stored
        lowercase), or the one difference of a legacy `differs — <text>` line (`aspect` `None`); `[]` on `match`.
        `difference` is the texts joined with `; ` (`None` on `match`), for the readers that predate #241. A state
        given both verdicts, or two different difference sets, reads `differs` (fail closed: a conflicting comparer
        never clears a thread), its differences the first `differs` line's.
      - `unparsed` — verbatim lines inside the section that did not parse: an unknown verdict, a `differs` with
        no difference (inline or indented), a `match` carrying one, a bad state id, a difference line with no known
        aspect or no text, a legacy `differs — <text>` line with indented lines under it too, an indented line under
        a `match`, and an indented line under no state line. A state such a line names — its parent state line's, for
        an indented line, and any backticked token in it, or any bare token another line gives a verdict for — is not
        in `states`, whatever another line says about it (over-poisoning only holds more); a line naming none leaves
        every state out.

    Lines outside the section are ignored, as is prose inside it. Never raises."""
    lines = (text or "").splitlines() if isinstance(text, str) else []
    start = next((i for i, line in enumerate(lines) if _COMPARISON_HEADING_RE.match(line.strip())), None)
    if start is None:
        return {"present": False, "ambiguous": False, "states": {}, "unparsed": []}
    end = next((j for j in range(start + 1, len(lines)) if re.match(r"^##(?!#)", lines[j])), len(lines))
    unparsed, ambiguous = [], False
    # A state any unreadable line names is left out whatever another line says, after the loop so line order never
    # matters and a bare token is read against every verdict line; an unreadable line naming no state leaves every
    # state out (fail closed: never `match`). Each entry is (ticked, bare, parent): `parent` the state line an
    # indented line sits under, poisoned whatever the line itself names.
    unreadable = []
    blocks = []  # each {"state", "verdict", "inline", "line", "nested": [(aspect, text)], "bad": bool}

    def poison(stripped, parent=None):
        unparsed.append(stripped)
        ticked = {token.lower() for chunk in _COMPARISON_TICKED_RE.findall(stripped)
                  for token in _COMPARISON_TOKEN_RE.findall(chunk)}
        bare = {token.lower() for token in _COMPARISON_TOKEN_RE.findall(stripped)}
        unreadable.append((ticked, bare, parent))

    current = None  # the latest state line's block, which an indented line belongs to
    for raw_line in lines[start + 1:end]:
        stripped = raw_line.strip()
        if not stripped:
            continue
        if _TRIAGE_CODE_RE.match(stripped):
            ambiguous = True
            continue
        indented = raw_line[:1] in (" ", "\t") and stripped.startswith(("-", "*", "+"))
        if indented:
            difference = _COMPARISON_DIFFERENCE_RE.match(stripped)
            aspect = difference.group(1).lower() if difference else None
            if current is None:
                # An indented line under no state line names its own states only.
                poison(stripped)
                continue
            if current["verdict"] != "differs" or current["inline"] is not None or aspect not in DESIGN_ASPECTS:
                # Under a `match`, under a legacy one-line `differs`, or no known aspect: the parent state is poisoned.
                current["bad"] = True
                poison(stripped, parent=current["state"])
                continue
            current["nested"].append((aspect, difference.group(2).strip()))
            continue
        match = _COMPARISON_LINE_RE.match(stripped)
        verdict = match.group(2).lower() if match else None
        inline = (match.group(3) or "").strip() or None if match else None
        if not match or verdict not in DESIGN_VERDICTS or (verdict == "match" and inline is not None):
            current = None
            if stripped.startswith(("-", "*", "+")) or " · " in stripped:
                poison(stripped)
            continue
        current = {"state": match.group(1), "verdict": verdict, "inline": inline, "line": stripped,
                   "nested": [], "bad": False}
        blocks.append(current)
    states = {}
    for block in blocks:
        if block["bad"]:
            continue
        if block["verdict"] == "differs":
            pairs = block["nested"] or ([(None, block["inline"])] if block["inline"] is not None else [])
            if not pairs:
                # A `differs` with no difference, inline or indented.
                poison(block["line"])
                continue
        else:
            pairs = []
        state = block["state"]
        entry = {"verdict": block["verdict"], "pairs": pairs}
        prior = states.get(state)
        if prior is not None and prior != entry:
            entry = {"verdict": "differs", "pairs": prior["pairs"] if prior["verdict"] == "differs" else pairs}
        states[state] = entry
    verdicted = set(states)  # read before any pop, so no unreadable line's reading depends on another's
    for ticked, bare, parent in unreadable:
        named = ticked | (bare & verdicted) | ({parent} if parent else set())
        if not named:
            states = {}
            break
        for state in named:
            states.pop(state, None)
    out = {}
    for state, entry in states.items():
        differences = [{"id": "%s#%d" % (state, n), "aspect": aspect, "text": text}
                       for n, (aspect, text) in enumerate(entry["pairs"], start=1)]
        out[state] = {"verdict": entry["verdict"],
                      "difference": "; ".join(d["text"] for d in differences) if differences else None,
                      "differences": differences}
    return {"present": True, "ambiguous": ambiguous, "states": out, "unparsed": unparsed}


# The resolver's `## Design departures` PR-body section (#241, `skills/_shared/design-check.md` "The departures
# section"): one `` - D<n> · `<state-id>` · <aspect> — <what the build does instead> — reason: <what was found after
# the design> `` line per recorded state the build departs from at the declared fidelity. The reason is the text
# after the LAST ` — reason: `, so a departure that itself holds ` — ` still splits once, as `## Decided deviations`'
# answer does. A repeated id is unparsed (the first stands): ids are never reused, and re-wording keeps the id.
_DESIGN_DEPARTURE_RE = re.compile(
    r"^-\s*(D[1-9][0-9]*)\s+·\s+`([a-z0-9][a-z0-9-]*)`\s+·\s+([A-Za-z]+)\s+—\s+(\S.*)$")
_DESIGN_DEPARTURE_REASON_SEP = " — reason: "


def scan_design_departures(pr_body_text):
    """Scan a PR body's `## Design departures` section. Returns `{"present", "entries", "unparsed"}`:

      - `present` — the section exists (independent of whether any line parsed).
      - `entries` — `{"id", "state", "aspect", "departure", "reason"}` dicts in source order, `aspect` one of
        `DESIGN_ASPECTS` (stored lowercase).
      - `unparsed` — bullet lines that did not parse, verbatim: no `D<n>` id, no backticked state id, an unknown
        aspect, no ` — reason: ` after the departure, an empty departure or reason, or an id already read.

    Whether an entry counts is the caller's trust read (`facts.design_departures.trusted`), not this scanner's.
    Never raises."""
    lines = (pr_body_text or "").splitlines() if isinstance(pr_body_text, str) else []
    found = _find_section(lines, r"Design\s+departures")
    if found is None:
        return absent_design_departures()
    start, end = found
    entries, unparsed, seen = [], [], set()
    for raw_line in lines[start:end]:
        stripped = raw_line.strip()
        if not stripped:
            continue
        match = _DESIGN_DEPARTURE_RE.match(stripped)
        entry = None
        if match and match.group(3).lower() in DESIGN_ASPECTS:
            departure, sep, reason = match.group(4).rpartition(_DESIGN_DEPARTURE_REASON_SEP)
            if sep and departure.strip() and reason.strip():
                entry = {"id": match.group(1), "state": match.group(2), "aspect": match.group(3).lower(),
                         "departure": departure.strip(), "reason": reason.strip()}
        if entry is not None and entry["id"] not in seen:
            seen.add(entry["id"])
            entries.append(entry)
        elif _OUT_OF_PLAN_ROWLIKE_RE.match(stripped):
            unparsed.append(stripped)
    return {"present": True, "entries": entries, "unparsed": unparsed}


def absent_design_departures():
    """The design-departures fact when there is no PR body, or no section, to scan. A factory (fresh dicts per
    call), as `absent_decided_deviations` is."""
    return {"present": False, "entries": [], "unparsed": []}


# The departure classification's verdict (#241, `skills/evaluator/references/design-departure-prompt.md`): a
# `## Classification` section holding one `` - `<state-id>#<n>` · explained — <id>[, <id>…] `` or
# `` - `<state-id>#<n>` · unexplained `` line per difference, the ids `D<n>` / `U<n>` / `X<n>` from
# `review_threads.py explain`'s explanations file — or the single line `code: AMBIGUOUS`. The model classifies;
# `review_threads.py` checks each cited explanation against the difference it is said to cover, so the model never
# decides what clears a thread. Import-only, never raising, no decision code: a difference this cannot read reads
# `unexplained`, which gates individually.
DESIGN_CLASSES = ("explained", "unexplained")

_CLASSIFICATION_HEADING_RE = re.compile(r"^##\s+Classification\s*$", re.IGNORECASE)
_CLASSIFICATION_LINE_RE = re.compile(
    r"^-\s+`([a-z0-9][a-z0-9-]*#[1-9][0-9]*)`\s+·\s+([A-Za-z]+)(?:\s+—\s+(\S.*?))?\s*$")
_EXPLANATION_ID_RE = re.compile(r"^[DUX][1-9][0-9]*$")
_DIFFERENCE_ID_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9-]*#[1-9][0-9]*")


def scan_design_classification(text):
    """Scan the departure classification's verdict. Returns `{"present", "ambiguous", "verdicts", "unparsed"}`:

      - `present` — the `## Classification` section exists.
      - `ambiguous` — it carries a `code: AMBIGUOUS` line; the caller then reads every difference unexplained.
      - `verdicts` — `{"<state-id>#<n>": {"class", "by"}}`: `class` one of `DESIGN_CLASSES`; `by` the explanation
        ids an `explained` line cites, in order (`[]` on `unexplained`). A difference given two different verdicts
        reads `unexplained` (fail closed).
      - `unparsed` — verbatim lines inside the section that did not parse: an unknown class, an `explained` line
        citing no id or a malformed one, an `unexplained` line citing any, a bad difference id. Every difference id
        such a line names reads `unexplained`, whatever another line says about it; one naming none leaves every
        difference unexplained (`verdicts` empty), as an unreadable comparison line naming no state leaves every state
        out.

    Lines outside the section are ignored, as is prose inside it. Never raises."""
    lines = (text or "").splitlines() if isinstance(text, str) else []
    start = next((i for i, line in enumerate(lines) if _CLASSIFICATION_HEADING_RE.match(line.strip())), None)
    if start is None:
        return {"present": False, "ambiguous": False, "verdicts": {}, "unparsed": []}
    end = next((j for j in range(start + 1, len(lines)) if re.match(r"^##(?!#)", lines[j])), len(lines))
    verdicts, unparsed, ambiguous, poisoned, wipe = {}, [], False, set(), False
    for raw_line in lines[start + 1:end]:
        stripped = raw_line.strip()
        if not stripped:
            continue
        if _TRIAGE_CODE_RE.match(stripped):
            ambiguous = True
            continue
        match = _CLASSIFICATION_LINE_RE.match(stripped)
        cls = match.group(2).lower() if match else None
        cited = [part.strip() for part in (match.group(3) or "").split(",")] if match and match.group(3) else []
        valid = bool(match) and cls in DESIGN_CLASSES and (
            (cls == "explained" and cited and all(_EXPLANATION_ID_RE.match(c) for c in cited))
            or (cls == "unexplained" and not cited))
        if not valid:
            if stripped.startswith(("-", "*", "+")) or " · " in stripped:
                unparsed.append(stripped)
                named = _DIFFERENCE_ID_TOKEN_RE.findall(stripped)
                poisoned.update(named)
                wipe = wipe or not named
            continue
        entry = {"class": cls, "by": cited if cls == "explained" else []}
        prior = verdicts.get(match.group(1))
        if prior is not None and prior != entry:
            entry = {"class": "unexplained", "by": []}
        verdicts[match.group(1)] = entry
    if wipe:
        verdicts = {}
    for difference in poisoned:
        verdicts[difference] = {"class": "unexplained", "by": []}
    return {"present": True, "ambiguous": ambiguous, "verdicts": verdicts, "unparsed": unparsed}


# `security-coverage <changed-files> <findings>` — security-review.md "The procedure" step 1. The pass
# must read every changed file and list what it read in a `Covered:` block at the end of `## Findings`;
# this compares that list with the staged `git diff --name-only` list as exact repo-relative strings, so
# the model never does the set difference. Always `ok`, no decision code: a gap is the caller's to act on
# (one re-dispatch, then "the pass did not complete").
_COVERED_HEADER_RE = re.compile(r"^(\*\*)?Covered:(\*\*)?\s*$")
_COVERED_ITEM_RE = re.compile(r"^-\s+(.+?)\s*$")


def _covered_paths(findings_text):
    """The `Covered:` block's `- <path>` lines, in source order. The block starts at a line that is
    exactly `Covered:` (bolded or not) and ends at the first line that is neither blank nor a `- ` item;
    a reply with no block covers nothing. The only normalisation is cosmetic: surrounding backticks and
    a leading `./` are dropped, so a formatting slip never reads as a skipped file."""
    lines = (findings_text or "").splitlines()
    for i, line in enumerate(lines):
        if not _COVERED_HEADER_RE.match(line.strip()):
            continue
        paths = []
        for item in lines[i + 1:]:
            stripped = item.strip()
            if not stripped:
                continue
            match = _COVERED_ITEM_RE.match(stripped)
            if not match:
                break
            path = match.group(1).strip("`")
            paths.append(path[2:] if path.startswith("./") else path)
        return paths
    return []


def security_coverage(changed_text, findings_text):
    """`{"covered", "uncovered", "extra"}`: `covered` the `Covered:` block's paths, `uncovered` the listed
    changed paths absent from it, `extra` the covered paths absent from the list — each in source order.
    `changed_text` is one repo-relative path per line (`git diff --name-only`); blank lines are skipped."""
    changed = [line.strip() for line in (changed_text or "").splitlines() if line.strip()]
    covered = _covered_paths(findings_text)
    covered_set, changed_set = set(covered), set(changed)
    return {
        "covered": covered,
        "uncovered": [path for path in changed if path not in covered_set],
        "extra": [path for path in covered if path not in changed_set],
    }


# The merger's conflict resolution (#289): what the sub-agent that resolved a conflict replies, how a second one classes
# each resolved file, and the security pass over the resolution. The models judge; `merge_route.py` decides what a verdict
# does. Import-only, never raising, no decision code.
#
# One rule holds for all three: `unparsed` is every line of the reply that no other field holds, wherever it stands. So a
# caller never reads `resolved`, `mechanical` or `findings: []` beside a non-empty `unparsed` as a clean answer: the model
# said something more, and it may be the finding. Each scanner used to guess which lines mattered, and dropped the rest.
RESOLUTION_VERDICTS = ("resolved", "failed")
RESOLUTION_CLASSES = ("mechanical", "judgment")
RESOLUTION_KINDS = ("lockfile", "imports", "changelog")

_RESOLUTION_HEADING_RE = re.compile(r"^##\s+Resolution$", re.IGNORECASE)
_RESOLUTION_VERDICT_RE = re.compile(r"^verdict:\s*(.*)$", re.IGNORECASE)
_RESOLUTION_FILE_RE = re.compile(r"^-\s+`([^`]+)`\s+—\s+(\S.*)$")
_RESOLUTION_CLASS_HEADING_RE = re.compile(r"^##\s+Class$", re.IGNORECASE)
_FINDINGS_HEADING_RE = re.compile(r"^##\s+Findings$", re.IGNORECASE)
_FINDING_LINE_RE = re.compile(r"^\d+[.)]\s+\S")
_NO_FINDINGS_RE = re.compile(r"^(?:[-*+]\s+)?(?:none|no findings)\.?$", re.IGNORECASE)
_REPLY_FENCE_RE = re.compile(r"^`{3,}\w*$")


def _reply_section(text, heading_re):
    """``(section, outside)``, which between them hold every non-blank line of a reply, stripped. ``section`` is the lines
    under each heading ``heading_re`` matches, up to the next `##` heading; ``None`` with no such heading. ``outside`` is
    the rest, a repeat of the heading included: its lines join the section's, and the repeat says the reply is not the one
    it was asked for. A code fence around the whole reply is dropped; one inside it is a line like any other, as it is to
    `_covered_paths`."""
    lines = [line for line in map(str.strip, text.splitlines() if isinstance(text, str) else []) if line]
    if len(lines) > 1 and _REPLY_FENCE_RE.match(lines[0]) and _REPLY_FENCE_RE.match(lines[-1]):
        lines = lines[1:-1]
    section, outside, inside = None, [], False
    for line in lines:
        if not re.match(r"^##(?!#)", line):
            (section if inside else outside).append(line)
            continue
        inside = heading_re.match(line) is not None
        if inside and section is None:
            section = []
        else:
            outside.append(line)
    return section, outside


def _reply_ambiguous(unparsed):
    """Whether the reply carries a `code: AMBIGUOUS` line, under whatever heading: no field but `unparsed` holds one."""
    return any(_TRIAGE_CODE_RE.match(line) for line in unparsed)


def _plain_path(path):
    """A path as a model wrote it, without surrounding backticks or a leading `./`: a formatting slip is not another file."""
    path = path.strip().strip("`")
    return path[2:] if path.startswith("./") else path


def scan_resolution(text):
    """Scan the resolving sub-agent's `## Resolution`. Returns `{"verdict", "files", "unparsed"}`:

      - `verdict` — `"resolved"` or `"failed"` when every `verdict:` line in the section says the same one; `None` with no
        section, no such line, one off the vocabulary, or two that differ.
      - `files` — `{path: note}` from the ``- `<path>` — <note>`` lines. Whether every conflicted file has one is the
        caller's test, since only it holds the list; `resolved` counts only then.
      - `unparsed` — the rest, an off-vocabulary verdict and a second, different note on one path included.

    Never raises."""
    section, unparsed = _reply_section(text, _RESOLUTION_HEADING_RE)
    verdicts, files = set(), {}
    for line in section or []:
        verdict, entry = _RESOLUTION_VERDICT_RE.match(line), _RESOLUTION_FILE_RE.match(line)
        if verdict:
            verdicts.add(verdict.group(1).lower())
            if verdict.group(1).lower() not in RESOLUTION_VERDICTS:
                unparsed.append(line)
        elif not entry or files.setdefault(_plain_path(entry.group(1)), entry.group(2)) != entry.group(2):
            unparsed.append(line)
    verdict = verdicts.pop() if len(verdicts) == 1 else None
    return {"verdict": verdict if verdict in RESOLUTION_VERDICTS else None, "files": files, "unparsed": unparsed}


def scan_resolution_class(text):
    """Scan the resolution class's `## Class`. Returns `{"present", "ambiguous", "verdicts", "unparsed"}`:

      - `present` — the section exists.
      - `ambiguous` — the reply carries a `code: AMBIGUOUS` line anywhere, so no class in it counts.
      - `verdicts` — `{path: {"class", "kind", "evidence"}}` from `- mechanical · <path> — <kind>: <evidence>` and
        `- judgment · <path> — <evidence>` lines, the path ending at the first ` — `. A `mechanical` line with no kind from
        `RESOLUTION_KINDS`, or nothing after it, reads `judgment`, and so does every path an `unparsed` line names.
      - `unparsed` — the rest, a line with an unknown class and a second, different line for one path included.

    A file with no verdict is `judgment` to the caller, which holds the list. Never raises."""
    section, unparsed = _reply_section(text, _RESOLUTION_CLASS_HEADING_RE)
    verdicts = {}
    for line in section or []:
        match = _TRIAGE_LINE_RE.match(line)
        cls = match.group(1).lower() if match else None
        if cls not in RESOLUTION_CLASSES:
            unparsed.append(line)
            continue
        path, evidence, kind = _plain_path(match.group(2)), match.group(3), None
        if cls == "mechanical":
            said = _TRIAGE_KIND_RE.match(evidence)
            kind = said.group(1).lower() if said and said.group(2).strip() else None
            if kind not in RESOLUTION_KINDS:
                cls, kind = "judgment", None
        entry = {"class": cls, "kind": kind, "evidence": evidence}
        if verdicts.setdefault(path, entry) != entry:
            unparsed.append(line)
    for path, verdict in verdicts.items():
        if any(path in line for line in unparsed):
            verdict.update({"class": "judgment", "kind": None})
    return {"present": section is not None, "ambiguous": _reply_ambiguous(unparsed), "verdicts": verdicts,
            "unparsed": unparsed}


def scan_security_findings(text):
    """Scan a security pass's reply (`skills/evaluator/references/security-review-prompt.md`) for what it found. Returns
    `{"present", "ambiguous", "findings", "unparsed"}`:

      - `present` — the `## Findings` section exists.
      - `ambiguous` — the reply carries a `code: AMBIGUOUS` line anywhere: the pass did not run, and its `## Exception`
        form has no `## Findings`.
      - `findings` — the numbered lines under `## Findings`, before the `Covered:` block, verbatim.
      - `unparsed` — the rest, but for a plain "None" or "No findings", which says what `findings: []` says, and the
        `Covered:` block's `- <path>` items. Those are `security_coverage`'s, whose `extra` names one that is no listed
        file; an item holding ` — `, the separator between a finding's fields, is not a path.

    What the pass read is `security_coverage`'s answer, not this one's. Never raises."""
    section, unparsed = _reply_section(text, _FINDINGS_HEADING_RE)
    findings, covered = [], False
    for line in section or []:
        if covered:
            if not _COVERED_ITEM_RE.match(line) or " — " in line:
                unparsed.append(line)
        elif _COVERED_HEADER_RE.match(line):
            covered = True
        elif _FINDING_LINE_RE.match(line):
            findings.append(line)
        elif not _NO_FINDINGS_RE.match(line):
            unparsed.append(line)
    return {"present": section is not None, "ambiguous": _reply_ambiguous(unparsed), "findings": findings,
            "unparsed": unparsed}


def run_security_coverage(args):
    changed_text = _read_text_or_die(args.changed_files)
    findings_text = _read_text_or_die(args.findings)
    emit_ok(payload=security_coverage(changed_text, findings_text))
    sys.exit(EXIT_OK)


# ============================================================================================
# `## Follow-ups` section (a PR body) — import-only, NO subcommand and NO decision code
# ============================================================================================
#
# skills/_shared/follow-ups-section.md: `- Filed: <ref> — <title>[ · covers <ledger ids>]` per filed
# issue, `- To file: <type> — <item>` per finding an approval leaves for the merger to file (#287), `- Note: <text>`
# per procedural note. Read by `prep_evaluator`'s epic residue (the deferrals
# an epic's merged story PRs left). Lenient, never raises: a body written before the contract (4.37.0)
# has free-form bullets, so any other bullet's issue references are read too — except a `Note:` line
# (and its indented continuation) and lines under a legacy *Procedural notes* label, whose issue
# mentions are context, never deferrals. A `Filed:` or `To file:` bullet is read wherever it stands, nested
# or under that label included: the merger replaces one with the other in place.
#
# `#N` counts only when not preceded by a word character or `/`, so `owner/repo#5` (another repo) and
# `abc#5` are not this repo's #5. A full URL counts only when it names `repo`; with `repo` None, bare
# `#N` references alone are read.
_FOLLOW_UP_HASH_RE = re.compile(r"(?<![\w/])#(\d+)\b")
_FOLLOW_UPS_HEADING = r"Follow-?ups?(?:\s+filed)?"
_FOLLOW_UP_FILED_RE = re.compile(r"^-\s*Filed:\s*(.*)$", re.IGNORECASE)
_FOLLOW_UP_NOTE_RE = re.compile(r"^-\s*Note:", re.IGNORECASE)
_FOLLOW_UP_TO_FILE_RE = re.compile(r"^-\s*To file:\s*(.*)$", re.IGNORECASE)
_FOLLOW_UP_TO_FILE_ITEM_RE = re.compile(r"^(\S+)\s+—\s+(\S.*)$")
# skills/_shared/follow-up-filing.md's `Type:` set.
FOLLOW_UP_TYPES = ("bug", "incomplete-feature", "feature", "deferred-test", "revise-existing")
_FOLLOW_UP_COVERS_RE = re.compile(r"·\s*covers\s+(P\d+\.\d+(?:\s*,\s*P\d+\.\d+)*)", re.IGNORECASE)
_LEDGER_ID_RE = re.compile(r"P\d+\.\d+")


def _follow_up_label(line):
    """A legacy sub-label line (`*Filed*`, `**Procedural notes:**`, …) reduced to its words, else None."""
    words = re.sub(r"[-*_:\s]+", " ", line).strip().lower()
    return words if words in ("filed", "procedural notes", "procedural note") else None


def _issue_refs(text, url_re):
    hits = []
    if url_re is not None:
        hits += [(m.start(), int(m.group(1))) for m in url_re.finditer(text)]
        text = url_re.sub(lambda m: " " * len(m.group(0)), text)
    hits += [(m.start(), int(m.group(1))) for m in _FOLLOW_UP_HASH_RE.finditer(text)]
    return [number for _pos, number in sorted(hits)]


def scan_follow_ups(pr_body_text, repo=None):
    """A PR body's `## Follow-ups` section. Returns `{"present", "issues", "covers", "to_file"}`:

      - `present` — the section exists.
      - `issues` — the filed issue numbers, in source order, de-duplicated: a `Filed:` line's own
        reference (a mention in its title is not a second filing), and every reference on a legacy
        free-form bullet.
      - `covers` — `{issue: [ledger ids]}` from each `Filed:` line's ` · covers` segment.
      - `to_file` — `{"type", "item", "line"}` per `To file:` bullet, `line` being the bullet verbatim, its indented
        continuation included (what its `Filed:` line replaces), and `item` holding that continuation too. An issue it
        mentions is never in `issues`. A bullet whose type is not in `FOLLOW_UP_TYPES` keeps its whole text as `item`
        with `type` `None`, so no finding is lost.

    A `Filed:` or `To file:` bullet is read wherever in the section it stands, its own entry even when nested.

    Never raises."""
    lines = (pr_body_text or "").splitlines()
    verbatim = (pr_body_text or "").splitlines(keepends=True)
    found = _find_section(lines, _FOLLOW_UPS_HEADING)
    if found is None:
        return {"present": False, "issues": [], "covers": {}, "to_file": []}
    start, end = found
    url_re = None
    if repo:
        url_re = re.compile(
            r"https?://github\.com/" + re.escape(repo) + r"/issues/(\d+)\b", re.IGNORECASE
        )
    issues, covers, bullets = [], {}, []
    in_notes = False  # under a legacy *Procedural notes* label
    in_note = False  # inside a `- Note:` or `- To file:` bullet (its indented continuation lines too)
    pending = None  # the open `To file:` bullet: {"first", "last", "texts"}
    for index in range(start, end):
        raw = lines[index]
        if not raw.strip():
            continue
        stripped = raw.strip()
        label = _follow_up_label(stripped)
        if label is not None:
            in_notes = label != "filed"
            in_note, pending = False, None
            continue
        to_file_match = _FOLLOW_UP_TO_FILE_RE.match(stripped)
        if to_file_match:
            pending = {"first": index, "last": index, "texts": [to_file_match.group(1).strip()]}
            bullets.append(pending)
            in_note = True
            continue
        filed = _FOLLOW_UP_FILED_RE.match(stripped)
        indented = raw[:1].isspace()
        if indented and in_note and not filed:
            if pending is not None:
                pending["texts"].append(stripped)
                pending["last"] = index
            continue
        pending = None
        if not (indented and filed):  # a nested `Filed:` leaves the note around it open
            in_note = bool(_FOLLOW_UP_NOTE_RE.match(stripped))
        if not filed and (in_note or in_notes):
            continue
        if filed:
            refs = _issue_refs(filed.group(1), url_re)[:1]
            if refs:
                cover = _FOLLOW_UP_COVERS_RE.search(filed.group(1))
                if cover:
                    ids = covers.setdefault(refs[0], [])
                    ids += [i for i in _LEDGER_ID_RE.findall(cover.group(1)) if i not in ids]
        else:
            refs = _issue_refs(stripped, url_re)
        for number in refs:
            if number not in issues:
                issues.append(number)
    to_file = []
    for bullet in bullets:
        text = " ".join(part for part in bullet["texts"] if part)
        if not text:
            continue
        typed = _FOLLOW_UP_TO_FILE_ITEM_RE.match(text)
        known = typed is not None and typed.group(1) in FOLLOW_UP_TYPES
        to_file.append({"type": typed.group(1) if known else None, "item": typed.group(2) if known else text,
                        "line": "".join(verbatim[bullet["first"]:bullet["last"] + 1]).strip()})
    return {"present": True, "issues": issues, "covers": covers, "to_file": to_file}


# ---------------------------------------------------------------------------
# The PR body's `Rigor:` line (#198)
# ---------------------------------------------------------------------------
#
# `Rigor: <level>[ · phase <N> <passes>[, phase <M> <passes>…]]`, the PR body's second line, written by the
# resolver at each S5.2 (skills/resolver/playbooks/resolve-spine.md). `<passes>` is the phase's passes in run
# order, joined by `>` (`phase 2 full>light`); each pass is its level, with a `!` suffix when it ran on `full`
# rules — a sensitive match or a failed sensitive read (`phase 2 light>light!`). The head `<level>` is the
# lowest level any pass ran. Read by `scripts/review_report.py`, which counts each phase under the level it
# ran at. Never raises: a line that fails the grammar reads as no line.
RIGOR_LEVELS = ("full", "medium", "light")
_RIGOR_LEVEL = r"(?:full|medium|light)"
_RIGOR_PASS = r"%s!?" % _RIGOR_LEVEL
RIGOR_LINE_RE = re.compile(r"^Rigor:\s*(%s)\s*$" % _RIGOR_LEVEL)
_RIGOR_LINE_LIKE_RE = re.compile(r"^Rigor:")
_RIGOR_PHASE_RE = re.compile(r"^phase\s+(\d+)\s+(%s(?:>%s)*)$" % (_RIGOR_PASS, _RIGOR_PASS))


def _scan_rigor_line(line):
    segments = [segment.strip() for segment in line.split("·")]
    head = RIGOR_LINE_RE.match(segments[0])
    if not head or len(segments) > 2:
        return None
    per_phase = {}
    if len(segments) == 2:
        for item in segments[1].split(","):
            found = _RIGOR_PHASE_RE.match(item.strip())
            if not found or int(found.group(1)) in per_phase:
                return None
            per_phase[int(found.group(1))] = [
                {"level": token.rstrip("!"), "full_rules": token.endswith("!")} for token in found.group(2).split(">")
            ]
    return {"level": head.group(1), "per_phase": per_phase}


def scan_rigor(pr_body_text):
    """The PR body's `Rigor:` line (#198): `{"level", "per_phase": {phase: [{"level", "full_rules"}, …]}}`, `{}`
    the empty form, or `None` when the body has no such line outside a code fence. The first line led by
    `Rigor:` outside a fence is the one read, wherever it sits; one that fails the grammar reads as `None` (a
    later line is not tried — the line is the resolver's own, one per body). Never raises."""
    for line in _blank_fenced_lines((pr_body_text or "").splitlines()):
        stripped = line.strip()
        if _RIGOR_LINE_LIKE_RE.match(stripped):
            return _scan_rigor_line(stripped)
    return None


def rigor_of_phase(scan, phase):
    """The level phase `phase` counts under (#198): `full` with no `Rigor:` line (`scan` `None`, what such a PR
    ran under); else the lowest level any of its passes ran, a `!` pass (on `full` rules) counting as `full`,
    when the line lists them; else the line's head level. `phase` `None` (a record with no phase) takes the
    head level."""
    if scan is None:
        return "full"
    passes = scan["per_phase"].get(phase)
    if passes:
        return max(("full" if p["full_rules"] else p["level"] for p in passes), key=RIGOR_LEVELS.index)
    return scan["level"]


def _rigor_effective(rigor_pass):
    return "full" if rigor_pass["full_rules"] else rigor_pass["level"]


def render_rigor(per_phase):
    """The `Rigor:` line for `per_phase` (`{phase: [{"level", "full_rules"}, …]}`, every pass the PR ran, in run
    order): the head is the lowest level any pass ran, a `!` pass counting as `full`, and a phase is listed only
    when one of its passes is not a plain pass at the head level. `full` when `per_phase` is empty."""
    passes = [p for phase_passes in per_phase.values() for p in phase_passes]
    head = max((_rigor_effective(p) for p in passes), key=RIGOR_LEVELS.index, default="full")
    listed = []
    for phase in sorted(per_phase):
        phase_passes = per_phase[phase]
        if any(p["full_rules"] or p["level"] != head for p in phase_passes):
            tokens = ">".join(p["level"] + ("!" if p["full_rules"] else "") for p in phase_passes)
            listed.append("phase %d %s" % (phase, tokens))
    return "Rigor: %s" % head + (" · " + ", ".join(listed) if listed else "")


def rigor_line_update(pr_body_text, phase, rigor_pass, ticked=()):
    """`(body, line)`: `pr_body_text` with its `Rigor:` line refreshed for one more pass (#198,
    skills/resolver/references/review-level.md §4) — the pass `rigor_pass` (`{"level", "full_rules"}`) appended to
    phase `phase`, the head recomputed, and the line placed as the body's second line. The line it replaces is the
    one `scan_rigor` reads when that one parses, else a `Rigor:`-led second line; any other `Rigor:`-led line is a
    person's text and stays. Every phase in `ticked` the current line does not list ran plainly at its head level
    (`full` when the body has no readable line: those passes predate the line, and ran on `full` rules), so it counts
    one such pass, which keeps it attributed correctly when the head moves. A `full` pass carries no `!`: `full`'s
    rules are the ones it ran. The body's line ending (CRLF, as GitHub stores a web-edited body, or LF) is kept."""
    rigor_pass = {"level": rigor_pass["level"], "full_rules": bool(rigor_pass["full_rules"]) and rigor_pass["level"] != "full"}
    scan = scan_rigor(pr_body_text)
    base = scan["level"] if scan else "full"
    per_phase = {n: [dict(p) for p in passes] for n, passes in (scan["per_phase"] if scan else {}).items()}
    for n in ticked:
        per_phase.setdefault(int(n), [{"level": base, "full_rules": False}])
    per_phase.setdefault(int(phase), []).append(dict(rigor_pass))
    line = render_rigor(per_phase)
    text = pr_body_text or ""
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    visible = _blank_fenced_lines(lines)
    for i, seen in enumerate(visible):
        if _RIGOR_LINE_LIKE_RE.match(seen.strip()):
            if scan is not None or i == 1:
                del lines[i]
            break
    lines.insert(1 if lines else 0, line)
    trailing = eol if text.endswith(("\n", "\r")) or not text else ""
    return eol.join(lines) + trailing, line


_RIGOR_PASS_ARG_RE = re.compile(r"^(full|medium|light)(!?)$")


def run_rigor_line(args):
    found = _RIGOR_PASS_ARG_RE.match(args.rigor_pass)
    if not found or args.phase < 1 or any(n < 1 for n in args.ticked or ()):
        print("parse.py rigor-line: --pass is <full|medium|light>[!], and --phase and each --ticked a positive integer",
              file=sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    body_text = _read_text_or_die(args.body_file)
    body, line = rigor_line_update(body_text, args.phase, {"level": found.group(1), "full_rules": bool(found.group(2))},
                                   ticked=args.ticked or ())
    try:
        with open(args.out, "w", encoding="utf-8", newline="") as fh:
            fh.write(body)
    except OSError as exc:
        print("parse.py rigor-line: cannot write %s: %s" % (args.out, exc), file=sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    emit_ok(payload={"line": line, "out": args.out, "rigor": scan_rigor(body)})
    sys.exit(EXIT_OK)


# ---------------------------------------------------------------------------
# The PR body's `Test gate:` line (#301)
# ---------------------------------------------------------------------------
#
# `Test gate: <outcome> @ <40-hex sha>`, directly under the `Rigor:` line, written by the resolver at each S5.2
# (skills/resolver/references/test-overlap.md §7): the outcome of the pass's pre-push test gates, and the pushed
# HEAD it holds for. Read by `prep_resolver.build_test_gate`: only a settled outcome at the workspace HEAD lets a
# later session take the commits it finds as tested, so a line that fails the grammar reads as no line.
TEST_GATE_OUTCOMES = ("passed", "none-selected", "accepted", "failed", "unfinished")
TEST_GATE_SETTLED = ("passed", "none-selected", "accepted")
_TEST_GATE_LINE_LIKE_RE = re.compile(r"^Test gate:")
_TEST_GATE_LINE_RE = re.compile(r"^Test gate:\s*(%s)\s*@\s*([0-9a-f]{40})$" % "|".join(TEST_GATE_OUTCOMES))


def scan_test_gate(pr_body_text):
    """The PR body's `Test gate:` line (#301): `{"outcome", "sha"}`, or `None` when the body has no such line outside
    a code fence. The first line led by `Test gate:` outside a fence is the one read; one that fails the grammar (an
    unknown outcome, a SHA that is not 40 lowercase hex) reads as `None`, and no later line is tried. Never raises."""
    for line in _blank_fenced_lines((pr_body_text or "").splitlines()):
        stripped = line.strip()
        if _TEST_GATE_LINE_LIKE_RE.match(stripped):
            found = _TEST_GATE_LINE_RE.match(stripped)
            return {"outcome": found.group(1), "sha": found.group(2)} if found else None
    return None


def test_gate_line_update(pr_body_text, outcome, sha):
    """`(body, line)`: `pr_body_text` with its `Test gate:` line set to `outcome` at `sha` (#301). The line sits
    directly under a second-line `Rigor:`, else is the second line. It replaces one line: the one `scan_test_gate` reads,
    else a `Test gate:`-led line that fails the grammar in that position; any other `Test gate:`-led line is a person's text and stays. The
    body's line ending (CRLF or LF) is kept."""
    line = "Test gate: %s @ %s" % (outcome, sha)
    text = pr_body_text or ""
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    scan = scan_test_gate(text)
    if scan is not None:
        visible = _blank_fenced_lines(lines)
        del lines[next(i for i, seen in enumerate(visible) if _TEST_GATE_LINE_LIKE_RE.match(seen.strip()))]
    at = min(len(lines), 1)
    if len(lines) > 1 and _RIGOR_LINE_LIKE_RE.match(lines[1].strip()):
        at = 2
    if scan is None and len(lines) > at and _TEST_GATE_LINE_LIKE_RE.match(lines[at].strip()):
        del lines[at]
    lines.insert(at, line)
    trailing = eol if text.endswith(("\n", "\r")) or not text else ""
    return eol.join(lines) + trailing, line


def run_test_gate_line(args):
    if args.outcome not in TEST_GATE_OUTCOMES or not re.fullmatch(r"[0-9a-f]{40}", args.head):
        print("parse.py test-gate-line: --outcome is one of %s, and --head a 40-hex lowercase SHA"
              % ", ".join(TEST_GATE_OUTCOMES), file=sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    body, line = test_gate_line_update(_read_text_or_die(args.body_file), args.outcome, args.head)
    try:
        with open(args.out, "w", encoding="utf-8", newline="") as fh:
            fh.write(body)
    except OSError as exc:
        print("parse.py test-gate-line: cannot write %s: %s" % (args.out, exc), file=sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    emit_ok(payload={"line": line, "out": args.out, "test_gate": scan_test_gate(body)})
    sys.exit(EXIT_OK)


# ============================================================================================
# The CI diagnosis verdict (#283) — import-only, NO subcommand and NO decision code
# ============================================================================================
#
# skills/resolver/references/ci-diagnosis-prompt.md: the resolver's context-blind CI diagnosis sub-agent judges
# each failing check's cause and writes one line per check under `## Diagnosis`:
#
#   - `<check>` · cause: <pr|base|flaky|environment> · intent: <regression|test-encodes-old-behaviour|unclear|-> · tests: <`<id>`[, `<id>`…] | (none identified)> — <evidence>
#
# or the single line `code: AMBIGUOUS`. `intent` is required for `pr` and is `-` for every other cause. The model
# judges the cause; `ci_failures.py route` turns the verdict into one route per failing check, so the model never
# applies the base-tip rule (`base` stands only where that check itself is also failing on the base tip) or decides
# what a cause does.
CI_CAUSES = ("pr", "base", "flaky", "environment")
CI_INTENTS = ("regression", "test-encodes-old-behaviour", "unclear")

_CI_DIAGNOSIS_HEADING_RE = re.compile(r"^##\s+Diagnosis\s*$", re.IGNORECASE)
_CI_DIAGNOSIS_CODE_RE = re.compile(r"^code:\s*AMBIGUOUS\b", re.IGNORECASE)
# The tests field: one or more backticked ids, comma-separated, or the literal `(none identified)`.
_CI_DIAGNOSIS_TESTS = r"(`[^`]+`(?:\s*,\s*`[^`]+`)*|\(none identified\))"
_CI_DIAGNOSIS_LINE_RE = re.compile(
    r"^-\s+`([^`]+)`\s+·\s+cause:\s*(\S+)\s+·\s+intent:\s*(\S+)\s+·\s+tests:\s*" + _CI_DIAGNOSIS_TESTS
    + r"\s+—\s+(\S.*?)\s*$"
)
# A line that looks like a diagnosis line, read loosely: inside the section, a bullet naming a backticked check or
# any line carrying a `cause:` field; outside it, only a line carrying a `cause:` field, since the sub-agent's prose
# may bullet backticked paths. Such a line lands in `unparsed` when it fails the grammar, or sits outside the section.
_CI_DIAGNOSIS_LIKE_RE = re.compile(r"^[-*+]\s+`[^`]+`|·\s*cause:", re.IGNORECASE)
_CI_DIAGNOSIS_CAUSE_FIELD_RE = re.compile(r"·\s*cause:", re.IGNORECASE)


def scan_ci_diagnosis(text):
    """Scan the CI diagnosis verdict. Returns `{"present", "ambiguous", "entries", "unparsed"}`:

      - `present` — the `## Diagnosis` section exists.
      - `ambiguous` — it carries a `code: AMBIGUOUS` line; the caller then reads no entry's verdict.
      - `entries` — `{"check", "cause", "intent", "tests", "evidence"}` dicts in source order, one per valid line:
        `cause` one of `CI_CAUSES` and `intent` one of `CI_INTENTS` (both stored lowercase) on a `pr` line, `None`
        on any other cause; `tests` the backticked ids in order, `[]` for `(none identified)`. A check named twice
        is kept twice: whether two lines conflict is the caller's call (`ci_failures.py route`).
      - `unparsed` — verbatim lines that did not parse: inside the section, a diagnosis-shaped line (a bullet naming
        a backticked check, or any line carrying a `cause:` field) with an unknown cause, a `pr` line with no valid
        intent (`-` included), a non-`pr` line with an intent, a malformed tests field or no evidence; outside the
        section, any line carrying a `cause:` field, which the caller must not read as a verdict.

    Prose inside or outside the section is ignored. Never raises."""
    lines = (text or "").splitlines() if isinstance(text, str) else []
    start = next((i for i, line in enumerate(lines) if _CI_DIAGNOSIS_HEADING_RE.match(line.strip())), None)
    end = None
    if start is not None:
        end = next((j for j in range(start + 1, len(lines)) if re.match(r"^##(?!#)", lines[j])), len(lines))
    entries, unparsed, ambiguous = [], [], False
    for index, raw_line in enumerate(lines):
        stripped = raw_line.strip()
        if not stripped:
            continue
        inside = start is not None and start < index < end
        if not inside:
            if index != start and _CI_DIAGNOSIS_CAUSE_FIELD_RE.search(stripped):
                unparsed.append(stripped)
            continue
        if _CI_DIAGNOSIS_CODE_RE.match(stripped):
            ambiguous = True
            continue
        match = _CI_DIAGNOSIS_LINE_RE.match(stripped)
        entry = None
        if match:
            cause, intent = match.group(2).lower(), match.group(3).lower()
            if cause == "pr" and intent in CI_INTENTS:
                entry_intent = intent
            elif cause in CI_CAUSES and cause != "pr" and intent == "-":
                entry_intent = None
            else:
                cause = None
            if cause is not None:
                tests_field = match.group(4)
                tests = [] if tests_field == "(none identified)" else re.findall(r"`([^`]+)`", tests_field)
                entry = {"check": match.group(1).strip(), "cause": cause, "intent": entry_intent,
                         "tests": [t.strip() for t in tests], "evidence": match.group(5).strip()}
        if entry is not None:
            entries.append(entry)
        elif _CI_DIAGNOSIS_LIKE_RE.search(stripped):
            unparsed.append(stripped)
    return {"present": start is not None, "ambiguous": ambiguous, "entries": entries, "unparsed": unparsed}


# ============================================================================================
# The review-loop record (a PR's loop comment) — import-only, NO subcommand and NO decision code
# ============================================================================================
#
# skills/_shared/review-loop-record.md: the resolver's loop comment opens with the marker, then one
# `- R<phase>.<seq> · …` line per classified finding and one `Review runs:` line per loop pass. Read
# by `scripts/review_report.py` (the `review-report` tool, and `prep_setup.py --repo` through it)
# through `scan_review_loop`, and by `scripts/prep_resolver.py` for `facts.interrupted`
# (`scan_interrupted` for the record, `scan_review_loop`'s `runs` for its retirement). A loop
# comment written before the marker is read leniently as `legacy`: only the shapes the resolver's
# step 8 already fixed (`Settled (not addressed):` entries, `Defect fixes:` lines) and the phase and
# round headings, never its prose items — their parentheticals were never pinned. Never raises. In
# `scan_review_loop` a finding-shaped or `Review runs:`-led line that fails the grammar lands in
# `unparsed`, and an `Interrupted:` line is skipped; `scan_interrupted` returns `None` when the first
# `Interrupted:` line fails its grammar.
REVIEW_LOOP_MARKER = "<!-- review-loop:v1 -->"

# The evaluator's verdict record (skills/_shared/verdict-record.md; `carry_forward.VERDICT_MARKER` is this constant).
# It quotes the PR body's `## Summary` verbatim as its squash body, so a summary with loop-shaped lines would scan as
# a `legacy` loop comment: the review-loop readers skip the whole comment (#287, F1 on PR #293).
VERDICT_RECORD_MARKER = "<!-- evaluator-verdict:v1 -->"


def is_verdict_record(comment_text):
    """Whether a comment is a verdict record: its first non-blank line is `VERDICT_RECORD_MARKER`. Never raises."""
    lines = (comment_text or "").strip().splitlines()
    return bool(lines) and lines[0].strip() == VERDICT_RECORD_MARKER

# The closed sets, in review-loop-record.md's table order (the contract test pins both).
REVIEW_BUCKETS = (
    "addressable",
    "pre-existing",
    "no-shown-cost",
    "explicitly-deferred",
    "decision-required",
    "grounding-violation",
    "plan-settled",
    "refuted",
    "deferred-by-plan",
)
REVIEW_PROVENANCES = ("introduced", "adjacent", "pre-existing")
REVIEW_TIERS = ("defect", "polish")
# `ledger` stands for the `ledger P<phase>.<seq>` form, whose id rides in `ledger_id`.
REVIEW_ACTIONS = ("fixed", "ledger", "settled", "deferred", "decision")
REVIEW_SOURCES = ("review", "cold-read", "evaluator", "human")
REVIEW_CHECKS = ("upheld", "overturned")
REVIEW_EXITS = ("settled", "accepted", "re-plan", "restructure", "abort", "interrupted", "budget")

_REVIEW_FINDING_RE = re.compile(r"^-\s*R(\d+)\.(\d+)\s*·\s*(.*)$")
# Finding-shaped: a bullet led by `R<digit>`, so a near-miss is reported rather than skipped.
_REVIEW_FINDING_LIKE_RE = re.compile(r"^[-*+]\s*R\d")
_REVIEW_FIELD_SEP = "·"
_REVIEW_ITEM_SEP = " — "
_REVIEW_LEDGER_ACTION_RE = re.compile(r"^ledger (P(\d+)\.(\d+))$")
_REVIEW_CLASS_KEY_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+){0,4}$")
# A site is one file path: no whitespace and no `:` — never `path:line` (the ledger's durable-anchor
# rule) and never `path:symbol` (a `Defect fixes:` site), which would split one file's counts.
_REVIEW_SITE_RE = re.compile(r"^[^\s:]+$")
_REVIEW_RUNS_RE = re.compile(r"^Review runs:\s*phase\s+(\d+)\s*·\s*(\d+)\s*·\s*([a-z-]+)\s*$")
_REVIEW_RUNS_LIKE_RE = re.compile(r"^Review runs:", re.IGNORECASE)
# `## Review loop — phase <N>` is the pinned heading; `## Phase <N> review loop` is a shape some
# pre-contract comments used, read for legacy round counts only.
_REVIEW_PHASE_HEADING_RE = re.compile(
    r"^##(?!#)\s*(?:Review loop\s*[—–-]+\s*phase\s+(\d+)|Phase\s+(\d+)\s+review loop)\b", re.IGNORECASE
)
_REVIEW_ROUND_HEADING_RE = re.compile(r"^###(?!#)\s*Round\b", re.IGNORECASE)
# Pre-contract comments also opened a round with a bold `**Round <k>**` line; read on legacy only, where
# the heading was never pinned (the record format's round is always `### Round <k>`).
_REVIEW_LEGACY_ROUND_RE = re.compile(r"^\*\*Round\s+\d+\b", re.IGNORECASE)
_REVIEW_SETTLED_HEAD = "Settled (not addressed):"
_REVIEW_SETTLED_ENTRY_RE = re.compile(r"^-\s*([a-z-]+)\s*—\s*(.+)$")
# The block's three lead words (review-fix-round.md step 8): any other bullet is prose that follows it.
_REVIEW_SETTLED_BUCKETS = ("plan-settled", "deferred-by-plan", "refuted")
_REVIEW_SETTLED_CHECK_RE = re.compile(r"—\s*check:\s*upheld\b")
_REVIEW_SETTLED_REPEATS_RE = re.compile(r"\(×\s*(\d+)[^)]*\)\s*$")
_REVIEW_DEFECT_FIXES_RE = re.compile(r"^Defect fixes:\s*phase\s+(\d+)\s*@\s*([0-9a-f]{7,40})\s*[—–-]+\s*(.*)$")
_REVIEW_LEGACY_TRIGGERS = (_REVIEW_SETTLED_HEAD, "Defect fixes: phase", "Cold read: phase")


def _parse_review_finding(stripped):
    """One finding line → its dict, or None when it fails the grammar."""
    match = _REVIEW_FINDING_RE.match(stripped)
    if match is None:
        return None
    head, sep, item = match.group(3).partition(_REVIEW_ITEM_SEP)
    item = item.strip()
    if not sep or not item:
        return None
    fields = [part.strip() for part in head.split(_REVIEW_FIELD_SEP)]
    if len(fields) not in (7, 8):
        return None
    bucket, provenance, tier, action, source, class_field, site_field = fields[:7]
    check_field = fields[7] if len(fields) == 8 else None
    ledger = _REVIEW_LEDGER_ACTION_RE.match(action)
    if ledger:
        action, ledger_id = "ledger", ledger.group(1)
    else:
        ledger_id = None
    if not class_field.startswith("class:") or not site_field.startswith("site:"):
        return None
    class_key = class_field[len("class:"):].strip()
    site = site_field[len("site:"):].strip()
    check = None
    if check_field is not None:
        if not check_field.startswith("check:"):
            return None
        check = check_field[len("check:"):].strip()
    valid = (
        bucket in REVIEW_BUCKETS
        and provenance in REVIEW_PROVENANCES
        and tier in REVIEW_TIERS
        and action in REVIEW_ACTIONS
        and source in REVIEW_SOURCES
        and _REVIEW_CLASS_KEY_RE.match(class_key)
        and (site == "(none)" or _REVIEW_SITE_RE.match(site))
        and (check is None or check in REVIEW_CHECKS)
    )
    if not valid:
        return None
    return {
        "id": "R%s.%s" % (match.group(1), match.group(2)),
        "phase": int(match.group(1)),
        "seq": int(match.group(2)),
        "bucket": bucket,
        "provenance": provenance,
        "tier": tier,
        "action": action,
        "ledger_id": ledger_id,
        "source": source,
        "class_key": class_key,
        "site": None if site == "(none)" else site,
        "check": check,
        "item": item,
        "line": stripped,
    }


def _parse_settled_entry(stripped):
    match = _REVIEW_SETTLED_ENTRY_RE.match(stripped)
    if match is None or match.group(1) not in _REVIEW_SETTLED_BUCKETS:
        return None
    repeats = _REVIEW_SETTLED_REPEATS_RE.search(stripped)
    return {
        "bucket": match.group(1),
        "item": match.group(2).split(_REVIEW_ITEM_SEP)[0].strip(),
        "check": "upheld" if _REVIEW_SETTLED_CHECK_RE.search(stripped) else None,
        "repeats": int(repeats.group(1)) if repeats else 1,
    }


def absent_review_loop():
    """The scan of a comment that is not a loop comment. A factory, as `absent_polish` is."""
    return {
        "format": None,
        "phase_headings": [],
        "findings": [],
        "runs": [],
        "settled": [],
        "defect_fixes": [],
        "unparsed": [],
    }


def scan_review_loop(comment_text):
    """Scan one PR comment for the review-loop record. Returns
    `{"format", "phase_headings", "findings", "runs", "settled", "defect_fixes", "unparsed"}`:

      - `format` — `"record"` when the first non-blank line is `REVIEW_LOOP_MARKER`; `"legacy"` when
        the comment carries a phase heading or a `Settled (not addressed):` / `Defect fixes: phase` /
        `Cold read: phase` line; else `None`, and every list is empty. A verdict record
        (`is_verdict_record`) is always `None`, whatever its squash body holds.
      - `phase_headings` — `{"phase", "rounds"}` per phase heading in order, `rounds` counting the
        `### Round` headings under it (and, on a legacy comment, `**Round <k>**` lines); rounds before
        the first heading open a `phase: None` entry.
      - `findings` — record only: one dict per valid finding line (`id`, `phase`, `seq`, `bucket`,
        `provenance`, `tier`, `action`, `ledger_id`, `source`, `class_key`, `site`, `check`,
        `item`, and `line`, the line verbatim). `site` is `None` for `site: (none)`.
      - `runs` — record only: `{"phase", "count", "exit"}` per `Review runs:` line.
      - `settled` — `{"bucket", "item", "check", "repeats"}` per `Settled (not addressed):` entry.
      - `defect_fixes` — `{"phase", "sha", "sites"}` per `Defect fixes:` line, `sites` verbatim.
      - `unparsed` — record only: finding-shaped or `Review runs:`-led lines that fail the grammar,
        and a finding line repeating an id already seen. `Security review:` and `Finalisation:`
        summary lines are neither.

    Never raises.
    """
    if is_verdict_record(comment_text):
        return absent_review_loop()
    lines = [line.strip() for line in (comment_text or "").splitlines()]
    first = next((line for line in lines if line), None)
    if first == REVIEW_LOOP_MARKER:
        fmt = "record"
    elif any(
        _REVIEW_PHASE_HEADING_RE.match(line) or line.startswith(_REVIEW_LEGACY_TRIGGERS) for line in lines
    ):
        fmt = "legacy"
    else:
        return absent_review_loop()

    scan = absent_review_loop()
    scan["format"] = fmt
    seen_ids, in_settled = set(), False
    for line in lines:
        if not line:
            # The block is one run of lines; prose after a blank line is never one of its entries.
            in_settled = False
            continue
        heading = _REVIEW_PHASE_HEADING_RE.match(line)
        if heading:
            in_settled = False
            scan["phase_headings"].append({"phase": int(heading.group(1) or heading.group(2)), "rounds": 0})
            continue
        if _REVIEW_ROUND_HEADING_RE.match(line) or (fmt == "legacy" and _REVIEW_LEGACY_ROUND_RE.match(line)):
            in_settled = False
            if not scan["phase_headings"]:
                scan["phase_headings"].append({"phase": None, "rounds": 0})
            scan["phase_headings"][-1]["rounds"] += 1
            continue
        if line == _REVIEW_SETTLED_HEAD:
            in_settled = True
            continue
        if in_settled:
            entry = _parse_settled_entry(line) if line.startswith("-") else None
            if entry is not None:
                scan["settled"].append(entry)
                continue
            in_settled = False
        fixes = _REVIEW_DEFECT_FIXES_RE.match(line)
        if fixes:
            scan["defect_fixes"].append(
                {
                    "phase": int(fixes.group(1)),
                    "sha": fixes.group(2),
                    "sites": [site.strip() for site in fixes.group(3).split(";") if site.strip()],
                }
            )
            continue
        if fmt != "record":
            continue
        runs = _REVIEW_RUNS_RE.match(line)
        if runs and runs.group(3) in REVIEW_EXITS:
            scan["runs"].append({"phase": int(runs.group(1)), "count": int(runs.group(2)), "exit": runs.group(3)})
        elif _REVIEW_RUNS_LIKE_RE.match(line):
            scan["unparsed"].append(line)
        elif _REVIEW_FINDING_LIKE_RE.match(line):
            finding = _parse_review_finding(line)
            if finding is None or finding["id"] in seen_ids:
                scan["unparsed"].append(line)
            else:
                seen_ids.add(finding["id"])
                scan["findings"].append(finding)
    return scan


# An interrupted pass's resume seed (#155): `Interrupted: phase <N> @ <40-hex HEAD> · build — <note>`, or
# `… · changes from <40-hex entry SHA> — <note>` when the wrap-up landed during a changes-required round.
_REVIEW_INTERRUPTED_RE = re.compile(
    r"^Interrupted:\s*phase\s+(\d+)\s*@\s*(\S+)\s*·\s*(build|changes\s+from\s+(\S+))\s+—\s+(\S.*)$"
)
_REVIEW_INTERRUPTED_LIKE_RE = re.compile(r"^Interrupted:", re.IGNORECASE)


def scan_interrupted(comment_text):
    """The first `Interrupted:` line of a marker-led loop comment (skills/_shared/review-loop-record.md
    "Interrupted passes") as `{"phase", "sha", "kind", "entry", "note"}` — `kind` `build` or `changes`,
    `entry` the changes record's entry SHA (`None` for `build`) — or `None`: no marker, no such line, or
    a first such line that fails the grammar (an unknown kind, a `changes` line without
    `from <40-hex>`, or a SHA that is not exactly 40 lowercase hex characters, as `scan_security` treats
    `Reviewed:`, so a short SHA never names a commit to resume from). Whether the comment's author is
    trusted is the caller's fact. Never raises."""
    lines = [line.strip() for line in (comment_text or "").splitlines()]
    first = next((line for line in lines if line), None)
    if first != REVIEW_LOOP_MARKER:
        return None
    for line in lines:
        if not _REVIEW_INTERRUPTED_LIKE_RE.match(line):
            continue
        match = _REVIEW_INTERRUPTED_RE.match(line)
        if match is None or not FULL_SHA_RE.fullmatch(match.group(2)):
            return None
        kind = "build" if match.group(3) == "build" else "changes"
        entry = match.group(4)
        if kind == "changes" and not FULL_SHA_RE.fullmatch(entry or ""):
            return None
        return {
            "phase": int(match.group(1)),
            "sha": match.group(2),
            "kind": kind,
            "entry": entry if kind == "changes" else None,
            "note": match.group(5).strip(),
        }
    return None


# ============================================================================================
# `## Stories` checklist parsing (legacy epic body) — import-only, NO subcommand and NO decision code
# ============================================================================================
#
# The `checklist` tier of `skills/_shared/epic-story-hierarchy.md`'s two-tier read: epics filed
# before the native parent/sub-issue relation carry their story set only as `- [ ] #NN — <title>`
# bullets, and with no backfill path they do so for life. Best-effort and non-raising: a line that
# matches neither bullet shape is prose, not a story entry. One copy, shared by the planner and the
# slicer (who read the story set) and `branching.search_parent_epic` (who reads it from the story's
# side — membership in this checklist, never a mention anywhere else in the epic body, is the legacy
# parent edge).
#
# A filed bullet is `#NN`, then either nothing or a separator (`—`, `--`, `-`) and a title: the
# checklist is hand-maintained, so a ticked `- [x] #151` is still story #151. `#NN` followed straight
# by prose (`- [ ] #3 lanes of work`, `- [ ] #151abc`) is NOT a filed story — reading it as one would
# send the planner and slicer to fetch an issue nobody filed (a fatal `gh issue view` on a missing
# number) — so it falls through to a placeholder. The heading is the one `dod_summary` already
# excepts: `## Stories` or `## Stories (…)`, so a hand-annotated heading keeps its story set.
_STORY_FILED_RE = re.compile(r"^-\s*\[( |x|X)\]\s*#(\d+)\s*(?:(?:—|--|-)\s*(.*))?$")
_STORY_PLAIN_RE = re.compile(r"^-\s*\[( |x|X)\]\s*(.+)$")
_LEVEL2_HEADING_RE = re.compile(r"^##(?!#)")


def _is_stories_heading(line):
    match = _ANY_SECTION_HEADING_RE.match(line)
    return bool(match) and bool(_NON_DOD_CHECKLIST_HEADING_RE.match(match.group(1)))


def parse_stories_section(issue_body):
    """An epic body's `## Stories` checklist as `[{"number", "title", "checked"}]`, in source order.
    `number` is `None` for a placeholder bullet (a story not yet filed). No section returns `[]` —
    a fresh epic (native children only) or a non-epic body both legitimately lack one."""
    lines = (issue_body or "").splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if _is_stories_heading(line)), None)
    if start is None:
        return []
    end = next((j for j in range(start, len(lines)) if _LEVEL2_HEADING_RE.match(lines[j])), len(lines))

    entries = []
    for raw_line in lines[start:end]:
        stripped = raw_line.strip()
        filed_match = _STORY_FILED_RE.match(stripped)
        if filed_match:
            entries.append(
                {
                    "number": int(filed_match.group(2)),
                    "title": (filed_match.group(3) or "").strip(),
                    "checked": filed_match.group(1) in ("x", "X"),
                }
            )
            continue
        plain_match = _STORY_PLAIN_RE.match(stripped)
        if plain_match:
            entries.append(
                {
                    "number": None,
                    "title": plain_match.group(2).strip(),
                    "checked": plain_match.group(1) in ("x", "X"),
                }
            )
    return entries


def stories_checklist_lists(issue_body, story_number):
    """Whether `issue_body`'s `## Stories` checklist carries a filed bullet for `story_number` — the
    legacy epic↔story edge. A `#<N>` anywhere else in the body (prose, another section's checklist,
    a placeholder bullet that merely mentions it) is a reference, not membership."""
    number = int(story_number)
    return any(entry["number"] == number for entry in parse_stories_section(issue_body))


# ============================================================================================
# Dispatch
# ============================================================================================


def build_parser():
    parser = argparse.ArgumentParser(
        prog="parse.py",
        description="One parser for the shared GitHub body grammars (architecture.md §2, §3).",
    )
    sub = parser.add_subparsers(dest="subcommand")

    p_dod = sub.add_parser("dod")
    p_dod.add_argument("body_file")
    p_dod.add_argument("--render", action="store_true")

    p_oq = sub.add_parser("oq-links")
    p_oq.add_argument("body_file")

    p_phases = sub.add_parser("phases")
    p_phases.add_argument("body_file")
    p_phases.add_argument("--issue-body", default=None)
    p_phases.add_argument("--files", default=None)

    p_coverage = sub.add_parser("security-coverage")
    p_coverage.add_argument("changed_files")
    p_coverage.add_argument("findings")

    p_rigor = sub.add_parser("rigor-line")
    p_rigor.add_argument("body_file")
    p_rigor.add_argument("--phase", type=int, required=True)
    p_rigor.add_argument("--pass", dest="rigor_pass", required=True)
    p_rigor.add_argument("--ticked", type=int, nargs="*", default=[])
    p_rigor.add_argument("--out", required=True)

    p_test_gate = sub.add_parser("test-gate-line")
    p_test_gate.add_argument("body_file")
    p_test_gate.add_argument("--outcome", required=True)
    p_test_gate.add_argument("--head", required=True)
    p_test_gate.add_argument("--out", required=True)

    return parser


def main(argv):
    parser = build_parser()
    if not argv:
        parser.print_usage(sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    args = parser.parse_args(argv)
    if args.subcommand is None:
        parser.print_usage(sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)

    if args.subcommand == "dod":
        run_dod(args)
    elif args.subcommand == "oq-links":
        run_oq_links(args)
    elif args.subcommand == "phases":
        run_phases(args)
    elif args.subcommand == "security-coverage":
        run_security_coverage(args)
    elif args.subcommand == "rigor-line":
        run_rigor_line(args)
    elif args.subcommand == "test-gate-line":
        run_test_gate_line(args)
    else:  # pragma: no cover — argparse's own subparser choices already exclude this
        parser.print_usage(sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)


if __name__ == "__main__":
    main(sys.argv[1:])
