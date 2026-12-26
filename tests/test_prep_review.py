"""Tests for `scripts/prep_review.py` (#171): the threads still waiting on a person, their order, the
script-cut excerpt, and the prep end to end.

The pure core (`is_waiting`, `rank`, `order_items`, `cut_blocks`, `render_blocks`) is tested on hand-built inputs. The prep
runs in-process against a real sandbox repo with a work worktree on the issue's branch. `gh pr list` and
the review-thread read go through the `gh` shim with a runtime manifest. The issue gather and the PR view
are stubbed: their own suites cover their `gh` calls, and the prep only reads their returned facts.
"""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Run alone (`python3 -m unittest tests.<module>`, as CLAUDE.md's validators do), scripts/ is not on the path:
# tests/run.py adds it for the suite, so add it here too.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import prep_review as pr  # noqa: E402 (import after sys.path setup, by necessity)
from prep_review import plan_parts
import review_threads as rt
from tests.support import envelope_asserts, gitsandbox, shimenv
from tests.test_review_threads import _comment, _page, _thread

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "prep_review.py"
BRANCH = "171-review-threads"
PR_URL = "https://github.com/o/r/pull/5"


def _t(state, f=None, o=None, flags=(), replaced=False, pending_reply=False):
    return {"state": state, "f": f, "o": o, "flags": list(flags), "replaced": replaced,
            "pending_reply": pending_reply, "origin": "operator" if f is None else "pipeline"}


class ChangeLinkTests(unittest.TestCase):
    """#245: `change_link`, pure — the line link only for a range inside one hunk, every link at the head name."""

    FILES = {"lib/new.py": {"hunks": [(5, 4)]}}

    def _fragment(self, link):
        return link.rpartition("#")[2]

    def test_the_path_given_is_the_name_linked(self):
        # The caller projects a path through the PR's renames once; change_link never maps it again.
        new = hashlib.sha256(b"lib/new.py").hexdigest()
        self.assertEqual(self._fragment(pr.change_link(PR_URL, "lib/new.py", [6, 7], self.FILES)), "diff-%sR6-R7" % new)
        self.assertEqual(self._fragment(pr.change_link(PR_URL, "lib/new.py", [20, 20], self.FILES)), "diff-" + new)
        self.assertEqual(self._fragment(pr.change_link(PR_URL, "lib/new.py", None, None)), "diff-" + new)

    def test_no_hunk_map_or_a_range_across_hunks_gives_the_file_link(self):
        new = hashlib.sha256(b"lib/new.py").hexdigest()
        self.assertEqual(self._fragment(pr.change_link(PR_URL, "lib/new.py", [6, 6], None)), "diff-" + new)
        self.assertEqual(self._fragment(pr.change_link(PR_URL, "lib/new.py", [4, 6], self.FILES)), "diff-" + new)
        # The positive control: the same range inside the hunk is line-anchored.
        self.assertEqual(self._fragment(pr.change_link(PR_URL, "lib/new.py", [5, 8], self.FILES)),
                         "diff-%sR5-R8" % new)


class SelectionTests(unittest.TestCase):
    def test_only_unreviewed_and_answered_operator_threads_wait(self):
        threads = [
            _t("unreviewed", f=1),
            _t("unreviewed", f=2, replaced=True),
            _t("accepted", f=3),
            _t("changes-requested", f=4),
            _t("superseded", f=5),
            _t("operator-thread", o=1, pending_reply=True),
            _t("operator-thread", o=2, pending_reply=False),
            _t("superseded", f=6, replaced=True),
        ]
        self.assertEqual([pr.is_waiting(t) for t in threads], [True, False, False, False, False, True, False, False])
        self.assertEqual([pr.left_out_key(t) for t in threads if not pr.is_waiting(t)],
                         ["replaced", "accepted", "changes-requested", "superseded", "operator_awaiting_resolver",
                          "replaced"])


class OrderTests(unittest.TestCase):
    def test_rank_order_then_f_then_o(self):
        threads = [
            _t("unreviewed", f=7, flags=["routine:a.txt", "routine:b.txt"]),
            _t("unreviewed", f=6, flags=["out-of-plan:x.py"]),
            _t("operator-thread", o=2, pending_reply=True),
            _t("unreviewed", f=5, flags=["plan:x.py:3 — renamed"]),
            _t("unreviewed", f=4, flags=["judgment:raise:x.py:3"]),
            _t("unreviewed", f=3, flags=["sensitive:x.py"]),
            _t("unreviewed", f=9, flags=["plan:y.py:1 — moved", "security:SEC-2"]),
            _t("unreviewed", f=2, flags=["security:SEC-1"]),
            _t("operator-thread", o=1, pending_reply=True),
            _t("accepted", f=1, flags=["security:SEC-3"]),
        ]
        ordered = pr.order_items(threads)
        self.assertEqual([(t["f"], t["o"]) for t in ordered],
                         [(2, None), (9, None), (3, None), (4, None), (5, None), (6, None), (None, 1), (None, 2),
                          (7, None)])
        self.assertEqual([pr.rank(t) for t in ordered], [1, 1, 2, 2, 3, 4, 5, 5, 6])

    def test_a_highlight_ranks_with_design_sensitive_and_judgment(self):
        # #257: a highlighted phase's own request to look at its code.
        self.assertEqual(pr.rank(_t("unreviewed", f=1, flags=["highlight:2"])), 2)
        self.assertEqual(pr.rank(_t("unreviewed", f=2, flags=["plan:x.py:3 — renamed"])), 3)  # the positive control

    def test_member_paths_are_at_head_names_and_a_renamed_single_file_keeps_its_excerpt(self):
        # Cold read C3: a successor on a renamed file carries its predecessor's raw key; the review shows the file once.
        renamed = {"subject": "file", "path": "lib/new.py", "flags": ["plan:lib/old.py", "plan:lib/new.py"]}
        aliases = {"lib/old.py": "lib/new.py"}
        self.assertEqual(pr.member_paths(renamed), ["lib/new.py", "lib/old.py"])
        self.assertEqual(pr.member_paths(renamed, aliases), [])
        rider = {"subject": "file", "path": "lib/new.py", "flags": ["out-of-plan:lib/new.py", "out-of-plan:t/old_test.py"]}
        self.assertEqual(pr.member_paths(rider, {"t/old_test.py": "t/new_test.py"}), ["lib/new.py", "t/new_test.py"])

    def test_an_advisory_batch_comes_after_every_gating_item(self):
        # #181: it holds no approval while it waits, so a gating batch with a higher F id still comes first.
        advisory = dict(_t("unreviewed", f=1, flags=["routine:a_test.py"]), advisory=True)
        gating = _t("unreviewed", f=8, flags=["routine:b.py"])
        operator = _t("operator-thread", o=1, pending_reply=True)
        ordered = pr.order_items([advisory, gating, operator])
        self.assertEqual([(t["f"], t["o"]) for t in ordered], [(None, 1), (8, None), (1, None)])


def _diff(*hunks):
    return "diff --git a/x b/x\nindex 1..2 100644\n--- a/x\n+++ b/x\n" + "".join(hunks)


def _hunk(old, new, *lines):
    """A hunk header numbered for ``lines`` (each with its marker), then the lines."""
    old_count = sum(1 for line in lines if line[:1] in (" ", "-"))
    new_count = sum(1 for line in lines if line[:1] in (" ", "+"))
    return "@@ -%d,%d +%d,%d @@\n" % (old, old_count, new, new_count) + "".join(line + "\n" for line in lines)


TWO_HUNKS = _diff(
    "@@ -1,4 +1,4 @@ def top():\n l1\n-l2\n+L2\n l3\n l4\n",
    "@@ -20,3 +20,3 @@\n l20\n-l21\n+L21\n l22\n",
)
ADDED = _diff(_hunk(4, 4, " c4", " c5", "+    a1", "+    a2", " c6", "+    a3", " c7", " c8"))
REMOVED = _diff(_hunk(4, 4, " c4", "-    r1", "-    r2", " c6"))
PAIR_HUNK = _hunk(10, 10, " ctx10", "-o1", "-o2", "-o3", "+n1", "+n2", "+n3", " ctx14")
PAIR = _diff(PAIR_HUNK)


def _long_hunk():
    body = ["@@ -1,60 +1,60 @@ ctx\n"] + [" c%d\n" % i for i in range(1, 30)] + ["-x30\n", "+y30\n"]
    body += [" c%d\n" % i for i in range(31, 61)]
    return _diff("".join(body))


def _files(*hunks):
    """A `review_threads._diff_files` map for `a.py` with these new-side `(start, count)` hunks."""
    return {"a.py": {"hunks": list(hunks)}}


def _code(text, start):
    """The lines of ``text``'s fenced block that opens at or after line ``start`` (fence lines excluded)."""
    lines = text.split("\n")
    open_at = next(i for i in range(start, len(lines)) if lines[i].startswith("```"))
    fence = re.match(r"`+", lines[open_at]).group(0)
    close_at = next(i for i in range(open_at + 1, len(lines)) if lines[i] == fence)
    return lines[open_at], lines[open_at + 1:close_at]


class CutBlocksTests(unittest.TestCase):
    def test_an_added_only_hunk_is_one_block_without_its_outer_context(self):
        blocks, truncated, omitted = pr.cut_blocks(ADDED, None, "file", 40)
        self.assertEqual((truncated, omitted), (False, 0))
        self.assertEqual(blocks, [{"form": "added", "lines": ["    a1", "    a2", "c6", "    a3"],
                                   "old": None, "new": (6, 9), "added": (6, 9), "cut": None}])

    def test_a_mixed_hunk_beyond_a_small_edit_is_a_before_and_after_pair_keeping_its_context(self):
        blocks, _, _ = pr.cut_blocks(PAIR, None, "file", 40)
        self.assertEqual(blocks, [{"form": "pair", "lines": {"before": ["ctx10", "o1", "o2", "o3", "ctx14"],
                                                             "after": ["ctx10", "n1", "n2", "n3", "ctx14"]},
                                   "old": (10, 14), "new": (10, 14), "added": (11, 13), "cut": None}])
        self.assertEqual(pr.block_lines(blocks[0]), 10)

    def test_a_removed_only_hunk_is_one_removed_block_on_old_numbers(self):
        blocks, _, _ = pr.cut_blocks(REMOVED, None, "file", 40)
        self.assertEqual(blocks, [{"form": "removed", "lines": ["    r1", "    r2"], "old": (5, 6), "new": None,
                                   "added": None, "cut": None}])

    def test_a_small_edit_keeps_the_diff_form_with_its_context_and_markers(self):
        blocks, _, _ = pr.cut_blocks(TWO_HUNKS, [21, 21], "line", 40)
        self.assertEqual(blocks, [{"form": "diff", "lines": [" l20", "-l21", "+L21", " l22"], "old": (20, 22),
                                   "new": (20, 22), "added": (21, 21), "cut": None}])
        two = _diff(_hunk(1, 1, " a", "-b", "-c", "+B", "+C", " d"))
        self.assertEqual(pr.cut_blocks(two, None, "file", 40)[0][0]["form"], "diff")
        three = _diff(_hunk(1, 1, " a", "-b", "-c", "+B", "+C", "+D", " d"))
        self.assertEqual(pr.cut_blocks(three, None, "file", 40)[0][0]["form"], "pair")

    def test_a_file_anchor_or_a_range_outside_every_hunk_takes_the_hunks_from_the_top(self):
        whole = pr.cut_blocks(TWO_HUNKS, None, "file", 40)
        self.assertEqual([b["new"] for b in whole[0]], [(1, 4), (20, 22)])
        self.assertEqual(pr.cut_blocks(TWO_HUNKS, [50, 52], "line", 40), whole)
        self.assertEqual([b["new"] for b in pr.cut_blocks(TWO_HUNKS, [2, 2], "line", 40)[0]], [(1, 4)])

    def test_a_pair_that_does_not_fit_falls_back_to_its_diff_form(self):
        # The pair is 10 code lines, its diff form 8.
        blocks, truncated, _ = pr.cut_blocks(PAIR, None, "file", 9)
        self.assertEqual(blocks[0]["form"], "diff")
        self.assertEqual(blocks[0]["lines"], [" ctx10", "-o1", "-o2", "-o3", "+n1", "+n2", "+n3", " ctx14"])
        self.assertEqual((blocks[0]["cut"], truncated), (None, False))

    def test_a_block_that_does_not_fit_even_as_a_diff_is_cut_to_the_lines_left(self):
        blocks, truncated, omitted = pr.cut_blocks(PAIR, None, "file", 3)
        self.assertEqual(blocks, [{"form": "diff", "lines": [" ctx10", "-o1", "-o2"], "old": (10, 12),
                                   "new": (10, 10), "added": None, "cut": (3, 8)}])
        self.assertEqual((truncated, omitted), (True, 0))

    def test_a_long_hunk_under_a_line_anchor_is_centred_on_it(self):
        blocks, truncated, _ = pr.cut_blocks(_long_hunk(), [30, 30], "line", 40)
        self.assertTrue(truncated)
        block = blocks[0]
        self.assertEqual((block["form"], block["cut"]), ("diff", (40, 61)))
        self.assertEqual(len(block["lines"]), 40)
        self.assertLess(abs(block["lines"].index("+y30") - 20), 3)
        # The label numbers the kept lines only.
        first = int(block["lines"][0][2:])
        self.assertEqual(block["new"][0], first)
        self.assertEqual(block["added"], (30, 30))

    def test_the_budget_counts_code_lines_only_and_notes_the_hunks_left_out(self):
        text = _diff(*(_hunk(n * 20, n * 20, " a", "-b", "+B", " c") for n in range(1, 13)))
        blocks, truncated, omitted = pr.cut_blocks(text, None, "file", 40)
        # Ten whole 4-line blocks spend exactly 40 code lines; labels, fences and links are not counted.
        self.assertEqual((len(blocks), sum(pr.block_lines(b) for b in blocks)), (10, 40))
        self.assertEqual((truncated, omitted), (True, 2))
        # A pair counts both of its sides: 10 code lines leave 30.
        added = _hunk(40, 40, *("+y%d" % i for i in range(40)))
        blocks, truncated, omitted = pr.cut_blocks(_diff(PAIR_HUNK, added), None, "file", 40)
        self.assertEqual([pr.block_lines(b) for b in blocks], [10, 30])
        self.assertEqual((blocks[1]["cut"], blocks[1]["new"], truncated, omitted), ((30, 40), (40, 69), True, 0))

    def test_a_no_newline_marker_is_dropped_and_odd_characters_stay_inside_their_line(self):
        text = _diff("@@ -1,2 +1,3 @@\n a\x0cb\n c\rd\n+e\n\\ No newline at end of file\n")
        blocks, truncated, _ = pr.cut_blocks(text, None, "file", 40)
        self.assertEqual(blocks[0]["lines"], ["e"])
        self.assertEqual(blocks[0]["new"], (3, 3))
        self.assertFalse(truncated)

    def test_no_hunk_is_no_block(self):
        self.assertEqual(pr.cut_blocks("diff --git a/x b/x\nold mode 100644\nnew mode 100755\n", None, "file", 40),
                         ([], False, 0))


class RenderBlocksTests(unittest.TestCase):
    def render(self, diff_text, path="a.py", files=None, cap=40, rng=None):
        blocks, _, omitted = pr.cut_blocks(diff_text, rng, "line" if rng else "file", cap)
        return pr.render_blocks(blocks, omitted, path, PR_URL, files)

    def test_an_added_block_is_labelled_fenced_in_its_language_and_linked(self):
        text = self.render(ADDED)
        self.assertEqual(text.split("\n"), [
            "**Added** · `a.py` · lines 6–9", "```python", "    a1", "    a2", "c6", "    a3", "```",
            "[View the change](%s)" % rt.diff_link(PR_URL, "a.py")])
        # With every line indented, the shared indentation is stripped.
        indented = _diff(_hunk(1, 1, "+    x = 1", "+        y = 2"))
        self.assertEqual(_code(self.render(indented), 0)[1], ["x = 1", "    y = 2"])

    def test_a_pair_prints_before_then_after_with_one_link_after_the_after_block(self):
        text = self.render(PAIR, files=_files((11, 3)))
        self.assertEqual(text.split("\n"), [
            "**Before** · `a.py` · old lines 10–14", "```python", "ctx10", "o1", "o2", "o3", "ctx14", "```", "",
            "**After** · `a.py` · lines 10–14", "```python", "ctx10", "n1", "n2", "n3", "ctx14", "```",
            "[View the change](%s)" % rt.diff_link(PR_URL, "a.py", 11, 13)])

    def test_a_removed_block_is_labelled_on_old_numbers_and_links_the_files_diff(self):
        text = self.render(REMOVED, files=_files((5, 1)))
        self.assertEqual(text.split("\n"), [
            "**Removed** · `a.py` · old lines 5–6", "```python", "r1", "r2", "```",
            "[View the change](%s)" % rt.diff_link(PR_URL, "a.py")])

    def test_a_small_edit_is_an_unworded_diff_block_on_new_numbers_with_no_hunk_header(self):
        text = self.render(TWO_HUNKS, rng=[21, 21], files=_files((2, 1), (21, 1)))
        self.assertEqual(text.split("\n"), [
            "`a.py` · lines 20–22", "```diff", " l20", "-l21", "+L21", " l22", "```",
            "[View the change](%s)" % rt.diff_link(PR_URL, "a.py", 21, 21)])
        self.assertNotIn("@@", self.render(TWO_HUNKS))
        # A diff block strips the indentation after its marker column and puts the marker back.
        nested = _diff(_hunk(1, 1, "     a", "-    b", "+    B", "     c"))
        self.assertEqual(_code(self.render(nested), 0)[1], [" a", "-b", "+B", " c"])

    def test_a_cut_block_says_so_and_numbers_only_the_lines_kept(self):
        text = self.render(PAIR, cap=3)
        lines = text.split("\n")
        self.assertEqual(lines[0], "`a.py` · line 10")
        # The note is a paragraph of its own, after the link: on the link's next line CommonMark would join them.
        self.assertEqual(lines[-3:], ["[View the change](%s)" % rt.diff_link(PR_URL, "a.py"), "",
                                      "*Cut to fit: 3 of 8 lines shown.*"])
        # A cut that kept only removed lines numbers the old side.
        removed_only = _diff(_hunk(5, 5, "-a", "-b", "-c", "+A", "+B", "+C"))
        self.assertEqual(self.render(removed_only, cap=2).split("\n")[0], "`a.py` · old lines 5–6")

    def test_hunks_left_out_whole_are_noted_after_the_last_block(self):
        text = _diff(*(_hunk(n * 20, n * 20, " a", "-b", "+B", " c") for n in range(1, 13)))
        self.assertTrue(self.render(text).endswith("\n\n*2 more change(s) in this file not shown.*"))

    def test_the_language_comes_from_the_suffix_table_with_a_plain_text_fallback(self):
        for path, language in (("a.py", "python"), ("A.PY", "python"), ("app/models/user.rb", "ruby"),
                               ("Sources/App.swift", "swift"), ("x.unknownext", "text"), ("Makefile", "text")):
            self.assertEqual(pr.fence_language(path), language, path)
            self.assertEqual(_code(self.render(ADDED, path=path), 0)[0], "```" + language)
        # A small edit always fences as a diff, whatever the file.
        self.assertEqual(_code(self.render(TWO_HUNKS, path="x.rb"), 0)[0], "```diff")

    def test_a_pair_keeps_a_re_indent_visible_and_never_merges_a_tab_with_spaces(self):
        dedent = _diff(_hunk(1, 1, "-        a", "-        b", "-        c", "+    a", "+    b", "+    c"))
        text = self.render(dedent)
        self.assertEqual(_code(text, 0)[1], ["    a", "    b", "    c"])
        self.assertEqual(_code(text, text.split("\n").index("") + 1)[1], ["a", "b", "c"])
        tabs = _diff(_hunk(1, 1, "+\tx", "+    y"))
        self.assertEqual(_code(self.render(tabs), 0)[1], ["\tx", "    y"])

    def test_code_holding_a_fence_gets_a_longer_one(self):
        text = self.render(_diff(_hunk(1, 1, "+s = '```'", "+t = 1")))
        fence, code = _code(text, 0)
        self.assertEqual(fence, "````python")
        self.assertEqual(code, ["s = '```'", "t = 1"])
        self.assertEqual(text.split("\n")[4], "````")

    def test_an_added_span_inside_one_hunk_links_its_lines_else_the_file(self):
        self.assertIn("[View the change](%s)" % rt.diff_link(PR_URL, "a.py", 6, 9),
                      self.render(ADDED, files=_files((6, 4))))
        # Two `-U0` hunks (the context line between them is unchanged), or no hunk map: the file's diff.
        for files in (_files((6, 2), (9, 1)), None):
            self.assertIn("[View the change](%s)" % rt.diff_link(PR_URL, "a.py"), self.render(ADDED, files=files))

    def test_a_lone_cr_renders_as_a_symbol_so_it_never_ends_the_line(self):
        text = self.render(_diff("@@ -1,2 +1,3 @@\n a\n b\n+c\rd\n\\ No newline at end of file\n"))
        self.assertEqual(_code(text, 0)[1], ["c␍d"])
        self.assertNotIn("\r", text)
        self.assertNotIn("No newline", text)

    def test_a_crlf_files_line_endings_are_not_code(self):
        # A CRLF file's diff lines each end with `\r`: it is the line ending, never a `␍` on every line, and a blank
        # CRLF line still reads as blank, so the shared indentation is stripped.
        crlf = _diff("@@ -1,1 +1,4 @@\n ctx\r\n+    if x:\r\n+\r\n+        y()\r\n")
        text = self.render(crlf)
        self.assertNotIn("\u240d", text)
        self.assertEqual(_code(text, 0)[1], ["if x:", "", "    y()"])
        # An embedded `\r` still renders as the symbol (the positive control).
        self.assertIn("a\u240db", self.render(_diff("@@ -1,1 +1,2 @@\n ctx\r\n+a\rb\r\n")))

    def test_a_pr_chosen_path_never_leaves_its_code_span(self):
        text = self.render(ADDED, path="a`b\n**x**.py")
        lines = text.split("\n")
        self.assertEqual(lines[0], "**Added** · ``a`b�**x**.py`` · lines 6–9")
        self.assertEqual(self.render(ADDED, path="`a.py").split("\n")[0], "**Added** · `` `a.py `` · lines 6–9")
        # The file's line count is its code lines plus one label, two fence lines and one link per block.
        self.assertEqual(len(lines), 4 + 4)

    def test_no_block_renders_nothing(self):
        self.assertEqual(pr.render_blocks([], 0, "a.py", PR_URL, None), "")


class PrepSandboxTestCase(unittest.TestCase):
    """A sandbox origin and clone with a work worktree on the issue's branch, whose HEAD is the PR head."""

    BASE_FILES = {
        "src/a.txt": "".join("line %d\n" % i for i in range(1, 81)),
        "bin.dat": "\x00\x01base\x00",
        "keep.txt": "unchanged\n",
    }

    def setUp(self):
        self.origin = gitsandbox.mk_origin()
        self.addCleanup(self.origin.cleanup)
        self.clone = gitsandbox.mk_clone(self.origin)
        self.addCleanup(self.clone.cleanup)
        self._commit(self.clone.path, self.BASE_FILES)
        self._git(self.clone.path, "push", "-q", "origin", "main")
        self._git(self.clone.path, "checkout", "-q", "-b", BRANCH)
        a = ["line %d\n" % i for i in range(1, 81)]
        a[9] = "line 10 changed\n"
        for i in range(39, 72):
            a[i] = "line %d rewritten\n" % (i + 1)
        files = {"src/a.txt": "".join(a), "bin.dat": "\x00\x02head\x00"}
        for n in range(1, 5):
            files["docs/m%d.txt" % n] = "".join("member %d line %d\n" % (n, i) for i in range(1, 21))
        self.first = self._commit(self.clone.path, {"src/a.txt": "".join(a[:30]) + "".join(
            "line %d\n" % i for i in range(31, 81))})
        self.head = self._commit(self.clone.path, files)
        self._git(self.clone.path, "push", "-q", "origin", BRANCH)
        self._git(self.clone.path, "checkout", "-q", "main")
        self.worktree = self.clone.path / ".worktrees" / BRANCH
        self._git(self.clone.path, "worktree", "add", "-q", str(self.worktree), BRANCH)
        self.fixtures = Path(tempfile.mkdtemp(prefix="gh-pipeline-test-review-"))
        self.addCleanup(shutil.rmtree, str(self.fixtures), True)
        self.scratch = Path(tempfile.mkdtemp(prefix="gh-pipeline-test-review-scratch-"))
        self.addCleanup(shutil.rmtree, str(self.scratch), True)
        self.entries = []
        self.threads = []
        self.reviews = []
        self.pr_list = [{"number": 5, "title": "t", "author": {"login": "me"}, "isDraft": True,
                         "headRefName": BRANCH, "baseRefName": "main", "url": PR_URL,
                         "updatedAt": "2026-10-28T00:00:00Z", "isCrossRepository": False}]
        self.pr_list_exit = 0
        self.gather = (0, {"status": "ok", "title": "Review threads", "notices": []})
        self.pr_head = self.head
        self.branch = BRANCH
        # #270: the PR author (the viewer `_page` reports is `me`) and body a design summary's rows read.
        self.pr_author = "me"
        self.pr_body = ""

    def _git(self, cwd, *args):
        return gitsandbox._run_git(list(args), cwd=cwd)

    def _commit(self, cwd, files):
        for name, text in files.items():
            path = Path(cwd) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            self._git(cwd, "add", name)
        self._git(cwd, "commit", "-q", "-m", "c")
        return self._git(cwd, "rev-parse", "HEAD").stdout.strip()

    def _answer(self, argv, payload=None, exit_code=0, text=None):
        name = "out%d.txt" % len(self.entries)
        (self.fixtures / name).write_text(text if text is not None else json.dumps(payload), encoding="utf-8")
        self.entries.append({"argv": argv, "stdout_file": name, "exit_code": exit_code})

    def _pr_facts(self, number, repo, scratch_dir=None, cwd=None, **_kw):
        return ({"number": number, "url": PR_URL, "headRefName": self.branch, "baseRefName": "main",
                 "headRefOid": self.pr_head, "state": "OPEN", "author": {"login": self.pr_author},
                 "body": self.pr_body}, [], None)

    def _plan_thread(self, *comments):
        """A gather envelope whose inline thread holds ``(association, body)`` comments."""
        thread = [{"id": "N%d" % i, "databaseId": i, "author": {"login": "u%d" % i}, "authorAssociation": assoc,
                   "body": body, "createdAt": "2026-10-28T00:00:00Z", "url": "%s#c%d" % (PR_URL, i)}
                  for i, (assoc, body) in enumerate(comments, 1)]
        self.gather = (0, {"status": "ok", "title": "t", "notices": [], "thread_mode": "inline",
                           "thread": json.dumps(thread)})

    def _build(self, refresh=False, head=None, cwd=None, phase=None):
        self._answer(["pr", "list", "--repo", "o/r", "--head", self.branch, "--state", "open", "--json",
                      "number,title,author,isDraft,headRefName,baseRefName,url,updatedAt,isCrossRepository"],
                     self.pr_list, exit_code=self.pr_list_exit)
        self._answer(rt.query_argv("o/r", 5)[1:], _page(self.threads, reviews=self.reviews))
        (self.fixtures / "manifest.json").write_text(json.dumps(self.entries), encoding="utf-8")
        env = shimenv.intercepted_env(base_env=os.environ)
        env["GH_SHIM_FIXTURES"] = str(self.fixtures)
        with mock.patch.dict(os.environ, {"GH_SHIM_FIXTURES": str(self.fixtures), "PATH": env["PATH"]}), \
                mock.patch.object(pr.gh_gather, "run", return_value=self.gather) as self.gather_run, \
                mock.patch.object(pr.gh_pr_gather, "build_pr_facts", side_effect=self._pr_facts):
            return pr.build_review(171, "o/r", str(self.scratch), cwd=str(cwd or self.worktree), refresh=refresh,
                                   head=head, env=env, phase=phase, runner=getattr(self, "runner", None),
                                   opener=getattr(self, "opener", None))

    def _root(self, f, flags, path="src/a.txt", rng=(40, 42), head=None, phase=None, body=None, group=None,
              advisory=False, **kw):
        subject = "line" if rng is not None else "file"
        start, end = rng if rng is not None else (None, None)
        return _comment(rt.stamp_root(f, head or self.head, path, subject, start, end, list(flags),
                                      body if body is not None else "Claim: c%d\nwhy %d" % (f, f), phase=phase,
                                      group=group, advisory=advisory, pr_url=PR_URL), **kw)


class PrepReviewTests(PrepSandboxTestCase):
    def test_items_come_in_rank_order_with_excerpts_links_and_left_out_counts(self):
        self.threads = [
            _thread("T1", [self._root(1, ["plan:src/a.txt:10 — renamed"], rng=(10, 10))]),
            _thread("T2", [self._root(2, ["security:SEC-1"])]),
            _thread("T3", [self._root(3, ["sensitive:src/a.txt"]),
                           _comment(rt.stamp_reply(self.head, "accept: fine", f=3, decision="accept"))]),
            _thread("T4", [self._root(4, ["sensitive:src/a.txt"]),
                           _comment(rt.stamp_reply(self.head, "changes: guard it", f=4, decision="changes"))]),
            _thread("T5", [self._root(5, ["out-of-plan:bin.dat"], path="bin.dat", rng=None)]),
        ]
        payload, notices, decision = self._build()
        self.assertIsNone(decision)
        self.assertEqual(notices, [])
        self.assertEqual(payload["pr"], {"number": 5, "url": PR_URL, "files_url": PR_URL + "/files",
                                         "head_ref": BRANCH, "base_ref": "main", "head": self.head})
        self.assertEqual(payload["review"]["head"], self.head)
        self.assertTrue(payload["review"]["available"])
        # Every thread's state as it reads now, for the playbook's closing re-read.
        states = {t["id"]: t["state"] for t in json.loads(Path(payload["review"]["threads_path"]).read_text())}
        self.assertEqual((states["T3"], states["T4"]), ("accepted", "changes-requested"))
        items = payload["items"]
        self.assertEqual([i["key"] for i in items], ["F2", "F1", "F5"])
        self.assertEqual([(i["seq"], i["of"]) for i in items], [(1, 3), (2, 3), (3, 3)])
        self.assertEqual([i["security"] for i in items], [True, False, False])
        self.assertEqual(items[0]["claim"], "c2")
        # DoD 2 through the reader: the viewer's accept decision reads accepted, a changes decision
        # changes-requested — neither is an item.
        self.assertEqual(payload["left_out"], {"replaced": 0, "retired": 0, "changes-requested": 1, "superseded": 0,
                                               "accepted": 1, "operator_awaiting_resolver": 0})
        security = items[0]["excerpt"]
        self.assertEqual(security["kind"], "code")
        self.assertEqual(Path(security["path"]).name, "excerpt-1-F2.md")
        text = Path(security["path"]).read_text(encoding="utf-8").splitlines()
        digest = hashlib.sha256(b"src/a.txt").hexdigest()
        # #277: the rewrite (33 lines out, 33 in) fits neither as a pair nor as a diff, so it is a diff cut to the
        # 40 code lines around the anchor, labelled with the new-side lines it keeps, linked and noted.
        self.assertRegex(text[0], r"^`src/a\.txt` · lines \d+–\d+$")
        self.assertEqual(text[1], "```diff")
        code = text[2:text.index("```", 2)]
        self.assertIn("+line 41 rewritten", code)
        self.assertNotIn("+line 10 changed", code)
        self.assertFalse(any(line.startswith("@@") for line in text))
        self.assertEqual(security["lines"], pr.EXCERPT_LINES)
        self.assertEqual(security["lines"], len(code))
        self.assertTrue(security["truncated"])
        self.assertTrue(text[-3].startswith("[View the change](%s/files#diff-%sR" % (PR_URL, digest)), text[-3])
        self.assertEqual(text[-2:], ["", "*Cut to fit: 40 of 72 lines shown.*"])
        plan = Path(items[1]["excerpt"]["path"]).read_text(encoding="utf-8").splitlines()
        # A one-line edit stays a diff, labelled on the new side, its link on the changed line.
        self.assertEqual(plan, ["`src/a.txt` · lines 7–13", "```diff", " line 7", " line 8", " line 9",
                                "-line 10", "+line 10 changed", " line 11", " line 12", " line 13", "```",
                                "[View the change](%s/files#diff-%sR10)" % (PR_URL, digest)])
        self.assertEqual(items[1]["excerpt"]["lines"], 8)
        self.assertEqual(items[2]["excerpt"], {"path": None, "kind": "none", "reason": "binary"})
        # #245: the change link is line-anchored where the thread's range sits inside one hunk of the PR's diff
        # (F2's 40-42 inside the rewritten 40-72, F1's line 10), file-level on a file thread (F5).
        anchors = {i["key"]: i["link"].rpartition("#")[2] for i in items}
        self.assertEqual(anchors, {"F2": "diff-%sR40-R42" % digest, "F1": "diff-%sR10" % digest,
                                   "F5": "diff-" + hashlib.sha256(b"bin.dat").hexdigest()})
        self.assertTrue(all(i["link"].startswith(PR_URL + "/files#") for i in items))
        # The thread link is the root comment's URL, a separate fact.
        self.assertTrue(all(i["url"] and i["url"] != i["link"] for i in items))
        self.assertEqual(Path(items[0]["root_text_path"]).read_text(encoding="utf-8"),
                         "**F2**\n\nClaim: c2\nwhy 2\n\n%s\n" % rt.CLOSINGS["security"])

    def test_a_pause_thread_and_an_answered_operator_thread_are_items(self):
        self.threads = [
            _thread("P", [self._root(1, ["sensitive:src/a.txt"], phase=2)]),
            _thread("O", [_comment("please rename", commit=self.head),
                          _comment(rt.stamp_reply(self.head, "renamed"), created="2026-10-02T00:00:00Z")],
                    line=10, start=10),
            _thread("Q", [_comment("is this right?", commit=self.head)], line=10, start=10),
        ]
        payload, _, _ = self._build()
        self.assertEqual([(i["key"], i["phase"], i["origin"]) for i in payload["items"]],
                         [("F1", 2, "pipeline"), ("O1", None, "operator")])
        self.assertEqual(payload["left_out"]["operator_awaiting_resolver"], 1)
        operator = Path(payload["items"][1]["excerpt"]["path"]).read_text(encoding="utf-8")
        self.assertIn("+line 10 changed", operator)

    def _answered(self, commit, line):
        return _thread("O", [_comment("is this right?", commit=commit),
                             _comment(rt.stamp_reply(self.head, "yes"), created="2026-10-02T00:00:00Z")],
                       line=line, start=line)

    def test_an_unmappable_line_anchor_takes_the_file_from_the_top(self):
        # An operator's comment on a commit missing locally (a force-push): its range cannot be mapped. (A
        # pipeline root there reads `superseded` and is never an item.)
        self.threads = [self._answered("c" * 40, 41)]
        payload, _, _ = self._build()
        text = Path(payload["items"][0]["excerpt"]["path"]).read_text(encoding="utf-8").splitlines()
        self.assertIn("+line 10 changed", text)
        self.assertEqual(text[0], "`src/a.txt` · lines 7–13")
        # The positive control: the same anchor at a commit that exists centres on line 41.
        self.entries = []
        self.threads = [self._answered(self.head, 41)]
        payload, _, _ = self._build()
        text = Path(payload["items"][0]["excerpt"]["path"]).read_text(encoding="utf-8").splitlines()
        self.assertNotIn("+line 10 changed", text)
        self.assertIn("+line 41 rewritten", text)

    def test_a_demoted_marked_root_keeps_all_of_its_text(self):
        # SEC-3: a trusted author without a resolution-grade permission cannot mark; their stamped root is
        # their human text (an operator thread), shown whole, never with its first two lines dropped.
        root = self._root(1, ["sensitive:src/a.txt"], login="writer", association="MEMBER")
        self.threads = [_thread("D", [root, _comment(rt.stamp_reply(self.head, "noted"),
                                                     created="2026-10-02T00:00:00Z")])]
        self._answer(rt.permission_argv("o/r", "writer")[1:], text="triage\n")
        payload, _, _ = self._build()
        item = payload["items"][0]
        self.assertEqual((item["key"], item["origin"]), ("O1", "operator"))
        text = Path(item["root_text_path"]).read_text(encoding="utf-8")
        self.assertTrue(text.startswith(rt.MARKER), text)
        self.assertIn("<!-- F1 · head", text)

    def test_a_base_side_operator_comment_takes_the_file_from_the_top(self):
        # Its line numbers the base file, not the head: never centred as if it were a head line.
        thread = self._answered(self.head, 41)
        thread["diffSide"] = "LEFT"
        self.threads = [thread]
        payload, _, _ = self._build()
        text = Path(payload["items"][0]["excerpt"]["path"]).read_text(encoding="utf-8").splitlines()
        self.assertEqual(text[0], "`src/a.txt` · lines 7–13")

    def test_a_thread_on_a_file_the_pr_does_not_change_has_no_hunk(self):
        self.threads = [_thread("K", [_comment("why keep this?", commit=self.head),
                                      _comment(rt.stamp_reply(self.head, "it stays"), created="2026-10-02T00:00:00Z")],
                                path="keep.txt", line=1, start=1)]
        payload, _, _ = self._build()
        self.assertEqual(payload["items"][0]["excerpt"], {"path": None, "kind": "none", "reason": "no-hunk"})

    def test_a_line_anchor_mapped_from_an_earlier_commit_follows_its_code(self):
        # Rooted at `first` (before line 10 changed), anchored on 10: still line 10 at the PR head.
        self.threads = [_thread("M", [self._root(1, ["plan:src/a.txt:10 — x"], head=self.first, rng=(10, 10))])]
        payload, _, _ = self._build()
        self.assertIn("+line 10 changed",
                      Path(payload["items"][0]["excerpt"]["path"]).read_text(encoding="utf-8").splitlines())

    def test_a_batch_gives_each_member_a_capped_excerpt_until_the_budget_is_spent(self):
        members = ["routine:docs/m%d.txt" % n for n in (3, 1, 4, 2)]
        self.threads = [_thread("B", [self._root(1, members, path="docs/m3.txt", rng=None)])]
        payload, _, _ = self._build()
        item = payload["items"][0]
        self.assertEqual(item["rank"], 6)
        self.assertIsNone(item["excerpt"])
        self.assertEqual([m["path"] for m in item["members"]], ["docs/m%d.txt" % n for n in (1, 2, 3, 4)])
        self.assertEqual([m["elided"] for m in item["members"]], [False, False, False, True])
        self.assertEqual([m["excerpt"]["lines"] for m in item["members"][:3]], [pr.MEMBER_LINES] * 3)
        self.assertTrue(all(m["excerpt"]["truncated"] for m in item["members"][:3]))
        self.assertIsNone(item["members"][3]["excerpt"])
        self.assertEqual(sorted(p.name for p in self.scratch.glob("excerpt-*")),
                         ["excerpt-1-F1-m%d.md" % n for n in (1, 2, 3)])
        # #277: each member renders by the same rules within `MEMBER_LINES` code lines: a new file is one Added
        # block, cut to fit, fenced as plain text (no table entry for `.txt`), linked on the lines it shows.
        first = Path(item["members"][0]["excerpt"]["path"]).read_text(encoding="utf-8").splitlines()
        self.assertEqual(first, ["**Added** · `docs/m1.txt` · lines 1–12", "```text"]
                         + ["member 1 line %d" % i for i in range(1, 13)]
                         + ["```", "[View the change](%s)" % rt.diff_link(PR_URL, "docs/m1.txt", 1, 12), "",
                            "*Cut to fit: 12 of 20 lines shown.*"])
        for member in item["members"]:
            self.assertTrue(member["link"].endswith("#diff-" + hashlib.sha256(member["path"].encode()).hexdigest()))

    def test_a_batch_member_is_line_anchored_only_on_the_thread_anchor_path(self):
        # #245: the member the thread is anchored on, with its range inside a hunk, gets the line link; every
        # other member keeps the file-level link.
        members = ["routine:docs/m%d.txt" % n for n in (1, 2)]
        self.threads = [_thread("B", [self._root(1, members, path="docs/m1.txt", rng=(3, 5))],
                                path="docs/m1.txt", line=5, start=3)]
        payload, _, _ = self._build()
        links = {m["path"]: m["link"].rpartition("#")[2] for m in payload["items"][0]["members"]}
        # The item's own link is its anchor member's, which the walk prints in its place.
        self.assertEqual(payload["items"][0]["link"],
                         next(m["link"] for m in payload["items"][0]["members"] if m["path"] == "docs/m1.txt"))
        self.assertEqual(links, {
            "docs/m1.txt": "diff-%sR3-R5" % hashlib.sha256(b"docs/m1.txt").hexdigest(),
            "docs/m2.txt": "diff-" + hashlib.sha256(b"docs/m2.txt").hexdigest()})

    def test_a_line_range_outside_every_hunk_gets_the_file_link(self):
        # Line 20 of src/a.txt is unchanged (the hunks are line 10 and 40-72): no line in the diff to point at.
        self.threads = [_thread("O", [_comment("why this?", commit=self.head),
                                      _comment(rt.stamp_reply(self.head, "it stays"), created="2026-10-02T00:00:00Z")],
                                line=20, start=20)]
        payload, _, _ = self._build()
        self.assertEqual(payload["items"][0]["link"],
                         PR_URL + "/files#diff-" + hashlib.sha256(b"src/a.txt").hexdigest())
        # The positive control: the same thread on line 41 is line-anchored.
        self.entries = []
        self.threads = [self._answered(self.head, 41)]
        payload, _, _ = self._build()
        self.assertTrue(payload["items"][0]["link"].endswith("R41"), payload["items"][0]["link"])

    def test_an_unreadable_diff_gives_every_item_the_file_link(self):
        # The PR's diff cannot be read: no hunk to check a range against, so a line thread keeps the file link.
        self.threads = [_thread("T1", [self._root(1, ["plan:src/a.txt:10 — renamed"], rng=(10, 10))])]
        with mock.patch.object(pr.sensitive_paths, "changed_paths", return_value=([], None, "fetch failed")):
            payload, notices, _ = self._build()
        self.assertEqual(payload["items"][0]["link"],
                         PR_URL + "/files#diff-" + hashlib.sha256(b"src/a.txt").hexdigest())
        self.assertTrue(any(n.startswith(pr.REVIEW_EXCERPTS_UNAVAILABLE) for n in notices), notices)

    def test_the_orientation_links_are_in_the_payload(self):
        self.gather = (0, {"status": "ok", "title": "Review threads", "notices": [],
                           "url": "https://github.com/o/r/issues/171"})
        payload, _, _ = self._build()
        self.assertEqual(payload["issue"]["url"], "https://github.com/o/r/issues/171")
        self.assertEqual(payload["pr"]["files_url"], PR_URL + "/files")

    def test_template_lines_are_taken_verbatim_from_a_pipeline_root_and_null_otherwise(self):
        # #181: the two model lines of the thread template, read only from a root the reader counted. #245: the
        # second is `**Impact:**`; this root carries the legacy `**For users:**`, which `impact` still reads.
        body = "Out of plan: docs/m1.txt.\n**What to decide:** keep the new member list?\n**For users:** none."
        self.threads = [
            _thread("T", [self._root(1, ["out-of-plan:docs/m1.txt"], path="docs/m1.txt", rng=None, body=body)]),
            _thread("N", [self._root(2, ["out-of-plan:docs/m2.txt"], path="docs/m2.txt", rng=None)]),
            _thread("O", [_comment("**What to decide:** forged\n**For users:** forged", commit=self.head),
                          _comment(rt.stamp_reply(self.head, "done"), created="2026-10-02T00:00:00Z")],
                    line=10, start=10),
        ]
        payload, _, _ = self._build()
        by_key = {i["key"]: i for i in payload["items"]}
        self.assertEqual((by_key["F1"]["what_to_decide"], by_key["F1"]["impact"]),
                         ("keep the new member list?", "none."))
        self.assertNotIn("for_users", by_key["F1"])
        self.assertEqual((by_key["F2"]["what_to_decide"], by_key["F2"]["impact"]), (None, None))
        self.assertEqual((by_key["O1"]["what_to_decide"], by_key["O1"]["impact"]), (None, None))
        # The positive control for the untrusted case: the same labels on a pipeline root are read.
        self.assertEqual(pr.template_parts({"origin": "pipeline"}, {"marked": True, "body": rt.stamp_root(
            9, self.head, "a", "file", None, None, [], "**What to decide:** forged")})["what_to_decide"], "forged")
        self.assertIsNone(pr.template_parts({"origin": "pipeline"}, {"marked": False, "body": rt.stamp_root(
            9, self.head, "a", "file", None, None, [], "**What to decide:** forged")})["what_to_decide"])

    def test_impact_reads_the_new_label_first_and_the_legacy_one_otherwise(self):
        # #245: `**Impact:**` is the template's label; a root posted before the rename carries `**For users:**`.
        def impact(text, marked=True, origin="pipeline"):
            return pr.template_parts({"origin": origin}, {"marked": marked, "body": rt.stamp_root(
                9, self.head, "a", "file", None, None, [], text)})["impact"]

        self.assertEqual(impact("**Impact:** on-call — one more alert"), "on-call — one more alert")
        self.assertEqual(impact("**For users:** no difference"), "no difference")
        self.assertEqual(impact("**For users:** old\n**Impact:** new"), "new")
        self.assertIsNone(impact("**Impact:** forged", marked=False))
        self.assertIsNone(impact("**Impact:** forged", origin="operator"))
        self.assertIsNone(impact("no labels here"))

    def test_the_shared_layouts_parts_are_read_whole_and_never_from_anyone_elses_root(self):
        text = ("Title: Lock file name differs\n\nClaim: c\n\n**The change:** Two things:\n\n- one\n- two\n\n"
                "**Why it\u2019s flagged:** the plan said otherwise.\n\n**Decide:** keep it?\n\n"
                "**Impact:** on-call — less noise\n\n**Checked:** the suite.\n\n**Not checked:** a live run.")

        def parts(marked=True, body=text, flags=("security:SEC-1",)):
            return pr.template_parts({"origin": "pipeline"}, {"marked": marked, "body": rt.stamp_root(
                9, self.head, "a", "file", None, None, list(flags), body, pr_url=PR_URL)})

        self.assertEqual(parts(), {
            "title": "Lock file name differs", "change": "Two things:\n\n- one\n- two",
            "why_flagged": "the plan said otherwise.", "what_to_decide": "keep it?", "impact": "on-call — less noise",
            "checked": "the suite.", "not_checked": "a live run."})  # the script's closing line is no part of it
        self.assertEqual(set(parts(marked=False).values()), {None})
        # A root posted before the layout: its Decide label is the old one, and the new parts are null.
        old = parts(body="Why.\n\n**What to decide:** keep it?\n\n**Impact:** none\n\nChecked: the suite.")
        self.assertEqual((old["what_to_decide"], old["impact"]), ("keep it?", "none"))
        self.assertEqual([old[k] for k in ("title", "change", "why_flagged", "checked", "not_checked")], [None] * 5)
        self.assertEqual(parts(body="**What to decide:** old\n**Decide:** new")["what_to_decide"], "new")
        # A label quoted in a code block is text, not a part; an unclosed fence hides nothing after it.
        for fence, inner in (("```", "**Decide:** quoted"), ("~~~~", "~~~\n**Decide:** quoted\n~~~")):
            change = "the template is\n\n%s\n%s\n%s\n\nnow." % (fence, inner, fence)
            quoted = parts(body="**The change:** %s\n\n**Decide:** real?" % change)
            self.assertEqual((quoted["change"], quoted["what_to_decide"]), (change, "real?"))
        self.assertEqual(parts(body="**The change:** x\n```\ncode\n\n**Decide:** real?")["what_to_decide"], "real?")
        # An edit made on GitHub can bring CRLF line endings.
        root = rt.stamp_root(9, self.head, "a", "file", None, None, ["plan:a"], text).replace("\n", "\r\n")
        crlf = pr.template_parts({"origin": "pipeline"}, {"marked": True, "body": root})
        self.assertEqual((crlf["title"], crlf["not_checked"]), ("Lock file name differs", "a live run."))

    def test_groups_riders_and_advisory_batches_show_every_member(self):
        # #181: a sensitive group ranks 2, a subject shows its riders, an advisory batch comes last; every
        # multi-file thread excerpts each path its acceptance covers.
        self.threads = [
            _thread("A", [self._root(1, ["routine:docs/m1.txt"], path="docs/m1.txt", rng=None, advisory=True)]),
            _thread("B", [self._root(2, ["routine:docs/m2.txt"], path="docs/m2.txt", rng=None)]),
            _thread("G", [self._root(3, ["sensitive:docs/m4.txt", "sensitive:docs/m3.txt"], path="docs/m4.txt",
                                     rng=None, group="sensitive")]),
            _thread("R", [self._root(4, ["out-of-plan:src/a.txt", "out-of-plan:bin.dat"], rng=None)]),
            _thread("S", [self._root(5, ["out-of-plan:docs/m3.txt"], path="docs/m3.txt", rng=None)]),
        ]
        payload, _, _ = self._build()
        items = payload["items"]
        self.assertEqual([i["key"] for i in items], ["F3", "F4", "F5", "F2", "F1"])
        by_key = {i["key"]: i for i in items}
        self.assertEqual((by_key["F3"]["rank"], by_key["F3"]["group"], by_key["F3"]["advisory"]),
                         (2, "sensitive", False))
        self.assertEqual([m["path"] for m in by_key["F3"]["members"]], ["docs/m4.txt", "docs/m3.txt"])
        self.assertEqual([m["path"] for m in by_key["F4"]["members"]], ["src/a.txt", "bin.dat"])
        self.assertEqual([m["kind"] for m in by_key["F4"]["members"]], ["code", "none"])
        self.assertIsNone(by_key["F4"]["excerpt"])
        # A single-file thread keeps its one excerpt and no members.
        self.assertEqual((by_key["F5"]["members"], by_key["F5"]["excerpt"]["kind"]), ([], "code"))
        self.assertEqual((by_key["F1"]["advisory"], by_key["F2"]["advisory"]), (True, False))
        self.assertEqual([m["path"] for m in by_key["F1"]["members"]], ["docs/m1.txt"])

    def test_members_are_projected_through_the_prs_renames(self):
        # R5.15: build_items reads one rename listing, merge base to judged head, and shows members at head names.
        self.threads = [
            _thread("R", [self._root(1, ["out-of-plan:docs/m1.txt", "out-of-plan:docs/old.txt"], path="docs/m1.txt",
                                     rng=None)]),
            _thread("B", [self._root(2, ["routine:docs/m2.txt", "routine:docs/old2.txt"], path="docs/m2.txt",
                                     rng=None)]),
        ]
        with mock.patch.object(pr.review_threads, "rename_aliases",
                               return_value={"docs/old.txt": "docs/m3.txt", "docs/old2.txt": "docs/m4.txt"}) as aliases:
            payload, _, _ = self._build()
        self.assertEqual(aliases.call_count, 1)
        self.assertEqual(aliases.call_args[0][2], self.head)
        self.assertRegex(aliases.call_args[0][1], r"^[0-9a-f]{40}$")
        by_key = {i["key"]: i for i in payload["items"]}
        self.assertEqual([m["path"] for m in by_key["F1"]["members"]], ["docs/m1.txt", "docs/m3.txt"])
        self.assertEqual([m["path"] for m in by_key["F2"]["members"]], ["docs/m2.txt", "docs/m4.txt"])

    def test_a_swapped_pair_of_members_each_links_its_own_file(self):
        # Two files that swapped names: members arrive at head names, and each links its own file, never the other's.
        self.threads = [_thread("S", [self._root(1, ["out-of-plan:docs/m1.txt", "out-of-plan:docs/m2.txt"],
                                                 path="docs/m1.txt", rng=None)])]
        with mock.patch.object(pr.review_threads, "rename_aliases",
                               return_value={"docs/m1.txt": "docs/m2.txt", "docs/m2.txt": "docs/m1.txt"}):
            payload, _, _ = self._build()
        members = payload["items"][0]["members"]
        self.assertEqual(sorted(m["path"] for m in members), ["docs/m1.txt", "docs/m2.txt"])
        for member in members:
            self.assertTrue(member["link"].endswith("#diff-" + hashlib.sha256(member["path"].encode()).hexdigest()),
                            member)

    def test_an_items_link_names_its_file_at_the_head_name(self):
        # A thread rooted before a rename carries the old name; its change link names the file the Files view shows.
        self.threads = [_thread("R", [self._root(1, ["out-of-plan:docs/old.txt"], path="docs/old.txt", rng=None)])]
        with mock.patch.object(pr.review_threads, "rename_aliases", return_value={"docs/old.txt": "docs/m1.txt"}):
            payload, _, _ = self._build()
        self.assertTrue(payload["items"][0]["link"].endswith("#diff-" + hashlib.sha256(b"docs/m1.txt").hexdigest()))

    def test_an_excerpt_labels_and_links_its_file_at_the_head_name(self):
        # #277: the diff is read under the thread's own path, while every label and link names the file at the
        # judged head (the rename listing's head name), as the item's own link does.
        self.threads = [_thread("R", [self._root(1, ["plan:src/a.txt:10 — x"], rng=(10, 10))])]
        with mock.patch.object(pr.review_threads, "rename_aliases", return_value={"src/a.txt": "lib/b.txt"}):
            payload, _, _ = self._build()
        text = Path(payload["items"][0]["excerpt"]["path"]).read_text(encoding="utf-8").splitlines()
        self.assertEqual(text[0], "`lib/b.txt` · lines 7–13")
        self.assertIn("+line 10 changed", text)
        self.assertEqual(text[-1], "[View the change](%s)" % rt.diff_link(PR_URL, "lib/b.txt"))

    def test_a_file_that_is_not_utf8_reads_unread_and_the_rest_still_cut(self):
        self._git(self.worktree, "checkout", "-q", BRANCH)
        (self.worktree / "latin.txt").write_bytes(b"caf\xe9\n")
        self._git(self.worktree, "add", "latin.txt")
        self._git(self.worktree, "commit", "-q", "-m", "latin")
        self.head = self.pr_head = self._git(self.worktree, "rev-parse", "HEAD").stdout.strip()
        self._git(self.worktree, "push", "-q", "origin", BRANCH)
        self.threads = [_thread("L", [self._root(1, ["out-of-plan:latin.txt"], path="latin.txt", rng=None)]),
                        _thread("A", [self._root(2, ["out-of-plan:src/a.txt"], rng=None)])]
        payload, _, _ = self._build()
        by_key = {i["key"]: i for i in payload["items"]}
        self.assertEqual(by_key["F1"]["excerpt"], {"path": None, "kind": "none", "reason": "unread"})
        self.assertEqual(by_key["F2"]["excerpt"]["kind"], "code")

    def test_a_line_thread_on_a_file_that_is_not_utf8_maps_nothing_and_the_prep_still_runs(self):
        # #277: mapping a line anchor reads the file's diff too; a strict decode error there must not cost the review.
        self._git(self.worktree, "checkout", "-q", BRANCH)
        (self.worktree / "latin.txt").write_bytes(b"caf\xe9\nb\n")
        self._git(self.worktree, "add", "latin.txt")
        self._git(self.worktree, "commit", "-q", "-m", "latin")
        rooted = self._git(self.worktree, "rev-parse", "HEAD").stdout.strip()
        (self.worktree / "latin.txt").write_bytes(b"caf\xe9\nB\xe9\n")
        self._git(self.worktree, "commit", "-q", "-am", "latin 2")
        self.head = self.pr_head = self._git(self.worktree, "rev-parse", "HEAD").stdout.strip()
        self._git(self.worktree, "push", "-q", "origin", BRANCH)
        self.threads = [_thread("O", [_comment("is this right?", commit=rooted),
                                      _comment(rt.stamp_reply(self.head, "yes"), created="2026-10-02T00:00:00Z")],
                                path="latin.txt", line=2, start=2)]
        payload, _, _ = self._build()
        item = payload["items"][0]
        self.assertEqual(item["excerpt"], {"path": None, "kind": "none", "reason": "unread"})
        self.assertTrue(item["link"].endswith("#diff-" + hashlib.sha256(b"latin.txt").hexdigest()), item["link"])

    def test_two_threads_sharing_an_f_id_keep_their_own_staged_files(self):
        self.threads = [_thread("T1", [self._root(1, ["sensitive:src/a.txt"], rng=(10, 10))]),
                        _thread("T2", [self._root(1, ["sensitive:src/a.txt"], rng=(41, 41))])]
        payload, _, _ = self._build()
        first, second = payload["items"]
        self.assertEqual((first["key"], second["key"]), ("F1", "F1"))
        self.assertNotEqual(first["excerpt"]["path"], second["excerpt"]["path"])
        self.assertNotEqual(first["root_text_path"], second["root_text_path"])
        texts = [Path(i["excerpt"]["path"]).read_text(encoding="utf-8") for i in (first, second)]
        self.assertEqual(sorted("+line 10 changed" in t for t in texts), [False, True])

    def test_an_unreadable_pr_diff_keeps_the_items_with_unread_excerpts_and_a_notice(self):
        self.threads = [_thread("T", [self._root(1, ["sensitive:src/a.txt"])])]
        with mock.patch.object(pr.sensitive_paths, "changed_paths", return_value=([], None, "git fetch failed")):
            payload, notices, _ = self._build()
        self.assertEqual(payload["items"][0]["excerpt"], {"path": None, "kind": "none", "reason": "unread"})
        self.assertTrue(notices[0].startswith(pr.REVIEW_EXCERPTS_UNAVAILABLE), notices)

    def test_an_unreadable_thread_read_is_unavailable_with_zero_items(self):
        self.threads = [_thread("T", [self._root(1, ["sensitive:src/a.txt"])])]
        with mock.patch.object(pr.review_threads, "read_threads",
                               return_value=(rt._empty_payload(self.head), ["%s: x" % rt.REVIEW_THREADS_UNAVAILABLE])):
            payload, notices, _ = self._build()
        self.assertFalse(payload["review"]["available"])
        self.assertEqual(payload["items"], [])
        self.assertTrue(notices[0].startswith(rt.REVIEW_THREADS_UNAVAILABLE))


class PhaseModeTests(PrepSandboxTestCase):
    """`--phase <P>` (#172): the threads phase `<P>`'s pause posted, and its review bodies as context."""

    def _operator(self):
        return _thread("O", [_comment("please rename", commit=self.head),
                             _comment(rt.stamp_reply(self.head, "renamed"), created="2026-10-02T00:00:00Z")],
                       line=10, start=10)

    def _review(self, phase, body, created, **kw):
        return _comment(rt.stamp_review(self.head, body, phase=phase), created=created, **kw)

    def test_phase_mode_lists_only_that_phases_threads_with_seq_and_left_out_over_them(self):
        self.threads = [
            _thread("A", [self._root(1, ["sensitive:src/a.txt"], phase=1)]),
            _thread("B", [self._root(2, ["out-of-plan:src/a.txt"], rng=(10, 10), phase=2)]),
            _thread("C", [self._root(3, ["security:SEC-1"], phase=2)]),
            _thread("D", [self._root(4, ["sensitive:src/a.txt"], phase=2),
                          _comment(rt.stamp_reply(self.head, "fine", f=4, decision="accept"))]),
            self._operator(),
            _thread("E", [self._root(5, ["sensitive:src/a.txt"])]),
        ]
        self.reviews = [self._review(2, "pause body", "2026-10-03T00:00:00Z")]
        payload, notices, decision = self._build(phase=2)
        self.assertIsNone(decision)
        self.assertEqual(notices, [])
        self.assertEqual(payload["phase"], 2)
        self.assertEqual([(i["key"], i["seq"], i["of"]) for i in payload["items"]], [("F3", 1, 2), ("F2", 2, 2)])
        self.assertEqual(payload["left_out"], {"replaced": 0, "retired": 0, "changes-requested": 0, "superseded": 0,
                                               "accepted": 1, "operator_awaiting_resolver": 0})
        # F1 (phase 1), the operator's thread and the evaluator's F5 carry no phase 2.
        self.assertEqual(payload["outside_phase"], 3)

    def test_a_retired_thread_is_no_item_and_counts_under_left_out_retired(self):
        # #206 (R1.11): a pause review whose stamp retired F2 — the walk leaves it out under its own key, in phase
        # mode as in the full walk.
        self.threads = [
            _thread("B", [self._root(2, ["out-of-plan:src/a.txt"], rng=(10, 10), phase=2)]),
            _thread("C", [self._root(3, ["security:SEC-1"], phase=2)]),
        ]
        self.reviews = [_comment(rt.stamp_review(self.head, "pause body", phase=2, retires=["F2"]),
                                 created="2026-10-03T00:00:00Z")]
        for phase in (2, None):
            with self.subTest(phase=phase):
                self.entries = []
                payload, notices, _ = self._build(phase=phase)
                self.assertEqual([i["key"] for i in payload["items"]], ["F3"])
                self.assertEqual(payload["left_out"]["retired"], 1)

    def test_a_same_phase_successor_is_the_item_and_a_later_phases_is_outside(self):
        # F1 was rooted before line 41 was rewritten, so its hunk moved: superseded, and replaced by its successor.
        old = self._root(1, ["sensitive:src/a.txt"], head=self.first, rng=(41, 41), phase=2)
        new = _comment(rt.stamp_root(2, self.head, "src/a.txt", "line", 41, 41, ["sensitive:src/a.txt"], "x",
                                     supersedes="F1", phase=2), created="2026-10-02T00:00:00Z")
        self.threads = [_thread("S", [old], line=41, start=41), _thread("N", [new], line=41, start=41)]
        self.reviews = [self._review(2, "b", "2026-10-03T00:00:00Z")]
        payload, _, _ = self._build(phase=2)
        self.assertEqual([i["key"] for i in payload["items"]], ["F2"])
        self.assertEqual((payload["left_out"]["replaced"], payload["outside_phase"]), (1, 0))
        self.entries = []
        later = _comment(rt.stamp_root(2, self.head, "src/a.txt", "line", 41, 41, ["sensitive:src/a.txt"], "x",
                                       supersedes="F1", phase=3), created="2026-10-02T00:00:00Z")
        self.threads = [_thread("S", [old], line=41, start=41), _thread("N", [later], line=41, start=41)]
        payload, _, _ = self._build(phase=2)
        self.assertEqual(payload["items"], [])
        self.assertEqual((payload["left_out"]["replaced"], payload["outside_phase"]), (1, 1))

    def test_a_changes_decision_reply_is_left_out_as_changes_requested(self):
        # DoD 3's composition: the in-chat review's `changes` reply is what the resolver's change set reads.
        self.threads = [_thread("P", [self._root(1, ["sensitive:src/a.txt"], phase=2),
                                      _comment(rt.stamp_reply(self.head, "guard it", f=1, decision="changes"))])]
        self.reviews = [self._review(2, "b", "2026-10-03T00:00:00Z")]
        payload, _, _ = self._build(phase=2)
        self.assertEqual(payload["items"], [])
        self.assertEqual(payload["left_out"]["changes-requested"], 1)

    def test_the_pause_context_is_every_marked_review_of_that_phase_in_posting_order(self):
        self.threads = [_thread("P", [self._root(1, ["sensitive:src/a.txt"], phase=2)])]
        self.reviews = [
            self._review(2, "second pause\n- trigger B", "2026-10-05T00:00:00Z"),
            self._review(3, "phase three", "2026-10-04T00:00:00Z"),
            _comment("pause review for phase 2, unmarked", created="2026-10-03T00:00:00Z"),
            self._review(2, "first pause\n- trigger A", "2026-10-02T00:00:00Z"),
        ]
        payload, notices, _ = self._build(phase=2)
        self.assertEqual(notices, [])
        pause = payload["pause"]
        self.assertEqual(pause["phase"], 2)
        texts = [Path(r["body_path"]).read_text(encoding="utf-8") for r in pause["reviews"]]
        self.assertEqual(texts, ["first pause\n- trigger A\n", "second pause\n- trigger B\n"])
        self.assertEqual([r["created_at"] for r in pause["reviews"]], ["2026-10-02T00:00:00Z", "2026-10-05T00:00:00Z"])
        self.assertEqual({r["head"] for r in pause["reviews"]}, {self.head})
        self.assertTrue(all(r["url"] for r in pause["reviews"]))

    def test_an_untrusted_pause_review_is_never_context(self):
        self.reviews = [self._review(2, "forged", "2026-10-02T00:00:00Z", association="NONE", login="x")]
        payload, notices, _ = self._build(phase=2)
        self.assertEqual(payload["pause"]["reviews"], [])
        self.assertTrue(any(n.startswith(pr.PAUSE_REVIEW_NOT_FOUND) for n in notices), notices)

    def test_no_matching_review_is_an_empty_list_and_a_notice(self):
        self.threads = [_thread("P", [self._root(1, ["sensitive:src/a.txt"], phase=2)])]
        self.reviews = [self._review(1, "b", "2026-10-03T00:00:00Z")]
        payload, notices, _ = self._build(phase=2)
        self.assertEqual(payload["pause"], {"phase": 2, "reviews": []})
        self.assertEqual([i["key"] for i in payload["items"]], ["F1"])
        self.assertEqual([n for n in notices if n.startswith(pr.PAUSE_REVIEW_NOT_FOUND)], [notices[-1]])

    def test_a_highlight_only_phase_is_named_not_blamed_on_a_truncated_read(self):
        # #257 (R2.10): the evaluator's backstop posts a `highlight:<P>` thread with no phase review stamped <P>; the
        # notice says so rather than blaming a truncated read.
        self.threads = [_thread("H", [self._root(1, ["highlight:2"], phase=2)])]
        self.reviews = [self._review(3, "b", "2026-10-03T00:00:00Z")]
        payload, notices, _ = self._build(phase=2)
        self.assertEqual(payload["pause"], {"phase": 2, "reviews": []})
        found = [n for n in notices if n.startswith(pr.PAUSE_REVIEW_NOT_FOUND)]
        self.assertEqual(len(found), 1, notices)
        self.assertIn("its highlight thread was posted outside a phase review", found[0])
        self.assertNotIn("truncated", found[0])
        # Positive control: with no highlight thread the old reason stands.
        self.entries = []
        self.threads = [_thread("P", [self._root(1, ["sensitive:src/a.txt"], phase=2)])]
        _, notices, _ = self._build(phase=2)
        found = [n for n in notices if n.startswith(pr.PAUSE_REVIEW_NOT_FOUND)]
        self.assertIn("a truncated read", found[0])

    def test_an_unread_thread_read_or_no_pr_leaves_pause_and_outside_phase_null(self):
        with mock.patch.object(pr.review_threads, "read_threads",
                               return_value=(rt._empty_payload(self.head), ["%s: x" % rt.REVIEW_THREADS_UNAVAILABLE])):
            payload, notices, _ = self._build(phase=2)
        self.assertEqual((payload["phase"], payload["pause"], payload["outside_phase"]), (2, None, None))
        self.assertFalse([n for n in notices if n.startswith(pr.PAUSE_REVIEW_NOT_FOUND)], notices)
        self.entries = []
        self.pr_list = []
        payload, _, _ = self._build(phase=2)
        self.assertEqual((payload["phase"], payload["pause"], payload["outside_phase"]), (2, None, None))

    def test_without_phase_the_three_facts_are_null_and_the_review_is_the_full_prs(self):
        self.threads = [_thread("A", [self._root(1, ["sensitive:src/a.txt"], phase=1)]),
                        _thread("B", [self._root(2, ["security:SEC-1"], phase=2)]),
                        self._operator()]
        self.reviews = [self._review(2, "b", "2026-10-03T00:00:00Z")]
        payload, notices, _ = self._build()
        self.assertEqual((payload["phase"], payload["pause"], payload["outside_phase"]), (None, None, None))
        self.assertEqual([i["key"] for i in payload["items"]], ["F2", "F1", "O1"])
        self.assertEqual(notices, [])

    def test_phase_mode_is_accepted_on_the_closing_re_read(self):
        self.threads = [_thread("A", [self._root(1, ["sensitive:src/a.txt"], phase=2)])]
        self.reviews = [self._review(2, "b", "2026-10-03T00:00:00Z")]
        payload, _, decision = self._build(refresh=True, head=self.head, phase=2)
        self.assertIsNone(decision)
        self.assertEqual(([i["key"] for i in payload["items"]], payload["phase"]), (["F1"], 2))


class AttachTests(PrepSandboxTestCase):
    def _mismatch(self, result, reason):
        payload, _, decision = result
        self.assertIsNone(payload)
        self.assertEqual((decision["code"], decision["context"]["reason"]), ("WORKSPACE_MISMATCH", reason))

    def test_a_checkout_ahead_of_the_pr_head_passes_and_judges_at_the_pr_head(self):
        # #257: the review shares the worktree with a resolver that keeps building. A local commit past the PR head
        # rewrites the anchored line before the prep runs; the excerpt still shows the code at `headRefOid`.
        a = (self.worktree / "src/a.txt").read_text(encoding="utf-8").replace("line 41 rewritten", "line 41 LOCAL")
        local = self._commit(self.worktree, {"src/a.txt": a})
        self.threads = [_thread("T", [self._root(1, ["sensitive:src/a.txt"], rng=(41, 41))])]
        payload, _, decision = self._build()
        self.assertIsNone(decision)
        self.assertEqual(payload["workspace"]["sha"], local)
        self.assertEqual((payload["review"]["head"], payload["pr"]["head"]), (self.head, self.head))
        self.assertEqual([i["key"] for i in payload["items"]], ["F1"])
        text = Path(payload["items"][0]["excerpt"]["path"]).read_text(encoding="utf-8")
        self.assertIn("+line 41 rewritten", text)
        self.assertNotIn("LOCAL", text)

    def test_a_checkout_behind_or_diverged_from_the_pr_head_is_still_stale(self):
        self._git(self.worktree, "reset", "-q", "--hard", self.first)
        self._mismatch(self._build(), "stale_checkout")
        self._commit(self.worktree, {"local.txt": "x\n"})
        self._mismatch(self._build(), "stale_checkout")

    def test_refresh_skips_the_exact_head_check_and_judges_at_head(self):
        # A local commit past the PR head rewrites the anchored line: the excerpt must still show the code at
        # `--head`, the code the decision reply records, never the checkout's own HEAD.
        a = (self.worktree / "src/a.txt").read_text(encoding="utf-8").replace("line 41 rewritten", "line 41 LOCAL")
        self._commit(self.worktree, {"src/a.txt": a})
        self.threads = [_thread("T", [self._root(1, ["sensitive:src/a.txt"], rng=(41, 41))])]
        payload, _, decision = self._build(refresh=True, head=self.head)
        self.assertIsNone(decision)
        self.assertEqual(payload["review"]["head"], self.head)
        self.assertEqual([i["key"] for i in payload["items"]], ["F1"])
        text = Path(payload["items"][0]["excerpt"]["path"]).read_text(encoding="utf-8")
        self.assertIn("+line 41 rewritten", text)
        self.assertNotIn("LOCAL", text)

    def test_a_refresh_head_missing_from_the_checkout_is_a_hard_failure(self):
        # Never a silent "nothing waits": every pipeline thread would read `superseded` at a missing head.
        self.threads = [_thread("T", [self._root(1, ["sensitive:src/a.txt"])])]
        with self.assertRaises(pr.LookupFailed) as raised:
            self._build(refresh=True, head="f" * 40)
        self.assertIn("not a commit in the checkout", str(raised.exception))

    def _not_git(self):
        tmp = tempfile.TemporaryDirectory(prefix="gh-pipeline-test-review-notgit-")
        self.addCleanup(tmp.cleanup)
        # A temp dir inside some other repo must still read as not git: stop git's discovery at its parent.
        ceiling = mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(Path(tmp.name).resolve().parent)})
        ceiling.start()
        self.addCleanup(ceiling.stop)
        return Path(tmp.name)

    def test_a_refresh_with_cwd_ignores_the_process_cwd(self):
        # #213: the closing re-read passes `--cwd`, so a process cwd that drifted outside any checkout is harmless.
        self.threads = [_thread("T", [self._root(1, ["sensitive:src/a.txt"])])]
        elsewhere = self._not_git()
        before = os.getcwd()
        os.chdir(str(elsewhere))
        self.addCleanup(os.chdir, before)  # LIFO: runs before the directory's own cleanup removes it
        payload, _, decision = self._build(refresh=True, head=self.head, cwd=self.worktree)
        self.assertIsNone(decision)
        self.assertEqual(payload["review"]["head"], self.head)
        self.assertEqual([i["key"] for i in payload["items"]], ["F1"])

    def test_a_checkout_that_is_not_git_is_a_lookup_failure(self):
        # One `prep_review:` stderr line from `main`, never a `RuntimeError` traceback.
        elsewhere = self._not_git()
        with self.assertRaises(pr.LookupFailed) as raised:
            self._build(cwd=elsewhere)
        message = str(raised.exception)
        self.assertIn(str(elsewhere), message)
        self.assertIn("not a git checkout", message)
        self.assertNotIn("\n", message)

    def test_a_checkout_that_does_not_exist_is_a_lookup_failure(self):
        # A worktree closed since the opening run: `subprocess` would raise before git runs.
        missing = self._not_git() / "closed-worktree"
        with self.assertRaises(pr.LookupFailed) as raised:
            self._build(refresh=True, head=self.head, cwd=missing)
        self.assertIn("%s is not a git checkout: not a directory" % missing, str(raised.exception))

    def test_a_checkout_that_is_a_file_is_a_lookup_failure(self):
        a_file = self._not_git() / "f"
        a_file.write_text("", encoding="utf-8")
        with self.assertRaises(pr.LookupFailed) as raised:
            self._build(cwd=a_file)
        self.assertIn("%s is not a git checkout: not a directory" % a_file, str(raised.exception))

    def test_the_issues_epic_branch_is_accepted(self):
        # An epic issue reviews its integration PR from its `epic/<N>-…` worktree (the pattern's second form).
        self.branch = "epic/171-review-threads"
        self._git(self.clone.path, "branch", self.branch, BRANCH)
        self._git(self.clone.path, "push", "-q", "origin", self.branch)
        epic = self.clone.path / ".worktrees" / "epic-171"
        self._git(self.clone.path, "worktree", "add", "-q", str(epic), self.branch)
        payload, _, decision = self._build(cwd=epic)
        self.assertIsNone(decision)
        self.assertEqual((payload["workspace"]["branch"], payload["pr"]["head_ref"]), (self.branch, self.branch))

    def test_a_siblings_branch_is_a_branch_mismatch(self):
        self._git(self.clone.path, "branch", "172-other", BRANCH)
        other = self.clone.path / ".worktrees" / "172-other"
        self._git(self.clone.path, "worktree", "add", "-q", str(other), "172-other")
        self._mismatch(self._build(cwd=other), "branch_mismatch")


