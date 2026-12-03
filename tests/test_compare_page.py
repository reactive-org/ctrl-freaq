"""Tests for `scripts/compare_page.py` (#237, #270): the review walk's one design findings page."""

import copy
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Run alone (`python3 -m unittest tests.<module>`), scripts/ is not on the path: tests/run.py adds it for the suite.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import compare_page as cp  # noqa: E402
from pipelib.limits import ATTACH_IMAGE_TYPES  # noqa: E402

RECORD_LINK = "https://github.com/user-attachments/assets/r"
BUILD_LINK = "https://github.com/o/r/blob/abc/design/b.png"
THREAD_URL = "https://github.com/o/r/pull/5#discussion_r1"
CHANGE_URL = "https://github.com/o/r/pull/5/files#diff-abc"


class FillTests(unittest.TestCase):
    def test_values_are_escaped_except_html_slots(self):
        out = cp._fill("<p>{{text}}</p>{{body_html}}", {"text": "<b>&\"'", "body_html": "<i>x</i>"})
        self.assertEqual(out, "<p>&lt;b&gt;&amp;&quot;&#x27;</p><i>x</i>")

    def test_a_missing_or_unused_name_raises(self):
        with self.assertRaises(ValueError):
            cp._fill("{{a}}{{b}}", {"a": "x"})
        with self.assertRaises(ValueError):
            cp._fill("{{a}}", {"a": "x", "extra": "y"})

    def test_one_pass_never_rescans_an_inserted_value(self):
        out = cp._fill("{{a}}|{{b_html}}", {"a": "{{b_html}}", "b_html": "{{a}}"})
        self.assertEqual(out, "{{b_html}}|{{a}}")

    def test_a_backreference_in_a_value_is_literal(self):
        self.assertEqual(cp._fill("{{a}}", {"a": r"\1 \g<0>"}), r"\1 \g&lt;0&gt;")

    def test_the_templates_use_exactly_the_slots_the_module_fills(self):
        page = (cp.TEMPLATE_DIR / cp.PAGE_TEMPLATE).read_text(encoding="utf-8")
        finding = (cp.TEMPLATE_DIR / cp.FINDING_TEMPLATE).read_text(encoding="utf-8")
        self.assertEqual(set(cp._SLOT_RE.findall(page)), {"csp", "title", "style_html", "findings_html", "script_html"})
        self.assertEqual(set(cp._SLOT_RE.findall(finding)),
                         {"finding", "heading", "lines_html", "captures_html", "explanations_html", "links_html"})


class WritePageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gh-pipeline-test-compare-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.staged = self.tmp / "staged"
        self.staged.mkdir()
        self.record = self.staged / "record.png"
        self.record.write_bytes(b"R")
        self.build = self.staged / "build.svg"
        self.build.write_bytes(b"<svg/>")
        self.out = self.tmp / "out" / "compare"

    def _side(self, path, link, error=None):
        return {"kind": "path", "ref": "x", "link": link, "staged_path": str(path) if path else None, "error": error}

    def _finding(self, seq=1, key="F7", states=("empty",), caption="no illustration", record=None, build=None,
                 record_link=RECORD_LINK, build_link=BUILD_LINK, captures=True, decide="whether it matches",
                 impact="users — they see it", explanations=None, thread_id=None):
        caps = None
        if captures:
            caps = {"state": states[0] if states else None, "caption": caption,
                    "record": self._side(self.record if record is None else record, record_link,
                                         None if (self.record if record is None else record) else "no record"),
                    "build": self._side(self.build if build is None else build, build_link,
                                        None if (self.build if build is None else build) else "no build")}
        return {"id": thread_id or "T%d" % seq, "seq": seq, "key": key, "states": list(states), "captures": caps,
                "what_to_decide": decide, "impact": impact, "url": THREAD_URL, "link": CHANGE_URL,
                "explanations": explanations}

    def _write(self, findings, pr=5):
        path, ids = cp.write_page(self.out, pr, findings)
        return Path(path), ids, Path(path).read_text(encoding="utf-8")

    def _section(self, text, stem):
        match = re.search(r'<section class="finding" data-finding="%s">(.*?)</section>' % re.escape(stem), text, re.S)
        self.assertIsNotNone(match, stem)
        return match.group(1)

    def _files(self, root):
        return sorted(str(p.relative_to(root)) for p in Path(root).rglob("*"))

    def test_the_page_and_images_are_written_in_out_dir_only_named_from_seq_and_key(self):
        before = self._files(self.tmp)
        page, ids, text = self._write([self._finding(seq=1, key="F7"), self._finding(seq=2, key="F8")])
        self.assertEqual(page, self.out / "index.html")
        self.assertEqual(ids, ["T1", "T2"])
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         ["1-F7-build.svg", "1-F7-record.png", "2-F8-build.svg", "2-F8-record.png", "index.html"])
        added = set(self._files(self.tmp)) - set(before)
        self.assertTrue(all(a.startswith("out") for a in added), added)
        self.assertEqual((self.out / "1-F7-record.png").read_bytes(), b"R")
        self.assertIn('src="1-F7-record.png"', text)
        self.assertIn('src="2-F8-build.svg"', text)
        self.assertIn("<title>Design findings — PR #5</title>", text)

    def test_image_names_never_come_from_a_state_id(self):
        _page, _ids, text = self._write([self._finding(states=("../../evil",))])
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         ["1-F7-build.svg", "1-F7-record.png", "index.html"])
        self.assertFalse((self.tmp / "evil").exists())
        with self.assertRaises(ValueError):
            cp.write_page(self.out, 5, [self._finding(key="../x")])

    def test_github_text_is_escaped_and_never_substituted(self):
        hostile = '<script>alert(1)</script> "q" \'s\' {{findings_html}} {{title}} {{script_html}} {{findings}}'
        rows = [{"id": "D1", "source": "departure", "states": [hostile], "aspect": "copy", "text": hostile,
                 "reason": hostile}]
        _page, _ids, text = self._write([
            self._finding(seq=1, states=(hostile, "b"), caption=hostile, decide=hostile, impact=hostile),
            self._finding(seq=2, key="F9", captures=False, explanations=rows),
        ])
        self.assertNotIn("<script>alert", text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", text)
        self.assertIn("&quot;q&quot; &#x27;s&#x27;", text)
        for slot in ("{{findings_html}}", "{{title}}", "{{script_html}}", "{{findings}}"):
            self.assertIn(slot, text)
        # The page's own slots were filled exactly once: one title element, one script element.
        self.assertEqual(text.count("<title>"), 1)
        self.assertEqual(text.count("<script>"), 1)

    def test_csp_is_present_and_nothing_loads_remotely(self):
        _page, _ids, text = self._write([self._finding(build_link="/tmp/local/build.png")])
        self.assertRegex(text, r'<meta http-equiv="Content-Security-Policy" content="default-src &#x27;none&#x27;')
        self.assertNotIn("http:", text)
        self.assertEqual(re.findall(r'\bsrc="(?:https?:)?//', text), [])
        self.assertEqual(re.findall(r'src="https', text), [])
        self.assertEqual(re.findall(r'src="//', text), [])
        hrefs = re.findall(r'href="([^"]*)"', text)
        self.assertEqual(sorted(set(hrefs)), sorted({RECORD_LINK, THREAD_URL, CHANGE_URL}))
        self.assertIn('<span class="link">/tmp/local/build.png</span>', text)
        for tag in ("<object", "<embed", "<iframe", "<form", "<textarea"):
            self.assertNotIn(tag, text)

    def test_a_javascript_or_local_link_is_text_never_an_anchor(self):
        finding = self._finding(record_link="javascript:alert(1)", build_link="/home/me/b.png")
        finding["url"] = "javascript:alert(2)"
        _page, _ids, text = self._write([finding])
        self.assertNotIn('href="javascript', text)
        self.assertNotIn('href="/home', text)
        self.assertIn('<span class="link">javascript:alert(1)</span>', text)

    def test_the_only_input_is_the_overlay_slider(self):
        _page, _ids, text = self._write([self._finding()])
        inputs = re.findall(r"<input[^>]*>", text)
        self.assertEqual(len(inputs), 1)
        self.assertIn('type="range" min="0" max="100"', inputs[0])

    def test_each_section_carries_its_own_controls_with_no_ids_or_document_handler(self):
        _page, _ids, text = self._write([self._finding(seq=1, key="F7"), self._finding(seq=2, key="F8")])
        for stem in ("1-F7", "2-F8"):
            section = self._section(text, stem)
            self.assertIn('<button type="button" data-view="flip"', section)
            self.assertIn('data-view="overlay"', section)
            self.assertIn('class="opacity" type="range"', section)
            self.assertIn("Flip switches the two", section)
        self.assertNotRegex(text, r'\sid="')
        self.assertNotIn(" for=", text)
        self.assertNotIn("keydown", text)
        self.assertNotIn("getElementById", text)
        self.assertNotIn("document.addEventListener", text)
        self.assertIn("section.querySelector", cp._SCRIPT)
        self.assertIn("section[data-finding]", cp._SCRIPT)
        self.assertIn("prefers-color-scheme: dark", text)

    def test_a_difference_shows_its_heading_caption_decide_impact_and_links(self):
        _page, _ids, text = self._write([self._finding()])
        section = self._section(text, "1-F7")
        self.assertIn("<h2>F7 — Design state empty</h2>", section)
        self.assertIn('<p class="difference">no illustration</p>', section)
        self.assertIn("<strong>Decide:</strong> whether it matches", section)
        self.assertIn("<strong>Impact:</strong> users — they see it", section)
        self.assertIn('href="%s"' % THREAD_URL, section)
        self.assertIn('href="%s"' % CHANGE_URL, section)

    def test_no_caption_or_template_lines_fall_back(self):
        _page, _ids, text = self._write([self._finding(caption=None, decide=None, impact=None)])
        section = self._section(text, "1-F7")
        self.assertIn("The difference is on the thread.", section)
        self.assertNotIn("Decide:", section)
        self.assertNotIn("Impact:", section)

    def test_a_group_shows_its_first_members_captures_and_names_the_others(self):
        _page, _ids, text = self._write([self._finding(states=("empty", "loading", "error"))])
        section = self._section(text, "1-F7")
        self.assertIn("<h2>F7 — Design states empty, loading, error</h2>", section)
        self.assertIn("Approved design · <code>empty</code>", section)
        self.assertIn("The differences for <code>loading</code>, <code>error</code> are on the thread.", section)
        self.assertEqual(section.count('src="1-F7-record.png"'), 3)  # side by side, flip, overlay

    def test_a_summary_lists_one_row_per_id_and_reads_the_rest_on_the_thread(self):
        rows = [{"id": "D1", "source": "departure", "states": ["empty"], "aspect": "copy", "text": "shorter copy",
                 "reason": "found in testing"},
                {"id": "U2", "source": "plan", "states": ["empty", "error"], "aspect": None, "text": "no art",
                 "reason": None},
                {"id": "X1"}]
        _page, _ids, text = self._write([self._finding(states=(), captures=False, explanations=rows)])
        section = self._section(text, "1-F7")
        self.assertIn("<h2>F7 — Design summary</h2>", section)
        self.assertEqual(section.count("<tr><td>"), 3)
        self.assertIn("<tr><td>D1</td><td>PR body: design departure</td><td><code>empty</code></td>"
                      "<td>shorter copy</td><td>found in testing</td></tr>", section)
        self.assertIn("<td><code>empty</code>, <code>error</code></td><td>no art</td><td>—</td>", section)
        self.assertIn('<tr><td>X1</td><td colspan="4">Read it on the thread.</td></tr>', section)
        self.assertNotIn("<img", section)
        self.assertNotIn("The thread carries no captures", section)

    def test_one_staged_side_shows_alone_and_names_the_other_with_its_error(self):
        _page, _ids, text = self._write([self._finding(build=False)])
        section = self._section(text, "1-F7")
        self.assertIn('src="1-F7-record.png"', section)
        self.assertNotIn("data-view", section)
        self.assertIn("Build not shown: no build.", section)
        self.assertFalse(any(p.name.endswith("-build.svg") for p in self.out.iterdir()))

    def test_neither_side_or_no_captures_is_one_line_why(self):
        _page, _ids, text = self._write([self._finding(record=False, build=False),
                                         self._finding(seq=2, key="F8", captures=False)])
        first = self._section(text, "1-F7")
        self.assertNotIn("<img", first)
        self.assertIn("The page shows no image. Approved design not shown: no record.", first)
        second = self._section(text, "2-F8")
        self.assertNotIn("<img", second)
        self.assertIn("The thread carries no captures", second)

    def test_a_non_image_capture_drops_only_its_image_with_a_reason(self):
        pdf = self.staged / "record.pdf"
        pdf.write_bytes(b"%PDF")
        page, ids, text = self._write([self._finding(record=pdf)])
        self.assertEqual(ids, ["T1"])
        section = self._section(text, "1-F7")
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["1-F7-build.svg", "index.html"])
        self.assertNotIn("1-F7-record", section)
        self.assertNotIn("data-view", section)
        self.assertIn('src="1-F7-build.svg"', section)
        self.assertIn("Approved design not shown: the staged capture is a `.pdf` file", section)

    def test_write_page_does_not_mutate_its_findings(self):
        findings = [self._finding(), self._finding(seq=2, key="F8", captures=False,
                                                   explanations=[{"id": "D1"}])]
        before = copy.deepcopy(findings)
        self._write(findings)
        self.assertEqual(findings, before)

    def test_a_re_write_removes_earlier_images_and_never_follows_a_planted_symlink(self):
        self.out.mkdir(parents=True)
        outside = self.tmp / "outside.txt"
        outside.write_text("keep", encoding="utf-8")
        os.symlink(outside, self.out / "1-F7-record.png")
        os.symlink(outside, self.out / "index.html")
        (self.out / "9-F9-build.gif").write_bytes(b"old")
        (self.out / "3-F3-record.png").write_bytes(b"old")
        self._write([self._finding()])
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep")
        self.assertFalse((self.out / "1-F7-record.png").is_symlink())
        self.assertFalse((self.out / "index.html").is_symlink())
        self.assertFalse((self.out / "9-F9-build.gif").exists())
        self.assertFalse((self.out / "3-F3-record.png").exists())

    def test_an_unreadable_template_fails_before_anything_is_written(self):
        with mock.patch.object(cp, "TEMPLATE_DIR", self.tmp / "missing"):
            with self.assertRaises(OSError):
                cp.write_page(self.out, 5, [self._finding()])
        self.assertFalse(self.out.exists())

    def test_the_suffixes_are_the_image_types_gh_uploads(self):
        self.assertEqual(set(cp.IMAGE_SUFFIXES), {"." + t for t in ATTACH_IMAGE_TYPES})
        for suffix in cp.IMAGE_SUFFIXES:
            with self.subTest(suffix=suffix):
                image = self.staged / ("any" + suffix.upper())
                image.write_bytes(b"x")
                cp.write_page(self.out / suffix.strip("."), 5, [self._finding(record=image)])
                self.assertTrue((self.out / suffix.strip(".") / ("1-F7-record" + suffix)).exists())


if __name__ == "__main__":
    unittest.main()
