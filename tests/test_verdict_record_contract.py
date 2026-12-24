"""Prompt contract for skills/_shared/verdict-record.md (#286): the one statement of how the
`<!-- evaluator-verdict:v1 -->` verdict record is written, replaced, counted and voided.

The record's bytes are `scripts/carry_forward.py`'s; this file pins that the shared contract names every field
the script writes, states each rule the evaluator (and, from #287, the merger) renders, and that the evaluator's
`references/base-update.md` §5 links it rather than restating it.
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import carry_forward  # noqa: E402

SHARED = REPO_ROOT / "skills" / "_shared" / "verdict-record.md"
BASE_UPDATE = REPO_ROOT / "skills" / "evaluator" / "references" / "base-update.md"


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def _section(text, start, end=None):
    i = text.index(start)
    j = text.index(end, i) if end is not None else len(text)
    return text[i:j]


class VerdictRecordContractTests(unittest.TestCase):
    def setUp(self):
        self.raw = SHARED.read_text(encoding="utf-8")
        self.text = _flat(SHARED)

    def test_it_names_the_marker_and_every_field_the_script_writes(self):
        self.assertIn(carry_forward.VERDICT_MARKER, self.text)
        holds = _section(self.text, "## What it holds", "## When it is written")
        for label, _key in carry_forward._FIELDS:
            self.assertIn("`%s`" % label, holds, label)
        for name in carry_forward.MERGE_BLOCKS:
            self.assertIn("`%s`" % name, holds, name)
        for strategy in carry_forward.MERGE_STRATEGIES:
            self.assertIn("`%s`" % strategy, holds, strategy)
        # The bytes are the script's alone: the contract never shows a record line to copy.
        self.assertIn("Its bytes are `carry_forward.py render`'s alone", holds)
        self.assertNotIn("- Approved at: ", self.raw)

    def test_a_record_before_286_and_an_older_reader(self):
        holds = _section(self.text, "## What it holds", "## When it is written")
        self.assertIn("A record written before #286", holds)
        self.assertIn("with `approved_at` and `merge` `null`", holds)
        self.assertIn("reads a record carrying the #286 lines as no record", holds)
        self.assertIn("its COMMENT voids none", holds)

    def test_an_approval_is_for_one_branch(self):
        holds = _section(self.text, "## What it holds", "## When it is written")
        self.assertIn("an APPROVE whose `Base` is not the PR's current base, or that names none, approves nothing", holds)
        self.assertIn("(`other-base`, or `no-approval-fields` when it names none)", holds)
        self.assertIn("The change of base alone voids nothing", holds)
        self.assertIn("unless the record was replaced or voided meanwhile", holds)
        self.assertIn("**What this does not cover.**", holds)

    def test_the_write_point_is_after_s6_and_just_before_the_review(self):
        when = _section(self.text, "## When it is written", "## The approval time")
        self.assertIn("**Every APPROVE writes one**, on every PR type", when)
        self.assertIn("**after S5.5**", when)
        self.assertIn("**after S6**", when)
        self.assertIn("**It is written last** (#287), just before the review posts", when)
        self.assertIn("The one exception is an APPROVE whose record no comment can hold", when)

    def test_the_approval_time_rule(self):
        rule = _section(self.text, "## The approval time", "## The recorded merge")
        self.assertIn("`facts.carry_forward.approved_at`", rule)
        self.assertIn("passes it as `--approved-at` when it is non-null", rule)
        self.assertIn("When the flag is absent, `render` stamps the current UTC time", rule)
        self.assertIn("the first APPROVE's into this branch since the last void", rule)
        self.assertIn("Every later APPROVE that replaces a counted APPROVE for the same branch keeps it", rule)
        self.assertIn("A void resets it", rule)
        self.assertIn("**Read it from the latest full prep.**", rule)

    def test_the_recorded_merge_reaches_render_as_files(self):
        merge = _section(self.text, "## The recorded merge", "## Replacing a record")
        self.assertIn("`--merge` is S6's strategy", merge)
        self.assertIn("as files, never on a shell line", merge)
        self.assertIn("With `--verdict APPROVE`, `render` requires `--merge` and `--base-file`", merge)
        self.assertIn("it refuses `--merge`, `--approved-at`, `--base-file` and the squash files", merge)
        self.assertIn("`--base-file` is `facts.carry_forward.base_path`", merge)
        self.assertIn("neither `render` nor a refresh takes the name on a shell line", merge)
        self.assertIn("refuses any other line break (a carriage return included)", merge)
        # The record holds S6's choice; the merger's own card can merge an epic otherwise (#287).
        self.assertIn("**An epic-integration PR's merge card.**", merge)
        self.assertIn("**Merge commit** / **Squash** / **Leave it** card", merge)
        self.assertIn("nothing re-renders it", merge)

    def test_the_replace_count_and_void_rules(self):
        replace = _section(self.text, "## Replacing a record", "## Which record counts")
        self.assertIn("`--delete-marker-id`", replace)
        self.assertIn("Only a record this account wrote is ever replaced", replace)
        count = _section(self.text, "## Which record counts", "## Voiding")
        for rule in ("written by this account", "trusted author association", "**never edited**",
                     "**parsing**", "**newest by `createdAt`**", "an older record never stands in for it"):
            self.assertIn(rule, count)
        void = _section(self.text, "## Voiding", "## The `BODY_TOO_LONG` fallback")
        self.assertIn("**A COMMENT voids the record** whenever one is counted", void)
        self.assertIn("**rewrites the counted record in place** with `gh_persist.py edit-comment`", void)
        self.assertIn("An edited record never counts again", void)
        self.assertIn("**posts the COMMENT record as a new comment** with no `--delete-marker-id`", void)
        self.assertIn("With no counted record, a COMMENT writes nothing", void)
        self.assertIn("among evaluators on a release carrying #286", void)

    def test_the_merger_reads_it_and_is_the_second_voider(self):
        intro = self.text[:self.text.index("## What it holds")]
        self.assertIn("Two do.", intro)
        self.assertIn("(../merger/references/leaving-the-queue.md) §1", intro)
        self.assertTrue((SHARED.parent / "../merger/references/leaving-the-queue.md").resolve().is_file())
        holds = _section(self.text, "## What it holds", "## When it is written")
        self.assertIn("approved with `none` only at the recorded head, with the target's tip in it", holds)
        self.assertIn("or `none` when it can never be carried", holds)
        void = _section(self.text, "## Voiding", "## The `BODY_TOO_LONG` fallback")
        self.assertIn("a PR it passes over keeps its record", void)

    def test_the_body_too_long_fallback_keeps_the_merge_fields(self):
        fallback = _section(self.text, "## The `BODY_TOO_LONG` fallback")
        self.assertIn("re-renders with `--inputs none` and without the three block files", fallback)
        self.assertIn("**The fallback keeps the approval time and the recorded merge**", fallback)
        self.assertIn("the same `--approved-at`, `--merge`, `--base-file` and squash files", fallback)
        self.assertIn("it can never be carried", fallback)
        # A squash body alone can pass the cap: the second refusal has a defined route, never an improvised one.
        self.assertIn("**When the fallback is refused too.**", fallback)
        self.assertIn("A second `BODY_TOO_LONG` means no record can be written for this APPROVE", fallback)
        self.assertIn("it voids the counted record, if there is one", fallback)
        section = _section(_flat(BASE_UPDATE), "## §5 The verdict record", "## §6 What the summary")
        self.assertIn("A second `BODY_TOO_LONG` (the squash body alone passes the cap) writes no record", section)


class ArchitectureRowTests(unittest.TestCase):
    def test_the_286_entry_records_the_newly_required_flag_and_the_older_reader(self):
        arch = _flat(REPO_ROOT / "docs" / "architecture.md")
        entry = arch.split("#286 (2026-12-21) added", 1)[1].split(" | ", 1)[0]
        self.assertIn("an APPROVE render without it, valid before, is a usage error", entry)
        self.assertIn("reads a record carrying them as no record", entry)
        self.assertIn("a squash `merge`'s body spilled per §3", entry)


class BaseUpdateRendersItTests(unittest.TestCase):
    def test_section_5_links_the_shared_contract_and_keeps_the_commands(self):
        text = _flat(BASE_UPDATE)
        section = _section(text, "## §5 The verdict record", "## §6 What the summary")
        self.assertIn("[`../../_shared/verdict-record.md`](../../_shared/verdict-record.md)", section)
        self.assertTrue((BASE_UPDATE.parent / "../../_shared/verdict-record.md").resolve().is_file())
        self.assertIn("carry_forward.py render --head <gated head> --verdict APPROVE", section)
        self.assertIn("gh_persist.py edit-comment <owner/repo> <comment_id>", section)
        # The rules it no longer states live in the shared file: §5 does not restate the counting rule.
        self.assertNotIn("includesCreatedEdit", section)


if __name__ == "__main__":
    unittest.main()