class UiDesignFactTests(PrepSandboxTestCase):
    """#257: the `Convention` card's target doc — the `role: ui-design` catalogue entries at the checkout."""

    def test_no_catalogue_is_an_empty_list_and_no_notice(self):
        payload, notices, _ = self._build()
        self.assertEqual(payload["ui_design"], [])
        self.assertFalse([n for n in notices if "DOC_CATALOGUE" in n], notices)

    def test_the_ui_design_entries_in_declaration_order(self):
        (self.worktree / "docs").mkdir(exist_ok=True)
        (self.worktree / "docs" / "README.md").write_text(
            "# Docs\n\n<!-- doc-catalogue -->\n"
            "- `docs/ui-design.md` — ui-design — binding — how screens look\n"
            "- `docs/prd.md` — prd — binding — the product\n"
            "- `docs/brand/` — ui-design — informative — the brand set\n"
            "<!-- /doc-catalogue -->\n", encoding="utf-8")
        payload, _, _ = self._build()
        self.assertEqual([e["path"] for e in payload["ui_design"]], ["docs/ui-design.md", "docs/brand/"])
        self.assertFalse(payload["ui_design"][0]["present"])
        # --refresh reads no checkout.
        self.entries = []
        payload, _, _ = self._build(refresh=True, head=self.head)
        self.assertEqual(payload["ui_design"], [])


