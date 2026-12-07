"""Tests for `scripts/board_feed.py` (#272): the board mod's feed name, phase detail builder and issue-body
fact, shared by `prep_coordinator` and `prep_resolver`.

The coordinator's own pins (`PhaseViewTests`, `BoardFeedTests`, `BoardReadKeysTests` in
`tests/test_prep_coordinator.py`) run unchanged against the coordinator's names, which are now this module's;
this file pins that they are the same objects, that there is one copy, and the builder's write cases called
directly, with the `who` prefix the resolver passes.
"""

import hashlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(SCRIPTS_DIR))

import board_feed  # noqa: E402
import prep_coordinator as pc  # noqa: E402
import prep_resolver  # noqa: E402
from tests import test_prep_coordinator as tpc  # noqa: E402  (its fixtures, not its test classes)


class SharedNamesTests(unittest.TestCase):
    """One builder, two preps: the coordinator's names are this module's objects, not copies."""

    def test_the_coordinator_names_are_the_shared_objects(self):
        self.assertIs(pc.phase_rows, board_feed.phase_rows)
        for name in ("FEED_FILE", "NOTICE_BOARD_FEED_UNWRITTEN", "PHASE_DIR", "PHASE_STATUSES", "PHASE_AFTERS",
                     "PHASE_PR_STATES", "PHASE_ACTIONLESS_KINDS", "PHASE_SHIPPED", "PHASE_NEXT", "PHASE_PENDING"):
            self.assertIs(getattr(pc, name), getattr(board_feed, name), name)

    def test_the_resolver_reads_the_same_feed_name(self):
        self.assertIs(prep_resolver.board_feed, board_feed)

    def test_no_prep_keeps_a_copy_of_the_builder(self):
        for script in ("prep_coordinator.py", "prep_resolver.py"):
            source = (SCRIPTS_DIR / script).read_text(encoding="utf-8")
            self.assertTrue(source, script)
            for pattern in (r"^def phase_rows\b", r"^def _?phase_after\b", r"^def _int_list\b", r'^PHASE_DIR = "',
                            r'^FEED_FILE = "', r"^def write_phase_view\b", r"^def body_facts\b"):
                self.assertIsNone(re.search(pattern, source, re.M), "%s keeps %s" % (script, pattern))
        # The positive control: the scan sees the one copy.
        shared = (SCRIPTS_DIR / "board_feed.py").read_text(encoding="utf-8")
        self.assertRegex(shared, r"(?m)^def phase_rows\b")
        self.assertRegex(shared, r'(?m)^PHASE_DIR = "')


class BodyFactsTests(unittest.TestCase):
    def test_the_body_is_always_spilled_with_the_hash_of_its_utf8_bytes(self):
        body = "## Summary\ncafé — ✓\n"
        with tempfile.TemporaryDirectory() as scratch:
            facts = board_feed.body_facts(scratch, body)
            self.assertEqual(facts["body_mode"], "path")
            self.assertNotIn("body", facts)
            written = Path(facts["body_path"]).read_bytes()
            self.assertTrue(facts["body_path"].startswith(str(Path(scratch) / "target")))
        self.assertEqual(written, body.encode("utf-8"))
        self.assertEqual(facts["body_bytes"], len(body.encode("utf-8")))
        self.assertEqual(facts["body_sha256"], hashlib.sha256(body.encode("utf-8")).hexdigest())

    def test_line_endings_are_normalised_before_the_write_and_the_hash(self):
        """#272: the board hashes the body it reads back, so `\r\n` / `\r` are written as `\n`, as the plan text is."""
        with tempfile.TemporaryDirectory() as scratch:
            facts = board_feed.body_facts(scratch, "one\r\ntwo\rthree\n")
            written = Path(facts["body_path"]).read_bytes()
        self.assertEqual(written, b"one\ntwo\nthree\n")
        self.assertEqual(facts["body_sha256"], hashlib.sha256(written).hexdigest())
        self.assertEqual(facts["body_bytes"], len(written))

    def test_the_body_is_written_atomically(self):
        """A board read that lands mid-rewrite must never see a torn body: the write goes through `atomic`."""
        with tempfile.TemporaryDirectory() as scratch, \
                mock.patch.object(board_feed.atomic, "write_text", wraps=board_feed.atomic.write_text) as write:
            facts = board_feed.body_facts(scratch, "body")
        write.assert_called_once()
        self.assertEqual(str(write.call_args[0][0]), facts["body_path"])

    def test_an_empty_body_hashes_the_empty_bytes(self):
        with tempfile.TemporaryDirectory() as scratch:
            facts = board_feed.body_facts(scratch, None)
        self.assertEqual((facts["body_mode"], facts["body_bytes"]), ("path", 0))
        self.assertEqual(facts["body_sha256"], hashlib.sha256(b"").hexdigest())


