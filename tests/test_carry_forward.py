"""Tests for scripts/carry_forward.py (#255, #286): the evaluator's verdict record and the base-only-update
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
from pipelib import spill  # noqa: E402
from tests.support import envelope_asserts, gitsandbox  # noqa: E402

SCRIPT = REPO_ROOT / "scripts" / "carry_forward.py"

VIEWER = "pipeline-bot"
HEAD_A = "a" * 40
HEAD_B = "b" * 40
DIGEST = "c" * 64
APPROVED_AT = "2026-12-20T18:49:50Z"
SQUASH = {"strategy": "squash", "subject": "feat(merger): record the merge (#286)",
          "body": "Records the merge.\n\n```\na fence in the body\n```\n\nFixes #286\n"}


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
                                           carried_from=HEAD_B, blocks=blocks, base="epic/9-widgets")
        self.assertTrue(body.startswith(carry_forward.VERDICT_MARKER + "\n"))
        parsed = carry_forward.parse_record(body)
        self.assertEqual(parsed, {
            "head": HEAD_A, "base": "epic/9-widgets", "verdict": "APPROVE", "rigor": "medium", "full_rules": True,
            "inputs": DIGEST, "carried_from": HEAD_B, "blocks": blocks,
            "approved_at": None, "merge": None,
        })

    def test_the_approval_time_and_each_merge_strategy_round_trip(self):
        blocks = {"plan-threads": "src/x.py:3 — built differently\n"}
        for merge in (SQUASH, {"strategy": "merge", "subject": None, "body": None},
                      {"strategy": "rebase", "subject": None, "body": None}):
            with self.subTest(merge["strategy"]):
                body = carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST, blocks=blocks,
                                                   approved_at=APPROVED_AT, merge=merge)
                parsed = carry_forward.parse_record(body)
                self.assertEqual(parsed["approved_at"], APPROVED_AT)
                self.assertEqual(parsed["merge"], merge)
                # The squash body is a record block, never a carried judgment file.
                self.assertEqual(parsed["blocks"], blocks)

    def test_the_squash_body_follows_the_carried_blocks_under_its_own_fence(self):
        body = carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST,
                                           blocks={"plan-threads": "x\n"}, approved_at=APPROVED_AT, merge=SQUASH)
        self.assertLess(body.index("### plan-threads"), body.index("### squash-body"))
        self.assertIn("\n````\nRecords the merge.", body)  # one longer than the body's own fence
        self.assertIn("- Approved at: %s\n- Merge: squash\n- Squash subject: %s\n" % (APPROVED_AT, SQUASH["subject"]),
                      body)

    def test_a_record_written_before_286_parses_with_no_approval_or_merge(self):
        body = (carry_forward.VERDICT_MARKER + "\nThe evaluator's verdict.\n\n- Head: %s\n- Verdict: APPROVE\n"
                "- Rigor: full\n- Full rules: no\n- Inputs: %s\n" % (HEAD_A, DIGEST))
        parsed = carry_forward.parse_record(body)
        self.assertIsNotNone(parsed)
        self.assertIsNone(parsed["approved_at"])
        self.assertIsNone(parsed["merge"])

    def test_a_break_in_the_286_lines_reads_none(self):
        good = carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST,
                                           approved_at=APPROVED_AT, merge=SQUASH)
        plain = carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST,
                                            approved_at=APPROVED_AT, merge={"strategy": "merge"})
        subject_line = "- Squash subject: %s\n" % SQUASH["subject"]
        body_block = good[good.index("\n### squash-body"):]
        bad = {
            "a date with no Z": good.replace(APPROVED_AT, "2026-12-20T18:49:50"),
            "fractional seconds": good.replace(APPROVED_AT, "2026-12-20T18:49:50.000Z"),
            "an offset": good.replace(APPROVED_AT, "2026-12-20T18:49:50+00:00"),
            "a date only": good.replace(APPROVED_AT, "2026-12-20"),
            "not a real date": good.replace(APPROVED_AT, "2026-02-30T00:00:00Z"),
            "not a real hour": good.replace(APPROVED_AT, "2026-12-20T24:00:00Z"),
            "fullwidth digits": good.replace(APPROVED_AT, "\uff12\uff10\uff12\uff16-12-20T18:49:50Z"),
            "an unknown strategy": plain.replace("- Merge: merge", "- Merge: fast-forward"),
            "squash without its subject": good.replace(subject_line, ""),
            "squash with a blank subject": good.replace(subject_line, "- Squash subject:    \n"),
            "squash without its body": good.replace(body_block, "\n"),
            "merge with a subject": plain.replace("- Merge: merge\n", "- Merge: merge\n" + subject_line),
            "merge with a body": plain + body_block,
            "rebase with a subject": plain.replace("- Merge: merge\n", "- Merge: rebase\n" + subject_line),
            "a subject with no merge": plain.replace("- Merge: merge\n", subject_line),
            "a body with no merge": plain.replace("- Merge: merge\n", "") + body_block,
            "a duplicated merge": plain.replace("- Merge: merge\n", "- Merge: merge\n- Merge: merge\n"),
            "a duplicated squash body": good + body_block,
        }
        self.assertIsNotNone(carry_forward.parse_record(good))
        self.assertIsNotNone(carry_forward.parse_record(plain))
        for name, body in bad.items():
            with self.subTest(name):
                self.assertNotIn(body, (good, plain))  # each case really edits the record
                self.assertIsNone(carry_forward.parse_record(body))

    def test_render_refuses_a_286_value_outside_its_grammar(self):
        cases = {
            "a bad time": {"approved_at": "2026-12-20 18:49:50"},
            "an unreal time": {"approved_at": "2026-02-30T00:00:00Z"},
            "fullwidth digits": {"approved_at": "\uff12\uff10\uff12\uff16-12-20T18:49:50Z"},
            "a bad strategy": {"merge": {"strategy": "octopus"}},
            "not a dict": {"merge": "squash"},
            "squash without a body": {"merge": dict(SQUASH, body=None)},
            "squash without a subject": {"merge": dict(SQUASH, subject=None)},
            "a subject with a line feed": {"merge": dict(SQUASH, subject="one\ntwo")},
            "a subject with a carriage return": {"merge": dict(SQUASH, subject="one\rtwo")},
            "a blank subject": {"merge": dict(SQUASH, subject="   ")},
            "merge with a subject": {"merge": {"strategy": "merge", "subject": "x", "body": None}},
            "rebase with a body": {"merge": {"strategy": "rebase", "subject": None, "body": "x\n"}},
        }
        for name, kwargs in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST, **kwargs)

    def test_the_branch_is_one_name_or_absent(self):
        plain = carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST)
        self.assertIsNone(carry_forward.parse_record(plain)["base"])  # a record written before #290
        for name in ("main", "epic/9-widgets", "$(id)", "caf\u00e9", "a\u00a0b"):
            body = carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST, base=name)
            self.assertEqual(carry_forward.parse_record(body)["base"], name)
        for name in ("", "a b", "main\n", "main\r", "main\n- Inputs: none", "a\x7f"):
            with self.subTest(name), self.assertRaises(ValueError):
                carry_forward.render_record(HEAD_A, "APPROVE", "full", False, DIGEST, base=name)
        for line in ("- Base: ", "- Base: a b", "- Base: main\n- Base: main"):
            with self.subTest(line):
                self.assertIsNone(carry_forward.parse_record(plain.replace("- Verdict:", line + "\n- Verdict:")))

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


class ApprovedRecordTests(unittest.TestCase):
    """#287: the one reading of "this PR is approved", shared by the merger's queue and the coordinator."""

    def _body(self, verdict="APPROVE", base="main", **kwargs):
        return carry_forward.render_record(HEAD_A, verdict, "full", False, DIGEST, base=base, **kwargs)

    def _approved(self):
        return self._body(approved_at=APPROVED_AT, merge=SQUASH)

    def test_the_counted_approve_with_both_fields_is_returned_whole(self):
        record = carry_forward.approved_record([_comment(self._approved())], VIEWER, "main")
        self.assertEqual((record["head"], record["approved_at"], record["merge"]), (HEAD_A, APPROVED_AT, SQUASH))
        self.assertEqual((record["comment_id"], record["created_at"]), (101, "2026-12-01T00:00:00Z"))

    def test_nothing_else_is_an_approval(self):
        # Each is one change from the comment the test above accepts.
        good = _comment(self._approved())
        cases = {
            "a COMMENT": [good, _comment(self._body("COMMENT"), created="2026-12-02T00:00:00Z")],
            "an edited record": [dict(good, includesCreatedEdit=True)],
            "one from before #286": [_comment(self._body())],
            "no merge": [_comment(self._body(approved_at=APPROVED_AT))],
            "no approval time": [_comment(self._body(merge=SQUASH))],
            "another account's": [_comment(self._approved(), login="a-maintainer", association="OWNER")],
            "an untrusted author's": [_comment(self._approved(), association="NONE")],
            "no comments": [],
        }
        for name, comments in cases.items():
            with self.subTest(name):
                self.assertIsNone(carry_forward.approved_record(comments, VIEWER, "main"))

    def test_an_approval_is_for_the_branch_it_was_judged_for(self):
        def approved(recorded, base):
            comments = [_comment(self._body(base=recorded, approved_at=APPROVED_AT, merge=SQUASH))]
            return carry_forward.approved_record(comments, VIEWER, base) is not None

        self.assertTrue(approved("epic/9-widgets", "epic/9-widgets"))
        self.assertFalse(approved("epic/9-widgets", "main"))
        self.assertFalse(approved("main", "Main"))
        self.assertFalse(approved(None, "main"))  # written before #290: it cannot show which branch it was for
        self.assertFalse(approved(None, None))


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
                       blocks=None, approved_at=None, merge=None, base="main"):
        body = carry_forward.render_record(head or self.recorded, verdict, rigor, full_rules,
                                           inputs if inputs is not None else self.inputs, blocks=blocks,
                                           approved_at=approved_at, merge=merge, base=base)
        return _comment(body)

    def assertReasons(self, fact, expected):
        """``reasons`` is exactly ``expected`` (in ``CARRY_REASONS`` order), ``reason`` its first entry, and
        ``holds`` true exactly when it is empty (#286)."""
        self.assertEqual(fact["reasons"], expected, fact)
        self.assertEqual(fact["reason"], expected[0] if expected else None)
        self.assertEqual(fact["holds"], not expected)
        self.assertEqual(expected, sorted(expected, key=carry_forward.CARRY_REASONS.index))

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


