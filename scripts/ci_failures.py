#!/usr/bin/env python3
"""ci_failures.py — the facts of the resolver's CI step (#283): did checks register on the pushed head, how
did they end, how does each failing check fare on the base tip, the failed jobs' logs, and one route per
failing check from the CI diagnosis verdict.

**Why a script.** Which checks failed, their logs and whether each is also failing on the base tip are what CI
and the base branch already record, so a script reads them (CLAUDE.md "facts by script, meaning by model"). The
model judges only the cause, in the context-blind CI diagnosis sub-agent
(``skills/resolver/references/ci-diagnosis-prompt.md``), and this script — never the model — decides what each
cause does: ``base`` stands only where the base-tip fact shows the check failing there. The procedure that calls
it is ``skills/resolver/references/ci-watch.md``.

Three subcommands, each an always-``ok`` envelope (architecture.md §3) with notices and no decision code; exit 2
on a usage error (a missing or malformed flag, an unreadable ``--status`` / ``--diagnosis`` file). A hard ``gh``
failure the PR read exits on stays a hard failure (non-zero, stderr, no envelope), which the CI step treats as a
skip. Only ``gh`` is spawned, through ``pipelib.process``.

**Outside text and the scratch dir** (SEC-1–3 on PR #284). A check name, a test id and a log line are outside text:
a status context's name is anyone's with commit-status write access, and a log prints whatever a test printed. So
``route`` sends a ``pr`` check to ``reproduce`` only when every test id matches :data:`SAFE_TEST_ID_RE` (inert when
single-quoted on a shell line), and lists in ``search_terms`` only the name and ids safe to single-quote for a
known-issue search. The scratch dir is a fixed ``/tmp`` path another local account could create first, so every
subcommand refuses one it does not own or that is world-writable (:func:`scratch_trusted`): ``status`` reads
``presence: unknown`` with ``CI_SCRATCH_UNTRUSTED`` and writes nothing, and ``logs`` / ``route`` exit 2 on such a
``--status`` or ``--diagnosis`` file or its directory, or (``logs``) such a ``--scratch`` dir.

**``status <owner/repo> <pr> --head <40-hex> --base-ref <branch> --scratch <dir> [--expect-ci]``.** Reads the PR
through ``gh_pr_gather.build_pr_facts`` and the base tip's check rollup in one ``gh api graphql`` call
(``repository.ref(qualifiedName: "refs/heads/<base-ref>")``, owner, name and ref passed as variables, never
spliced into the query). Both are classified by the shared ``ci_rollup`` classifier, so the evaluator and this
script cannot disagree about a rollup. The payload, also written to ``<scratch>/ci/status.json``:

- ``status_path`` — the path of that written ``status.json``, which ``logs`` and ``route`` take as ``--status``.

- ``head`` — ``sha`` (the PR's ``headRefOid`` as read, ``null`` when unread) and ``matches`` (it equals
  ``--head``). The CI step ends on ``matches: false``: the PR was not read (``AUTH_REQUIRED``: ``sha`` ``null``,
  ``presence: unknown``), the PR head moved to a commit this session did not push, or GitHub still reports an older
  head after the bounded re-read.
- ``ci`` — ``class`` (``ci_rollup.classify`` of the head rollup as read: ``green`` / ``red`` / ``pending`` /
  ``none``, ``null`` when the PR was not read), ``fail_checks`` (its failing names) and ``registered`` (the head
  rollup is non-empty). An empty rollup is ``none`` here, not the evaluator's ``pending``: ``presence`` carries
  whether that means "no CI" or "not registered yet".
- ``base`` — ``ref``, ``sha`` (the tip's oid, ``null`` when unread), ``read`` (the rollup was read whole),
  ``class`` (``null`` unless ``read``) and ``has_checks``. A tip with no rollup at all reads ``read: true`` with no
  checks. A rollup with more than :data:`BASE_PAGE_SIZE` contexts is truncated: ``read: false`` (every
  ``base_result`` then reads ``unread``) and ``has_checks: true``, with ``CI_BASE_UNREAD``. A failed call, a
  reply that is not UTF-8 or does not parse, or a missing ref is ``read: false``, ``has_checks: false``, with
  ``CI_BASE_UNREAD``.
- ``presence`` — one of :data:`PRESENCES`: ``checks`` (the head rollup has any check), else ``not-registered``
  (the base tip has checks), else ``no-ci`` (the base tip read cleanly with none), else ``unknown`` (the base read
  failed). A PR read that returned a decision (``AUTH_REQUIRED``) is not forwarded: ``presence: unknown`` with
  ``CI_HEAD_UNREAD``.
- ``failing[]`` — one entry per failing head check while ``ci.class`` is ``red`` (as ``fail_checks`` is filled
  only then; a pending rollup has no settled failure yet): ``check`` (the identifier the diagnosis and ``route``
  use, unique among the entries: the ``name``; ``<workflow> / <name>`` when two failing entries share a name; and,
  when that still collides — one workflow's job failing twice on the head, from a ``push`` and a ``pull_request``
  run — `` #<k>`` appended in rollup order, ``k`` from 1), ``name``, ``workflow``
  (``null`` for a status context or a check run with none), ``kind`` (``check-run`` / ``status-context``),
  ``run_id`` and ``job_id`` (digits only, parsed from a GitHub Actions ``detailsUrl``
  ``https://github.com/<owner>/<repo>/actions/runs/<run>/job/<job>``, else ``null``) and ``base_result``.

``base_result`` is one of :data:`BASE_RESULTS`, from the base-tip entries matching the check — a check run on
(workflow, name), a status context on its context — classified by ``ci_rollup.classify_entry``: ``failing`` when
every match fails, ``passing`` when every match passes, ``pending`` when any is still running or the matches
disagree (mixed evidence is never ``failing``), ``absent`` with no match, ``unread`` when the base rollup was not
read whole.

``--expect-ci`` re-reads the PR, ``ci_rollup.EXPECT_CI_TRIES`` times ``ci_rollup.EXPECT_CI_DELAY`` seconds apart
(read at call time, so a patch reaches it), until the PR reports ``--head`` **and** a check has registered on it —
a just-pushed head can lag on both. After the last read with no check on the head, ``CI_NOT_REGISTERED``.

**``logs <owner/repo> --status <status.json> --scratch <dir>``.** For each ``failing[]`` entry with a ``job_id``,
``gh run view --job <job_id> --log-failed --repo <owner/repo>`` (gh ≥ 2.40, no capability gate), written to
``<scratch>/ci/<n>-<slug>.log`` with its last :data:`LOG_SLICE_LINES` lines in ``<n>-<slug>.slice.log`` (``<n>``
the 1-based entry index, ``<slug>`` the check name reduced to ``[a-z0-9-]``, at most :data:`SLUG_MAX` characters,
so no name can reach outside the dir). Per entry: ``check``, ``log`` (``fetched`` / ``unavailable``),
``log_path``, ``slice_path``, ``log_bytes`` and ``reason`` (``null`` when fetched; ``no-actions-job`` with no job
id — a status context or a non-Actions check; ``fetch-failed`` on a failed or undecodable ``gh`` call, with
``CI_LOGS_UNAVAILABLE``). **No log text ever enters the envelope**: a log is data that reaches a prompt by path.

**``route --status <status.json> --diagnosis <verdict.md>``.** Reads the verdict through
``parse.scan_ci_diagnosis`` and gives each ``failing[]`` entry one route from :data:`ROUTES`, with a ``reason``
from :data:`ROUTE_REASONS` (``null`` on ``reproduce`` and ``known-failure``): cause ``pr`` with a readable intent and every test id
safe → ``reproduce`` (an unsafe id → ``card`` · ``unreadable``); cause ``base`` with ``base_result: failing`` → ``known-failure``; every other case → ``card`` —
``base`` without that fact (``base-not-failing``), ``flaky`` or ``environment`` (``unverified-cause``), and
(``unreadable``) a check the verdict omits, names twice with a different cause or intent, or names on a line that
did not parse. A verdict line names an entry by its ``check``, or by its bare ``name`` / ``<workflow> / <name>``
when the name is unique among the failing entries. An unparsed diagnosis line naming no failing check, a verdict
with no ``## Diagnosis`` section, and ``code: AMBIGUOUS`` route every entry ``card`` · ``unreadable``: a verdict
that cannot be read gets no automatic fix. Two lines naming one check with the same cause and intent are one
verdict, their tests joined. Payload: ``readable`` (the section is present and not ``AMBIGUOUS``), ``routes[]``
(``{check, name, workflow, cause, intent, tests, route, reason, search_terms}``, ``cause`` / ``intent`` /
``tests`` as the verdict read, ``null`` when unread, ``search_terms`` the entry's name and tests safe to single-quote,
``[]`` on an unread verdict) and ``unmatched`` (verdict lines' checks that name no failing entry).
"""

