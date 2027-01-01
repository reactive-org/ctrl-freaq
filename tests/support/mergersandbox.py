"""A small GitHub for the merger's offline tests (#287): a real git origin and clone, a work worktree per PR, and the
``gh`` shim fixtures rewritten from the origin's current refs before every call.

The shim replays a static manifest, while a merger run moves heads and bases between its calls. So
:meth:`MergerSandbox.publish` writes a fresh fixture case each time, computing each PR's head and its ``behind_by``
from the origin itself. A script under test therefore sees what GitHub would report after the last push or merge."""

import contextlib
import itertools
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import carry_forward
import ci_rollup
import gh_gather
import gh_pr_gather
import merge_route
import plan_parts
import prep_evaluator
import prep_merger
import review_threads
import rigor
from tests.support import envelope_asserts, gitsandbox, shimenv

REPO = "octo/widgets"
VIEWER = "reviewer-bot"
SCRIPTS = shimenv.REPO_ROOT / "scripts"
GREEN = [{"name": "ci/build", "status": "COMPLETED", "conclusion": "SUCCESS"}]
RED = [{"name": "ci/build", "status": "COMPLETED", "conclusion": "FAILURE"}]
CATALOGUE = "<!-- doc-catalogue -->\n- `docs/prd.md` — prd — binding — What it is.\n<!-- /doc-catalogue -->\n"


def git(args, cwd):
    result = subprocess.run(["git"] + args, cwd=str(cwd), capture_output=True, encoding="utf-8", check=False)
    if result.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), result.stderr))
    return result.stdout.strip()


def issue_node(number, repo=REPO):
    return {"number": number, "url": "https://github.com/%s/issues/%d" % (repo, number)}


def resolution_reply(files, verdict="resolved"):
    """The resolving sub-agent's reply."""
    return "## Resolution\nverdict: %s\n%s" % (verdict, "".join("- `%s` — both kept\n" % name for name in files))


def class_reply(kinds):
    """The class sub-agent's reply: each file's mechanical kind, or ``None`` for one that took judgment."""
    return "## Class\n" + "".join("- mechanical · %s — %s: two lists joined\n" % item if item[1] else
                                  "- judgment · %s — one side was dropped\n" % item[0] for item in kinds.items())


def security_reply(files, *findings):
    """The security sub-agent's reply, having read ``files``."""
    return "## Findings\n%s\nCovered:\n%s" % ("".join("%d. %s\n" % item for item in enumerate(findings, 1)),
                                             "".join("- %s\n" % name for name in files))


HOLD = "## Judgment\nverdict: hold\n"
RAISE = "## Judgment\nverdict: raise\n- seam · shared.txt:2 — the retry order\n"


class PR:
    """One pull request's GitHub-side state; its head is whatever the origin's branch points at."""

    def __init__(self, number, branch, issue):
        self.number, self.branch, self.issue = number, branch, issue
        self.title = "fix: change %d" % number
        self.body = "Fixes #%d\n" % issue
        self.issue_body = "## Definition of done\n- [ ] It works\n"
        self.plan = None  # the issue's plan, without its marker
        self.issue_comments = []  # bodies of the issue's other comments, by a trusted author
        self.sub_issues = []
        self.unlinked = False  # closes no issue
        self.closes_elsewhere = []  # closing references to issues of other repositories
        self.issue_labels = []
        self.issue_title = "Issue %d" % issue
        self.blocked_by = []
        self.author = VIEWER
        self.base = "main"
        self.state = "OPEN"
        self.draft = self.cross = False
        self.rollup = GREEN
        self.review_decision = None
        self.merge_state = "CLEAN"
        self.comments = []
        self.marked_comments = []
        self.threads = []
        self.head = None  # set once merged, when the branch may be gone
        self.merge_commit = "c" * 40  # what GitHub names once it is merged
        self.merged_at = "2026-12-21T09:30:00Z"
        self.base_oid = None  # the base it merged onto

    def comment(self, body, at, author=VIEWER, association="MEMBER"):
        number = 1000 * self.number + len(self.comments)
        self.comments.append({
            "id": "IC_%d" % number, "author": {"login": author}, "authorAssociation": association, "body": body,
            "createdAt": at, "includesCreatedEdit": False,
            "url": "https://github.com/%s/pull/%d#issuecomment-%d" % (REPO, self.number, number),
        })
        return number


    @property
    def plan_body(self):
        return None if self.plan is None else "%s\n%s" % (plan_parts.MAIN_MARKER, self.plan)

    def issue_thread(self):
        bodies = ([] if self.plan is None else [self.plan_body]) + self.issue_comments
        return [{"id": number, "node_id": "IC_i%d" % number, "body": body, "user": {"login": VIEWER},
                 "author_association": "MEMBER", "created_at": "2026-01-02T00:00:00Z",
                 "html_url": "https://github.com/%s/issues/%d#issuecomment-%d" % (REPO, self.issue, number)}
                for number, body in enumerate(bodies, 100 * self.issue)]