class ConflictReadTests(_Sandbox):
    """The merger's reads of a conflict before the merge and of its resolution after it (#289)."""

    def _sides(self, pr, base):
        """Commit `pr()` on the PR and `base()` on the base, and return `(head, tip)`."""
        pr()
        self.commit("pr side")
        head = self.rev("HEAD")
        return head, self.advance_base(None, None, edit=base)

    def _merge(self, tip, resolve):
        """Merge `tip`, conflict or not, with `resolve()`'s edits in the merge commit."""
        subprocess.run(["git", "merge", "--no-ff", "--no-commit", tip], cwd=str(self.dir), capture_output=True)
        resolve()
        self.commit("merge")
        return self.rev("HEAD")

    def _shared(self):
        return self._sides(lambda: self.write("shared.txt", "pr side\n"), lambda: self.write("shared.txt", "base side\n"))

    def test_conflict_files_for_a_clean_and_a_content_conflict(self):
        tip = self.rev("refs/remotes/origin/main")
        self.assertEqual(carry_forward.conflict_files(self.dir, self.recorded, tip), [])
        head, tip = self._shared()
        self.assertEqual(carry_forward.conflict_files(self.dir, head, tip), ["shared.txt"])
        self.assertEqual(self.git("status", "--porcelain"), "", "nothing is written to the checkout")

    def test_conflict_files_names_an_edit_delete_and_an_awkward_path(self):
        self.merge_base()
        self.write("a é.txt", "seed\n")
        self.commit("awkward")
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")

        def pr():
            self.write("a é.txt", "pr\n")
            self.write("shared.txt", "pr side\n")

        def base():
            self.write("a é.txt", "base\n")
            (self.dir / "shared.txt").unlink()

        head, tip = self._sides(pr, base)
        self.assertEqual(carry_forward.conflict_files(self.dir, head, tip), ["a é.txt", "shared.txt"])

    def test_a_missing_commit_raises_and_never_reads_as_a_conflict(self):
        for head, tip in ((self.recorded, "1" * 40), ("1" * 40, self.recorded)):
            with self.assertRaises(carry_forward._GitFailure):
                carry_forward.conflict_files(self.dir, head, tip)

    def test_remerge_diff_shows_what_the_merge_commit_wrote(self):
        _head, tip = self._shared()

        def resolve():
            self.write("shared.txt", "both\n")
            self.edit_line("app.py", 5, "slipped in\n")

        text, paths = carry_forward.remerge_diff(self.dir, self._merge(tip, resolve))
        self.assertEqual(paths, ["app.py", "shared.txt"])
        self.assertIn("+slipped in", text)
        self.assertIn("+both", text)
        self.assertIn("-|||||||", text, "diff3, whatever the config")

    def test_no_attribute_hides_what_a_resolution_wrote(self):
        for attribute in ("-diff", "binary"):
            with self.subTest(attribute):
                self.write(".gitattributes", "shared.txt %s\n" % attribute)
                self.commit("attributes")
                _head, tip = self._sides(lambda: self.write("shared.txt", "pr side %s\n" % attribute),
                                         lambda: self.write("shared.txt", "base side %s\n" % attribute))
                text, _paths = carry_forward.remerge_diff(
                    self.dir, self._merge(tip, lambda: self.write("shared.txt", "both %s\n" % attribute)))
                self.assertIn("+both %s" % attribute, text)
                ours, theirs = carry_forward.conflict_sides(self.dir, _head, tip, ["shared.txt"])
                self.assertIn("+pr side %s" % attribute, ours)
                self.assertIn("+base side %s" % attribute, theirs)

    def test_remerge_diff_names_both_ends_of_a_move(self):
        self.write("moved.txt", "".join("content %d\n" % n for n in range(20)))
        head, tip = self._shared()

        def resolve():
            (self.dir / "moved.txt").rename(self.dir / "elsewhere.txt")
            self.write("shared.txt", "both\n")

        self.git("config", "diff.renames", "copies")
        _text, paths = carry_forward.remerge_diff(self.dir, self._merge(tip, resolve))
        self.assertEqual(paths, ["elsewhere.txt", "moved.txt", "shared.txt"])

    def test_remerge_diff_of_a_clean_merge_and_a_kept_file_is_empty(self):
        self.assertEqual(carry_forward.remerge_diff(self.dir, self.merge_base()), ("", []))
        _head, tip = self._sides(lambda: self.write("shared.txt", "pr side\n"), lambda: (self.dir / "shared.txt").unlink())
        _text, paths = carry_forward.remerge_diff(self.dir, self._merge(tip, lambda: None))
        self.assertEqual(paths, [], "why a caller adds the conflict's own files")

    def test_remerge_diff_raises_on_anything_but_a_readable_merge(self):
        for commit in (self.recorded, "1" * 40):
            with self.assertRaises(carry_forward._GitFailure):
                carry_forward.remerge_diff(self.dir, commit)
        _head, tip = self._shared()
        merge = self._merge(tip, lambda: (self.dir / "shared.txt").write_bytes(b"caf\xe9\n"))
        with self.assertRaises(carry_forward._GitFailure):
            carry_forward.remerge_diff(self.dir, merge)

    def test_resolved_merges_are_the_ones_git_did_not_make_alone(self):
        clean = self.merge_base()
        _head, tip = self._shared()
        resolved = self._merge(tip, lambda: self.write("shared.txt", "both\n"))
        tip = self.advance_base("third.txt", "x\n")
        edited = self._merge(tip, lambda: self.write("third.txt", "edited inside a clean merge\n"))
        chain = [{"merge": sha, "base_parent": self.rev(sha + "^2")} for sha in (clean, resolved, edited)]
        self.assertEqual(carry_forward.resolved_merges(self.dir, chain), [resolved, edited])
        self.assertEqual(carry_forward.resolved_merges(self.dir, chain[:1]), [])
        self.assertEqual(carry_forward.resolved_merges(self.dir, []), [])
        with self.assertRaises(carry_forward._GitFailure):
            carry_forward.resolved_merges(self.dir, [{"merge": "1" * 40, "base_parent": tip}])
        with self.assertRaises(carry_forward._GitFailure):  # a commit git lacks is not a conflict
            carry_forward._clean_merge_tree(self.dir, self.recorded, "1" * 40)

        def undecodable(*_args, **_kwargs):
            b"caf\xe9".decode("utf-8")

        with mock.patch.object(carry_forward.process, "run", undecodable), \
                self.assertRaises(carry_forward._GitFailure):
            carry_forward._clean_merge_tree(self.dir, self.recorded, tip)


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
        self.assertReasons(fact, [])

    def test_two_consecutive_base_updates_hold_as_a_two_step_chain(self):
        first = self.merge_base()
        second_tip = self.advance_base("other2.txt", "base 2\n")
        second = self.merge_base()
        fact, _ = self.fact()
        self.assertTrue(fact["holds"], fact)
        self.assertEqual([step["merge"] for step in fact["chain"]], [first, second])
        self.assertEqual(fact["chain"][1]["base_parent"], second_tip)
        self.assertReasons(fact, [])

    def test_a_non_merge_commit_is_not_a_merge(self):
        self.merge_base()
        self.write("app2.py", "new\n")
        self.commit("a PR commit after the update")
        self.assertEqual(self.fact()[0]["reason"], "not-a-merge")
        fact = self.fact()[0]
        self.assertReasons(fact, ["not-a-merge"])
        self.assertEqual(fact["chain"], [])

    def test_a_merge_whose_first_parent_is_the_base_is_not_on_chain(self):
        self.git("checkout", "-q", "-B", "reversed", "refs/remotes/origin/main")
        self.git("merge", "-q", "--no-edit", "--no-ff", self.recorded)
        fact, _ = self.fact()
        self.assertEqual(fact["reason"], "not-on-chain")
        self.assertFalse(fact["holds"])
        self.assertReasons(fact, ["not-on-chain"])
        self.assertEqual(fact["chain"], [])

    def test_a_second_parent_not_on_the_base_is_refused(self):
        self.git("checkout", "-q", "-B", "side", self.rev("refs/remotes/origin/main~1"))
        self.write("side.txt", "side\n")
        self.commit("not on the base")
        side = self.rev("HEAD")
        self.git("checkout", "-q", "pr")
        self.git("merge", "-q", "--no-edit", "--no-ff", side)
        self.assertEqual(self.fact()[0]["reason"], "parent-not-on-base")
        fact = self.fact()[0]
        self.assertReasons(fact, ["parent-not-on-base", "base-touches-pr-file"])
        self.assertEqual(len(fact["chain"]), 1)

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
        self.assertReasons(fact, ["resolved-conflict", "base-touches-pr-file"])

    def test_an_edited_clean_merge_is_refused_too(self):
        self.git("merge", "-q", "--no-edit", "--no-ff", "--no-commit", self.rev("refs/remotes/origin/main"))
        self.write("app.py", "rewritten inside the merge\n")
        self.git("add", "app.py")
        self.git("commit", "-q", "--no-edit")
        self.assertEqual(self.fact()[0]["reason"], "resolved-conflict")
        self.assertReasons(self.fact()[0], ["resolved-conflict"])

    def test_a_base_commit_touching_a_pr_file_is_refused(self):
        self.advance_base(None, None, edit=lambda: self.edit_line("app.py", 9, "line 10 (base)\n"))
        self.merge_base()
        self.assertEqual(self.fact()[0]["reason"], "base-touches-pr-file")
        self.assertReasons(self.fact()[0], ["base-touches-pr-file"])

    def test_a_base_commit_touching_a_binding_doc_is_refused(self):
        self.advance_base("docs/prd.md", "# PRD v2\n")
        self.merge_base()
        fact, _ = self.fact(binding={"docs/README.md", "docs/prd.md"})
        self.assertEqual(fact["reason"], "base-touches-grounding-doc")
        self.assertReasons(fact, ["base-touches-grounding-doc"])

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
        self.assertReasons(self.fact()[0], ["base-touches-pr-file"])

    def test_a_base_commit_touching_only_an_informative_doc_still_holds(self):
        self.advance_base("docs/notes.md", "notes v2\n")
        self.merge_base()
        fact, _ = self.fact(binding={"docs/README.md", "docs/prd.md"})
        self.assertTrue(fact["holds"], fact)

    def test_the_same_head_reads_same_head(self):
        self.assertEqual(self.fact(head=self.recorded)[0]["reason"], "same-head")
        fact = self.fact(head=self.recorded)[0]
        self.assertReasons(fact, ["same-head"])
        self.assertEqual(fact["chain"], [])

    def test_an_empty_issue_set_reads_no_inputs(self):
        self.merge_base()
        fact, _ = self.fact(issues=[])
        self.assertEqual(fact["reason"], "no-inputs")
        self.assertEqual(fact["inputs"], "none")
        self.assertReasons(fact, ["no-inputs", "inputs-changed"])

    def test_no_record_or_an_unparseable_one_reads_no_record(self):
        self.merge_base()
        self.assertEqual(self.fact(comments=[])[0]["reason"], "no-record")
        broken = _comment(carry_forward.VERDICT_MARKER + "\n- Head: nope\n")
        self.assertEqual(self.fact(comments=[broken])[0]["reason"], "no-record")
        self.assertReasons(self.fact(comments=[])[0], ["no-record"])

    def test_a_comment_verdict_reads_not_approve(self):
        self.merge_base()
        fact, _ = self.fact(comments=[self.record_comment(verdict="COMMENT")])
        self.assertEqual(fact["reason"], "not-approve")
        self.assertEqual(fact["record"]["verdict"], "COMMENT")
        self.assertReasons(fact, ["not-approve"])

    def test_a_missing_recorded_head_object_reads_history_unreadable(self):
        self.merge_base()
        loose = self.dir / ".git" / "objects" / self.recorded[:2] / self.recorded[2:]
        self.assertTrue(loose.exists(), "the recorded head should be a loose object in the sandbox")
        loose.unlink()
        fact, _ = self.fact()
        self.assertEqual(fact["reason"], "history-unreadable")
        self.assertFalse(fact["holds"])
        self.assertReasons(fact, ["history-unreadable"])
        self.assertEqual(fact["chain"], [])

    def test_inputs_none_never_matches(self):
        self.merge_base()
        fact, _ = self.fact(comments=[self.record_comment(inputs="none")])
        self.assertEqual(fact["reason"], "inputs-changed")
        self.assertReasons(fact, ["inputs-changed"])
        self.assertEqual(len(fact["chain"]), 1)

    def test_changed_inputs_read_inputs_changed(self):
        self.merge_base()
        edited = [dict(self.issues[0], plan_body="plan five, revised")]
        self.assertEqual(self.fact(issues=edited)[0]["reason"], "inputs-changed")
        self.assertReasons(self.fact(issues=edited)[0], ["inputs-changed"])

    def test_a_stricter_rigor_or_newly_full_rules_reads_rigor_raised(self):
        self.merge_base()
        medium = [self.record_comment(rigor="medium")]
        self.assertEqual(self.fact(comments=medium)[0]["reason"], "rigor-raised")
        self.assertEqual(
            self.fact(rigor_fact={"level": "full", "full_rules": True})[0]["reason"], "rigor-raised")
        self.assertEqual(self.fact(rigor_fact={})[0]["reason"], "rigor-raised")  # unread level
        self.assertReasons(self.fact(comments=medium)[0], ["rigor-raised"])
        # A level no stricter than the record's carries.
        self.assertTrue(self.fact(rigor_fact={"level": "medium", "full_rules": False})[0]["holds"])

    def test_a_local_branch_shadowing_the_remote_ref_changes_nothing(self):
        self.merge_base()
        # A local branch literally named `origin/main`, at the seed: `origin/main` would resolve it first.
        self.git("branch", "origin/main", self.rev("refs/remotes/origin/main~1"))
        fact, _ = self.fact()
        self.assertTrue(fact["holds"], fact)

    def test_security_skip_needs_all_four_conditions(self):
        self.merge_base()
        marked = {"reviewed_sha": self.recorded, "reviewed_base": "main", "record": {"basis": "marker"}}
        self.assertTrue(self.fact(security=marked)[0]["security_skip"])
        cases = {
            "another head": dict(marked, reviewed_sha="f" * 40),
            "another branch": dict(marked, reviewed_base="release"),
            "no branch named": dict(marked, reviewed_base=None),
            "an unmarked record": dict(marked, record={"basis": "heading"}),
            "no record": dict(marked, record=None),
        }
        for name, security in cases.items():
            with self.subTest(name):
                self.assertFalse(self.fact(security=security)[0]["security_skip"])
        self.assertFalse(self.fact(security=marked, self_review=False)[0]["security_skip"])

    def test_security_skip_is_false_when_the_fact_does_not_hold(self):
        marked = {"reviewed_sha": self.recorded, "reviewed_base": "main", "record": {"basis": "marker"}}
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
        # The record sits at the current head (the fixture never moved it) and the issue set is empty.
        self.assertReasons(fact, ["epic-integration", "same-head", "no-inputs", "inputs-changed"])
        self.assertEqual(fact["record"]["comment_id"], 101)
        self.assertEqual(fact["record"]["head"], self.recorded)
        self.assertEqual(fact["untrusted"], 1)
        self.assertEqual(len(notices), 1)