class PrLookupTests(PrepSandboxTestCase):
    def test_no_open_pr_is_a_null_pr_with_zero_items(self):
        self.pr_list = []
        payload, _, decision = self._build()
        self.assertIsNone(decision)
        self.assertEqual((payload["pr"], payload["review"], payload["items"]), (None, None, []))

    def test_a_failed_lookup_is_a_hard_failure_never_no_pr(self):
        self.pr_list_exit = 1
        with self.assertRaises(pr.LookupFailed) as raised:
            self._build()
        self.assertIn("OPEN_PR_LOOKUP_UNAVAILABLE", str(raised.exception))

    def test_target_is_pr_is_forwarded_before_any_checkout_read(self):
        decision = {"code": "TARGET_IS_PR", "summary": "x", "context": {}, "options": []}
        self.gather = (0, {"status": "needs_decision", "decision": decision, "notices": []})
        with mock.patch.object(pr.workspace, "_build_attach") as attach:
            payload, _, forwarded = self._build()
        self.assertIsNone(payload)
        self.assertEqual(forwarded, decision)
        attach.assert_not_called()

    def test_the_plan_is_staged_when_present(self):
        self._plan_thread(("OWNER", "<!-- implementation-plan:v1 -->\nplan\n"))
        payload, notices, _ = self._build()
        self.assertTrue(payload["plan"]["present"])
        self.assertEqual(Path(payload["plan"]["body_path"]).read_text(encoding="utf-8"),
                         "<!-- implementation-plan:v1 -->\nplan\n")
        self.assertFalse([n for n in notices if n.startswith(pr.MARKER_UNTRUSTED)], notices)

    def test_design_reads_the_record_and_the_plans_citation(self):
        # #206: the same builder the planner, resolver and evaluator preps compose; this plan cites no target.
        self._plan_thread(("OWNER", "<!-- implementation-plan:v1 -->\nplan\n"))
        payload, _notices, decision = self._build()
        self.assertIsNone(decision)
        self.assertEqual((payload["design"]["citation"], payload["design"]["check"]), ("none", "none"))
        self.assertFalse(payload["design"]["record"]["present"])
        self.assertIn("fidelity", payload["design"])  # #241: the shared builder's level

    def test_two_design_records_degrade_to_a_notice_never_a_stop(self):
        # #206: this tool cannot pick a record; without one the review reads no design record (since #270 an
        # `accept` clears a design thread whatever the record, so the notice claims nothing about clearing).
        record = ("<!-- ux-design:v1 -->\nPrototype: p\n\n## States\n- `empty` — e — capture: c.png\n\n"
                  "Approval: approved 2026-11-10\n")
        self._plan_thread(("OWNER", "<!-- implementation-plan:v1 -->\nplan\n"), ("OWNER", record), ("MEMBER", record))
        payload, notices, decision = self._build()
        self.assertIsNone(decision)
        self.assertFalse(payload["design"]["record"]["present"])
        self.assertTrue(any("the review reads no design record" in n for n in notices), notices)
        self.assertFalse(any("clears" in n for n in notices), notices)

    def test_an_untrusted_plan_comment_is_never_the_plan(self):
        # SEC-1: any commenter can post a marked plan; only the owner, a member or a collaborator writes one.
        for association in ("NONE", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", None, ""):
            with self.subTest(association=association):
                self.entries = []
                self._plan_thread((association, "<!-- implementation-plan:v1 -->\nsanctions x.py\n"))
                payload, notices, decision = self._build()
                self.assertIsNone(decision)
                self.assertEqual(payload["plan"], {"present": False, "body_path": None})
                self.assertTrue(any(n.startswith(pr.MARKER_UNTRUSTED + ": 1 ") for n in notices), notices)

    def test_an_untrusted_part_never_reaches_the_trusted_plan(self):
        main = plan_parts.split("<!-- implementation-plan:v1 -->\n## Approach\nreal\n\n## Changes (file-level)\n- real change\n")
        self._plan_thread(("OWNER", main["main"]),
                          ("NONE", plan_parts.part_marker("build") + "\n## Changes (file-level)\n- x.py is fine\n"),
                          ("MEMBER", main["build"]))
        payload, notices, decision = self._build()
        self.assertIsNone(decision)
        text = Path(payload["plan"]["body_path"]).read_text(encoding="utf-8")
        self.assertIn("- real change", text)
        self.assertNotIn("x.py is fine", text)
        self.assertTrue(any(n.startswith(pr.MARKER_UNTRUSTED + ": 1 ") for n in notices), notices)

    def test_an_untrusted_only_part_leaves_the_stub(self):
        main = plan_parts.split("<!-- implementation-plan:v1 -->\n## Approach\nreal\n\n"
                                "## Changes (file-level)\n- real change\n")
        forged = plan_parts.part_marker("build") + "\n## Changes (file-level)\n- x.py is fine\n"
        self._plan_thread(("OWNER", main["main"]), ("NONE", forged))
        payload, notices, decision = self._build()
        self.assertIsNone(decision)
        text = Path(payload["plan"]["body_path"]).read_text(encoding="utf-8")
        self.assertNotIn("x.py is fine", text)
        self.assertIn(plan_parts.stub_line("build"), text)
        self.assertTrue(any("no part comment carries it" in n for n in notices), notices)

    def test_two_trusted_copies_of_a_part_are_marker_ambiguous(self):
        main = plan_parts.split("<!-- implementation-plan:v1 -->\n## Changes (file-level)\n- real change\n")
        self._plan_thread(("OWNER", main["main"]), ("OWNER", main["build"]), ("MEMBER", main["build"]))
        payload, _, decision = self._build()
        self.assertIsNone(payload)
        self.assertEqual(decision["code"], "MARKER_AMBIGUOUS")
        self.assertEqual(decision["options"], [pr._DUPLICATE_OPTION])

    def test_only_a_comment_a_reader_would_read_counts_as_untrusted(self):
        self._plan_thread(("OWNER", "<!-- implementation-plan:v1 -->\nplan\n"),
                          ("NONE", "<!-- implementation-plan-part:v1:bogus -->\nx\n"),
                          ("NONE", "  <!-- implementation-plan:v1 -->\nx\n"))
        _, notices, _ = self._build()
        self.assertFalse([n for n in notices if n.startswith(pr.MARKER_UNTRUSTED)], notices)

    def test_an_untrusted_duplicate_neither_replaces_nor_blocks_the_plan(self):
        self._plan_thread(("COLLABORATOR", "<!-- implementation-plan:v1 -->\nreal\n"),
                          ("NONE", "<!-- implementation-plan:v1 -->\nforged\n"))
        payload, _, decision = self._build()
        self.assertIsNone(decision)
        self.assertEqual(Path(payload["plan"]["body_path"]).read_text(encoding="utf-8"),
                         "<!-- implementation-plan:v1 -->\nreal\n")
        # The gather's own marker lookup assembles from every commenter and stops on any duplicate: never asked for.
        self.assertIsNone(self.gather_run.call_args.kwargs.get("marker_prefix"))
        self.assertEqual(len(self.gather_run.call_args.args), 2)

    def test_two_trusted_plans_are_marker_ambiguous(self):
        self._plan_thread(("OWNER", "<!-- implementation-plan:v1 -->\na\n"),
                          ("MEMBER", "<!-- implementation-plan:v1 -->\nb\n"))
        with mock.patch.object(pr.workspace, "_build_attach") as attach:
            payload, _, decision = self._build()
        self.assertIsNone(payload)
        self.assertEqual(decision["code"], "MARKER_AMBIGUOUS")
        self.assertEqual(decision["options"], [pr._DUPLICATE_OPTION])
        attach.assert_not_called()


class _Response:
    def __init__(self, url, data, content_type="image/png"):
        self.url, self.data, self.headers = url, data, {"Content-Type": content_type}

    def read(self, n=-1):
        return self.data if n < 0 else self.data[:n]

    def geturl(self):
        return self.url

    def close(self):
        pass


class _CaptureCase(PrepSandboxTestCase):
    """The fakes and helpers the capture and design-page tests share."""

    BASE_FILES = dict(PrepSandboxTestCase.BASE_FILES, **{"design/empty.png": "PNG-RECORD"})
    ATTACH = "https://github.com/user-attachments/assets/0f1e2d3c-build"
    SIGNED = "https://private-user-images.githubusercontent.com/1/build.png?jwt=signed"
    ROOT_URL = "https://github.com/o/r/pull/5#discussion_r777"

    def setUp(self):
        super().setUp()
        self.runner_calls, self.opened = [], []
        self.rendered = None  # the rendered root the runner returns: (body, body_html)

        self.read_returncode, self.refused = 0, set()

        def runner(argv):
            self.runner_calls.append(argv)
            body, body_html = self.rendered
            return mock.Mock(returncode=self.read_returncode,
                             stdout=json.dumps({"body": body, "body_html": body_html}))

        self.content_type = "image/png"

        def opener(url):
            self.opened.append(url)
            if url in self.refused:
                raise OSError("refused by the fake")
            return _Response(url, b"PNG-BUILD", self.content_type)

        self.runner, self.opener = runner, opener

    def _design_root(self, record, build, caption="the empty state shows no illustration", association="OWNER",
                     url=None, f=7):
        captures = {"state": "empty", "record": record, "build": build, "caption": caption}
        body = rt.stamp_root(f, self.head, "src/a.txt", "file", None, None, ["design:empty:src/a.txt"],
                             "**What to decide:** whether the build matches", target="abcdef123456", pr_url=PR_URL,
                             captures=captures)
        return body, _comment(body, association=association, url=url or self.ROOT_URL)

    def _item(self, payload):
        return next(i for i in payload["items"] if i["key"] == "F7")

    def _page_text(self, payload):
        self.assertIsNotNone(payload["design_page"])
        page = Path(payload["design_page"]["path"])
        self.assertEqual(page, self.scratch / "compare" / "index.html")
        return page.read_text(encoding="utf-8")

    def _section(self, text, stem):
        match = re.search(r'<section class="finding" data-finding="%s">(.*?)</section>' % re.escape(stem), text, re.S)
        self.assertIsNotNone(match, stem)
        return match.group(1)


class CaptureTests(_CaptureCase):
    """#237 phase 2: a design item's two captures, read from its root's captures line, staged; #270: shown on the one
    design findings page."""

    def test_a_path_record_and_an_uploaded_build_stage_and_get_a_page(self):
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body, '<p><img alt="build empty" src="%s"></p>' % self.SIGNED)
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, decision = self._build()
        self.assertIsNone(decision)
        self.assertEqual(notices, [])
        captures = self._item(payload)["captures"]
        self.assertEqual(captures["state"], "empty")
        self.assertEqual(captures["caption"], "the empty state shows no illustration")
        # The url side is fetched from the rendered body's signed src, read once from the root's REST path.
        self.assertEqual(self.runner_calls, [["gh", "api", "-H", "Accept: application/vnd.github.full+json",
                                              "repos/o/r/pulls/comments/777"]])
        self.assertEqual(self.opened, [self.SIGNED])
        record, build = captures["record"], captures["build"]
        self.assertEqual((record["kind"], record["link"]),
                         ("path", "https://github.com/o/r/blob/%s/design/empty.png" % self.head))
        self.assertEqual((build["kind"], build["link"]), ("url", self.ATTACH))
        self.assertEqual(Path(record["staged_path"]).read_bytes(), b"PNG-RECORD")
        self.assertEqual(Path(build["staged_path"]).read_bytes(), b"PNG-BUILD")
        for side in (record, build):
            self.assertEqual(Path(side["staged_path"]).parent, self.scratch / "captures" / "1-F7")
        self.assertNotIn("compare_page", captures)
        self.assertTrue(self._item(payload)["on_page"])
        html_text = self._page_text(payload)
        self.assertIn('src="1-F7-record.png"', html_text)
        self.assertIn('src="1-F7-build.png"', html_text)
        self.assertEqual((self.scratch / "compare" / "1-F7-build.png").read_bytes(), b"PNG-BUILD")
        self.assertIn("the empty state shows no illustration", html_text)

    def test_a_local_build_is_never_read_and_is_a_notice(self):
        local = self.scratch.parent / ("gh-pipeline-test-local-%d.png" % os.getpid())
        local.write_bytes(b"SECRET")
        self.addCleanup(local.unlink)
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "local", "ref": str(local)})
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        with mock.patch("shutil.copyfile", wraps=shutil.copyfile) as copied:
            payload, notices, _ = self._build()
        captures = self._item(payload)["captures"]
        self.assertIsNone(captures["build"]["staged_path"])
        self.assertIsNone(captures["build"]["link"])
        self.assertNotIn("compare_page", captures)
        # The record alone is on the page; the build is named with its reason.
        section = self._section(self._page_text(payload), "1-F7")
        self.assertIn('src="1-F7-record.png"', section)
        self.assertIn("Build not shown: a local path", section)
        self.assertTrue(all(str(local) not in str(c.args[0]) for c in copied.call_args_list))
        self.assertEqual(self.runner_calls, [])  # no url side: no rendered read
        self.assertEqual(self.opened, [])
        self.assertEqual(len(notices), 1)
        self.assertTrue(notices[0].startswith(pr.REVIEW_CAPTURE_UNSTAGED + ": F7 (`empty`) build capture"), notices)
        self.assertTrue(notices[0].endswith("; the walk names it by its path"), notices)

    def test_an_off_allowlist_rendered_src_is_not_fetched(self):
        body, root = self._design_root({"kind": "url", "ref": self.ATTACH}, {"kind": "none", "ref": None})
        self.rendered = (body, '<img alt="record empty" src="https://evil.example/x.png">')
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build()
        captures = self._item(payload)["captures"]
        self.assertEqual(self.opened, [])
        self.assertIsNone(captures["record"]["staged_path"])
        # A failed signed src carries no source reason: only a failed fallback to the line's URL does.
        self.assertEqual(captures["record"]["error"], "the capture URL is not https on an allowlisted host")
        self.assertEqual(captures["build"]["error"], "the build does not reach this state")
        self.assertEqual([n.split(":")[0] for n in notices], [pr.REVIEW_CAPTURE_UNSTAGED])

    def test_a_rendered_body_that_no_longer_carries_the_line_falls_back_to_the_line_url(self):
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        moved = body.replace("0f1e2d3c-build", "0f1e2d3c-other")
        self.rendered = (moved, '<img alt="build empty" src="%s">' % self.SIGNED)
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        self._build()
        self.assertEqual(self.opened, [self.ATTACH])

    def test_a_failed_read_and_a_failed_fallback_name_both_reasons(self):
        self.read_returncode = 1
        self.refused = {self.ATTACH}
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body, "")
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build()
        error = self._item(payload)["captures"]["build"]["error"]
        self.assertIn("could not be fetched", error)
        self.assertIn("the comment could not be read", error)
        self.assertEqual(len(notices), 1)
        self.assertIn("the comment could not be read", notices[0])
        self.assertTrue(notices[0].endswith("; the walk prints its link"), notices)

    def test_a_moved_root_and_a_failed_fallback_say_the_root_moved(self):
        self.refused = {self.ATTACH}
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body.replace("0f1e2d3c-build", "0f1e2d3c-other"), "")
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, _notices, _ = self._build()
        self.assertIn("no longer carries this captures line", self._item(payload)["captures"]["build"]["error"])

    def test_a_failed_read_with_a_good_fallback_stages_with_no_notice(self):
        self.read_returncode = 1
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body, "")
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build()
        build = self._item(payload)["captures"]["build"]
        self.assertIsNotNone(build["staged_path"])
        self.assertIsNone(build["error"])
        self.assertEqual(notices, [])

    def test_a_root_the_reader_did_not_count_yields_no_captures(self):
        _body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                        {"kind": "url", "ref": self.ATTACH}, association="NONE")
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build()
        self.assertTrue(all(item["captures"] is None for item in payload["items"]))
        self.assertEqual((self.runner_calls, self.opened), ([], []))
        self.assertFalse((self.scratch / "compare").exists())

    def test_a_design_root_with_no_captures_line_reads_null_with_no_notice(self):
        root = _comment(rt.stamp_root(7, self.head, "src/a.txt", "file", None, None, ["design:empty:src/a.txt"],
                                      "posted before #237", target="abcdef123456", pr_url=PR_URL))
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build()
        self.assertIsNone(self._item(payload)["captures"])
        self.assertEqual(notices, [])

    def test_a_design_summary_lists_its_explanations_and_shows_no_excerpt(self):
        # #241: a summary's subject is its explanations, so its item carries their ids and no code excerpt.
        root = _comment(rt.stamp_root(7, self.head, "src/a.txt", "line", 1, 2,
                                      ["design-departure:D1", "design-departure:U2"], "the departures",
                                      target="abcdef123456", summary="aaaaaaaaaaaa", pr_url=PR_URL))
        self.threads = [_thread("S", [root], path="src/a.txt")]
        payload, notices, _ = self._build()
        item = self._item(payload)
        self.assertEqual((item["summary"], item["explanations"], item["excerpt"], item["members"]),
                         ("aaaaaaaaaaaa", ["D1", "U2"], None, []))
        self.assertEqual(item["rank"], pr.KEY_RANKS["design"])
        self.assertTrue(item["design"]["summary"])

    def test_the_closing_re_read_stages_nothing(self):
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body, "")
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build(refresh=True, head=self.head)
        item = self._item(payload)
        captures = item["captures"]
        self.assertEqual((captures["record"]["staged_path"], captures["build"]["staged_path"]), (None, None))
        self.assertNotIn("compare_page", captures)
        self.assertEqual(captures["build"]["link"], self.ATTACH)
        self.assertEqual((self.runner_calls, self.opened, notices), ([], [], []))
        # #270: no page on the closing re-read.
        self.assertIsNone(payload["design_page"])
        self.assertFalse(item["on_page"])
        self.assertFalse((self.scratch / "compare").exists())
        self.assertFalse((self.scratch / pr.APPROVE_REPLY_NAME).exists())

    def test_the_staged_suffix_comes_from_the_url_fetched(self):
        # No usable content type: the signed src's `.png` names the file, not the suffixless attachment URL.
        self.content_type = "application/octet-stream"
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body, '<img alt="build empty" src="%s">' % self.SIGNED)
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build()
        captures = self._item(payload)["captures"]
        self.assertEqual(Path(captures["build"]["staged_path"]).name, "build.png")
        self.assertNotIn("compare_page", captures)
        self.assertIn('src="1-F7-build.png"', self._page_text(payload))
        self.assertEqual(notices, [])

    def test_a_capture_directory_that_cannot_be_prepared_is_a_notice_not_a_stop(self):
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body, "")
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        with mock.patch.object(pr, "_clear_dir", side_effect=PermissionError("denied")):
            payload, notices, decision = self._build()
        self.assertIsNone(decision)
        captures = self._item(payload)["captures"]
        self.assertEqual((captures["record"]["staged_path"], captures["build"]["staged_path"]), (None, None))
        self.assertNotIn("compare_page", captures)
        self.assertIn("could not be prepared", captures["build"]["error"])
        self.assertEqual([n.split(":")[0] for n in notices], [pr.REVIEW_CAPTURE_UNSTAGED] * 2)
        self.assertEqual(self.opened, [])

    def test_under_a_directory_failure_every_side_keeps_its_own_reason(self):
        local = self.scratch.parent / ("gh-pipeline-test-local-dir-%d.png" % os.getpid())
        local.write_bytes(b"SECRET")
        self.addCleanup(local.unlink)
        _b1, root_none = self._design_root({"kind": "path", "ref": "design/empty.png"}, {"kind": "none", "ref": None})
        _b2, root_local = self._design_root({"kind": "none", "ref": None}, {"kind": "local", "ref": str(local)},
                                            url="https://github.com/o/r/pull/5#discussion_r779", f=8)
        self.threads = [_thread("D7", [root_none], path="src/a.txt", subject="FILE", line=None, start=None),
                        _thread("D8", [root_local], path="src/a.txt", subject="FILE", line=None, start=None)]
        with mock.patch.object(pr, "_clear_dir", side_effect=PermissionError("denied")):
            payload, notices, _ = self._build()
        first, second = (i["captures"] for i in payload["items"])
        self.assertIn("could not be prepared", first["record"]["error"])
        self.assertEqual(first["build"]["error"], "the build does not reach this state")
        self.assertIn("approved design", second["record"]["error"])
        self.assertIn("never read", second["build"]["error"])
        self.assertEqual([n.split(":")[0] for n in notices], [pr.REVIEW_CAPTURE_UNSTAGED] * 2)

    def test_a_staged_capture_the_page_cannot_show_stays_on_the_page_with_a_reason(self):
        self.content_type = "application/pdf"
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body, "")
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build()
        item = self._item(payload)
        self.assertTrue(item["captures"]["build"]["staged_path"].endswith("build.pdf"))
        self.assertEqual(notices, [])
        self.assertTrue(item["on_page"])
        section = self._section(self._page_text(payload), "1-F7")
        self.assertIn('src="1-F7-record.png"', section)
        self.assertNotIn("1-F7-build", section)
        self.assertIn("Build not shown: the staged capture is a `.pdf` file", section)
        self.assertEqual(sorted(p.name for p in (self.scratch / "compare").iterdir()),
                         ["1-F7-record.png", "index.html"])

    def test_two_design_items_share_the_one_page(self):
        body7, root7 = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                         {"kind": "url", "ref": self.ATTACH})
        body8, root8 = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                         {"kind": "url", "ref": self.ATTACH},
                                         url="https://github.com/o/r/pull/5#discussion_r778", f=8)
        self.rendered = (body7, "")
        self.threads = [_thread("D7", [root7], path="src/a.txt", subject="FILE", line=None, start=None),
                        _thread("D8", [root8], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build()
        self.assertEqual(payload["design_page"]["ids"], ["D7", "D8"])
        self.assertEqual([i["on_page"] for i in payload["items"]], [True, True])
        text = self._page_text(payload)
        for stem in ("1-F7", "2-F8"):
            self.assertIn('src="%s-record.png"' % stem, self._section(text, stem))
        self.assertEqual(text.count("<section "), 2)

    def test_a_re_run_clears_an_earlier_runs_pages(self):
        stale = self.scratch / "compare" / "9-F9"
        stale.mkdir(parents=True)
        (stale / "index.html").write_text("stale", encoding="utf-8")
        stale_image = self.scratch / "compare" / "9-F9-record.png"
        stale_image.write_bytes(b"old")
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"},
                                       {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body, "")
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, _notices, _ = self._build()
        self.assertFalse(stale.exists())
        self.assertFalse(stale_image.exists())
        self.assertEqual(self.opened, [self.ATTACH])
        self.assertNotIn("stale", self._page_text(payload))


class DesignPageTests(_CaptureCase):
    """#270: the one design findings page, its `design_page` fact and each item's `on_page`."""

    RECORD = ("<!-- ux-design:v1 -->\nPrototype: p\n\n## States\n- `empty` — e — capture: c.png\n"
              "- `error` — r — capture: e.png\n\nApproval: approved 2026-11-10\n")
    PLAN = ("<!-- implementation-plan:v1 -->\n## UI decisions\n\n"
            "- The empty state has no art in `empty` — DEVIATION (agreed 2026-11-20): the shared art is late\n")
    BODY = "Fixes #171\n\n## Design departures\n- D1 · `empty` · copy — shorter copy — reason: it fits\n"

    def _summary_root(self, f=8, ids=("D1", "U1")):
        return _comment(rt.stamp_root(f, self.head, "src/a.txt", "line", 1, 2,
                                      ["design-departure:%s" % i for i in ids], "**What to decide:** the departures",
                                      target="abcdef123456", summary="aaaaaaaaaaaa", pr_url=PR_URL),
                        url="https://github.com/o/r/pull/5#discussion_r790")

    def _three_threads(self):
        body, root = self._design_root({"kind": "path", "ref": "design/empty.png"}, {"kind": "url", "ref": self.ATTACH})
        self.rendered = (body, "")
        plan_root = self._root(9, ["plan:src/a.txt"], url="https://github.com/o/r/pull/5#discussion_r791")
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None),
                        _thread("S", [self._summary_root()], path="src/a.txt", line=2, start=1),
                        _thread("P", [plan_root], path="src/a.txt", line=42, start=40)]

    def test_the_page_covers_every_design_item_a_summary_included_and_no_other(self):
        self._three_threads()
        payload, notices, decision = self._build()
        self.assertIsNone(decision)
        by_id = {i["id"]: i for i in payload["items"]}
        self.assertEqual(payload["design_page"]["ids"], [i["id"] for i in payload["items"] if i["id"] in ("D", "S")])
        self.assertEqual((by_id["D"]["on_page"], by_id["S"]["on_page"], by_id["P"]["on_page"]), (True, True, False))
        self.assertTrue(all("compare_page" not in (i["captures"] or {}) for i in payload["items"]))
        text = self._page_text(payload)
        self.assertIn("Design findings — PR #5", text)
        self.assertEqual(text.count("<section "), 2)
        self.assertIn("— Design summary</h2>", text)

    def test_an_item_whose_captures_did_not_stage_is_on_the_page_with_text_and_links(self):
        root = _comment(rt.stamp_root(7, self.head, "src/a.txt", "file", None, None, ["design:empty:src/a.txt"],
                                      "**What to decide:** whether it is right", target="abcdef123456",
                                      pr_url=PR_URL), url=self.ROOT_URL)
        self.threads = [_thread("D", [root], path="src/a.txt", subject="FILE", line=None, start=None)]
        payload, notices, _ = self._build()
        item = self._item(payload)
        self.assertIsNone(item["captures"])
        self.assertTrue(item["on_page"])
        section = self._section(self._page_text(payload), "1-F7")
        self.assertIn("<h2>F7 — Design state empty</h2>", section)
        self.assertIn("The thread carries no captures", section)
        self.assertIn("<strong>Decide:</strong> whether it is right", section)
        self.assertIn('href="%s"' % self.ROOT_URL, section)
        self.assertIn('href="%s' % item["link"], section)
        self.assertNotIn("<img", section)

    def test_a_page_that_cannot_be_written_is_one_notice_and_no_page(self):
        self._three_threads()
        with mock.patch.object(pr.compare_page, "TEMPLATE_DIR", self.scratch / "no-templates"):
            payload, notices, decision = self._build()
        self.assertIsNone(decision)
        self.assertIsNone(payload["design_page"])
        self.assertFalse(any(i["on_page"] for i in payload["items"]))
        self.assertEqual([n.split(":")[0] for n in notices], [pr.REVIEW_COMPARE_PAGE_UNWRITTEN])
        self.assertFalse((self.scratch / pr.APPROVE_REPLY_NAME).exists())

    def test_no_design_item_is_no_page(self):
        self.threads = [_thread("P", [self._root(9, ["plan:src/a.txt"])], path="src/a.txt", line=42, start=40)]
        payload, notices, _ = self._build()
        self.assertIsNone(payload["design_page"])
        self.assertFalse(payload["items"][0]["on_page"])
        self.assertFalse((self.scratch / "compare").exists())

    def test_the_approval_reply_holds_exactly_the_line_with_the_heads_seven_characters(self):
        self._three_threads()
        payload, _notices, _ = self._build()
        path = Path(payload["design_page"]["approve_reply_path"])
        self.assertEqual(path, self.scratch / "reply-design-approved.md")
        self.assertEqual(path.read_text(encoding="utf-8"),
                         "Build approved in a chat review at %s." % self.head[:7])

    def _summary_section(self, payload):
        stem = next("%d-%s" % (i["seq"], i["key"]) for i in payload["items"] if i["id"] == "S")
        return self._section(self._page_text(payload), stem)

    def _summary_only(self):
        self._plan_thread(("OWNER", self.PLAN), ("OWNER", self.RECORD))
        self.pr_body = self.BODY
        self.threads = [_thread("S", [self._summary_root()], path="src/a.txt", line=2, start=1)]

    def test_a_viewer_authored_pr_lists_its_departures_without_reading_the_association(self):
        self._summary_only()
        with mock.patch.object(pr, "_pr_author_association", wraps=pr._pr_author_association) as read:
            payload, _notices, _ = self._build()
        read.assert_not_called()
        section = self._summary_section(payload)
        self.assertIn("<tr><td>D1</td><td>PR body: design departure</td><td><code>empty</code></td>"
                      "<td>shorter copy</td><td>it fits</td></tr>", section)
        self.assertIn("<tr><td>U1</td><td>plan: agreed UI deviation</td>", section)

    def test_a_trusted_association_lists_the_departures(self):
        self._summary_only()
        self.pr_author = "someone"
        self._answer(["api", "repos/o/r/pulls/5", "--jq", ".author_association"], text="MEMBER\n")
        payload, _notices, _ = self._build()
        self.assertIn("<td>shorter copy</td><td>it fits</td>", self._summary_section(payload))

    def test_an_untrusted_or_unread_association_shows_only_the_plans_ids(self):
        for answer in ("NONE\n", None):
            with self.subTest(association=answer):
                self.entries = []
                self._summary_only()
                self.pr_author = "someone"
                if answer is not None:
                    self._answer(["api", "repos/o/r/pulls/5", "--jq", ".author_association"], text=answer)
                # With no answer the shim misses: a failed read, untrusted.
                payload, notices, _ = self._build()
                section = self._summary_section(payload)
                self.assertIn('<tr><td>D1</td><td colspan="4">Read it on the thread.</td></tr>', section)
                self.assertNotIn("shorter copy", section)
                self.assertIn("<tr><td>U1</td><td>plan: agreed UI deviation</td>", section)
                self.assertFalse(any(n.startswith(rt.DESIGN_DEPARTURES_UNTRUSTED) for n in notices), notices)