class Epic:
    """An epic with an integration branch: its story set is every story PR's issue plus ``others``."""

    def __init__(self, number):
        self.number, self.branch = number, "epic/%d-widgets" % number
        self.plans = []  # its plan comments, without their marker; one is the normal state
        self.outsiders = []  # plan comments an untrusted author posted
        self.comments = []  # bodies of its other comments, by a trusted author
        self.others = []
        self.closed = set()  # the stories GitHub has closed
        self.native = True  # whether its stories are sub-issues; a legacy epic lists them in its body alone
        self.body = "## Definition of done\n- [ ] It works\n"

    def thread(self):
        marked = ["%s\n%s" % (plan_parts.MAIN_MARKER, plan) for plan in self.plans + self.outsiders]
        bodies = marked + self.comments
        outside = range(100 * self.number + len(self.plans), 100 * self.number + len(marked))
        return [{"id": number, "node_id": "IC_e%d" % number, "body": body, "user": {"login": VIEWER},
                 "author_association": "NONE" if number in outside else "MEMBER", "created_at": "2026-01-02T00:00:00Z",
                 "html_url": "https://github.com/%s/issues/%d#issuecomment-%d" % (REPO, self.number, number)}
                for number, body in enumerate(bodies, 100 * self.number)]


def epic_plan(stories, *rows):
    """An epic plan listing ``stories`` with one graph row per ``(story, waits on, kind, gate[, condition])``."""
    waiting = {row[0] for row in rows}
    table = ["| #%d | #%d | %s | %s | %s |" % (row + ("—",) * (5 - len(row))) for row in rows]
    table += ["| #%d | — | — | — | — |" % story for story in stories if story not in waiting]
    return "\n".join(["## Story breakdown"] + ["- #%d \"Story\" — scope" % story for story in stories]
                     + ["", "## Integration strategy", "", "### Dependency graph", "",
                        "| Story | Waits on | Kind | Gates | Condition |", "|---|---|---|---|---|"] + table
                     + ["", "### Concurrent sets", "",
                        "- **Wave 1: %s.** All of them." % ", ".join("#%d" % story for story in stories), ""])