import argparse
import json
import os
import re
import stat
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_rollup  # noqa: E402  (the shared CI check-rollup classifier, #283)
import gh_pr_gather  # noqa: E402
import parse  # noqa: E402
from pipelib import atomic, process  # noqa: E402
from pipelib.envelope import EXIT_OK, EXIT_USAGE_ERROR, emit_ok  # noqa: E402

PRESENCES = ("checks", "no-ci", "not-registered", "unknown")
BASE_RESULTS = ("failing", "passing", "pending", "absent", "unread")
ROUTES = ("reproduce", "known-failure", "card")
ROUTE_REASONS = ("base-not-failing", "unverified-cause", "unreadable")

# How many lines of a failed job's log the slice keeps: the tail, where a test runner prints its failures.
LOG_SLICE_LINES = 400
# The longest slug a check name becomes in a log file name.
SLUG_MAX = 60
# The base tip's rollup page: more contexts than this is a truncated read, never a partial one.
BASE_PAGE_SIZE = 100

CI_HEAD_UNREAD = "CI_HEAD_UNREAD"
CI_SCRATCH_UNTRUSTED = "CI_SCRATCH_UNTRUSTED"
CI_BASE_UNREAD = "CI_BASE_UNREAD"
CI_LOGS_UNAVAILABLE = "CI_LOGS_UNAVAILABLE"

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
# A test id a reproduction command may carry (SEC-1 on PR #284): the forms runners name tests by (a suite, a method, a
# spec path and line, a parametrised case) and nothing a shell reads specially, so a single-quoted id is inert. A check
# name or log line is outside text — a status context's name is anyone's with status write access — so an id that
# does not match is never run: its check routes to the card.
SAFE_TEST_ID_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./:,=+@#\[\]-]*$")
# A known-issue search term (SEC-2 on PR #284): single-quoted on the shell line, so it may hold spaces and brackets but
# never a quote, a backslash, a dollar sign, a backtick or a control character.
_SEARCH_SAFE_RE = re.compile(r"^[A-Za-z0-9 _./:,=+@#()\[\]-]+$")
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_ACTIONS_JOB_URL_RE = re.compile(r"^https://github\.com/[^/\s]+/[^/\s]+/actions/runs/(\d+)/job/(\d+)(?:[/?#]\S*)?$")