class CarryReasonsTests(_Sandbox):
    """``reasons`` (#286): every failing ``CARRY_REASONS`` member, in that order, not only the first."""

    def test_same_head_stops_only_the_walk(self):
        edited = [dict(self.issues[0], plan_body="plan five, revised")]
        fact, _ = self.fact(head=self.recorded, issues=edited)
        self.assertReasons(fact, ["same-head", "inputs-changed"])
        fact, _ = self.fact(head=self.recorded, comments=[self.record_comment(rigor="medium")])
        self.assertReasons(fact, ["same-head", "rigor-raised"])
        self.assertEqual(fact["chain"], [])

    def test_the_record_checks_run_after_the_walk_stops(self):
        self.merge_base()
        self.write("app2.py", "new\n")
        self.commit("a PR commit after the update")
        edited = [dict(self.issues[0], plan_body="plan five, revised")]
        fact, _ = self.fact(issues=edited)
        self.assertReasons(fact, ["not-a-merge", "inputs-changed"])
        self.assertEqual(fact["chain"], [])

    def test_a_parent_off_the_base_and_a_resolved_conflict_are_both_listed(self):
        self.git("checkout", "-q", "-B", "side", self.rev("refs/remotes/origin/main~1"))
        self.write("side.txt", "side\n")
        self.commit("not on the base")
        side = self.rev("HEAD")
        self.git("checkout", "-q", "pr")
        self.git("merge", "-q", "--no-edit", "--no-ff", "--no-commit", side)
        self.write("extra.txt", "made inside the merge\n")
        self.git("add", "extra.txt")
        self.git("commit", "-q", "--no-edit")
        fact, _ = self.fact()
        # The side branch's side.txt is also a path the PR now changes against the base tip.
        self.assertReasons(fact, ["parent-not-on-base", "resolved-conflict", "base-touches-pr-file"])
        self.assertEqual(len(fact["chain"]), 1)

    def test_a_base_touching_a_pr_file_and_a_binding_doc_lists_both(self):
        def edit():
            self.edit_line("app.py", 9, "line 10 (base)\n")
            self.write("docs/prd.md", "# PRD v2\n")
        self.advance_base(None, None, edit=edit)
        self.merge_base()
        fact, _ = self.fact(binding={"docs/README.md", "docs/prd.md"})
        self.assertReasons(fact, ["base-touches-pr-file", "base-touches-grounding-doc"])

    def test_a_git_failure_still_lists_the_record_checks_and_empties_the_chain(self):
        self.merge_base()
        loose = self.dir / ".git" / "objects" / self.recorded[:2] / self.recorded[2:]
        loose.unlink()
        fact, _ = self.fact(comments=[self.record_comment(rigor="medium")])
        self.assertReasons(fact, ["history-unreadable", "rigor-raised"])
        self.assertEqual(fact["chain"], [])

    def test_a_git_failure_after_a_chain_reason_keeps_both(self):
        self.merge_base()

        def failing(*args):
            raise carry_forward._GitFailure("merge-tree failed")

        # An ancestry check that finds the parent off the base, then a git failure in the next check.
        with mock.patch.object(carry_forward, "_is_ancestor", return_value=False), \
                mock.patch.object(carry_forward, "_clean_merge_tree", side_effect=failing):
            fact, _ = self.fact()
        self.assertReasons(fact, ["parent-not-on-base", "history-unreadable"])
        self.assertEqual(fact["chain"], [])

    def test_an_epic_integration_pr_lists_its_record_checks_and_runs_no_git(self):
        with tempfile.TemporaryDirectory() as not_a_repo:
            edited = [dict(self.issues[0], plan_body="plan five, revised")]
            with mock.patch.object(carry_forward.process, "run", side_effect=AssertionError("git ran")):
                no_record, _ = carry_forward.build_carry_forward(
                    not_a_repo, "main", HEAD_B, "epic-integration", 9, [], VIEWER, self.issues,
                    {"docs/README.md"}, {"level": "full", "full_rules": False}, {}, True, self.scratch)
                changed, _ = carry_forward.build_carry_forward(
                    not_a_repo, "main", HEAD_B, "epic-integration", 9,
                    [self.record_comment(approved_at=APPROVED_AT)], VIEWER, edited,
                    {"docs/README.md"}, {"level": "full", "full_rules": False}, {}, True, self.scratch)
        self.assertReasons(no_record, ["epic-integration", "no-record"])
        self.assertReasons(changed, ["epic-integration", "inputs-changed"])
        self.assertEqual(changed["approved_at"], APPROVED_AT)

    def test_no_record_and_no_inputs_are_both_listed(self):
        self.merge_base()
        self.assertReasons(self.fact(comments=[], issues=[])[0], ["no-record", "no-inputs"])

    def test_no_partial_carry_when_only_a_later_check_fails(self):
        self.merge_base()
        blocks = {"blast-radius-judgment": "## Judgment\nverdict: hold\n"}
        marked = {"reviewed_sha": self.recorded, "reviewed_base": "main", "record": {"basis": "marker"}}
        held, _ = self.fact(comments=[self.record_comment(blocks=blocks)], security=marked)
        self.assertReasons(held, [])
        self.assertTrue(held["security_skip"])
        self.assertIsNotNone(held["carried"]["blast-radius-judgment"])
        fact, _ = self.fact(comments=[self.record_comment(blocks=blocks, rigor="medium")], security=marked)
        self.assertReasons(fact, ["rigor-raised"])
        self.assertEqual(len(fact["chain"]), 1)  # the walk completed: its chain is still reported
        self.assertFalse(fact["security_skip"])
        self.assertEqual(fact["carried"], {name: None for name in carry_forward.CARRIED_BLOCKS})