class MergerSandbox(unittest.TestCase):
    """The base case: ``self.root`` is the main checkout, ``self.prs`` the open pull requests by number. With
    :meth:`open_epic`, a story PR (:meth:`open_story`) is into the epic's branch and, as on GitHub, records no closing
    issue."""

    def setUp(self):
        self.origin = gitsandbox.mk_origin()
        self.addCleanup(self.origin.cleanup)
        clone = gitsandbox.mk_clone(self.origin)
        self.addCleanup(clone.cleanup)
        self.root = clone.path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.scratch, self.locks = self.tmp / "scratch", self.tmp / "locks"
        self.prs = {}
        self.epic = None
        self.target = "main"  # what `route` passes as --target
        self.gh_fail = ()  # argv prefixes the shim answers with exit 1
        self.auth_fail = ()  # and with gh's auth exit code
        self.stale_compare = False  # GitHub's compare not yet reporting the last merge
        self._cases = itertools.count()
        self.push_to_main({"docs/README.md": CATALOGUE, "docs/prd.md": "# PRD\n", ".gitignore": ".worktrees/\n",
                           "shared.txt": "one\ntwo\nthree\n"})

    # -- the repository ------------------------------------------------------------------------------------------

    def write(self, root, files):
        for name, text in files.items():
            path = Path(root) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def commit(self, root, files, message="a change"):
        self.write(root, files)
        git(["add", "-A"], root)
        git(["commit", "-q", "-m", message], root)
        return git(["rev-parse", "HEAD"], root)

    def push_to_main(self, files):
        git(["pull", "-q", "--ff-only", "origin", "main"], self.root)
        sha = self.commit(self.root, files, "base moves")
        git(["push", "-q", "origin", "HEAD:main"], self.root)
        return sha

    def open_epic(self, number=9):
        """An epic branch at main's tip, which the run's calls then target."""
        self.epic = Epic(number)
        git(["push", "-q", "origin", "HEAD:refs/heads/%s" % self.epic.branch], self.root)
        self.target = self.epic.branch
        return self.epic

    def remote(self, branch):
        return git(["rev-parse", "refs/heads/%s" % branch], self.origin.path)

    def worktree(self, pr):
        return self.root / ".worktrees" / pr.branch

    def open_story(self, number, files=None):
        """PR ``number`` for story ``100 + number``, into the epic's branch."""
        return self.open_pr(number, files, "%d-change" % (100 + number), self.epic.branch)

    def open_pr(self, number, files=None, branch=None, base="main"):
        pr = PR(number, branch or "%d-change" % number, 100 + number)
        pr.base = base
        git(["fetch", "-q", "origin"], self.root)
        git(["worktree", "add", "-q", "-b", pr.branch, str(self.worktree(pr)), "origin/" + base], self.root)
        self.commit(self.worktree(pr), files or {"file%d.txt" % number: "change %d\n" % number})
        git(["push", "-q", "origin", pr.branch], self.worktree(pr))
        self.prs[number] = pr
        return pr

    def approve(self, pr, at="2026-12-20T10:00:00Z", merge="default", **fields):
        """This account's APPROVE record at the PR's current head, judged against its issue as it stands."""
        inputs = carry_forward.inputs_digest([{"number": pr.issue, "body": pr.issue_body, "plan_body": pr.plan_body}])[0]
        if merge == "default":
            merge = {"strategy": "squash", "subject": "fix: change %d (#%d)" % (pr.number, pr.number),
                     "body": "The summary.\n\nFixes #%d\n" % pr.issue}
        args = dict(rigor="full", full_rules=False, inputs=inputs, approved_at=at, merge=merge, base=pr.base)
        args.update(fields)
        return pr.comment(carry_forward.render_record(self.remote(pr.branch), "APPROVE", **args), at)

    def merge(self, pr, how="squash", behind=False):
        """What ``gh pr merge --squash`` (or ``--merge``) does to the origin, refused unless the PR's head contains its
        base. ``push`` is the branch pushed straight onto its base, which GitHub reads as a merge too. ``behind`` is a
        person merging a PR that lacks its base's tip, which GitHub allows and no merger run does."""
        pr.base_oid = self.remote(pr.base)
        git(["fetch", "-q", "origin"], self.root)
        if not behind:
            git(["merge-base", "--is-ancestor", "origin/" + pr.base, "origin/%s" % pr.branch], self.root)
        git(["checkout", "-q", "--detach", "origin/" + pr.base], self.root)
        if how == "squash":
            git(["merge", "-q", "--squash", "origin/%s" % pr.branch], self.root)
            git(["commit", "-q", "-m", pr.title], self.root)
        elif how == "push":
            git(["merge", "-q", "--ff-only", "origin/%s" % pr.branch], self.root)
        else:
            git(["merge", "-q", "--no-ff", "-m", pr.title, "origin/%s" % pr.branch], self.root)
        pr.merge_commit = git(["rev-parse", "HEAD"], self.root)
        git(["push", "-q", "origin", "HEAD:refs/heads/" + pr.base], self.root)
        git(["checkout", "-q", "main"], self.root)
        pr.head, pr.state = self.remote(pr.branch), "MERGED"
        git(["update-ref", "refs/pull/%d/head" % pr.number, pr.head], self.origin.path)

    # -- the shim ------------------------------------------------------------------------------------------------

    def _view(self, pr):
        head = pr.head or self.remote(pr.branch)
        return {
            "number": pr.number, "title": pr.title, "body": pr.body, "state": pr.state, "isDraft": pr.draft,
            "author": {"login": pr.author}, "baseRefName": pr.base, "headRefName": pr.branch, "headRefOid": head,
            "isCrossRepository": pr.cross, "commits": [{"oid": head}], "additions": 1, "deletions": 0,
            "changedFiles": 1, "comments": pr.comments,
            # GitHub records none on a PR into any branch but the default one, whatever its body says.
            "closingIssuesReferences": [] if pr.base != "main" else (
                ([] if pr.unlinked else [issue_node(pr.issue)]) + pr.closes_elsewhere),
            "reviews": [], "latestReviews": [], "reviewDecision": pr.review_decision,
            "mergeStateStatus": pr.merge_state, "mergeable": "MERGEABLE", "statusCheckRollup": pr.rollup,
            "url": "https://github.com/%s/pull/%d" % (REPO, pr.number), "labels": [],
            "mergeCommit": {"oid": pr.merge_commit} if pr.state == "MERGED" else None,
            "mergedAt": pr.merged_at if pr.state == "MERGED" else None, "baseRefOid": pr.base_oid,
        }

    def _issue(self, number, title, body, labels, blocked_by, sub_issues, thread):
        """The calls that read one issue."""
        yield (["issue", "view", str(number), "--repo", REPO, "--json",
                gh_gather.BASE_FIELDS + ",blockedBy,blocking" + gh_gather.SUBISSUE_FIELDS], {
            "number": number, "title": title, "body": body, "state": "OPEN",
            "labels": [{"name": name} for name in labels], "author": {"login": VIEWER},
            "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z", "assignees": [],
            "milestone": None, "url": "https://github.com/%s/issues/%d" % (REPO, number),
            "blockedBy": {"nodes": blocked_by}, "blocking": {"nodes": []}, "parent": None,
            "subIssues": {"nodes": [dict(issue_node(n["number"]), **n) for n in sub_issues],
                          "totalCount": len(sub_issues)}, "subIssuesSummary": {}})
        yield ["api", "--paginate", "repos/%s/issues/%d/comments" % (REPO, number)], thread
        yield (["pr", "list", "--repo", REPO, "--state", "open", "--search", "%d in:body" % number, "--json",
                gh_gather._OPEN_PR_SEARCH_FIELDS], [])
        yield (["api", "graphql", "-f", "query=" + rigor.labels_query(REPO, number, True)],
               {"data": {"repository": {"issue": {"labels": {"totalCount": 0, "nodes": []}, "parent": None}}}})

    def _answers(self):
        """``[(argv, answer)]`` for every ``gh`` call a merger run makes."""
        yield ["api", "repos/%s" % REPO], {
            "default_branch": "main", "allow_squash_merge": True, "allow_merge_commit": True,
            "allow_rebase_merge": False, "delete_branch_on_merge": True, "allow_auto_merge": False}
        yield ["api", "user"], {"login": VIEWER}
        for base in {"main"} | {pr.base for pr in self.prs.values()}:
            yield (["pr", "list", "--repo", REPO, "--base", base, "--state", "open", "--limit",
                    str(prep_merger.LIST_LIMIT), "--json", prep_merger._LIST_FIELDS],
                   [self._view(pr) for pr in self.prs.values() if pr.state == "OPEN" and pr.base == base])
        if self.epic is not None:
            epic = self.epic
            stories = [pr.issue for pr in self.prs.values() if pr.base == epic.branch] + epic.others
            yield from self._issue(epic.number, "Epic: widgets", epic.body, ["epic"], [],
                                   [{"number": story, "title": "Story %d" % story,
                                     "state": "CLOSED" if story in epic.closed else "OPEN"}
                                    for story in stories if epic.native],
                                   epic.thread())
            # A story with no native parent reads its base branch's epic, without the relation (rigor.read_labels).
            yield (["api", "graphql", "-f", "query=" + rigor.labels_query(REPO, epic.number, False)],
                   {"data": {"repository": {"issue": {"labels": {"totalCount": 0, "nodes": []}}}}})
        for pr in self.prs.values():
            view = self._view(pr)
            for fields in (merge_route._PR_FIELDS, gh_pr_gather._VIEW_JSON_FIELDS):
                yield ["pr", "view", str(pr.number), "--repo", REPO, "--json", fields], view
            yield ["api", gh_pr_gather._ISSUE_COMMENTS_ENDPOINT % (REPO, pr.number)], pr.marked_comments
            base = pr.base if self.epic is not None and pr.base == self.epic.branch else "main"
            behind = 0 if self.stale_compare else git(
                ["rev-list", "--count", "%s..refs/heads/%s" % (view["headRefOid"], base)], self.origin.path)
            yield (["api", "repos/%s/compare/%s...%s" % (REPO, pr.base, view["headRefOid"]), "--jq",
                    prep_evaluator._BASE_COMPARE_JQ],
                   {"status": "diverged", "ahead_by": 1, "behind_by": int(behind), "sha": self.remote(base)})
            conversation = {"totalCount": len(pr.comments), "nodes": pr.comments}
            yield review_threads.query_argv(REPO, pr.number)[1:], {"data": {
                "viewer": {"login": VIEWER}, "repository": {"pullRequest": {
                    "reviewThreads": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": pr.threads},
                    "comments": conversation, "reviews": {"totalCount": 0, "nodes": []}}}}}
            yield from self._issue(pr.issue, pr.issue_title, pr.issue_body, pr.issue_labels, pr.blocked_by,
                                   pr.sub_issues, pr.issue_thread())
            yield (["pr", "list", "--repo", REPO, "--base", pr.branch, "--state", "merged", "--limit",
                    str(prep_evaluator._STORY_PR_LIST_LIMIT), "--json", prep_evaluator._STORY_PR_FIELDS], [])
            yield ["api", "repos/%s/pulls/%d" % (REPO, pr.number), "--jq", ".author_association"], "MEMBER"

    def publish(self):
        """Write the fixture case for the world as it stands and return its directory."""
        case = self.tmp / ("gh-%d" % next(self._cases))
        case.mkdir()
        manifest = []
        for index, (argv, answer) in enumerate(self._answers()):
            code = next((code for prefixes, code in ((self.gh_fail, 1), (self.auth_fail, 4))
                         for prefix in prefixes if argv[:len(prefix)] == prefix), 0)
            entry = {"argv": argv, "exit_code": code}
            if code == 0:
                entry["stdout_file"] = "%d.json" % index
                text = answer if isinstance(answer, str) else json.dumps(answer)
                (case / entry["stdout_file"]).write_text(text, encoding="utf-8")
            manifest.append(entry)
        (case / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return case

    # -- the scripts ---------------------------------------------------------------------------------------------

    def run_script(self, name, args):
        env = shimenv.intercepted_env(base_env=os.environ, extra={"GH_SHIM_FIXTURES": str(self.publish())})
        return subprocess.run([sys.executable, str(SCRIPTS / name)] + [str(a) for a in args], env=env,
                              cwd=str(self.root), capture_output=True, encoding="utf-8", check=False)

    def envelope(self, result):
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1, msg=result.stdout)
        envelope = json.loads(lines[0])
        envelope_asserts.assert_decision_payload_shape(envelope)
        return envelope

    @contextlib.contextmanager
    def in_process(self):
        """``gh`` answered by the shim for calls made in this process, with the wait for CI checks cut to nothing."""
        env = shimenv.intercepted_env(base_env=os.environ, extra={"GH_SHIM_FIXTURES": str(self.publish())})
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(ci_rollup, "EXPECT_CI_DELAY", 0):
            yield

    def prep_result(self, *args):
        return self.run_script("prep_merger.py", [REPO, *args, "--scratch-dir", self.scratch, "--lock-dir",
                                                  self.locks])

    def prep(self, *args):
        """A prep that must succeed; its lock token becomes this run's."""
        facts = self.envelope(self.prep_result(*args))
        self.assertEqual(facts["status"], "ok", msg=str(facts))
        self.token = facts["lock"]["token"]
        return facts

    def route_result(self, subcommand, pr, *args):
        positional = [REPO] + ([pr.number] if pr is not None else [])
        scratch = ["--scratch-dir", self.scratch] if pr is not None else []
        return self.run_script("merge_route.py", [subcommand, *positional, *args, "--target", self.target, "--token",
                                                  self.token, "--lock-dir", self.locks, *scratch])

    def route(self, subcommand, pr, *args):
        return self.envelope(self.route_result(subcommand, pr, *args))

    # -- a conflict's resolution ---------------------------------------------------------------------------------

    def reply(self, name, text):
        path = self.tmp / ("reply-%s.md" % name)
        path.write_text(text, encoding="utf-8")
        return path

    def resolve_start(self, pr, files):
        """``resolve-start``, then ``files`` written as the resolving sub-agent would."""
        answer = self.route("resolve-start", pr)
        self.assertEqual(answer["result"], "started", msg=str(answer))
        self.write(self.worktree(pr), files)
        return answer

    def resolve_commit(self, pr, files, verdict=None):
        return self.route("resolve-commit", pr, "--verdict",
                          self.reply("verdict", resolution_reply(files) if verdict is None else verdict))

    def resolve_push(self, pr, files, *flags, kinds=None, judgment=HOLD, security=None):
        """``resolve-push`` on the three judges' replies: by default every file mechanical, a hold, and no finding."""
        return self.route("resolve-push", pr, *flags,
                          "--class", self.reply("class", class_reply(kinds or dict.fromkeys(files, "imports"))),
                          "--judgment", self.reply("judgment", judgment),
                          "--security", self.reply("security", security_reply(files) if security is None else security))

    def resolve(self, pr, files, **judged):
        """The whole sub-flow over ``files`` (name -> resolved text); ``resolve-push``'s answer."""
        self.resolve_start(pr, files)
        committed = self.resolve_commit(pr, files)
        self.assertEqual(committed["result"], "committed", msg=str(committed))
        return self.resolve_push(pr, files, **judged)