_BASE_QUERY = (
    "query($owner: String!, $name: String!, $qualifiedName: String!) { repository(owner: $owner, name: $name) "
    "{ ref(qualifiedName: $qualifiedName) { target { oid ... on Commit { statusCheckRollup { contexts(first: %d) "
    "{ pageInfo { hasNextPage } nodes { __typename ... on CheckRun { name status conclusion "
    "checkSuite { workflowRun { workflow { name } } } } ... on StatusContext { context state } } } } } } } } }"
    % BASE_PAGE_SIZE
)


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------


def scratch_trusted(path):
    """True when ``path`` exists, is owned by this process's user and is not world-writable (SEC-3 on PR #284).

    The scratch dir is a fixed ``/tmp`` path another local account could create first, and a file planted there
    would become a route or a test command; ``board_history``'s history cache uses the same owner rule for the same
    reason. Group write is allowed: under a user-private group (umask 002, Ubuntu's default) every file the session
    writes is group-writable, and that group admits no other account. Where the platform has no ``getuid`` the owner
    part is not checked."""
    try:
        st = os.lstat(str(path))
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return False
    getuid = getattr(os, "getuid", None)
    if getuid is not None and st.st_uid != getuid():
        return False
    return not st.st_mode & 0o002


def _untrusted_scratch(*paths):
    """The first of ``paths`` that is not :func:`scratch_trusted`, else ``None``."""
    return next((str(path) for path in paths if not scratch_trusted(path)), None)


def _workflow(value):
    """A workflow name, ``None`` when absent or empty, so a non-Actions check matches on ``None`` both sides."""
    return value if isinstance(value, str) and value else None