class CoordinatorBodyFactsTests(unittest.TestCase):
    """The coordinator's `_body_facts` wrapper: an unreadable or unspillable body is `{}` and one stderr line."""

    def _gatherer(self, scratch):
        class G:
            notices = []
            scratch_dir = scratch
        return G()

    def test_a_body_it_cannot_spill_is_no_facts_and_a_stderr_line(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as scratch, mock.patch.object(pc.sys, "stderr", err):
            (Path(scratch) / "target").write_text("not a folder\n", encoding="utf-8")
            facts = pc._body_facts(self._gatherer(scratch), {"issue_body": "## Summary\n"})
        self.assertEqual(facts, {})
        self.assertIn("prep_coordinator: issue body for the board not written:", err.getvalue())

    def test_an_unencodable_body_is_no_facts_not_a_raise(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as scratch, mock.patch.object(pc.sys, "stderr", err):
            facts = pc._body_facts(self._gatherer(scratch), {"issue_body": "bad \ud800"})
        self.assertEqual(facts, {})
        self.assertIn("prep_coordinator: issue body for the board not written:", err.getvalue())

    def test_a_readable_body_keeps_its_facts(self):
        with tempfile.TemporaryDirectory() as scratch:
            facts = pc._body_facts(self._gatherer(scratch), {"issue_body": "## Summary\n"})
        self.assertEqual(facts["body_sha256"], hashlib.sha256(b"## Summary\n").hexdigest())


class WritePhaseViewTests(unittest.TestCase):
    """`PhaseViewTests`' write cases, called on the shared builder with the resolver's `who`."""

    PLAN, BODY, TRACKER = tpc.PhaseViewTests.PLAN, tpc.PhaseViewTests.BODY, tpc.PhaseViewTests.TRACKER
    DRAFT = {"number": 5, "draft": True, "merged": False}

    def test_it_writes_both_files_and_returns_only_path_hash_and_counts(self):
        with tempfile.TemporaryDirectory() as scratch:
            view = board_feed.write_phase_view(scratch, 7, self.PLAN, self.BODY, self.DRAFT, self.TRACKER,
                                               "prep_resolver")
            self.assertEqual(set(view), {"path", "sha256", "total", "shipped", "next_phase"})
            self.assertEqual((view["total"], view["shipped"], view["next_phase"]), (3, 2, 3))
            detail_path = Path(scratch) / board_feed.PHASE_DIR / "7.json"
            plan_path = Path(scratch) / board_feed.PHASE_DIR / "7-plan.md"
            self.assertEqual(view["path"], str(detail_path))
            self.assertEqual(view["sha256"], hashlib.sha256(detail_path.read_bytes()).hexdigest())
            detail = json.loads(detail_path.read_text(encoding="utf-8"))
            self.assertEqual(plan_path.read_text(encoding="utf-8"), self.PLAN)
        self.assertEqual(detail["issue"], 7)
        self.assertEqual(detail["plan_path"], str(plan_path))
        self.assertEqual(detail["plan_sha256"], hashlib.sha256(self.PLAN.encode("utf-8")).hexdigest())
        self.assertEqual(detail["pr_state"], "draft")
        self.assertEqual([p["status"] for p in detail["phases"]], ["shipped", "shipped", "next"])

    def test_the_bytes_match_the_coordinators_wrapper(self):
        """The coordinator's `_phase_view` is a wrapper: the same inputs write the same detail bytes."""
        class G:
            notices = []

        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            G.scratch_dir = a
            mine = pc._phase_view(G(), 7, self.PLAN, self.BODY, self.DRAFT, self.TRACKER)
            shared = board_feed.write_phase_view(b, 7, self.PLAN, self.BODY, self.DRAFT, self.TRACKER, "x")
            # Each detail file names its own scratch dir's plan file; everything else is the same bytes.
            details = [Path(view["path"]).read_text(encoding="utf-8").replace(folder, "<scratch>")
                       for view, folder in ((mine, a), (shared, b))]
            self.assertEqual(details[0], details[1])
            self.assertIn('"plan_path": "<scratch>/phases/7-plan.md"', details[0])
            self.assertEqual({k: v for k, v in mine.items() if k not in ("path", "sha256")},
                             {k: v for k, v in shared.items() if k not in ("path", "sha256")})
            self.assertEqual((Path(a) / "phases" / "7-plan.md").read_bytes(),
                             (Path(b) / "phases" / "7-plan.md").read_bytes())

    def test_no_phases_touches_no_scratch_dir(self):
        with tempfile.TemporaryDirectory() as scratch:
            self.assertIsNone(board_feed.write_phase_view(scratch, 7, "## Approach\n", self.BODY, None, None, "w"))
            self.assertFalse((Path(scratch) / board_feed.PHASE_DIR).exists())

    def test_a_failed_write_is_none_with_a_stderr_line_naming_the_caller(self):
        with tempfile.TemporaryDirectory() as scratch, \
                mock.patch.object(board_feed.atomic, "write_text", side_effect=OSError("disk full")), \
                mock.patch.object(board_feed.sys, "stderr", new_callable=io.StringIO) as err:
            self.assertIsNone(board_feed.write_phase_view(scratch, 7, self.PLAN, self.BODY, None, None,
                                                          "prep_resolver"))
        self.assertIn("prep_resolver: phase view not written: disk full", err.getvalue())


if __name__ == "__main__":
    unittest.main()