class CompareChangeTests(_Sandbox):
    """`compare_change` (#288): whether the PR's own change is the same at the approved head and at a later one."""

    def compare(self, base="main"):
        return carry_forward.compare_change(str(self.dir), base, self.recorded, self.rev("HEAD"))

    def record(self, message="more of the PR"):
        self.commit(message)
        self.recorded = self.rev("HEAD")

    def update(self, edit):
        self.advance_base(None, None, edit=edit)
        self.merge_base()

    def test_a_target_edit_that_shifts_the_prs_lines_moves_nothing(self):
        self.edit_line("app.py", 7, "line 8 (pr)\n")
        self.record()
        self.update(lambda: self.edit_line("app.py", 4, "line 5 (base)\nand another\n"))
        self.assertEqual(self.compare(), {"files": ["app.py"], "moved": [], "touched": ["app.py"]})

    def test_a_change_the_target_made_too_is_moved(self):
        self.edit_line("app.py", 7, "line 8 (pr)\n")
        self.record()
        self.update(lambda: self.edit_line("app.py", 0, "line 1 (pr)\n"))
        self.assertEqual(self.compare(), {"files": ["app.py"], "moved": ["app.py"], "touched": ["app.py"]})

    def test_a_change_absorbed_whole_is_moved(self):
        self.update(lambda: self.edit_line("app.py", 0, "line 1 (pr)\n"))
        self.assertEqual(self.compare(), {"files": ["app.py"], "moved": ["app.py"], "touched": ["app.py"]})

    def test_a_file_only_the_target_changed_is_in_no_list(self):
        self.merge_base()  # other.txt
        self.assertEqual(self.compare(), {"files": ["app.py"], "moved": [], "touched": []})

    def test_two_updates_compare_the_first_head_with_the_last(self):
        self.edit_line("app.py", 5, "line 6 (pr)\n")
        self.record()
        self.update(lambda: self.edit_line("app.py", 3, "line 4 (base)\n"))
        self.assertEqual(self.compare()["moved"], [])
        self.update(lambda: self.edit_line("app.py", 5, "line 6 (pr)\n"))
        self.assertEqual(self.compare(), {"files": ["app.py"], "moved": ["app.py"], "touched": ["app.py"]})

    def test_every_kind_of_change_compares_equal_while_nothing_moved(self):
        self.write("pages/[id].txt", "new\n")
        (self.dir / "logo.bin").write_bytes(bytes(range(256)))
        (self.dir / "shared.txt").unlink()
        (self.dir / "docs" / "notes.md").chmod(0o755)
        self.record()
        self.update(lambda: self.edit_line("app.py", 9, "line 10 (base)\n"))
        self.assertEqual(self.compare(), {
            "files": ["app.py", "docs/notes.md", "logo.bin", "pages/[id].txt", "shared.txt"], "moved": [],
            "touched": ["app.py"]})
        for change in (lambda: (self.dir / "logo.bin").write_bytes(b"\0" + bytes(range(255))),
                       lambda: (self.dir / "docs" / "notes.md").chmod(0o644),
                       lambda: self.write("pages/[id].txt", "newer\n"), lambda: self.write("shared.txt", "shared\n")):
            before = self.rev("HEAD")
            change()
            self.commit("moved")
            self.assertEqual(len(self.compare()["moved"]), 1)
            self.git("reset", "-q", "--hard", before)

    def test_a_file_git_does_not_show_in_lines_is_compared_by_its_content(self):
        self.write(".gitattributes", "app.py -diff\n")
        self.edit_line("app.py", 7, "line 8 (pr)\n")
        self.record()
        self.update(lambda: self.edit_line("app.py", 0, "line 1 (pr)\n"))
        self.assertEqual(self.compare()["moved"], ["app.py"])

    def test_a_submodule_the_repo_ignores_is_still_a_changed_file(self):
        def pin(digit):
            self.git("update-index", "--add", "--cacheinfo", "160000,%s,lib" % (digit * 40))

        self.write(".gitmodules", '[submodule "lib"]\n\tpath = lib\n\turl = ../lib\n\tignore = all\n')
        self.git("add", ".gitmodules")
        pin("1")
        self.git("commit", "-q", "-m", "pin lib")
        self.recorded = self.rev("HEAD")
        tip = self.rev("refs/remotes/origin/main")
        self.assertIn("lib", self.compare()["files"])
        self.assertIn("lib", carry_forward._merge_sides(str(self.dir), self.recorded, tip)[0])
        paths = carry_forward.sensitive_paths.changed_paths_since(str(self.dir), tip)[0]
        self.assertIn("lib", paths)

    def test_a_read_that_fails_is_never_an_empty_answer(self):
        with self.assertRaises(carry_forward._GitFailure):
            self.compare(base="gone")
        (self.dir / "latin.txt").write_bytes("caf\xe9\n".encode("latin-1"))
        self.record()
        self.merge_base()
        with self.assertRaises(carry_forward._GitFailure):
            self.compare()
        self.assertTrue(issubclass(carry_forward._GitFailure, RuntimeError))  # what the merger reads twice


