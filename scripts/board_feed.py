"""board_feed.py — what a prep writes for the read-only board mod (`hooks/`, #116, #215, #272): the feed
file name and its notice, the per-issue phase detail file under ``<scratch>/phases/``, and the issue-body
fact the orientation paragraph hashes.

**Why this module exists.** Two preps feed the board — ``prep_coordinator`` (#116: every story of a run)
and ``prep_resolver`` (#272: the one issue a resolver session builds) — and the mod reads both through the
same guards (`isPhaseFile`, the ``body_sha256`` and ``plan_sha256`` checks), so they must write the same
bytes from one copy. This is the ``story_set.py`` / ``rigor.py`` promotion pattern: one builder, composed
in-process by several preps. There is no CLI surface (no shebang, no ``main()``), exactly like
``branching.py``. Everything here is presentational: no skill or script reads what it writes, and a
failure is a ``None`` or a notice, never a decision.

``prep_coordinator`` keeps every name below as its own (one ``from board_feed import …`` statement), so
its callers and its tests read them as before.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import parse  # noqa: E402
from pipelib import atomic, hashing  # noqa: E402

# The board feed (#116): the last envelope a prep emitted, in its scratch dir.
FEED_FILE = "envelope.json"
NOTICE_BOARD_FEED_UNWRITTEN = "BOARD_FEED_UNWRITTEN"

# The board's phase view (#215): one detail file and one plan-text file per issue, under
# `<scratch>/phases/`, and the closed status set a phase in the detail file carries. The board mod's
# `PhaseStatus` type repeats it (pinned by `BoardLiteralTests`).
PHASE_DIR = "phases"
PHASE_SHIPPED = "shipped"
PHASE_NEXT = "next"
PHASE_PENDING = "pending"
PHASE_STATUSES = (PHASE_SHIPPED, PHASE_NEXT, PHASE_PENDING)
# What the resolver does once a phase ships: highlight it for review and keep building (#257 — `pause`
# before it, which the board mod's `normalisePhaseFile` still reads from an older detail file), continue,
# or end the session.
PHASE_AFTER_HIGHLIGHT = "highlight"
PHASE_AFTER_CONTINUE = "continue"
PHASE_AFTER_END = "end"
PHASE_AFTERS = (PHASE_AFTER_HIGHLIGHT, PHASE_AFTER_CONTINUE, PHASE_AFTER_END)
PHASE_ACTIONLESS_KINDS = ("operator", "decision-only")
# The detail file's `pr_state`: no PR the pipeline continues, a draft, a ready PR, a merged one.
PHASE_PR_NONE, PHASE_PR_DRAFT, PHASE_PR_READY, PHASE_PR_MERGED = "none", "draft", "ready", "merged"
PHASE_PR_STATES = (PHASE_PR_NONE, PHASE_PR_DRAFT, PHASE_PR_READY, PHASE_PR_MERGED)


def phase_after(phase, by_number, last_code):
    """What the resolver does once ``phase`` ships (``skills/resolver/references/phase-continuation.md``
    §1, the operator-phase hard stop): ``end`` for the last code-shipping phase, every operator /
    decision-only phase, and a code-shipping phase whose next phase by number is one; otherwise its
    ``checkpoint`` — ``highlight`` (the parser reports a legacy ``pause`` as ``highlight``, #257) or
    ``continue`` — an absent key read as ``highlight`` (plan-schema.md "The `checkpoint:` phase key").
    "Next by number" is the plan's rule (#215) and approximates the resolver's own, the first unshipped
    phase whose ``depends-on`` is satisfied: the two differ only when the dependency order skips a number,
    and the value is display-only."""
    number = phase.get("number")
    if phase.get("kind") in PHASE_ACTIONLESS_KINDS or number == last_code:
        return PHASE_AFTER_END
    following = by_number.get(number + 1) if isinstance(number, int) else None
    if following is not None and following.get("kind") in PHASE_ACTIONLESS_KINDS:
        return PHASE_AFTER_END
    return phase.get("checkpoint") or PHASE_AFTER_HIGHLIGHT


def _int_list(value):
    """A parsed ``closes-dod`` / ``depends-on`` value as a list of ints: ``(none)`` is ``[]``."""
    return [item for item in value if isinstance(item, int)] if isinstance(value, list) else []


def phase_rows(plan_text, issue_body, pr, pr_body):
    """The board's per-phase detail for one issue (#215): ``{"pr_state", "phases"}``, each phase
    ``{number, title, kind, deliverable, depends_on, checkpoint, closes_dod, status, after, commit,
    annotation}``; ``None`` when the plan has no ``## Phases`` or a malformed one. Pure.

    What shipped: ``pr`` null (no PR the pipeline continues, a gated unit included) → nothing; a
    draft PR → the checked main rows of its ``## Phase tracker``, the selection ``prep_coordinator``'s
    ``_phase_facts`` makes, each with its row's ``commit_sha`` and ``annotation``; a ready or merged PR →
    every phase, with no commit or annotation (no body is fetched for one). The first phase not shipped
    is ``next``, the rest ``pending``. ``closes_dod[].text`` is the issue's DoD bullet text, ``None``
    for an index past the list or a malformed DoD."""
    try:
        phases = parse.parse_phases(plan_text or "")
    except parse._PhasesMalformed:  # noqa: SLF001
        return None
    if not phases:
        return None
    try:
        dod = {bullet["index"]: bullet["text"] for bullet in parse.parse_dod_bullets(issue_body or "")}
    except parse._DodMalformed:  # noqa: SLF001
        dod = {}
    # `ticked`: the draft PR's checked main tracker rows by phase; `all_shipped`: a ready or merged PR.
    ticked, all_shipped = {}, False
    if pr is None:
        pr_state = PHASE_PR_NONE
    elif pr.get("merged"):
        pr_state, all_shipped = PHASE_PR_MERGED, True
    elif pr.get("draft"):
        pr_state = PHASE_PR_DRAFT
        tracker = parse.scan_phase_tracker(pr_body or "")
        ticked = {row["phase"]: row for row in tracker.get("rows") or []
                  if row.get("checked") and not row.get("sub_label")}
    else:
        pr_state, all_shipped = PHASE_PR_READY, True
    by_number = {phase.get("number"): phase for phase in phases}
    code = [phase.get("number") for phase in phases if phase.get("kind") not in PHASE_ACTIONLESS_KINDS]
    last_code = max(code) if code else None
    entries, next_set = [], False
    for phase in phases:
        number = phase.get("number")
        row = ticked.get(number)
        if all_shipped or row is not None:
            status = PHASE_SHIPPED
        elif not next_set:
            status, next_set = PHASE_NEXT, True
        else:
            status = PHASE_PENDING
        entries.append({
            "number": number,
            "title": phase.get("title"),
            "kind": phase.get("kind"),
            "deliverable": phase.get("deliverable"),
            "depends_on": _int_list(phase.get("depends_on")),
            "checkpoint": phase.get("checkpoint"),
            "closes_dod": [{"index": index, "text": dod.get(index)} for index in _int_list(phase.get("closes_dod"))],
            "status": status,
            "after": phase_after(phase, by_number, last_code),
            "commit": (row or {}).get("commit_sha"),
            "annotation": (row or {}).get("annotation"),
        })
    return {"pr_state": pr_state, "phases": entries}


def write_phase_view(scratch_dir, number, plan_text, issue_body, pr, pr_body, who):
    """The envelope's ``phase_view`` for one issue (#215): writes the plan text to
    ``<scratch>/phases/<N>-plan.md`` and the detail document (:func:`phase_rows` plus ``issue``,
    ``plan_path`` and ``plan_sha256``) to ``<scratch>/phases/<N>.json``, atomically, and returns
    ``{path, sha256, total, shipped, next_phase}`` — the envelope carries only the path, the detail
    file's hash and counts, never a title or DoD text. ``None`` with no readable ``## Phases``
    (before touching the scratch dir) or when either write fails, a Unicode encode error included (one
    stderr line, ``<who>: phase view not written: …``, as the feed and history-cache writes do). Never
    raises, a notice or a decision. ``number`` is the issue number as the detail file's ``issue`` carries
    it, an int."""
    rows = phase_rows(plan_text, issue_body, pr, pr_body)
    if rows is None:
        return None
    try:
        folder = Path(scratch_dir) / PHASE_DIR
        folder.mkdir(parents=True, exist_ok=True)
        plan_path = folder / ("%s-plan.md" % number)
        detail_path = folder / ("%s.json" % number)
        # `\n` line endings only: the board hashes the text it reads back against `plan_sha256`, so a
        # host read that translates a GitHub body's `\r\n` must not change what it hashes.
        plan_body = (plan_text or "").replace("\r\n", "\n").replace("\r", "\n")
        plan_bytes = plan_body.encode("utf-8")
        atomic.write_text(plan_path, plan_body, ".phase-plan-")
        detail = {"issue": number, "plan_path": str(plan_path), "plan_sha256": hashing.sha256_hex(plan_bytes)}
        detail.update(rows)
        text = json.dumps(detail, indent=2, ensure_ascii=False) + "\n"
        atomic.write_text(detail_path, text, ".phase-detail-")
    except (OSError, ValueError) as exc:  # ValueError: a Unicode encode error on unpaired surrogates
        sys.stderr.write("%s: phase view not written: %s\n" % (who, exc))
        return None
    pending = [phase["number"] for phase in rows["phases"] if phase["status"] != PHASE_SHIPPED]
    return {
        "path": str(detail_path),
        "sha256": hashing.sha256_hex(text.encode("utf-8")),
        "total": len(rows["phases"]),
        "shipped": len(rows["phases"]) - len(pending),
        "next_phase": pending[0] if pending else None,
    }


def body_facts(scratch_dir, body_text):
    """The target's issue body for the board view's orientation paragraph: always written to
    ``<scratch>/target/body.txt`` (a prep's caller never reads the body from it, so it never sits inline in the
    caller's context), plus ``body_sha256`` of the same UTF-8 bytes — ``{body_bytes, body_mode: "path",
    body_path, body_sha256}``, the keys a forced spill reports. As for the plan text (:func:`write_phase_view`),
    the board hashes the text it reads back against ``body_sha256`` and sends the body to its model only on a
    match, so the text is written with ``\n`` line endings only (a host read that translates a GitHub body's
    ``\r\n`` must not change what it hashes) and atomically (a board read that lands while the next prep
    rewrites the file must never see a torn body, which it would cache as failed). Raises ``OSError`` /
    ``ValueError`` (an unencodable body) from the encode or the write: each prep catches them, leaves the keys
    out and writes one stderr line, so the fact never fails a prep."""
    text = (body_text or "").replace("\r\n", "\n").replace("\r", "\n")
    data = text.encode("utf-8")
    folder = Path(scratch_dir) / "target"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "body.txt"
    atomic.write_text(path, text, ".body-")
    return {"body_bytes": len(data), "body_mode": "path", "body_path": str(path),
            "body_sha256": hashing.sha256_hex(data)}