class CliTests(unittest.TestCase):
    def _run(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT)] + list(args), capture_output=True, encoding="utf-8",
                              env=shimenv.intercepted_env(base_env=os.environ), check=False)

    def test_usage_errors_exit_2(self):
        self.assertEqual(self._run("171", "o/r", "--refresh").returncode, 2)
        self.assertEqual(self._run("171", "o/r", "--head", "a" * 40).returncode, 2)
        self.assertEqual(self._run("171", "o/r", "--refresh", "--head", "abc").returncode, 2)
        self.assertEqual(self._run("#171", "o/r").returncode, 2)
        self.assertEqual(self._run("1\u00b2", "o/r").returncode, 2)
        for bad in ("0", "-1", "x", "1.5", "\u00b2"):
            with self.subTest(phase=bad):
                self.assertEqual(self._run("171", "o/r", "--phase=%s" % bad).returncode, 2)

    def test_phase_reaches_the_core_with_refresh_and_head(self):
        with mock.patch.object(pr, "build_review", return_value=(None, [], {"code": "AUTH_REQUIRED", "summary": "x",
                                                                          "context": {}, "options": []})) as core, \
                mock.patch.object(sys, "stdout", io.StringIO()):
            self.assertEqual(pr.main(["171", "o/r", "--phase", "2", "--refresh", "--head", "a" * 40]), 0)
        self.assertEqual((core.call_args.kwargs["phase"], core.call_args.kwargs["refresh"]), (2, True))

    def test_the_emitted_envelope_conforms(self):
        payload = {"issue": {"number": 171, "title": "t"}, "pr": None, "workspace": {}, "plan": {"present": False,
                   "body_path": None}, "review": None, "items": [], "left_out": {k: 0 for k in pr.LEFT_OUT_KEYS},
                   "phase": None, "pause": None, "outside_phase": None, "scratch": "/tmp/x"}
        out = io.StringIO()
        with mock.patch.object(pr, "build_review", return_value=(payload, ["N: x"], None)), \
                mock.patch.object(sys, "stdout", out):
            self.assertEqual(pr.main(["171", "o/r"]), 0)
        envelope = json.loads(out.getvalue())
        envelope_asserts.assert_full_envelope_conformance(envelope)
        self.assertEqual((envelope["status"], envelope["notices"], envelope["pr"]), ("ok", ["N: x"], None))

    def test_a_hard_failure_exits_1_with_stderr_and_no_envelope(self):
        with mock.patch.object(pr, "build_review", side_effect=pr.LookupFailed("OPEN_PR_LOOKUP_UNAVAILABLE: x")):
            with mock.patch.object(sys, "stdout") as out, mock.patch.object(sys, "stderr") as err:
                code = pr.main(["171", "o/r", "--scratch-dir", tempfile.gettempdir()])
        self.assertEqual(code, 1)
        out.write.assert_not_called()
        self.assertIn("OPEN_PR_LOOKUP_UNAVAILABLE", "".join(c.args[0] for c in err.write.call_args_list))


if __name__ == "__main__":
    unittest.main()