def _head_entry_key(entry):
    """``(kind, workflow, name)`` of a head rollup entry (``gh pr view``'s shape)."""
    if entry.get("__typename") == "StatusContext" or ("context" in entry and "name" not in entry):
        return "status-context", None, entry.get("context") or "(unnamed check)"
    return "check-run", _workflow(entry.get("workflowName")), entry.get("name") or "(unnamed check)"


def _base_entry_key(node):
    """``(kind, workflow, name)`` of a base-tip GraphQL context node."""
    if node.get("__typename") == "StatusContext":
        return "status-context", None, node.get("context") or "(unnamed check)"
    workflow = ((((node.get("checkSuite") or {}).get("workflowRun") or {}).get("workflow")) or {}).get("name")
    return "check-run", _workflow(workflow), node.get("name") or "(unnamed check)"


def _read_base(repo, base_ref, cwd):
    """``(base, nodes, notices)`` — the base tip's rollup: the ``base`` payload dict and its context nodes."""
    owner, name = repo.split("/", 1)
    base = {"ref": base_ref, "sha": None, "read": False, "class": None, "has_checks": False}
    try:
        result = process.run(
            ["gh", "api", "graphql", "-f", "owner=%s" % owner, "-f", "name=%s" % name,
             "-f", "qualifiedName=refs/heads/%s" % base_ref, "-f", "query=%s" % _BASE_QUERY],
            cwd=cwd,
        )
    except UnicodeDecodeError:
        return base, [], ["%s: the base tip's checks were not read (the reply was not UTF-8)" % CI_BASE_UNREAD]
    if result.returncode != 0:
        return base, [], ["%s: the base tip's checks were not read (gh exit %d)" % (CI_BASE_UNREAD, result.returncode)]
    try:
        target = ((json.loads(result.stdout).get("data") or {}).get("repository") or {}).get("ref") or {}
        target = target.get("target")
    except (ValueError, AttributeError):
        target = None
    if not isinstance(target, dict):
        return base, [], ["%s: the base tip `%s` was not found or its reply did not parse" % (CI_BASE_UNREAD, base_ref)]
    base["sha"] = target.get("oid")
    rollup = target.get("statusCheckRollup") or {}
    contexts = rollup.get("contexts") or {}
    nodes = [node for node in (contexts.get("nodes") or []) if isinstance(node, dict)]
    if (contexts.get("pageInfo") or {}).get("hasNextPage"):
        base["has_checks"] = True
        return base, [], ["%s: the base tip has more than %d checks, so its rollup was not read whole"
                          % (CI_BASE_UNREAD, BASE_PAGE_SIZE)]
    base["read"] = True
    base["has_checks"] = bool(nodes)
    base["class"] = ci_rollup.classify(nodes)[0]
    return base, nodes, []


def _base_result(key, base, base_nodes):
    if not base["read"]:
        return "unread"
    matches = [ci_rollup.classify_entry(node) for node in base_nodes if _base_entry_key(node) == key]
    if not matches:
        return "absent"
    if any(cls == ci_rollup.ENTRY_RUNNING for cls in matches):
        return "pending"
    if all(cls == ci_rollup.ENTRY_FAILING for cls in matches):
        return "failing"
    if all(cls == ci_rollup.ENTRY_PASSING for cls in matches):
        return "passing"
    return "pending"  # mixed failing and passing evidence is never `failing`


def _job_ids(details_url):
    match = _ACTIONS_JOB_URL_RE.match(details_url) if isinstance(details_url, str) else None
    return (match.group(1), match.group(2)) if match else (None, None)


def _failing_entries(rollup, base, base_nodes):
    keyed = [(entry, _head_entry_key(entry)) for entry in rollup
             if ci_rollup.classify_entry(entry) == ci_rollup.ENTRY_FAILING]
    name_counts = {}
    for _entry, (_kind, _workflow_name, name) in keyed:
        name_counts[name] = name_counts.get(name, 0) + 1
    checks = []
    for _entry, (_kind, workflow, name) in keyed:
        checks.append("%s / %s" % (workflow, name) if name_counts[name] > 1 and workflow else name)
    check_counts, seen = {}, {}
    for check in checks:
        check_counts[check] = check_counts.get(check, 0) + 1
    failing = []
    for (entry, key), check in zip(keyed, checks):
        kind, workflow, name = key
        if check_counts[check] > 1:
            seen[check] = seen.get(check, 0) + 1
            check = "%s #%d" % (check, seen[check])
        run_id, job_id = _job_ids(entry.get("detailsUrl")) if kind == "check-run" else (None, None)
        failing.append({
            "check": check, "name": name, "workflow": workflow, "kind": kind, "run_id": run_id, "job_id": job_id,
            "base_result": _base_result(key, base, base_nodes),
        })
    return failing