class ApprovedAtFactTests(_Sandbox):
    """``facts.carry_forward.approved_at`` and the record's ``approved_at`` / ``merge`` (#286)."""

    def test_the_counted_approves_time_and_merge_are_reported(self):
        self.merge_base()
        fact, _ = self.fact(comments=[self.record_comment(approved_at=APPROVED_AT, merge=SQUASH)])
        self.assertTrue(fact["holds"], fact)
        self.assertEqual(fact["approved_at"], APPROVED_AT)
        self.assertEqual(fact["record"]["approved_at"], APPROVED_AT)
        merge = fact["record"]["merge"]
        self.assertEqual((merge["strategy"], merge["subject"]), ("squash", SQUASH["subject"]))
        self.assertEqual(merge["body_mode"], "inline")
        self.assertEqual(spill.read_section(merge, "body"), SQUASH["body"])

    def test_a_long_squash_body_spills_to_a_file_and_never_sits_inline(self):
        self.merge_base()
        with mock.patch.dict(os.environ, {spill.THRESHOLD_ENV_VAR: "1"}):
            fact, _ = self.fact(comments=[self.record_comment(approved_at=APPROVED_AT, merge=SQUASH)])
        merge = fact["record"]["merge"]
        self.assertEqual(merge["body_mode"], "path")
        self.assertNotIn("body", merge)
        self.assertTrue(merge["body_path"].endswith(carry_forward.RECORDED_SQUASH_BODY))
        self.assertNotEqual(Path(merge["body_path"]).name, "squash-body.md")  # S6's own file in the same dir
        self.assertEqual(Path(merge["body_path"]).read_text(encoding="utf-8"), SQUASH["body"])
        self.assertEqual(merge["body_bytes"], len(SQUASH["body"].encode("utf-8")))
        # A later fact that spills nothing removes the file, so no stale body outlives it.
        self.fact(comments=[self.record_comment(approved_at=APPROVED_AT, merge={"strategy": "merge"})])
        self.assertFalse(Path(merge["body_path"]).exists())

    def test_a_merge_or_rebase_record_keeps_no_subject_or_body(self):
        self.merge_base()
        for strategy in ("merge", "rebase"):
            with self.subTest(strategy):
                fact, _ = self.fact(comments=[self.record_comment(approved_at=APPROVED_AT,
                                                                  merge={"strategy": strategy})])
                self.assertEqual(fact["record"]["merge"], {"strategy": strategy, "subject": None, "body": None})

    def test_no_time_without_a_counted_approve(self):
        self.merge_base()
        cases = {
            "no record": ([], None),
            # The core accepts a time on a COMMENT (only the `render` CLI refuses it), so this record carries one and
            # only the verdict check keeps it out of the fact.
            "a COMMENT record carrying a time": (
                [self.record_comment(verdict="COMMENT", approved_at=APPROVED_AT)], APPROVED_AT),
            "an APPROVE written before #286": ([self.record_comment()], None),
        }
        for name, (comments, recorded) in cases.items():
            with self.subTest(name):
                fact = self.fact(comments=comments)[0]
                self.assertIsNone(fact["approved_at"])
                if comments:
                    self.assertEqual(fact["record"]["approved_at"], recorded)  # counted, with its own time
                else:
                    self.assertIsNone(fact["record"])

    def test_an_approval_for_another_branch_or_none_never_carries_and_reports_no_time(self):
        head = self.merge_base()
        self.assertTrue(self.fact()[0]["holds"])
        for base in ("release", None):
            for at, expected in ((head, ["other-base"]), (self.recorded, ["other-base", "same-head"])):
                with self.subTest(base=base, expected=expected):
                    comments = [self.record_comment(approved_at=APPROVED_AT, base=base)]
                    fact, _ = self.fact(head=at, comments=comments)
                    self.assertReasons(fact, expected)
                    self.assertIsNone(fact["approved_at"])
                    self.assertEqual(fact["record"]["base"], base)  # still counted, so a void or a replacement finds it

    def test_the_prs_branch_is_staged_for_the_record(self):
        fact, _ = self.fact(head=self.recorded, comments=[])
        self.assertEqual(Path(fact["base_path"]).read_text(encoding="utf-8"), "main\n")
        # The scratch dir is every session's on the PR: another branch takes another file, and the same one the same.
        other = carry_forward._stage_base(self.scratch, "epic/9-$(id)")
        self.assertNotIn("$", other)
        self.assertEqual(Path(other).read_text(encoding="utf-8"), "epic/9-$(id)\n")
        self.assertEqual(Path(fact["base_path"]).read_text(encoding="utf-8"), "main\n")
        self.assertEqual(carry_forward._stage_base(self.scratch, "main"), fact["base_path"])

    def test_it_is_reported_before_any_check_fails(self):
        fact, _ = self.fact(head=self.recorded, comments=[self.record_comment(approved_at=APPROVED_AT)])
        self.assertReasons(fact, ["same-head"])
        self.assertEqual(fact["approved_at"], APPROVED_AT)


class RenderCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base_file = Path(tmp.name) / "record-base.txt"
        self.base_file.write_text("epic/9-widgets\n", encoding="utf-8")

    def _run(self, args, base=True):
        """``render`` as given, with ``--base-file`` on an APPROVE unless ``base`` is false."""
        if base and "APPROVE" in args:
            args = args + ["--base-file", str(self.base_file)]
        return subprocess.run([str(SCRIPT)] + args, capture_output=True, encoding="utf-8", check=False,
                              env=dict(os.environ))

    def test_render_writes_the_record_and_reports_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            judgment = Path(tmp) / "judgment.md"
            judgment.write_text("## Judgment\nverdict: hold\n", encoding="utf-8")
            out = Path(tmp) / "record.md"
            result = self._run(["render", "--head", HEAD_A, "--verdict", "APPROVE", "--rigor", "full",
                                "--full-rules", "--inputs", DIGEST, "--carried-from", HEAD_B,
                                "--judgment", str(judgment), "--merge", "merge", "--out", str(out)])
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            env = json.loads(result.stdout)
            envelope_asserts.assert_full_envelope_conformance(env)
            self.assertEqual(env["status"], "ok")
            self.assertEqual(env["blocks"], ["blast-radius-judgment"])
            parsed = carry_forward.parse_record(out.read_text(encoding="utf-8"))
            self.assertEqual(parsed["carried_from"], HEAD_B)
            self.assertTrue(parsed["full_rules"])
            self.assertEqual(parsed["blocks"]["blast-radius-judgment"], "## Judgment\nverdict: hold\n")
            self.assertEqual(parsed["merge"], {"strategy": "merge", "subject": None, "body": None})
            self.assertEqual(env["merge"], "merge")
            self.assertEqual(parsed["base"], "epic/9-widgets")

    def test_the_branch_comes_from_a_file_exactly_with_an_approve(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "record.md"
            render = ["render", "--head", HEAD_A, "--rigor", "full", "--inputs", "none", "--out", str(out), "--verdict"]
            approve = render + ["APPROVE", "--merge", "merge"]
            given = ["--base-file", str(self.base_file)]
            for name, args in {"APPROVE without it": approve, "COMMENT with it": render + ["COMMENT"] + given,
                               "unreadable": approve + ["--base-file", str(Path(tmp) / "nope")]}.items():
                with self.subTest(name):
                    result = self._run(args, base=False)
                    self.assertEqual((result.returncode, result.stdout), (2, ""), msg=result.stderr)
                    self.assertIn("base-file" if name != "unreadable" else "cannot read", result.stderr)
            for text in ("", "\n", "a b\n", "main\r\n", "main\nother\n"):
                with self.subTest(text=text):
                    self.base_file.write_bytes(text.encode("utf-8"))
                    result = self._run(approve)
                    self.assertEqual((result.returncode, result.stdout), (2, ""), msg=result.stderr)
                    self.assertIn("expected one branch name", result.stderr)
            self.assertFalse(out.exists())

    def test_a_failed_write_is_a_hard_failure_not_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "no-such-dir" / "record.md"
            result = self._run(["render", "--head", HEAD_A, "--verdict", "APPROVE", "--rigor", "full",
                                "--inputs", "none", "--merge", "merge", "--out", str(out)])
            self.assertEqual(result.returncode, 1, msg=result.stdout + result.stderr)
            self.assertEqual(result.stdout.strip(), "")
            self.assertIn("cannot write", result.stderr)

    def test_a_malformed_argument_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "record.md")
            base = ["render", "--verdict", "APPROVE", "--rigor", "full", "--inputs", "none", "--merge", "merge",
                    "--out", out]
            cases = {
                "short head": base + ["--head", "abc"],
                "no head": base,
                "bad inputs": ["render", "--head", HEAD_A, "--verdict", "APPROVE", "--rigor", "full",
                               "--inputs", "zz", "--merge", "merge", "--out", out],
                "missing block file": base + ["--head", HEAD_A, "--triage", str(Path(tmp) / "nope.md")],
                "no subcommand": [],
            }
            for name, args in cases.items():
                with self.subTest(name):
                    result = self._run(args)
                    self.assertEqual(result.returncode, 2, msg=result.stdout + result.stderr)
                    self.assertEqual(result.stdout.strip(), "")
            self.assertFalse(Path(out).exists())

    def _files(self, tmp, subject="feat: record the merge (#286)\n", body="Body.\n\nFixes #286\n", name="squash"):
        subject_file = Path(tmp) / ("%s-subject.txt" % name)
        body_file = Path(tmp) / ("%s-body.md" % name)
        subject_file.write_text(subject, encoding="utf-8")
        body_file.write_text(body, encoding="utf-8")
        return str(subject_file), str(body_file)

    def test_the_merge_pairing_rules_are_usage_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "record.md")
            subject, body = self._files(tmp)
            approve = ["render", "--head", HEAD_A, "--verdict", "APPROVE", "--rigor", "full", "--inputs", "none",
                       "--out", out]
            comment = ["render", "--head", HEAD_A, "--verdict", "COMMENT", "--rigor", "full", "--inputs", "none",
                       "--out", out]
            inner_break, _ = self._files(tmp, subject="one\ntwo\n", name="inner-break")
            crlf_inner, _ = self._files(tmp, subject="one\rtwo", name="carriage-return")
            blank, _ = self._files(tmp, subject="   \n", name="blank")
            crlf, _ = self._files(tmp, subject="feat: one line (#286)\r\n", name="crlf")
            cases = {
                "APPROVE without --merge": approve,
                "COMMENT with --merge": comment + ["--merge", "merge"],
                "COMMENT with --approved-at": comment + ["--approved-at", APPROVED_AT],
                "COMMENT with a squash subject file": comment + ["--squash-subject-file", subject],
                "COMMENT with a squash body file": comment + ["--squash-body-file", body],
                "squash without a subject file": approve + ["--merge", "squash", "--squash-body-file", body],
                "squash without a body file": approve + ["--merge", "squash", "--squash-subject-file", subject],
                "merge with squash files": approve + ["--merge", "merge", "--squash-subject-file", subject,
                                                      "--squash-body-file", body],
                "a subject with an inner line break": approve + ["--merge", "squash", "--squash-subject-file",
                                                                 inner_break, "--squash-body-file", body],
                "a subject with a carriage return": approve + ["--merge", "squash", "--squash-subject-file",
                                                               crlf_inner, "--squash-body-file", body],
                "a blank subject": approve + ["--merge", "squash", "--squash-subject-file", blank,
                                              "--squash-body-file", body],
                # The merge line's `$(cat …)` keeps a `\r`, so a CRLF subject would merge unlike the record.
                "a subject ending in CRLF": approve + ["--merge", "squash", "--squash-subject-file", crlf,
                                                       "--squash-body-file", body],
                "an unreadable subject file": approve + ["--merge", "squash", "--squash-subject-file",
                                                         str(Path(tmp) / "nope.txt"), "--squash-body-file", body],
                "an unknown strategy": approve + ["--merge", "octopus"],
                "a time with no Z": approve + ["--merge", "merge", "--approved-at", "2026-12-20T18:49:50"],
                "a date only": approve + ["--merge", "merge", "--approved-at", "2026-12-20"],
                "an unreal date": approve + ["--merge", "merge", "--approved-at", "2026-02-30T00:00:00Z"],
                "fullwidth digits": approve + ["--merge", "merge", "--approved-at", "\uff12\uff10\uff12\uff16-12-20T18:49:50Z"],
            }
            for name, args in cases.items():
                with self.subTest(name):
                    result = self._run(args)
                    self.assertEqual(result.returncode, 2, msg=result.stdout + result.stderr)
                    self.assertEqual(result.stdout.strip(), "")
                    self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(Path(out).exists())

    def test_with_no_approved_at_the_current_utc_time_is_stamped(self):
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "record.md"
            before = datetime.now(timezone.utc).replace(microsecond=0)
            result = self._run(["render", "--head", HEAD_A, "--verdict", "APPROVE", "--rigor", "full",
                                "--inputs", "none", "--merge", "rebase", "--out", str(out)])
            after = datetime.now(timezone.utc)
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            stamped = carry_forward.parse_record(out.read_text(encoding="utf-8"))["approved_at"]
            self.assertRegex(stamped, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
            when = datetime.strptime(stamped, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            self.assertTrue(before <= when <= after, (before, when, after))
            self.assertEqual(json.loads(result.stdout)["approved_at"], stamped)

    def test_a_given_approved_at_and_a_squash_are_written_as_given(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "record.md"
            subject, body = self._files(tmp, subject="feat: record the merge (#286)\n",
                                        body="Body with a fence:\n```\nx\n```\n")
            result = self._run(["render", "--head", HEAD_A, "--verdict", "APPROVE", "--rigor", "full",
                                "--inputs", DIGEST, "--approved-at", APPROVED_AT, "--merge", "squash",
                                "--squash-subject-file", subject, "--squash-body-file", body, "--out", str(out)])
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            parsed = carry_forward.parse_record(out.read_text(encoding="utf-8"))
            self.assertEqual(parsed["approved_at"], APPROVED_AT)
            self.assertEqual(parsed["merge"], {"strategy": "squash", "subject": "feat: record the merge (#286)",
                                               "body": "Body with a fence:\n```\nx\n```\n"})
            self.assertEqual(parsed["blocks"], {})

    def test_a_comment_record_carries_no_time_or_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "record.md"
            result = self._run(["render", "--head", HEAD_A, "--verdict", "COMMENT", "--rigor", "full",
                                "--inputs", "none", "--out", str(out)])
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            parsed = carry_forward.parse_record(out.read_text(encoding="utf-8"))
            self.assertIsNone(parsed["approved_at"])
            self.assertIsNone(parsed["merge"])


if __name__ == "__main__":
    unittest.main()
