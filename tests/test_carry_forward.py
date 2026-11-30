"""Tests for scripts/carry_forward.py (#255): the evaluator's verdict record and the base-only-update
fact.

The record half is pure (render / parse / find / digest). The fact half runs real git in a sandbox
clone (`tests/support/gitsandbox`): a PR branch, a recorded head on it, the base advanced on the
remote and merged into the PR branch with `--no-ff`, exactly as `workspace.py sync-base` does. No
`gh` call is made anywhere in the module.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import carry_forward  # noqa: E402
from tests.support import envelope_asserts, gitsandbox  # noqa: E402

SCRIPT = REPO_ROOT / "scripts" / "carry_forward.py"

VIEWER = "pipeline-bot"
HEAD_A = "a" * 40
HEAD_B = "b" * 40
DIGEST = "c" * 64


def _comment(body, login=VIEWER, association="MEMBER", created="2026-12-01T00:00:00Z",
             url="https://github.com/o/r/pull/9#issuecomment-101"):
    return {"id": "IC_node", "author": {"login": login}, "authorAssociation": association,
            "body": body, "createdAt": created, "url": url}


class RenderParseTests(unittest.TestCase):
    def test_every_field_and_block_round_trips(self):
        blocks = {
            "blast-radius-judgment": "## Judgment\nverdict: hold\n",
            "out-of-plan-triage": "## Triage\n- routine · `a.py` — test: a test\n",
            "plan-threads": "src/x.py:3 — built differently\n",
        }
        body = carry_forward.render_record(HEAD_A, "APPROVE", "medium", True, DIGEST,
                                           carried_from=HEAD_B, blocks=blocks)
        self.assertTrue(body.startswith(carry_forward.VERDICT_MARKER + "\n"))
        parsed = carry_forward.parse_record(body)
        self.assertEqual(parsed, {
            "head": HEAD_A, "verdict": "APPROVE", "rigor": "medium", "full_rules": True,
            "inputs": DIGEST, "carried_from": HEAD_B, "blocks": blocks,
        })

    def test_a_block_holding_a_backtick_fence_round_trips_verbatim(self):
        text = "before\n```\ninner fence\n```\n````more````\nafter\n"
        body = carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST,
                                           blocks={"plan-threads": text})
        self.assertIn("\n`````\n", body)  # one longer than the longest run (four)
        self.assertEqual(carry_forward.parse_record(body)["blocks"], {"plan-threads": text})

    def test_minimal_record_has_no_carried_from_and_no_blocks(self):
        body = carry_forward.render_record(HEAD_A, "COMMENT", "light", False, "none")
        parsed = carry_forward.parse_record(body)
        self.assertIsNone(parsed["carried_from"])
        self.assertEqual(parsed["blocks"], {})
        self.assertEqual(parsed["inputs"], "none")
        self.assertFalse(parsed["full_rules"])

    def test_crlf_line_endings_still_parse(self):
        body = carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST)
        self.assertEqual(carry_forward.parse_record(body.replace("\n", "\r\n"))["head"], HEAD_A)

    def test_a_record_that_does_not_parse_reads_none(self):
        good = carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST)
        bad = {
            "no marker": good.replace(carry_forward.VERDICT_MARKER, "<!-- other -->"),
            "short head": good.replace(HEAD_A, "a" * 7),
            "unknown verdict": good.replace("Verdict: APPROVE", "Verdict: MAYBE"),
            "unknown rigor": good.replace("Rigor: full", "Rigor: strict"),
            "bad full rules": good.replace("Full rules: no", "Full rules: perhaps"),
            "bad inputs": good.replace(DIGEST, "xyz"),
            "missing field": good.replace("- Inputs: %s\n" % DIGEST, ""),
            "duplicate field": good + "- Head: %s\n" % HEAD_B,
            "unknown field": good.replace("- Rigor: full", "- Rigor: full\n- Extra: 1"),
            "unknown block": good + "\n### other\n```\nx\n```\n",
            "unclosed block": good + "\n### plan-threads\n```\nx\n",
        }
        for name, body in bad.items():
            with self.subTest(name):
                self.assertIsNone(carry_forward.parse_record(body))
        self.assertIsNone(carry_forward.parse_record(None))

    def test_render_refuses_a_value_outside_its_grammar(self):
        with self.assertRaises(ValueError):
            carry_forward.render_record("abc", "APPROVE", "full", False, DIGEST)
        with self.assertRaises(ValueError):
            carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST, blocks={"x": "y"})


class FindRecordTests(unittest.TestCase):
    def _body(self, head=HEAD_A, verdict="APPROVE"):
        return carry_forward.render_record(head, verdict, "full", False, DIGEST)

    def test_this_accounts_trusted_record_counts_with_its_rest_id(self):
        record, untrusted, other = carry_forward.find_record([_comment(self._body())], VIEWER)
        self.assertEqual(record["head"], HEAD_A)
        self.assertEqual(record["comment_id"], 101)
        self.assertEqual(record["url"], "https://github.com/o/r/pull/9#issuecomment-101")
        self.assertEqual((untrusted, other), (0, 0))

    def test_an_untrusted_association_is_counted_and_never_read(self):
        comments = [_comment(self._body(), association="NONE"), _comment(self._body(), association=None)]
        record, untrusted, other = carry_forward.find_record(comments, VIEWER)
        self.assertIsNone(record)
        self.assertEqual((untrusted, other), (2, 0))

    def test_another_trusted_login_is_counted_separately(self):
        record, untrusted, other = carry_forward.find_record(
            [_comment(self._body(), login="a-maintainer", association="OWNER")], VIEWER)
        self.assertIsNone(record)
        self.assertEqual((untrusted, other), (0, 1))

    def test_no_viewer_counts_nothing(self):
        record, _untrusted, other = carry_forward.find_record([_comment(self._body())], None)
        self.assertIsNone(record)
        self.assertEqual(other, 1)

    def test_the_newest_of_two_counted_records_wins(self):
        comments = [
            _comment(self._body(head=HEAD_B), created="2026-12-02T00:00:00Z",
                     url="https://github.com/o/r/pull/9#issuecomment-202"),
            _comment(self._body(head=HEAD_A), created="2026-12-01T00:00:00Z"),
        ]
        record, _u, _o = carry_forward.find_record(comments, VIEWER)
        self.assertEqual(record["head"], HEAD_B)
        self.assertEqual(record["comment_id"], 202)

    def test_the_id_comes_from_the_url_fragment_never_the_node_id(self):
        record, _u, _o = carry_forward.find_record(
            [_comment(self._body(), url="https://github.com/o/r/pull/9")], VIEWER)
        self.assertIsNone(record["comment_id"])
        self.assertNotEqual(record["comment_id"], "IC_node")

    def test_an_unparseable_newest_record_reads_none(self):
        comments = [_comment(carry_forward.VERDICT_MARKER + "\nedited by hand\n")]
        self.assertIsNone(carry_forward.find_record(comments, VIEWER)[0])

    def test_an_edited_newest_record_never_counts(self):
        # SEC-1 on PR #256: write access can edit this account's comment and GitHub keeps its author and
        # createdAt, so an edited body proves nothing — an older unedited record does not stand in for it either.
        edited = dict(_comment(self._body(head=HEAD_B), created="2026-12-02T00:00:00Z",
                               url="https://github.com/o/r/pull/9#issuecomment-202"), includesCreatedEdit=True)
        older = _comment(self._body(head=HEAD_A), created="2026-12-01T00:00:00Z")
        self.assertIsNone(carry_forward.find_record([edited, older], VIEWER)[0])
        self.assertEqual(carry_forward.find_record([dict(older, includesCreatedEdit=False)], VIEWER)[0]["head"], HEAD_A)

    def test_other_comments_are_ignored(self):
        comments = [_comment("plain text"), _comment("<!-- pr-evaluator-health-cache:v1 -->\nSHA: x")]
        self.assertEqual(carry_forward.find_record(comments, VIEWER), (None, 0, 0))


class InputsDigestTests(unittest.TestCase):
    ISSUES = [{"number": 7, "body": "seven", "plan_body": "plan seven"},
              {"number": 3, "body": "three", "plan_body": None}]

    def test_order_independent_and_numbers_sorted(self):
        forward = carry_forward.inputs_digest(self.ISSUES)
        backward = carry_forward.inputs_digest(list(reversed(self.ISSUES)))
        self.assertEqual(forward, backward)
        self.assertEqual(forward[1], [3, 7])
        self.assertRegex(forward[0], r"^[0-9a-f]{64}$")

    def test_a_body_or_plan_edit_changes_it(self):
        base = carry_forward.inputs_digest(self.ISSUES)[0]
        body_edit = [dict(self.ISSUES[0], body="seven!"), self.ISSUES[1]]
        plan_edit = [dict(self.ISSUES[0], plan_body="plan seven!"), self.ISSUES[1]]
        self.assertNotEqual(carry_forward.inputs_digest(body_edit)[0], base)
        self.assertNotEqual(carry_forward.inputs_digest(plan_edit)[0], base)

    def test_an_absent_plan_hashes_its_own_token(self):
        absent = carry_forward.inputs_digest([{"number": 1, "body": "b", "plan_body": None}])[0]
        empty = carry_forward.inputs_digest([{"number": 1, "body": "b", "plan_body": ""}])[0]
        literal = carry_forward.inputs_digest([{"number": 1, "body": "b", "plan_body": "no-plan"}])[0]
        self.assertEqual(len({absent, empty, literal}), 3)
        self.assertEqual(absent, carry_forward.inputs_digest([{"number": 1, "body": "b"}])[0])

    def test_an_empty_set_is_none(self):
        self.assertEqual(carry_forward.inputs_digest([]), ("none", []))


class BindingPathsTests(unittest.TestCase):
    def test_binding_entries_normalized_and_the_catalogue_file(self):
        entries = [
            {"path": "./docs/prd.md", "authority": "binding", "kind": "file"},
            {"path": "docs/arch/", "authority": "binding", "kind": "dir", "members": ["docs/arch/a.md"]},
            {"path": "docs/gone", "authority": "binding", "kind": None},  # removed: no kind at the new head
            {"path": "docs/notes.md", "authority": "informative", "kind": "file"},
        ]
        self.assertEqual(carry_forward.binding_paths_from(entries),
                         {"docs/README.md", "docs/prd.md", "docs/arch", "docs/gone"})
        self.assertEqual(carry_forward.binding_paths_from(None), {"docs/README.md"})

    def test_the_hosts_replace_the_catalogue_file_default(self):
        self.assertEqual(carry_forward.binding_paths_from(None, ["docs/README.md", "./docs/cat.md", "/abs.md"]),
                         {"docs/README.md", "docs/cat.md"})


class CatalogueHostsTests(unittest.TestCase):
    def _hosts(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            for path, text in files.items():
                (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / path).write_text(text, encoding="utf-8")
            return carry_forward.doc_catalogue.catalogue_hosts(tmp)

    def test_every_include_candidate_counts_normalized_and_in_root(self):
        hosts = self._hosts({"docs/README.md": "See @./docs/cat.md and @docs/other.md and @/etc/abs.md\n"})
        self.assertEqual(hosts, ["docs/README.md", "docs/cat.md", "docs/other.md"])

    def test_a_symlinked_parent_directory_adds_the_physical_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "shared-docs").mkdir()
            (Path(tmp) / "shared-docs" / "README.md").write_text("@docs/cat.md\n", encoding="utf-8")
            (Path(tmp) / "shared-docs" / "cat.md").write_text("block\n", encoding="utf-8")
            (Path(tmp) / "docs").symlink_to("shared-docs")
            hosts = carry_forward.doc_catalogue.catalogue_hosts(tmp)
        self.assertEqual(hosts, ["docs/README.md", "shared-docs/README.md", "docs/cat.md", "shared-docs/cat.md"])

    def test_a_symlink_loop_keeps_the_unresolved_path_and_never_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "docs").mkdir()
            (Path(tmp) / "docs" / "README.md").write_text("@docs/loop.md\n", encoding="utf-8")
            (Path(tmp) / "docs" / "loop.md").symlink_to("loop.md")
            real_resolve = Path.resolve

            def resolve(path, *args, **kwargs):  # Python before 3.13 reports a loop as RuntimeError
                if path.name == "loop.md":
                    raise RuntimeError("Symlink loop from %r" % str(path))
                return real_resolve(path, *args, **kwargs)

            with mock.patch.object(Path, "resolve", resolve):
                hosts = carry_forward.doc_catalogue.catalogue_hosts(tmp)
        self.assertEqual(hosts, ["docs/README.md", "docs/loop.md"])

    def test_no_readme_is_the_catalogue_file_alone(self):
        self.assertEqual(self._hosts({}), ["docs/README.md"])


class _Sandbox(unittest.TestCase):
    """A clone whose `pr` branch carries the PR's change (line 1 of `app.py`) at the recorded head,
    with `main` advanced on the remote by a commit touching `other.txt`."""

    def setUp(self):
        self.origin = gitsandbox.mk_origin()
        self.addCleanup(self.origin.cleanup)
        self.clone = gitsandbox.mk_clone(self.origin)
        self.addCleanup(self.clone.cleanup)
        self.dir = self.clone.path
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.scratch = self._tmp.name
        self.write("app.py", "".join("line %d\n" % n for n in range(1, 11)))
        self.write("shared.txt", "shared\n")
        self.write("docs/prd.md", "# PRD\n")
        self.write("docs/README.md", "# Docs\n")
        self.write("docs/notes.md", "notes\n")
        self.write("docs/arch/a.md", "spoke\n")
        self.write("docs/cat.md", "catalogue block lives here\n")
        self.commit("seed")
        self.git("push", "origin", "HEAD:main")
        self.git("checkout", "-b", "pr")
        self.edit_line("app.py", 0, "line 1 (pr)\n")
        self.commit("pr change")
        self.recorded = self.rev("HEAD")
        self.advance_base("other.txt", "base 1\n")
        self.issues = [{"number": 5, "body": "issue five", "plan_body": "plan five"}]
        self.inputs = carry_forward.inputs_digest(self.issues)[0]

    # -- git helpers --------------------------------------------------------------------------
    def git(self, *args):
        result = subprocess.run(["git"] + list(args), cwd=str(self.dir), capture_output=True,
                                encoding="utf-8", check=False)
        if result.returncode != 0:
            raise RuntimeError("git %s failed: %s" % (" ".join(args), result.stderr))
        return result.stdout.strip()

    def rev(self, ref):
        return self.git("rev-parse", ref)

    def write(self, path, text):
        full = self.dir / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text, encoding="utf-8")

    def edit_line(self, path, index, text):
        lines = (self.dir / path).read_text(encoding="utf-8").splitlines(keepends=True)
        lines[index] = text
        self.write(path, "".join(lines))

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def advance_base(self, path, text, edit=None):
        """Commit on `main` (from the remote tip), push it, fetch, and return to `pr`."""
        self.git("checkout", "-q", "-B", "base-work", "refs/remotes/origin/main")
        if edit is not None:
            edit()
        else:
            self.write(path, text)
        self.commit("base: %s" % path)
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")
        self.git("fetch", "-q", "origin")
        self.git("checkout", "-q", "pr")
        return self.rev("refs/remotes/origin/main")

    def merge_base(self):
        """`sync-base`'s merge: the base tip SHA, `--no-ff`, default message."""
        self.git("merge", "-q", "--no-edit", "--no-ff", self.rev("refs/remotes/origin/main"))
        return self.rev("HEAD")

    # -- the call -----------------------------------------------------------------------------
    def record_comment(self, head=None, verdict="APPROVE", rigor="full", full_rules=False, inputs=None,
                       blocks=None):
        body = carry_forward.render_record(head or self.recorded, verdict, rigor, full_rules,
                                           inputs if inputs is not None else self.inputs, blocks=blocks)
        return _comment(body)

    def fact(self, head=None, comments=None, issues=None, binding=None, rigor_fact=None, security=None,
             self_review=True, pr_type="standard"):
        fact, notices = carry_forward.build_carry_forward(
            str(self.dir), "main", head or self.rev("HEAD"), pr_type, 9,
            [self.record_comment()] if comments is None else comments, VIEWER,
            self.issues if issues is None else issues,
            {"docs/README.md"} if binding is None else binding,
            {"level": "full", "full_rules": False} if rigor_fact is None else rigor_fact,
            security or {}, self_review, self.scratch,
        )
        return fact, notices