def build_status(repo, pr, head, base_ref, scratch, expect_ci, cwd=None):
    """``(payload, notices, None)`` — the head's CI and the base tip's, per the module docstring."""
    ci_dir = Path(scratch) / "ci"
    ci_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    untrusted = _untrusted_scratch(scratch, ci_dir)
    if untrusted is not None:
        base = {"ref": base_ref, "sha": None, "read": False, "class": None, "has_checks": False}
        payload = {
            "head": {"sha": None, "matches": False},
            "ci": {"class": None, "fail_checks": [], "registered": False},
            "base": base, "presence": "unknown", "failing": [], "status_path": None,
        }
        return payload, ["%s: %s is not owned by this user or is writable by another account, so nothing is read "
                         "or written there" % (CI_SCRATCH_UNTRUSTED, untrusted)], None

    def read_pr():
        return gh_pr_gather.build_pr_facts(pr, repo, scratch_dir=str(ci_dir), cwd=cwd)

    pr_facts, pr_notices, decision = read_pr()

    def satisfied(facts):
        return facts.get("headRefOid") == head and bool(facts.get("statusCheckRollup"))

    if decision is None and expect_ci:
        for _ in range(ci_rollup.EXPECT_CI_TRIES):
            if satisfied(pr_facts):
                break
            time.sleep(ci_rollup.EXPECT_CI_DELAY)
            pr_facts, pr_notices, decision = read_pr()
            if decision is not None:
                break

    # The last read's notices, as the evaluator's `_reread_until` keeps them.
    notices = list(pr_notices or [])
    base, base_nodes, base_notices = _read_base(repo, base_ref, cwd)
    notices.extend(base_notices)

    if decision is not None:
        notices.append("%s: the PR was not read (%s), so its checks are unknown"
                       % (CI_HEAD_UNREAD, decision.get("code")))
        payload = {
            "head": {"sha": None, "matches": False},
            "ci": {"class": None, "fail_checks": [], "registered": False},
            "base": base, "presence": "unknown", "failing": [],
        }
    else:
        rollup = [entry for entry in (pr_facts.get("statusCheckRollup") or []) if isinstance(entry, dict)]
        ci_class, fail_checks = ci_rollup.classify(rollup)
        head_sha = pr_facts.get("headRefOid")
        if rollup:
            presence = "checks"
        elif base["has_checks"]:
            presence = "not-registered"
        elif base["read"]:
            presence = "no-ci"
        else:
            presence = "unknown"
        if expect_ci and not rollup:
            notices.append("%s: no check registered on %s after %d re-reads"
                           % (ci_rollup.CI_NOT_REGISTERED, head, ci_rollup.EXPECT_CI_TRIES))
        payload = {
            "head": {"sha": head_sha, "matches": head_sha == head},
            "ci": {"class": ci_class, "fail_checks": fail_checks, "registered": bool(rollup)},
            "base": base,
            "presence": presence,
            "failing": _failing_entries(rollup, base, base_nodes) if ci_class == "red" else [],
        }
    payload["status_path"] = str(ci_dir / "status.json")
    atomic.write_text(payload["status_path"], json.dumps(payload, indent=2, sort_keys=True) + "\n", ".status-")
    return payload, notices, None


# ---------------------------------------------------------------------------
# logs
# ---------------------------------------------------------------------------


def _slug(name):
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:SLUG_MAX].strip("-")
    return slug or "check"


def build_logs(repo, status, scratch):
    """``(payload, notices, None)`` — each failing check's log, fetched to the scratch dir, reported by path."""
    ci_dir = Path(scratch) / "ci"
    ci_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    entries, failed = [], []
    failing = [entry for entry in (status.get("failing") or []) if isinstance(entry, dict)]
    for index, entry in enumerate(failing, start=1):
        stem = "%d-%s" % (index, _slug(entry.get("name")))
        out = {"check": entry.get("check"), "log": "unavailable", "log_path": None, "slice_path": None,
               "log_bytes": 0, "reason": None}
        job_id = entry.get("job_id")
        if not (isinstance(job_id, str) and job_id.isdigit()):
            out["reason"] = "no-actions-job"
            entries.append(out)
            continue
        try:
            result = process.run(["gh", "run", "view", "--job", job_id, "--log-failed", "--repo", repo])
            text = result.stdout if result.returncode == 0 else None
        except UnicodeDecodeError:
            text = None
        if text is None:
            out["reason"] = "fetch-failed"
            failed.append(entry.get("check"))
            entries.append(out)
            continue
        log_path, slice_path = ci_dir / (stem + ".log"), ci_dir / (stem + ".slice.log")
        lines = text.splitlines(keepends=True)
        atomic.write_text(log_path, text, ".log-")
        atomic.write_text(slice_path, "".join(lines[-LOG_SLICE_LINES:]), ".slice-")
        out.update({"log": "fetched", "log_path": str(log_path), "slice_path": str(slice_path),
                    "log_bytes": len(text.encode("utf-8"))})
        entries.append(out)
    notices = []
    if failed:
        notices.append("%s: %d failing check(s) had no log fetched" % (CI_LOGS_UNAVAILABLE, len(failed)))
    return {"entries": entries}, notices, None


# ---------------------------------------------------------------------------
# route
# ---------------------------------------------------------------------------


def _names_for(entry, failing):
    """The verdict identifiers that name ``entry``: its ``check``, plus its bare and qualified names when its name
    is unique among the failing entries."""
    names = {entry.get("check")}
    if sum(1 for other in failing if other.get("name") == entry.get("name")) == 1:
        names.add(entry.get("name"))
        if entry.get("workflow"):
            names.add("%s / %s" % (entry["workflow"], entry.get("name")))
    names.discard(None)
    return names


def _card(entry, reason, verdict=None):
    return {
        "check": entry.get("check"), "name": entry.get("name"), "workflow": entry.get("workflow"),
        "cause": verdict["cause"] if verdict else None, "intent": verdict["intent"] if verdict else None,
        "tests": verdict["tests"] if verdict else None, "route": "card", "reason": reason, "search_terms": [],
    }


def build_route(status, diagnosis_text):
    """``(payload, [], None)`` — one route per failing check, per the module docstring."""
    failing = [entry for entry in (status.get("failing") or []) if isinstance(entry, dict)]
    scan = parse.scan_ci_diagnosis(diagnosis_text)
    readable = scan["present"] and not scan["ambiguous"]
    names = [(entry, _names_for(entry, failing)) for entry in failing]
    all_names = set().union(*(n for _e, n in names)) if names else set()
    # An unparsed line poisons each failing check it names in backticks; one naming none poisons every check.
    poisoned, poison_all = set(), False
    for line in scan["unparsed"]:
        ticked = {token.strip() for token in re.findall(r"`([^`]+)`", line)}
        hit = ticked & all_names
        if hit:
            poisoned |= hit
        else:
            poison_all = True
    routes = []
    for entry, entry_names in names:
        verdicts = [v for v in scan["entries"] if v["check"] in entry_names]
        if not readable or poison_all or entry_names & poisoned or not verdicts:
            routes.append(_card(entry, "unreadable"))
            continue
        if len({(v["cause"], v["intent"]) for v in verdicts}) > 1:
            routes.append(_card(entry, "unreadable"))
            continue
        tests = []
        for verdict in verdicts:
            tests.extend(t for t in verdict["tests"] if t not in tests)
        verdict = {"cause": verdicts[0]["cause"], "intent": verdicts[0]["intent"], "tests": tests}
        if verdict["cause"] == "pr" and not all(SAFE_TEST_ID_RE.match(t) for t in tests):
            # A test id a shell would read specially is never run (SEC-1): the check goes to the card.
            route, reason = "card", "unreadable"
        elif verdict["cause"] == "pr":
            route, reason = "reproduce", None
        elif verdict["cause"] == "base":
            route, reason = ("known-failure", None) if entry.get("base_result") == "failing" else ("card",
                                                                                                    "base-not-failing")
        else:
            route, reason = "card", "unverified-cause"
        routes.append({
            "check": entry.get("check"), "name": entry.get("name"), "workflow": entry.get("workflow"),
            "cause": verdict["cause"], "intent": verdict["intent"], "tests": verdict["tests"],
            "route": route, "reason": reason,
            "search_terms": [t for t in [entry.get("name")] + verdict["tests"]
                             if isinstance(t, str) and _SEARCH_SAFE_RE.match(t)],
        })
    unmatched = []
    for verdict in scan["entries"]:
        if verdict["check"] not in all_names and verdict["check"] not in unmatched:
            unmatched.append(verdict["check"])
    return {"readable": readable, "routes": routes, "unmatched": unmatched}, [], None


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _usage(parser, message):
    parser.print_usage(sys.stderr)
    sys.stderr.write("ci_failures.py: error: %s\n" % message)
    sys.exit(EXIT_USAGE_ERROR)