class BuildCarryForwardTests(_Sandbox):
    def test_one_clean_base_update_holds(self):
        base_tip = self.rev("refs/remotes/origin/main")
        head = self.merge_base()
        fact, notices = self.fact()
        self.assertTrue(fact["holds"], fact)
        self.assertIsNone(fact["reason"])
        self.assertEqual(fact["recorded_head"], self.recorded)
        self.assertEqual(fact["chain"], [{"merge": head, "base_parent": base_tip}])
        self.assertEqual(fact["inputs"], self.inputs)
        self.assertEqual(fact["inputs_issues"], [5])
        self.assertEqual(notices, [])

    def test_two_consecutive_base_updates_hold_as_a_two_step_chain(self):
        first = self.merge_base()
        second_tip = self.advance_base("other2.txt", "base 2\n")
        second = self.merge_base()
        fact, _ = self.fact()
        self.assertTrue(fact["holds"], fact)
        self.assertEqual([step["merge"] for step in fact["chain"]], [first, second])
        self.assertEqual(fact["chain"][1]["base_parent"], second_tip)

    def test_a_non_merge_commit_is_not_a_merge(self):
        self.merge_base()
        self.write("app2.py", "new\n")
        self.commit("a PR commit after the update")
        self.assertEqual(self.fact()[0]["reason"], "not-a-merge")

    def test_a_merge_whose_first_parent_is_the_base_is_not_on_chain(self):
        self.git("checkout", "-q", "-B", "reversed", "refs/remotes/origin/main")
        self.git("merge", "-q", "--no-edit", "--no-ff", self.recorded)
        fact, _ = self.fact()
        self.assertEqual(fact["reason"], "not-on-chain")
        self.assertFalse(fact["holds"])

    def test_a_second_parent_not_on_the_base_is_refused(self):
        self.git("checkout", "-q", "-B", "side", self.rev("refs/remotes/origin/main~1"))
        self.write("side.txt", "side\n")
        self.commit("not on the base")
        side = self.rev("HEAD")
        self.git("checkout", "-q", "pr")
        self.git("merge", "-q", "--no-edit", "--no-ff", side)
        self.assertEqual(self.fact()[0]["reason"], "parent-not-on-base")

    def test_a_hand_resolved_conflict_is_refused(self):
        self.write("shared.txt", "pr side\n")
        self.commit("pr edits shared")
        recorded = self.rev("HEAD")
        self.advance_base(None, None, edit=lambda: self.write("shared.txt", "base side\n"))
        merge = subprocess.run(["git", "merge", "--no-edit", "--no-ff", self.rev("refs/remotes/origin/main")],
                               cwd=str(self.dir), capture_output=True, encoding="utf-8", check=False)
        self.assertNotEqual(merge.returncode, 0)  # the conflict
        self.write("shared.txt", "resolved\n")
        self.git("add", "shared.txt")
        self.git("commit", "-q", "--no-edit")
        fact, _ = self.fact(comments=[self.record_comment(head=recorded)])
        self.assertEqual(fact["reason"], "resolved-conflict")

    def test_an_edited_clean_merge_is_refused_too(self):
        self.git("merge", "-q", "--no-edit", "--no-ff", "--no-commit", self.rev("refs/remotes/origin/main"))
        self.write("app.py", "rewritten inside the merge\n")
        self.git("add", "app.py")
        self.git("commit", "-q", "--no-edit")
        self.assertEqual(self.fact()[0]["reason"], "resolved-conflict")

    def test_a_base_commit_touching_a_pr_file_is_refused(self):
        self.advance_base(None, None, edit=lambda: self.edit_line("app.py", 9, "line 10 (base)\n"))
        self.merge_base()
        self.assertEqual(self.fact()[0]["reason"], "base-touches-pr-file")

    def test_a_base_commit_touching_a_binding_doc_is_refused(self):
        self.advance_base("docs/prd.md", "# PRD v2\n")
        self.merge_base()
        fact, _ = self.fact(binding={"docs/README.md", "docs/prd.md"})
        self.assertEqual(fact["reason"], "base-touches-grounding-doc")

    def test_a_base_commit_touching_a_dir_entry_member_is_refused(self):
        self.advance_base("docs/arch/new.md", "a new spoke\n")
        self.merge_base()
        fact, _ = self.fact(binding={"docs/README.md", "docs/arch/"})
        self.assertEqual(fact["reason"], "base-touches-grounding-doc")

    def test_a_base_commit_touching_only_the_catalogue_file_is_refused(self):
        self.advance_base("docs/README.md", "# Docs v2\n")
        self.merge_base()
        self.assertEqual(self.fact()[0]["reason"], "base-touches-grounding-doc")

    def test_a_base_commit_removing_a_binding_dir_is_refused(self):
        self.advance_base(None, None, edit=lambda: self.git("rm", "-q", "-r", "docs/arch"))
        self.merge_base()
        binding = carry_forward.binding_paths_from([{"path": "docs/arch", "authority": "binding", "kind": None}])
        self.assertEqual(self.fact(binding=binding)[0]["reason"], "base-touches-grounding-doc")

    def test_a_base_edit_to_a_binding_doc_written_dot_slash_is_refused(self):
        self.advance_base("docs/prd.md", "# PRD v2\n")
        self.merge_base()
        binding = carry_forward.binding_paths_from([{"path": "./docs/prd.md", "authority": "binding"}])
        self.assertEqual(self.fact(binding=binding)[0]["reason"], "base-touches-grounding-doc")

    def test_a_base_edit_to_an_included_catalogue_host_is_refused(self):
        self.advance_base("docs/cat.md", "a binding entry added here\n")
        self.merge_base()
        binding = carry_forward.binding_paths_from(None, ["docs/README.md", "docs/cat.md"])
        self.assertEqual(self.fact(binding=binding)[0]["reason"], "base-touches-grounding-doc")

    def test_the_pr_paths_are_read_at_the_head_sha_not_the_checkouts_head(self):
        head = self.merge_base()
        # The checkout's HEAD moves to a commit that changes the base's own file: read by name, `other.txt`
        # would be a PR path and the base side would touch it.
        self.git("checkout", "-q", "--detach", self.rev("refs/remotes/origin/main~1"))
        self.write("other.txt", "elsewhere\n")
        self.commit("not the PR head")
        fact, _ = self.fact(head=head)
        self.assertTrue(fact["holds"], fact)

    def test_a_base_cherry_pick_of_a_pr_change_plus_a_further_edit_is_refused(self):
        # The base repeats the PR's change to line 1 of app.py and edits line 10: the merge is clean and app.py
        # drops out of the new head's diff, but the base still changed a file the PR changed.
        def edit():
            self.edit_line("app.py", 0, "line 1 (pr)\n")
            self.edit_line("app.py", 9, "line 10 (base)\n")
        self.advance_base(None, None, edit=edit)
        self.merge_base()
        changed = self.git("diff", "--name-only", "refs/remotes/origin/main", "HEAD").split()
        self.assertNotIn("app.py", changed)  # the new head's own set no longer names it
        self.assertEqual(self.fact()[0]["reason"], "base-touches-pr-file")

    def test_a_base_commit_touching_only_an_informative_doc_still_holds(self):
        self.advance_base("docs/notes.md", "notes v2\n")
        self.merge_base()
        fact, _ = self.fact(binding={"docs/README.md", "docs/prd.md"})
        self.assertTrue(fact["holds"], fact)

    def test_the_same_head_reads_same_head(self):
        self.assertEqual(self.fact(head=self.recorded)[0]["reason"], "same-head")

    def test_an_empty_issue_set_reads_no_inputs(self):
        self.merge_base()
        fact, _ = self.fact(issues=[])
        self.assertEqual(fact["reason"], "no-inputs")
        self.assertEqual(fact["inputs"], "none")

    def test_no_record_or_an_unparseable_one_reads_no_record(self):
        self.merge_base()
        self.assertEqual(self.fact(comments=[])[0]["reason"], "no-record")
        broken = _comment(carry_forward.VERDICT_MARKER + "\n- Head: nope\n")
        self.assertEqual(self.fact(comments=[broken])[0]["reason"], "no-record")

    def test_a_comment_verdict_reads_not_approve(self):
        self.merge_base()
        fact, _ = self.fact(comments=[self.record_comment(verdict="COMMENT")])
        self.assertEqual(fact["reason"], "not-approve")
        self.assertEqual(fact["record"]["verdict"], "COMMENT")

    def test_a_missing_recorded_head_object_reads_history_unreadable(self):
        self.merge_base()
        loose = self.dir / ".git" / "objects" / self.recorded[:2] / self.recorded[2:]
        self.assertTrue(loose.exists(), "the recorded head should be a loose object in the sandbox")
        loose.unlink()
        fact, _ = self.fact()
        self.assertEqual(fact["reason"], "history-unreadable")
        self.assertFalse(fact["holds"])

    def test_inputs_none_never_matches(self):
        self.merge_base()
        fact, _ = self.fact(comments=[self.record_comment(inputs="none")])
        self.assertEqual(fact["reason"], "inputs-changed")

    def test_changed_inputs_read_inputs_changed(self):
        self.merge_base()
        edited = [dict(self.issues[0], plan_body="plan five, revised")]
        self.assertEqual(self.fact(issues=edited)[0]["reason"], "inputs-changed")

    def test_a_stricter_rigor_or_newly_full_rules_reads_rigor_raised(self):
        self.merge_base()
        medium = [self.record_comment(rigor="medium")]
        self.assertEqual(self.fact(comments=medium)[0]["reason"], "rigor-raised")
        self.assertEqual(
            self.fact(rigor_fact={"level": "full", "full_rules": True})[0]["reason"], "rigor-raised")
        self.assertEqual(self.fact(rigor_fact={})[0]["reason"], "rigor-raised")  # unread level
        # A level no stricter than the record's carries.
        self.assertTrue(self.fact(rigor_fact={"level": "medium", "full_rules": False})[0]["holds"])

    def test_a_local_branch_shadowing_the_remote_ref_changes_nothing(self):
        self.merge_base()
        # A local branch literally named `origin/main`, at the seed: `origin/main` would resolve it first.
        self.git("branch", "origin/main", self.rev("refs/remotes/origin/main~1"))
        fact, _ = self.fact()
        self.assertTrue(fact["holds"], fact)

    def test_security_skip_needs_all_three_conditions(self):
        self.merge_base()
        marked = {"reviewed_sha": self.recorded, "record": {"basis": "marker"}}
        self.assertTrue(self.fact(security=marked)[0]["security_skip"])
        cases = {
            "another head": dict(marked, reviewed_sha="f" * 40),
            "an unmarked record": dict(marked, record={"basis": "heading"}),
            "no record": dict(marked, record=None),
        }
        for name, security in cases.items():
            with self.subTest(name):
                self.assertFalse(self.fact(security=security)[0]["security_skip"])
        self.assertFalse(self.fact(security=marked, self_review=False)[0]["security_skip"])

    def test_security_skip_is_false_when_the_fact_does_not_hold(self):
        marked = {"reviewed_sha": self.recorded, "record": {"basis": "marker"}}
        fact, _ = self.fact(head=self.recorded, security=marked)
        self.assertFalse(fact["holds"])
        self.assertFalse(fact["security_skip"])

    def test_carried_blocks_are_staged_only_while_it_holds(self):
        self.merge_base()
        blocks = {"blast-radius-judgment": "## Judgment\nverdict: hold\n"}
        fact, _ = self.fact(comments=[self.record_comment(blocks=blocks)])
        staged = fact["carried"]["blast-radius-judgment"]
        self.assertEqual(staged, str(Path(self.scratch) / "carried" / "blast-radius-judgment.md"))
        self.assertEqual(Path(staged).read_text(encoding="utf-8"), blocks["blast-radius-judgment"])
        self.assertIsNone(fact["carried"]["out-of-plan-triage"])
        self.assertIsNone(fact["carried"]["plan-threads"])
        # A later run that does not hold removes what it staged.
        fact, _ = self.fact(comments=[self.record_comment(blocks=blocks, inputs="none")])
        self.assertEqual(fact["carried"], {name: None for name in carry_forward.CARRIED_BLOCKS})
        self.assertFalse(Path(staged).exists())

    def test_an_untrusted_record_is_counted_with_a_notice(self):
        self.merge_base()
        stranger = dict(self.record_comment(), authorAssociation="CONTRIBUTOR")
        maintainer = dict(self.record_comment(), author={"login": "someone"})
        fact, notices = self.fact(comments=[stranger, maintainer, self.record_comment()])
        self.assertTrue(fact["holds"], fact)
        self.assertEqual((fact["untrusted"], fact["other_account"]), (1, 1))
        self.assertEqual(len(notices), 1)
        self.assertTrue(notices[0].startswith("MARKER_UNTRUSTED:"))
        self.assertIn("PR #9", notices[0])

    def test_an_epic_integration_pr_runs_no_git_and_still_reports_its_record(self):
        stranger = dict(self.record_comment(), authorAssociation="NONE")
        with mock.patch.object(carry_forward.process, "run", side_effect=AssertionError("git ran")):
            fact, notices = self.fact(pr_type="epic-integration",
                                      comments=[self.record_comment(), stranger], issues=[])
        self.assertEqual(fact["reason"], "epic-integration")
        self.assertEqual(fact["record"]["comment_id"], 101)
        self.assertEqual(fact["record"]["head"], self.recorded)
        self.assertEqual(fact["untrusted"], 1)
        self.assertEqual(len(notices), 1)