def _require_trusted(parser, path):
    """Exit 2 when ``path`` or its directory is one another account could have written (SEC-3 on PR #284)."""
    if not os.path.lexists(str(path)):
        return  # missing: the read that follows reports it
    untrusted = _untrusted_scratch(Path(path).parent, path)
    if untrusted is not None:
        _usage(parser, "%s: %s is not owned by this user or is writable by another account" % (CI_SCRATCH_UNTRUSTED,
                                                                                               untrusted))


def _read_json_file(parser, path):
    _require_trusted(parser, path)
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _usage(parser, "cannot read %s: %s" % (path, exc))
    if not isinstance(data, dict):
        _usage(parser, "%s is not a status payload" % path)
    return data


def main(argv):
    parser = argparse.ArgumentParser(prog="ci_failures.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="subcommand")
    p_status = sub.add_parser("status")
    p_status.add_argument("repo")
    p_status.add_argument("pr")
    p_status.add_argument("--head", required=True, help="the pushed head, a 40-hex SHA")
    p_status.add_argument("--base-ref", required=True, help="the PR's base branch, bare")
    p_status.add_argument("--scratch", required=True, help="the run scratch dir (facts.scratch)")
    p_status.add_argument("--expect-ci", action="store_true",
                          help="re-read, bounded, until the PR reports --head and a check registers on it")
    p_logs = sub.add_parser("logs")
    p_logs.add_argument("repo")
    p_logs.add_argument("--status", required=True, help="the status payload, <scratch>/ci/status.json")
    p_logs.add_argument("--scratch", required=True)
    p_route = sub.add_parser("route")
    p_route.add_argument("--status", required=True)
    p_route.add_argument("--diagnosis", required=True, help="the CI diagnosis sub-agent's verdict")
    if not argv:
        parser.print_usage(sys.stderr)
        sys.exit(EXIT_USAGE_ERROR)
    args = parser.parse_args(argv)
    if args.subcommand == "status":
        if not _REPO_RE.match(args.repo):
            _usage(parser, "repo must be <owner>/<name>")
        if not args.pr.isdigit() or int(args.pr) < 1:
            _usage(parser, "pr must be a positive number")
        if not _SHA_RE.match(args.head):
            _usage(parser, "--head must be a 40-character lowercase hex SHA")
        if not args.base_ref.strip() or any(ch.isspace() for ch in args.base_ref):
            _usage(parser, "--base-ref must be a bare branch name")
        payload, notices, _ = build_status(args.repo, args.pr, args.head, args.base_ref, args.scratch,
                                           args.expect_ci)
    elif args.subcommand == "logs":
        if not _REPO_RE.match(args.repo):
            _usage(parser, "repo must be <owner>/<name>")
        status = _read_json_file(parser, args.status)
        untrusted = _untrusted_scratch(*(path for path in (args.scratch, Path(args.scratch) / "ci")
                                         if os.path.lexists(str(path))))
        if untrusted is not None:
            _usage(parser, "%s: %s is not owned by this user or is writable by another account"
                   % (CI_SCRATCH_UNTRUSTED, untrusted))
        payload, notices, _ = build_logs(args.repo, status, args.scratch)
    elif args.subcommand == "route":
        status = _read_json_file(parser, args.status)
        _require_trusted(parser, args.diagnosis)
        try:
            diagnosis = Path(args.diagnosis).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            _usage(parser, "cannot read %s: %s" % (args.diagnosis, exc))
        payload, notices, _ = build_route(status, diagnosis)
    else:
        _usage(parser, "a subcommand is required")
    emit_ok(payload=payload, notices=notices)
    sys.exit(EXIT_OK)


if __name__ == "__main__":
    main(sys.argv[1:])