class RenderCliTests(unittest.TestCase):
    def _run(self, args):
        return subprocess.run([str(SCRIPT)] + args, capture_output=True, encoding="utf-8", check=False,
                              env=dict(os.environ))

    def test_render_writes_the_record_and_reports_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            judgment = Path(tmp) / "judgment.md"
            judgment.write_text("## Judgment\nverdict: hold\n", encoding="utf-8")
            out = Path(tmp) / "record.md"
            result = self._run(["render", "--head", HEAD_A, "--verdict", "APPROVE", "--rigor", "full",
                                "--full-rules", "--inputs", DIGEST, "--carried-from", HEAD_B,
                                "--judgment", str(judgment), "--out", str(out)])
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            env = json.loads(result.stdout)
            envelope_asserts.assert_full_envelope_conformance(env)
            self.assertEqual(env["status"], "ok")
            self.assertEqual(env["blocks"], ["blast-radius-judgment"])
            parsed = carry_forward.parse_record(out.read_text(encoding="utf-8"))
            self.assertEqual(parsed["carried_from"], HEAD_B)
            self.assertTrue(parsed["full_rules"])
            self.assertEqual(parsed["blocks"]["blast-radius-judgment"], "## Judgment\nverdict: hold\n")

    def test_a_failed_write_is_a_hard_failure_not_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "no-such-dir" / "record.md"
            result = self._run(["render", "--head", HEAD_A, "--verdict", "APPROVE", "--rigor", "full",
                                "--inputs", "none", "--out", str(out)])
            self.assertEqual(result.returncode, 1, msg=result.stdout + result.stderr)
            self.assertEqual(result.stdout.strip(), "")
            self.assertIn("cannot write", result.stderr)

    def test_a_malformed_argument_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "record.md")
            base = ["render", "--verdict", "APPROVE", "--rigor", "full", "--inputs", "none", "--out", out]
            cases = {
                "short head": base + ["--head", "abc"],
                "no head": base,
                "bad inputs": ["render", "--head", HEAD_A, "--verdict", "APPROVE", "--rigor", "full",
                               "--inputs", "zz", "--out", out],
                "missing block file": base + ["--head", HEAD_A, "--triage", str(Path(tmp) / "nope.md")],
                "no subcommand": [],
            }
            for name, args in cases.items():
                with self.subTest(name):
                    result = self._run(args)
                    self.assertEqual(result.returncode, 2, msg=result.stdout + result.stderr)
                    self.assertEqual(result.stdout.strip(), "")
            self.assertFalse(Path(out).exists())


if __name__ == "__main__":
    unittest.main()
